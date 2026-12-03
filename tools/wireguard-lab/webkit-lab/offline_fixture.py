"""Owned loopback-only WebKit controls. Never forwards a request or logs a URL."""
from __future__ import annotations

import contextlib
import http.server
import json
import threading
import time
import urllib.parse


class Fixture:
    def __init__(self, health_case: str = "valid", proxy: bool = False):
        self.health_case = health_case
        self.proxy = proxy
        self.port = 18696 if proxy else 18697
        self.counts = {"health": 0, "slow_image": 0, "other": 0, "responses": 0, "proxy_connect": 0, "proxy_get": 0}
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.server = None
        self.thread = None

    def __enter__(self):
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def setup(self):
                self.request.settimeout(3)
                super().setup()

            def log_message(self, *_args):
                pass

            def do_CONNECT(self):
                if not owner.proxy or self.path != "pureline.invalid:80":
                    self.send_error(400, "unsupported fixed fixture target")
                    return
                with owner.lock: owner.counts["proxy_connect"] += 1
                self._tunnel_target = "pureline.invalid"
                self.send_response_only(200, "Connection Established")
                self.end_headers()
                self.close_connection = False
                self.handle_one_request()
                self.close_connection = True

            def do_GET(self):
                # Fixed loopback paths only; no proxy, DNS or upstream socket.
                parsed = urllib.parse.urlsplit(self.path[:1024])
                if owner.proxy:
                    target = parsed.hostname or getattr(self, "_tunnel_target", "")
                    if target != "pureline.invalid":
                        self.send_error(400, "unsupported fixed fixture target")
                        return
                    with owner.lock: owner.counts["proxy_get"] += 1
                if parsed.path == "/health":
                    category = "health"
                    fields = urllib.parse.parse_qs(parsed.query, max_num_fields=2)
                    nonce = fields.get("nonce", [""])[0]
                    valid_nonce = len(nonce) == 32 and all(x in "0123456789abcdef" for x in nonce)
                    payload = {"schema": 1, "nonce": nonce if valid_nonce else "", "ready": True,
                               "runtime_manifest": "a" * 64, "timestamp": time.time(),
                               "coverage": {"ipv4": "synthetic", "ipv6": "synthetic"}}
                    case = owner.health_case
                    if case == "wrong_nonce": payload["nonce"] = ("a" if nonce[:1] != "a" else "b") + nonce[1:]
                    elif case == "wrong_manifest": payload["runtime_manifest"] = "b" * 64
                    elif case == "not_ready": payload["ready"] = False
                    elif case == "stale": payload["timestamp"] -= 180
                    elif case == "future": payload["timestamp"] += 180
                    elif case == "wrong_schema": payload["schema"] = 2
                    elif case == "boolean_schema": payload["schema"] = True
                    elif case == "number_ready": payload["ready"] = 1
                    elif case == "boolean_timestamp": payload["timestamp"] = True
                    elif case == "oversized": payload["padding"] = "x" * 600
                    body = json.dumps(payload, separators=(",", ":")).encode()
                    mime, status = "application/json", 503 if case == "http_error" else 200
                elif parsed.path == "/slow.png":
                    category = "slow_image"
                    # The image must still be pending when its source is retired.
                    owner.stopping.wait(5)
                    body, mime, status = b"invalid image control", "image/png", 200
                else:
                    category = "other"
                    body = b"<!doctype html><style>body{background:white}</style><h1>Owned loopback fixture</h1><p>Direct fallback would be an explicit failed control.</p>"
                    mime, status = "text/html", 200
                with owner.lock: owner.counts[category] += 1
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", mime)
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    with owner.lock: owner.counts["responses"] += 1
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        class Server(http.server.HTTPServer):
            # Reuse our own just-closed TIME_WAIT port, never SO_REUSEPORT or an
            # already-listening socket owned by another process.
            allow_reuse_address = True
            request_queue_size = 4

        self.server = Server(("127.0.0.1", self.port), Handler)
        self.server.timeout = 1
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self.thread.start()
        return self

    def snapshot(self):
        with self.lock: return dict(self.counts)

    def __exit__(self, *_args):
        self.stopping.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        if self.thread.is_alive(): raise RuntimeError("owned_fixture_thread_not_stopped")


def context(enabled: bool, health_case: str = "valid", proxy: bool = False):
    return Fixture(health_case, proxy) if enabled else contextlib.nullcontext(None)
