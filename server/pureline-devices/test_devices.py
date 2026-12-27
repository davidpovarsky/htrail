"""Registry and joining rules. No network or root needed: python -m unittest."""
import base64
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import closing, redirect_stdout
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import manage
from registry import CODE_SECONDS, Levels, Refused, Registry
from service import Devices, handler_for
from tunnel import Tunnel, config


def key():
    return base64.b64encode(os.urandom(32)).decode()


SERVER_KEY = key()


class FakeTunnel:
    broken, peers = False, []

    def __init__(self):
        self.connected = set()

    def handshakes(self):
        return {public: int(public in self.connected) for public, _ in self.peers}

    def public_key(self):
        return SERVER_KEY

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


class ProgramTest(Case):
    def test_service_runs_without_the_servers_key(self):
        """Accounts off, as today: only joining may depend on it."""
        joined = self.r.enroll(self.r.make_code(self.person), key(), "Mac", "macos")
        folder = self.db.parent
        (folder / "wg").write_text('#!/bin/sh\n[ "$1" = syncconf ] || [ -e "$0.works" ] && { cat >/dev/null; echo ' + key() + "; }\n")
        (folder / "wg").chmod(0o755)
        (folder / "any").write_text("any")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        self.r.clock = time.time
        code = self.r.make_code(self.person)
        program = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("service.py")), "--db", str(self.db),
                                    "--key-file", str(folder / "any"), "--certificate", str(folder / "any"), "--endpoint", "x",
                                    "--listen", str(port), "--wg", str(folder / "wg")])
        self.addCleanup(program.wait)
        self.addCleanup(program.terminate)

        def ask(method, path, body=None, **headers):
            for _ in range(100):
                try:
                    with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
                        conn.request(method, path, body and json.dumps(body), headers)
                        reply = conn.getresponse()
                        reply.read()
                        return reply.status
                except ConnectionRefusedError:
                    time.sleep(.1)
            self.fail("the service didn't start")
        body = dict(code=code, public_key=key(), name="phone", platform="ios")
        self.assertEqual(ask("GET", "/v1/device", Authorization="Bearer " + joined["token"]), 200)
        self.assertEqual(ask("POST", "/v1/enroll", body), 503)
        (folder / "wg.works").touch()
        self.assertEqual(ask("POST", "/v1/enroll", body), 200)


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

    def test_upgrade_while_proxy_running_and_read_failure(self):
        a, b = self.join(), self.join()
        with self.r.write() as db:
            db.execute("DROP TABLE person_app_choices")
            db.execute("DROP TABLE device_app_choices")
            db.execute("ALTER TABLE devices DROP COLUMN undecided")
            db.execute("ALTER TABLE devices DROP COLUMN choice_version")
            db.execute("ALTER TABLE people DROP COLUMN choice_version")
            db.execute("PRAGMA user_version=0")
        levels = Levels(self.db)
        levels.refresh()
        self.addCleanup(levels.db.close)
        self.assertEqual(levels.choices, {})
        self.assertEqual(levels.get(a["address"]), "high")
        upgraded = Registry(self.db)
        self.assertEqual(len(upgraded.peers()), 2)
        self.assertEqual(upgraded.read("SELECT undecided FROM devices"), [("today",), ("today",)])
        self.assertEqual(levels.refresh(), set())
        self.assertEqual(levels.undecided, {a["address"]: "today", b["address"]: "today"})
        upgraded.set_device_choice(a["device"], "telegram", "block")
        self.assertEqual(levels.refresh(), {a["address"]})
        self.assertEqual(levels.choices, {a["address"]: {"telegram": "block"}})
        upgraded.set_person_choice(self.person, "telegram", "open")
        self.assertEqual(levels.refresh(), {a["address"], b["address"]})
        self.assertEqual(levels.choices[a["address"]], {"telegram": "open"})
        upgraded.set_person_choice(self.person, "telegram", None)
        self.assertEqual(levels.refresh(), {a["address"], b["address"]})
        with upgraded.write() as db:
            db.execute("DROP TABLE device_app_choices")
        with self.assertRaises(sqlite3.Error):
            levels.refresh()
        self.assertEqual(levels.choices, {a["address"]: {"telegram": "block"}})
        with self.assertRaises(sqlite3.Error):
            Registry(self.db)
        self.assertEqual(upgraded.read("SELECT name FROM sqlite_master WHERE name='device_app_choices'"), [])

    def test_unchanged_enrollment_is_reused_across_registry_updates(self):
        import registry
        first = self.join(app_choices=True)
        levels = Levels(self.db)
        self.addCleanup(lambda: levels.db.close())
        with patch.object(registry, "enrollment_id", wraps=registry.enrollment_id) as digest:
            levels.refresh()
            self.r.set_device_choice(first["device"], "signal", "block")
            levels.refresh()
            self.assertEqual(digest.call_count, 1)

    def test_replacement_invalidates_both_versions_and_keeps_last_good_choices(self):
        device = self.join(app_choices=True)
        replacement = self.db.with_name("restored.sqlite3")
        replacement.write_bytes(self.db.read_bytes())
        self.r.set_device_choice(device["device"], "signal", "open")
        restored = Registry(replacement)
        restored.set_device_choice(device["device"], "signal", "block")
        levels = Levels(self.db)
        self.addCleanup(lambda: levels.db.close())
        levels.refresh()
        self.assertEqual(levels.choices[device["address"]], {"signal": "open"})
        # The replacement has the same device ID, owner counter and initial data_version.
        replacement.replace(self.db)
        self.assertEqual(levels.refresh(), {device["address"]})
        self.assertEqual(levels.choices[device["address"]], {"signal": "block"})
        self.db.replace(replacement)
        with self.assertRaises(OSError):
            levels.refresh()
        self.db.write_bytes(b"invalid registry")
        with self.assertRaises(sqlite3.Error):
            levels.refresh()
        self.assertEqual(levels.choices[device["address"]], {"signal": "block"})
        self.assertEqual(levels.undecided[device["address"]], "block")
        restored.set_person_choice(self.person, "signal", "open")
        replacement.replace(self.db)
        self.assertEqual(levels.refresh(), {device["address"]})
        self.assertEqual(levels.choices[device["address"]], {"signal": "open"})
        self.r.set_person_choice(self.person, "signal", None)
        self.assertEqual(levels.refresh(), {device["address"]})
        self.assertEqual(levels.choices[device["address"]], {"signal": "block"})

    def test_blocked_start_survives_read_failure_and_restart(self):
        a = self.join(app_choices=True)
        b = self.join(app_choices=False)
        levels = Levels(self.db)
        levels.refresh()
        self.addCleanup(levels.db.close)
        starts = {a["address"]: "block", b["address"]: "today"}
        self.assertEqual(levels.undecided, starts)
        with self.r.write() as db:
            db.execute("DROP TABLE person_app_choices")
        with self.assertRaises(sqlite3.Error):
            levels.refresh()
        self.assertEqual(levels.undecided, starts)
        cold = Levels(self.db)
        with self.assertRaises(sqlite3.Error):
            cold.refresh()
        self.addCleanup(cold.db.close)
        self.assertIsNone(cold.get(a["address"]))
        with self.assertRaises(sqlite3.Error):
            Registry(self.db)

    def test_missing_default_on_marked_database_is_not_recreated(self):
        self.join(app_choices=True)
        with self.r.write() as db:
            db.execute("ALTER TABLE devices DROP COLUMN undecided")
        with self.assertRaises(sqlite3.Error):
            Registry(self.db)

    def test_unchanged_saves_do_not_write_or_reload(self):
        a = self.join()
        levels = Levels(self.db)
        levels.refresh()
        self.addCleanup(levels.db.close)
        for save, key in ((self.r.set_device_choice, a["device"]), (self.r.set_person_choice, self.person)):
            for choice in ("block", "open", None):
                save(key, "telegram", choice)
                levels.refresh()
                version = levels.version
                save(key, "telegram", choice)
                self.assertEqual(levels.refresh(), set())
                self.assertEqual(levels.version, version)

    def test_reload_only_reads_changed_owners(self):
        a, b = self.join(), self.join()
        self.r.set_device_choice(b["device"], "signal", "open")
        levels = Levels(self.db)
        levels.refresh()
        self.addCleanup(levels.db.close)
        old = levels.choices[b["address"]]
        self.r.set_device_choice(a["device"], "signal", "block")
        self.assertEqual(levels.refresh(), {a["address"]})
        self.assertIs(levels.choices[b["address"]], old)
        with self.r.write() as db:
            db.execute("UPDATE device_app_choices SET choice='block' WHERE device=?", (b["device"],))
        self.assertEqual(levels.refresh(), {b["address"]})
        self.assertLess(levels.db.execute("PRAGMA busy_timeout").fetchone()[0], 100)

    def test_choices_belong_to_their_person_and_device(self):
        a = self.join()
        self.r.set_device_choice(a["device"], "signal", "block")
        self.r.set_person_choice(self.person, "signal", "open")
        self.refused("managed", self.r.set_device_choice, a["device"], "signal", None)
        self.refused("unknown_app", self.r.set_person_choice, self.person, "missing", "block")
        self.refused("bad_choice", self.r.set_person_choice, self.person, "signal", 1)
        self.r.remove_device(a["device"])
        self.assertEqual(self.r.read("SELECT * FROM device_app_choices"), [])
        self.assertEqual(len(self.r.read("SELECT * FROM person_app_choices")), 1)
        with self.r.write() as db:
            db.execute("DELETE FROM people WHERE id=?", (self.person,))
        self.assertEqual(self.r.read("SELECT * FROM person_app_choices"), [])

    def test_leave_default_and_management(self):
        with self.r.write() as db:
            other = db.execute("INSERT INTO people(customer,name,level) SELECT customer,'B','high' FROM people").lastrowid
        self.assertEqual(self.r.read("SELECT leave FROM people"), [("approval",), ("approval",)])
        joined = self.join()
        manage.main(self.db, "leave", str(self.person), "free")
        output = io.StringIO()
        with redirect_stdout(output):
            manage.main(self.db, "list")
        self.assertEqual(output.getvalue().splitlines(), [
            f"{self.person}\tדנה\thigh\t{joined['device']}\tMac\tmacos\t{joined['address']}\tfree",
            f"{other}\tB\thigh\tNone\tNone\tNone\tNone\tapproval"])
        self.refused("bad_leave", manage.main, self.db, "leave", str(other), "yes")
        self.refused("unknown_person", manage.main, self.db, "leave", "999", "free")
        manage.main(self.db, "leave", str(self.person), "approval")
        self.assertEqual(Registry(self.db).device_by_token(joined["token"])["leave"], "approval")

    def test_v21_upgrade_restart_and_rollback(self):
        old = ModuleType("v21")
        old.__file__ = str(Path(__file__).with_name("registry.py"))
        source = subprocess.check_output(["git", "show", "38ae8e5:server/pureline-devices/registry.py"],
                                         cwd=Path(__file__).parent)
        exec(compile(source, old.__file__, "exec"), vars(old))
        path = self.db.with_name("v21.sqlite3")
        original = old.Registry(path)
        customer = original.add_customer()
        person = original.add_person(customer, "A")
        first = original.enroll(original.make_code(person), key(), "Mac", "macos", True)
        original.set_device_choice(first["device"], "signal", "block")
        readers = [old.Levels(path), Levels(path)]

        def check_readers():
            for reader in readers:
                self.assertEqual(reader.refresh(), set())
                self.assertEqual(reader.get(first["address"]), "high")
                self.assertEqual(reader.choices[first["address"]], {"signal": "block"})

        check_readers()
        for reader in readers:
            self.addCleanup(reader.db.close)
        upgraded = Registry(path)
        self.assertEqual(upgraded.read("PRAGMA user_version"), [(1,)])
        self.assertEqual(upgraded.device_by_token(first["token"])["leave"], "free")
        self.assertEqual(upgraded.read("SELECT connected FROM devices"), [(1,)])
        upgraded.set_leave(person, "approval")
        check_readers()
        rollback = old.Registry(path)
        other = rollback.add_person(customer, "B")
        joined = rollback.enroll(rollback.make_code(other), key(), "PC", "windows")
        self.assertEqual(rollback.device_by_token(joined["token"])["person"], "B")
        self.assertEqual(rollback.read("SELECT connected FROM devices WHERE id=?", joined["device"]), [(1,)])
        self.assertEqual(rollback.device_by_token(first["token"])["level"], "high")
        rollback.remove_device(joined["device"])
        self.assertIsNone(rollback.device_by_token(joined["token"]))
        restarted = Registry(path)
        self.assertEqual(restarted.read("SELECT leave FROM people"), [("approval",), ("approval",)])
        check_readers()

    def test_failed_migration_rolls_back_both_columns(self):
        self.join()
        with self.r.write() as db:
            db.execute("ALTER TABLE devices DROP COLUMN connected")
            db.execute("ALTER TABLE people DROP COLUMN leave")
            db.execute("CREATE TRIGGER stop BEFORE UPDATE ON people BEGIN SELECT RAISE(ABORT,'stop'); END")
        with self.assertRaisesRegex(sqlite3.Error, "stop"):
            Registry(self.db)
        for table, column in (("people", "leave"), ("devices", "connected")):
            self.assertNotIn(column, [row[1] for row in self.r.read(f"PRAGMA table_info({table})")])
        with self.r.write() as db:
            db.execute("DROP TRIGGER stop")
            db.execute("ALTER TABLE devices ADD COLUMN connected INTEGER DEFAULT 1")
        with self.assertRaises(sqlite3.DatabaseError):
            Registry(self.db)

    def test_every_peer_gets_only_its_own_address(self):
        a = self.join()
        text = config("k", 1, self.r.peers())
        self.assertIn(f"AllowedIPs = {a['address']}/32", text)
        self.assertEqual(text.count("AllowedIPs"), 1)


