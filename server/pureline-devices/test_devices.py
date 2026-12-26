"""Registry and joining rules. No network or root needed: python -m unittest."""
import base64
import json
import os
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from registry import CODE_SECONDS, Levels, Refused, Registry
from service import Devices, handler_for
from tunnel import SHARES, TABLE, config, divide, names, routes


def key():
    return base64.b64encode(os.urandom(32)).decode()


class FakeTunnel:
    broken, peers = False, []

    def public_key(self):
        return "server"

    def sync(self, peers):
        if self.broken:
            raise RuntimeError("no interface")
        self.peers = peers


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = 1000.0
        self.db = Path(folder.name) / "devices.sqlite3"
        self.r = Registry(self.db, clock=lambda: self.now)
        self.person = self.r.add_person(self.r.add_customer(), "דנה")


class RegistryTest(Case):
    def join(self, **changes):
        return self.r.enroll(**{"code": self.r.make_code(self.person), "public_key": key(), "name": "Mac",
                                "platform": "macos", **changes})

    def refused(self, reason, call, *a, **k):
        with self.assertRaises(Refused) as caught:
            call(*a, **k)
        self.assertEqual(str(caught.exception), reason)

    def test_code_works_once_and_expires(self):
        code = self.r.make_code(self.person)
        self.join(code=code.lower())
        self.refused("bad_code", self.join, code=code)
        late = self.r.make_code(self.person)
        self.now += CODE_SECONDS
        self.refused("bad_code", self.join, code=late)

    def test_bad_input_does_not_burn_the_code(self):
        code, used = self.r.make_code(self.person), key()
        for reason, change in (("bad_public_key", {"public_key": "x"}), ("bad_public_key", {"public_key": None}),
                               ("bad_name", {"name": "a\nb"}), ("bad_platform", {"platform": "tv"})):
            self.refused(reason, self.join, code=code, **change)
        self.join(public_key=used)
        self.refused("key_in_use", self.join, code=code, public_key=used)
        self.join(code=code)

    def test_address_is_never_reused(self):
        first = self.join()
        self.r.remove_device(first["device"])
        self.assertNotEqual(self.join()["address"], first["address"])

    def test_secrets_are_not_stored(self):
        joined, code = self.join(), self.r.make_code(self.person)
        data = self.db.read_bytes()
        self.assertNotIn(joined["token"].encode(), data)
        self.assertNotIn(code.encode(), data)

    def test_undecided_levels_are_refused(self):
        for level in ("low", "medium", ""):
            self.refused("unknown_level", self.r.set_level, self.person, level)

    def test_proxy_sees_changes_and_removals(self):
        a, b = self.join(), self.join()
        levels = Levels(self.db)
        self.assertEqual(levels.refresh(), set())
        self.addCleanup(levels.db.close)
        self.assertEqual(levels.get(a["address"]), "high")
        self.r.remove_device(b["device"])
        self.assertEqual(levels.refresh(), {b["address"]})
        self.assertIsNone(levels.get(b["address"]))
        self.r.set_level(self.person, "blocked")
        self.assertEqual(levels.refresh(), {a["address"]})
        self.assertEqual(levels.refresh(), set())
        levels.db.close()  # Windows cannot delete an open file

    def test_every_peer_gets_only_its_own_address(self):
        a = self.join()
        text = config("k", 1, self.r.peers())
        self.assertIn(f"AllowedIPs = {a['address']}/32", text)
        self.assertEqual(text.count("AllowedIPs"), 1)


class PartsTest(unittest.TestCase):
    def test_undivided_is_what_runs_today(self):
        self.assertEqual(names("pltun0", 1), ["pltun0"])
        self.assertEqual(routes("wgpure0", 1), [("iif", "wgpure0", "lookup", "7764", "priority", "100")])
        self.assertEqual(divide("wgpure0", ["pltun0"]), "")

    def test_every_share_goes_to_a_part_that_exists(self):
        for parts in range(2, SHARES + 1):
            marks = {rule[3]: int(rule[5]) - TABLE for rule in routes("wgpure0", parts)}
            text = divide("wgpure0", names("pltun0", parts))
            shares = re.findall(r"0\.0\.0\.(\d+) : (0x[0-9a-f]+)", text)
            answers = re.findall(r'"pltun(\d+)" : (0x[0-9a-f]+)', text)
            self.assertEqual({mark: int(n) for n, mark in answers}, marks)
            self.assertEqual([int(n) for n, _ in shares], list(range(SHARES)))
            self.assertEqual({marks[mark] for _, mark in shares}, set(range(parts)))
            self.assertEqual(len(names("pltun0", parts)), parts)

    def test_impossible_numbers_are_refused(self):
        for parts in (0, -1, SHARES + 1):
            self.assertRaises(ValueError, names, "pltun0", parts)


class ServiceTest(Case):
    def setUp(self):
        super().setUp()
        self.tunnel = FakeTunnel()
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(Devices(self.r, self.tunnel, "host:1", "PEM")))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def call(self, method, path, body=None, token=None):
        request = urllib.request.Request(self.url + path, method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Authorization": f"Bearer {token}"} if token else {})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    def body(self):
        return {"code": self.r.make_code(self.person), "public_key": key(), "name": "PC", "platform": "windows"}

    def test_join_read_and_leave(self):
        status, joined = self.call("POST", "/v1/enroll", self.body())
        self.assertEqual((status, len(self.tunnel.peers)), (200, 1))
        self.assertEqual(self.call("GET", "/v1/device", token=joined["token"])[1]["level"], "high")
        self.assertEqual(self.call("GET", "/v1/device", token="x" * 43)[0], 401)
        self.assertEqual(self.call("DELETE", "/v1/device", token=joined["token"])[0], 200)
        self.assertEqual(self.tunnel.peers, [])
        self.assertEqual(self.call("GET", "/v1/device", token=joined["token"])[0], 401)

    def test_failed_tunnel_leaves_no_device(self):
        self.tunnel.broken = True
        self.assertEqual(self.call("POST", "/v1/enroll", self.body())[0], 503)
        self.assertEqual(self.r.peers(), [])

    def test_bad_requests(self):
        for body in ([], {}, {"code": 5}):
            self.assertEqual(self.call("POST", "/v1/enroll", body)[0], 400)
        self.assertEqual(self.call("POST", "/v1/other", {"a": 1})[0], 400)
        self.assertEqual(self.call("GET", "/")[0], 404)


if __name__ == "__main__":
    unittest.main()
