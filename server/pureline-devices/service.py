"""What an app calls to join a device and to read its own level.

Listens on loopback only. Opening it to the internet needs HTTPS in front of it and the
owner's decision. The optional account site uses the same origin.
"""
import argparse
import io
import json
import re
import socket
import sqlite3
import threading
from contextlib import suppress
from http.client import HTTPException, parse_headers
from time import monotonic
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from account_http import APP_CHOICE, APP_LIST, APP_PAGE, FILES, PERSON, configured
from check_app_release import proxy_ready
from registry import Refused, Registry, clean_key
from tunnel import DNS, Tunnel

MAXIMUM_BODY = 4096
RECEIVE_SECONDS = 10
WORKERS = 16
DEVICE_RESERVE = 4
FAMILY_RESERVE = 2
MAX_PENDING = 32


class Devices:
    def __init__(self, registry, tunnel, endpoint, certificate):
        self.registry, self.tunnel = registry, tunnel
        self.endpoint, self.certificate = endpoint, certificate
        self.server_key = None
        self.lock = threading.Lock()

    def sync(self, *, observe=False):
        with self.lock:  # two at once could leave out the newer device
            try:
                if observe:
                    self.registry.observe_handshakes(self.tunnel.handshakes)
            finally:
                # A failed read must not keep a peer removed by the manager.
                self.tunnel.sync(self.registry.peers())

    def leave(self, device):
        with self.lock:
            removed = self.registry.observe_handshakes(self.tunnel.handshakes, leaving=device)
            if removed:
                self.tunnel.sync(self.registry.peers())
            return removed

    @staticmethod
    def choices_ready():
        return proxy_ready(choices_only=True)

    def enroll(self, body):
        if body.get("app_choices") is True and not self.choices_ready():
            raise RuntimeError("app choices unavailable")
        if not self.server_key:
            # Before the code is spent: a device that joined must not depend on another program for the answer.
            try:
                self.server_key = clean_key(self.tunnel.public_key())
            except Refused:
                raise RuntimeError("invalid server key") from None
        joined = self.registry.enroll(body.get("code"), body.get("public_key"), body.get("name"),
                                      body.get("platform"), body.get("app_choices", False))
        try:
            self.sync()
        except Exception:
            self.registry.remove_device(joined["device"])
            raise
        return {**joined, "dns": DNS, "endpoint": self.endpoint, "server_public_key": self.server_key,
                "allowed_ips": ["0.0.0.0/0", "::/0"],  # IPv6 enters and stops here, so it cannot go around the filter
                "certificate": self.certificate}

    def answered(self, device, code):
        if self.registry.account_limits:
            # Only now has the device really joined. A failure here costs the page its confirmation, not the device its place.
            with suppress(sqlite3.Error):
                self.registry.record_joined(device, code)

    def unanswered(self, device):
        # It never got its settings and can't come back for them.
        self.registry.remove_device(device)
        self.sync()


class RequestInput(io.RawIOBase):
    def __init__(self, sock, deadline):
        self.connection, self.deadline = sock, deadline

    def readable(self):
        return True

    def readinto(self, buffer):
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        self.connection.settimeout(remaining)
        return self.connection.recv_into(buffer)


APP_REQUEST = re.compile((rf"(GET {APP_PAGE}|POST /v1/account/(ticket|token)|GET /v1/account(/ticket)?"
                          rf"|DELETE /v1/account/(session|ticket)|PUT {PERSON}"
                          rf"|GET {APP_LIST}|PUT {APP_CHOICE}) HTTP/1\.[01]\r?").encode())


def ready_device(request, accounts=True):
    # Only inspect overflow traffic. Peeking leaves the original request for the HTTP parser.
    try:
        data = request.recv(65537, socket.MSG_PEEK | socket.MSG_DONTWAIT)
    except BlockingIOError:
        return None
    line, newline, rest = data.partition(b"\n")
    if not data or len(data) > 65536:
        return False
    if not newline:
        return None
    if not (accounts and APP_REQUEST.fullmatch(line)) and not re.fullmatch(
            rb"(GET /v1/(device|apps)|DELETE /v1/device|POST /v1/enroll|PUT /v1/apps/[^\s/]+) HTTP/1\.[01]\r?", line):
        return False
    if not re.search(rb"\n\r?\n", data):
        return None
    stream = io.BytesIO(rest)
    headers = parse_headers(stream)
    size = int(headers.get("Content-Length", "0"))
    if len(rest) - stream.tell() < size <= MAXIMUM_BODY:
        return None
    return True