class ServiceTest(Case):
    def setUp(self):
        super().setUp()
        self.tunnel = FakeTunnel()
        self.ready = self.enterContext(patch("service.proxy_ready", return_value=True))
        self.devices = Devices(self.r, self.tunnel, "host:1", "PEM")
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.devices))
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

    def test_enrollment_probe_is_non_mutating(self):
        self.assertEqual(self.call("POST", "/v1/enroll", {"public_key": "!"}), (400, {"error": "bad_public_key"}))
        self.assertFalse(self.r.peers())
        self.assertFalse(self.tunnel.peers)

    def test_join_read_and_leave(self):
        status, joined = self.call("POST", "/v1/enroll", self.body())
        self.assertEqual((status, len(self.tunnel.peers)), (200, 1))
        self.assertEqual(self.call("GET", "/v1/device", token=joined["token"])[1]["level"], "high")
        self.assertEqual(self.call("GET", "/v1/device", token="x" * 43)[0], 401)
        self.assertEqual(self.call("DELETE", "/v1/device", token=joined["token"])[0], 200)
        self.assertEqual(self.tunnel.peers, [])
        self.assertEqual(self.call("GET", "/v1/device", token=joined["token"])[0], 401)

    def test_installed_app_cannot_leave_after_first_handshake_between_ticks(self):
        body = self.body()
        status, joined = self.call("POST", "/v1/enroll", body)
        self.assertEqual(status, 200)
        self.assertEqual(set(joined), {"device", "address", "token", "dns", "endpoint", "server_public_key",
                                       "allowed_ips", "certificate"})
        token = joined["token"]
        self.r.set_device_choice(joined["device"], "signal", "block")
        self.tunnel.connected.add(body["public_key"])
        denied = (403, {"error": "needs_approval"})
        with patch.object(self.tunnel, "sync") as sync:
            self.assertEqual(self.call("DELETE", "/v1/device", token=token), denied)
            sync.assert_not_called()
        self.assertEqual(self.call("GET", "/v1/device", token=token), (200, {
            "device": joined["device"], "name": "PC", "platform": "windows", "address": joined["address"],
            "person": "דנה", "level": "high", "leave": "approval"}))
        self.assertEqual(self.r.read("SELECT choice FROM device_app_choices"), [("block",)])
        self.tunnel.connected.clear()
        self.devices.registry = Registry(self.db)
        self.assertEqual(self.call("DELETE", "/v1/device", token=token), denied)
        manage.main(self.db, "remove", str(joined["device"]))
        for method in ("GET", "DELETE"):
            self.assertEqual(self.call(method, "/v1/device", token=token), (401, {"error": "refused"}))

    def test_unreadable_or_missing_handshake_never_allows_cleanup(self):
        joined = self.call("POST", "/v1/enroll", self.body())[1]
        token = joined["token"]
        public, _ = self.tunnel.peers[0]
        self.devices.tunnel = Tunnel("test0", "", 1, "custom-wg")
        with patch.object(self.devices.tunnel, "sync") as sync, patch("tunnel.run") as run:
            for result in (RuntimeError("offline"), "", f"{key()} 0", f"{public} ?", f"{public} -1",
                           f"{public} 0\nbad 0", f"{public} 1\n{public} 0", f"{public} 0\ninvalid"):
                run.side_effect = [result]
                self.assertEqual(self.call("DELETE", "/v1/device", token=token), (503, {"error": "unavailable"}))
                self.assertEqual(self.tunnel.peers, self.r.peers())
            sync.assert_not_called()
            run.assert_called_with("custom-wg", "show", "test0", "latest-handshakes")
            run.side_effect = None
            run.return_value = f"{public}\t0"
            self.assertEqual(self.call("DELETE", "/v1/device", token=token), (200, {"removed": True}))

    def test_free_device_leaves_when_handshakes_cannot_be_read(self):
        joined = self.call("POST", "/v1/enroll", self.body())[1]
        self.r.set_leave(self.person, "free")
        with patch.object(self.tunnel, "handshakes", side_effect=RuntimeError("offline")):
            self.assertEqual(self.call("DELETE", "/v1/device", token=joined["token"]), (200, {"removed": True}))
        self.assertEqual(self.tunnel.peers, [])

    def test_removed_device_is_cut_off_when_handshakes_cannot_be_read(self):
        kept, removed = (self.call("POST", "/v1/enroll", self.body())[1] for _ in range(2))
        self.r.remove_device(removed["device"])
        self.assertEqual(len(self.tunnel.peers), 2)
        with patch.object(self.tunnel, "handshakes", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                self.devices.sync(observe=True)
        self.assertEqual([address for _, address in self.tunnel.peers], [kept["address"]])

    def test_minute_read_survives_interface_restart_and_free_is_per_person(self):
        other = self.r.add_person(self.r.add_customer(), "Adult")
        child = self.call("POST", "/v1/enroll", self.body())[1]
        adult = self.call("POST", "/v1/enroll", dict(self.body(), code=self.r.make_code(other)))[1]
        manage.main(self.db, "leave", str(other), "free")
        self.tunnel.connected.update(public for public, _ in self.tunnel.peers)
        self.devices.sync(observe=True)
        self.tunnel.connected.clear()
        self.devices.registry = Registry(self.db)
        self.assertEqual(self.call("GET", "/v1/device", token=adult["token"])[1]["leave"], "free")
        self.assertEqual(self.call("DELETE", "/v1/device", {"device": adult["device"]}, child["token"]),
                         (403, {"error": "needs_approval"}))
        self.assertEqual(self.call("DELETE", "/v1/device", token=adult["token"]), (200, {"removed": True}))
        self.assertEqual([address for _, address in self.tunnel.peers], [child["address"]])

    def test_delete_rechecks_policy_and_serializes_the_live_read(self):
        body = self.body()
        joined = self.call("POST", "/v1/enroll", body)[1]
        self.r.set_leave(self.person, "free")
        lookup = self.r.device_by_token

        def change_after_lookup(token):
            result = lookup(token)
            self.r.set_leave(self.person, "approval")
            return result

        def sample():
            self.assertTrue(self.devices.lock.locked())
            writer = sqlite3.connect(self.db, timeout=0)
            try:
                with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                    writer.execute("BEGIN IMMEDIATE")
            finally:
                writer.close()
            return {body["public_key"]: 123}

        with patch.object(self.r, "device_by_token", change_after_lookup), patch.object(self.tunnel, "handshakes", sample):
            self.assertEqual(self.call("DELETE", "/v1/device", token=joined["token"]), (403, {"error": "needs_approval"}))
        self.assertEqual(self.r.read("SELECT connected FROM devices"), [(1,)])

    def test_only_the_peer_that_connected_needs_approval(self):
        a, b = [self.call("POST", "/v1/enroll", self.body())[1] for _ in range(2)]
        public, other = [key for key, _ in self.tunnel.peers]
        self.devices.tunnel = Tunnel("test0", "", 1)
        with patch("tunnel.run", return_value=f"{other}\t0\n{public}\t123"):
            self.assertEqual(self.call("DELETE", "/v1/device", token=b["token"]), (200, {"removed": True}))
        self.assertEqual(self.r.read("SELECT id,connected FROM devices"), [(a["device"], 1)])

    def test_enrollment_capability_is_a_boolean_and_does_not_spend_a_bad_request(self):
        body = self.body()
        for bad in (None, 0, 1, "true", [], {}):
            self.assertEqual(self.call("POST", "/v1/enroll", {**body, "app_choices": bad}),
                             (400, {"error": "bad_request"}))
        for value, expected in ((True, "block"), (False, "today")):
            status, device = self.call("POST", "/v1/enroll", {**body, "app_choices": value})
            self.assertEqual(status, 200)
            self.assertEqual(self.tunnel.peers, self.r.peers())
            self.assertTrue(self.tunnel.peers)
            token = device["token"]
            settings = self.call("GET", "/v1/apps", token=token)[1]
            self.assertEqual(settings["undecided"], expected)
            self.assertTrue(all(a["choice"] is None and not a["managed"] for a in settings["apps"]))
            self.assertNotIn("undecided", self.call("GET", "/v1/device", token=token)[1])
            for choice in ("open", None):
                self.assertEqual(self.call("PUT", "/v1/apps/telegram", {"choice": choice}, token)[0], 200)
                settings = self.call("GET", "/v1/apps", token=token)[1]
                self.assertEqual(settings["undecided"], expected)
                self.assertEqual(next(a["choice"] for a in settings["apps"] if a["id"] == "telegram"), choice)
            body = self.body()

    def test_apps_are_private_and_managed(self):
        a, b = [self.call("POST", "/v1/enroll", self.body())[1] for _ in range(2)]
        path = "/v1/apps/telegram"

        def app(device):
            status, body = self.call("GET", "/v1/apps", token=device["token"])
            self.assertEqual(status, 200)
            self.assertEqual(body["undecided"], "today")
            rows = body["apps"]
            self.assertEqual(len(rows), len({r["id"] for r in rows}))
            return next(r for r in rows if r["id"] == "telegram")

        def put(choice):
            return self.call("PUT", path, {"choice": choice}, a["token"])

        self.assertEqual(self.call("GET", "/v1/apps")[0], 401)
        self.assertEqual(self.call("PUT", path, {"choice": "open"}, "x" * 43)[0], 401)
        self.assertEqual(self.call("DELETE", "/v1/apps", token=a["token"])[0], 404)
        self.assertEqual(self.call("PUT", "/v1/apps/missing", {"choice": "open"}, a["token"])[0], 404)
        for bad in ({}, {"choice": False}, {"choice": []}, {"choice": "allow"},
                    {"choice": "open", "device": b["device"]}):
            self.assertEqual(self.call("PUT", path, bad, a["token"])[0], 400)
        self.assertEqual(app(a), {"id": "telegram", "name": {"he": "טלגרם", "en": "Telegram"},
                                  "android": ["org.telegram.messenger", "org.thunderdog.challegram"],
                                  "ios": ["ph.telegra.Telegraph"],
                                  "group": "messaging", "managed": False, "choice": None})
        self.assertEqual(put("open")[0], 200)
        self.assertEqual(app(a)["choice"], "open")
        self.assertIsNone(app(b)["choice"])
        self.r.set_person_choice(self.person, "telegram", "block")
        for device in (a, b):
            self.assertEqual(app(device)["choice"], "block")
            self.assertTrue(app(device)["managed"])
        for choice in ("block", "open", None):
            self.assertEqual(put(choice), (409, {"error": "managed"}))
        self.r.set_person_choice(self.person, "telegram", None)
        self.assertEqual(app(a)["choice"], "open")
        self.assertEqual(put("block")[0], 200)
        self.assertEqual(put(None)[0], 200)
        self.assertIsNone(app(a)["choice"])
        self.assertNotIn("apps", self.call("GET", "/v1/device", token=a["token"])[1])

    def test_rollback_hides_choices_and_cannot_spend_capable_enrollment(self):
        joined = self.call("POST", "/v1/enroll", self.body())[1]
        token = joined["token"]
        path = "/v1/apps/telegram"
        self.assertEqual(self.call("PUT", path, {"choice": "block"}, token)[0], 200)
        self.ready.return_value = False
        self.assertEqual(self.call("GET", "/v1/apps", token=token)[0], 404)
        self.assertEqual(self.call("PUT", path, {"choice": "open"}, token)[0], 404)
        self.assertEqual(self.call("GET", "/v1/device", token=token)[0], 200)
        body = {**self.body(), "app_choices": True}
        self.assertEqual(self.call("POST", "/v1/enroll", body)[0], 503)
        self.ready.return_value = True
        self.assertEqual(self.call("POST", "/v1/enroll", body)[0], 200)
        self.assertEqual(self.r.read("SELECT choice FROM device_app_choices"), [("block",)])

    def test_app_operations_request_only_choice_readiness(self):
        self.ready.side_effect = lambda *, choices_only=False: choices_only
        status, joined = self.call("POST", "/v1/enroll", {**self.body(), "app_choices": True})
        self.assertEqual(status, 200)
        token = joined["token"]
        self.assertEqual(self.call("PUT", "/v1/apps/telegram", {"choice": "block"}, token)[0], 200)
        status, settings = self.call("GET", "/v1/apps", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(next(a["choice"] for a in settings["apps"] if a["id"] == "telegram"), "block")
        self.assertEqual(self.ready.call_count, 3)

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
