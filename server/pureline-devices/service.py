"""What an app calls to join a device and to read its own level.

Listens on loopback only. Opening it to the internet needs HTTPS in front of it and the
owner's decision. The optional account site uses the same origin.
"""
import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from account_http import FILES, configured
from check_app_release import proxy_ready
from registry import Refused, Registry
from tunnel import DNS, Tunnel

MAXIMUM_BODY = 4096


class Devices:
    def __init__(self, registry, tunnel, endpoint, certificate):
        self.registry, self.tunnel = registry, tunnel
        self.endpoint, self.certificate = endpoint, certificate
        self.lock = threading.Lock()

    def sync(self):
        with self.lock:  # two at once could leave out the newer device
            self.tunnel.sync(self.registry.peers())

    def enroll(self, body):
        if body.get("app_choices") is True and not proxy_ready(choices_only=True):
            raise RuntimeError("app choices unavailable")
        joined = self.registry.enroll(body.get("code"), body.get("public_key"), body.get("name"),
                                      body.get("platform"), body.get("app_choices", False))
        try:
            self.sync()
        except Exception:
            self.registry.remove_device(joined["device"])
            raise
        return {**joined, "dns": DNS, "endpoint": self.endpoint, "server_public_key": self.tunnel.public_key(),
                "allowed_ips": ["0.0.0.0/0", "::/0"],  # IPv6 enters and stops here, so it cannot go around the filter
                "certificate": self.certificate}


class JoinServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # The default socketserver diagnostic includes the peer and exception text.
        print("join request failed", flush=True)


def handler_for(devices, website=None):
    class Handler(BaseHTTPRequestHandler):
        timeout = 10
        account_reply = False

        def log_message(self, *_):
            pass  # addresses of customers do not belong in a log

        def send_bytes(self, status, data, content_type, *headers):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            if self.account_reply:
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            for name, content in headers:
                self.send_header(name, content)
            self.end_headers()
            self.wfile.write(data)

        def answer(self, status, value, *headers):
            self.send_bytes(status, json.dumps(value).encode(), "application/json", *headers)

        def account_request(self):
            path = self.path.partition("?")[0]
            if not website or (path not in FILES and path != "/v1/account"
                               and not path.startswith(("/account/", "/v1/account/"))):
                return False
            self.account_reply = True
            website.serve(self, devices)
            return True

        def device(self, valid_path):
            match = re.fullmatch(r"Bearer ([\w-]{20,100})", self.headers.get("Authorization", ""))
            found = devices.registry.device_by_token(match[1]) if match and valid_path else None
            if found is None:
                self.answer(401 if valid_path else 404, {"error": "refused"})
            return found

        def do_GET(self):
            if self.account_request():
                return
            if self.path == "/v1/device":
                if device := self.device(True):
                    self.answer(200, device)
                return
            try:
                if device := self.device(self.path == "/v1/apps" and proxy_ready(choices_only=True)):
                    self.answer(200, devices.registry.apps(device["address"]))
            except Exception:
                self.answer(503, {"error": "unavailable"})

        def do_DELETE(self):
            if self.account_request():
                return
            if device := self.device(self.path == "/v1/device"):
                devices.registry.remove_device(device["device"])
                devices.sync()
                self.answer(200, {"removed": True})

        def body(self):
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= MAXIMUM_BODY:
                raise Refused("bad_request")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise Refused("bad_request")
            return body

        def do_PUT(self):
            if self.account_request():
                return
            try:
                match = re.fullmatch(r"/v1/apps/([^/]+)", self.path)
                device = self.device(match is not None and proxy_ready(choices_only=True))
                if not device:
                    return
                body = self.body()
                if body.keys() != {"choice"}:
                    raise Refused("bad_choice")
                devices.registry.set_device_choice(device["device"], match[1], body["choice"])
                self.answer(200, body)
            except Refused as error:
                status = {"managed": 409, "unknown_app": 404, "unknown_device": 401}.get(str(error), 400)
                self.answer(status, {"error": str(error)})
            except ValueError:
                self.answer(400, {"error": "bad_request"})
            except Exception:
                self.answer(503, {"error": "unavailable"})

        def do_POST(self):
            if self.account_request():
                return
            try:
                if self.path != "/v1/enroll":
                    raise Refused("bad_request")
                self.answer(200, devices.enroll(self.body()))
            except Refused as error:
                self.answer(400, {"error": str(error)})
            except ValueError:
                self.answer(400, {"error": "bad_request"})
            except Exception:
                self.answer(503, {"error": "unavailable"})

    return Handler


def main():
    p = argparse.ArgumentParser()
    for name in ("--db", "--key-file", "--certificate", "--endpoint"):
        p.add_argument(name, required=True)
    p.add_argument("--interface", default="wgpure0")
    p.add_argument("--port", type=int, default=51821)
    p.add_argument("--listen", type=int, default=18260)
    p.add_argument("--wg", default="wg")
    p.add_argument("--accounts-db")
    p.add_argument("--public")
    p.add_argument("--client-id")
    p.add_argument("--public-key", help="iTorah Ed25519 public key (PEM)")
    p.add_argument("--signups", choices=("invited", "open"), default="invited")
    a = p.parse_args()
    tunnel = Tunnel(a.interface, Path(a.key_file).read_text().strip(), a.port, a.wg)
    devices = Devices(Registry(a.db), tunnel, a.endpoint, Path(a.certificate).read_text())
    website = configured(a, devices.registry)
    devices.sync()

    def keep_in_step():
        # Devices removed by hand (manage.py) lose their key here; the proxy already refuses them.
        pause = threading.Event()
        while not pause.wait(60):
            try:
                devices.sync()
            except Exception as error:
                print(f"device list not applied: {type(error).__name__}", flush=True)
    threading.Thread(target=keep_in_step, daemon=True).start()
    JoinServer(("127.0.0.1", a.listen), handler_for(devices, website)).serve_forever()


if __name__ == "__main__":
    main()