class JoinServer(ThreadingHTTPServer):
    request_queue_size = 64

    def __init__(self, *args, **kwargs):
        self.workers = {}
        self.pending = {}
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if len(self.pending) >= MAX_PENDING:
            self.service_actions()  # drops what expired and starts what can start
        if len(self.pending) >= MAX_PENDING:
            # A complete device request keeps its place. Only an unfinished one makes room, and never for a visitor.
            unfinished = next((r for r in self.pending if self.state(r) is None), None)
            if unfinished is None or self.state(request) is False:
                return self.shutdown_request(request)
            del self.pending[unfinished]
            self.shutdown_request(unfinished)
        self.pending[request] = (client_address, monotonic() + RECEIVE_SECONDS)

    def serve_forever(self, poll_interval=.05):
        try:
            super().serve_forever(poll_interval)
        finally:
            for request in self.pending:
                self.shutdown_request(request)
            self.pending.clear()

    def state(self, request):
        """True for a complete device request, None while it may still become one, False for anything else."""
        try:
            family = (getattr(self.RequestHandlerClass, "accounts_enabled", False)
                      and len(self.workers) < WORKERS - DEVICE_RESERVE)
            return ready_device(request, family)
        except (OSError, HTTPException, ValueError):
            return False

    def service_actions(self):
        # The listener alone owns admission. A partial request never blocks accept or uses
        # a reserved thread, even if its first bytes look like a device request.
        self.workers = {s: row for s, row in self.workers.items() if row[0].is_alive()}
        # Leave the last four slots exclusively for the device routes, even during family traffic.
        reserve = DEVICE_RESERVE
        if getattr(self.RequestHandlerClass, "accounts_enabled", False):
            reserve += FAMILY_RESERVE
        for request, (address, deadline) in list(self.pending.items()):
            ready = deadline > monotonic()
            if ready and len(self.workers) >= WORKERS - reserve:
                ready = self.state(request)
            if ready is None or (ready and len(self.workers) >= WORKERS):
                continue
            del self.pending[request]
            if ready:
                thread = threading.Thread(target=self.process_request_thread, args=(request, address), daemon=True)
                self.workers[request] = thread, deadline
                try:
                    thread.start()
                    continue
                except RuntimeError:
                    del self.workers[request]
            self.shutdown_request(request)

    def handle_error(self, request, client_address):
        # The default socketserver diagnostic includes the peer and exception text.
        print("join request failed", flush=True)


def handler_for(devices, website=None):
    class Handler(BaseHTTPRequestHandler):
        timeout = RECEIVE_SECONDS
        accounts_enabled = website is not None
        account_reply = False

        def setup(self):
            super().setup()
            if isinstance(self.server, JoinServer):
                self.rfile.close()
                deadline = self.server.workers[self.request][1]
                self.rfile = io.BufferedReader(RequestInput(self.request, deadline))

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
                if device := self.device(self.path == "/v1/apps" and devices.choices_ready()):
                    self.answer(200, devices.registry.apps(device["address"]))
            except Exception:
                self.answer(503, {"error": "unavailable"})

        def do_DELETE(self):
            if self.account_request():
                return
            if device := self.device(self.path == "/v1/device"):
                try:
                    if devices.leave(device["device"]):
                        self.answer(200, {"removed": True})
                    else:
                        self.answer(403, {"error": "needs_approval"})
                except Refused:
                    self.answer(401, {"error": "refused"})
                except Exception:
                    self.answer(503, {"error": "unavailable"})

        def body(self, *, object_pairs_hook=None):
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= MAXIMUM_BODY:
                raise Refused("bad_request")
            body = json.loads(self.rfile.read(size), object_pairs_hook=object_pairs_hook)
            if not isinstance(body, dict):
                raise Refused("bad_request")
            return body

        def do_PUT(self):
            if self.account_request():
                return
            try:
                match = re.fullmatch(r"/v1/apps/([^/]+)", self.path)
                device = self.device(match is not None and devices.choices_ready())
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
                body = self.body()
                joined = devices.enroll(body)
            except Refused as error:
                self.answer(400, {"error": str(error)})
            except ValueError:
                self.answer(400, {"error": "bad_request"})
            except Exception:
                self.answer(503, {"error": "unavailable"})
            else:
                try:
                    self.answer(200, joined)
                except OSError:
                    devices.unanswered(joined["device"])
                    raise
                devices.answered(joined["device"], body["code"])

    return Handler


def follow_provider(website, wait):
    # Wait first. A new process doesn't know how many questions the one before it asked in the last minute.
    failing = False
    while not wait(60):
        try:
            website.follow_provider()
            if failing:
                print("account check works again", flush=True)
            failing = False
        except Exception as error:
            if not failing:
                print(f"account check fails, deleted accounts stay open: {type(error).__name__}", flush=True)
            failing = True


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
                devices.sync(observe=True)
            except Exception as error:
                print(f"device list not applied: {type(error).__name__}", flush=True)
    threading.Thread(target=keep_in_step, daemon=True).start()

    if website:
        threading.Thread(target=follow_provider, args=(website, threading.Event().wait), daemon=True).start()
    JoinServer(("127.0.0.1", a.listen), handler_for(devices, website)).serve_forever()


if __name__ == "__main__":
    main()
