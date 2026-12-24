"""What an app calls to join a device and to read its own level.

Listens on loopback only. Opening it to the internet needs HTTPS in front of it and the
owner's decision. Managing people and levels is not here: that waits for customer login.
"""
import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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
        joined = self.registry.enroll(body.get("code"), body.get("public_key"), body.get("name"), body.get("platform"))
        try:
            self.sync()
        except Exception:
            self.registry.remove_device(joined["device"])
            raise
        return {**joined, "dns": DNS, "endpoint": self.endpoint, "server_public_key": self.tunnel.public_key(),
                "allowed_ips": ["0.0.0.0/0", "::/0"],  # IPv6 enters and stops here, so it cannot go around the filter
                "certificate": self.certificate}


def handler_for(devices):
    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *_):
            pass  # addresses of customers do not belong in a log

        def answer(self, status, value):
            data = json.dumps(value).encode()
            self.send_response(status)
            for name, content in (("Content-Type", "application/json"), ("Cache-Control", "no-store"),
                                  ("Content-Length", str(len(data)))):
                self.send_header(name, content)
            self.end_headers()
            self.wfile.write(data)

        def device(self):
            match = re.fullmatch(r"Bearer ([\w-]{20,100})", self.headers.get("Authorization", ""))
            found = devices.registry.device_by_token(match[1]) if match and self.path == "/v1/device" else None
            if found is None:
                self.answer(401 if self.path == "/v1/device" else 404, {"error": "refused"})
            return found

        def do_GET(self):
            if device := self.device():
                self.answer(200, device)

        def do_DELETE(self):
            if device := self.device():
                devices.registry.remove_device(device["device"])
                devices.sync()
                self.answer(200, {"removed": True})

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", ""))
                if self.path != "/v1/enroll" or not 0 < size <= MAXIMUM_BODY:
                    raise Refused("bad_request")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise Refused("bad_request")
                self.answer(200, devices.enroll(body))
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
    a = p.parse_args()
    tunnel = Tunnel(a.interface, Path(a.key_file).read_text().strip(), a.port, a.wg)
    devices = Devices(Registry(a.db), tunnel, a.endpoint, Path(a.certificate).read_text())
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
    ThreadingHTTPServer(("127.0.0.1", a.listen), handler_for(devices)).serve_forever()


if __name__ == "__main__":
    main()
