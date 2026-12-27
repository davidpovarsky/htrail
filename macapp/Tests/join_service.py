"""The real join service with a stand-in for the VPN interface, for the Mac and Windows tests."""
import json
import os
import socket
import sys
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path

if os.name == "nt":  # the list of apps is read the way the Linux server does, and Windows lacks these two
    os.O_NOFOLLOW, os.O_NONBLOCK = os.O_BINARY, 0
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server/pureline-devices"))
from registry import Registry
import service
from service import Devices, handler_for

service.proxy_ready = lambda **_: True  # there is no filter here, so nothing to ask whether it obeys the choices


class NoTunnel:
    def public_key(self):
        return "BwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwc="

    def sync(self, peers):
        pass


registry = Registry(Path(tempfile.mkdtemp()) / "devices.sqlite3")
person = registry.add_person(registry.add_customer(), "דנה")
Base = handler_for(Devices(registry, NoTunnel(), "192.0.2.1:51821", Path(sys.argv[1]).read_text()))


class Handler(Base):
    def do_GET(self):
        if self.path == "/remove-all":
            with registry.write() as db:
                db.execute("DELETE FROM devices")
        self.answer(200, len(registry.peers())) if self.path in ("/count", "/remove-all") else super().do_GET()


socket.getfqdn = lambda *_: "localhost"  # the server asks for its own name, which can take a Mac half a minute
server = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[3]) if len(sys.argv) > 3 else 0), Handler)
Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/pureline-join-test.json").write_text(json.dumps(
    {"url": f"http://127.0.0.1:{server.server_port}", "codes": [registry.make_code(person) for _ in range(2)]}))
server.serve_forever()
