"""Release checks use only fake connections here, never the public join address."""
import contextlib
import io
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import check_app_release as release
import open_choices
from registry import app_catalog


class Release(unittest.TestCase):
    def test_public_routes_match_the_app_service(self):
        path = Path(__file__).resolve().parents[2] / "deploy/pureline-devices-join/Caddyfile.block"
        block = path.read_text()
        expression = next(line for line in block.splitlines() if "@device expression" in line)
        self.assertIn("(method('GET') && path('/v1/apps'))", expression)
        pattern = re.search(r"method\('PUT'\) && path_regexp\('app', '([^']+)'\)", expression)[1]
        for app in app_catalog():
            self.assertRegex("/v1/apps/" + app, pattern)
        for bad in ("/v1/apps", "/v1/apps/", "/v1/apps/a/b", "/v1/apps/../device", "/v1/other"):
            self.assertNotRegex(bad, pattern)
        self.assertEqual(expression.count("/v1/apps"), 2)
        self.assertRegex(block, r"handle @device\s*\{\s*request_body\s*\{\s*max_size 4KB\s*\}\s*reverse_proxy 127\.0\.0\.1:18260")
        self.assertIn("respond 404", block)

    def test_proxy_must_have_loaded_the_same_release_and_choices(self):
        with patch.object(release, "HTTPConnection") as connection, patch.object(
            release.Path, "read_text", return_value='{"identity":"expected"}'
        ), patch.object(release.secrets, "token_hex", return_value="probe"):
            response = connection.return_value.getresponse.return_value
            response.status = 200
            body = {"nonce": "probe", "ready": True, "runtime_manifest": "expected",
                    "coverage": {"app_choices": True, "choices_loaded": True}}
            response.read.return_value = json.dumps(body)
            self.assertTrue(release.proxy_ready())
            for change in ({"runtime_manifest": "old"}, {"nonce": "stale"}, {"ready": False},
                           {"coverage": {}}, {"coverage": {"app_choices": True, "choices_loaded": False}}):
                response.read.return_value = json.dumps({**body, **change})
                self.assertFalse(release.proxy_ready())
            self.assertTrue(release.proxy_ready(require_tables=False))
            connection.side_effect = OSError
            self.assertFalse(release.proxy_ready())

    def test_read_only_probe_detects_each_missing_component(self):
        def reply(status):
            conn = Mock()
            conn.getresponse.return_value.status = status
            conn.getresponse.return_value.read.return_value = b'{"error":"refused"}'
            return conn

        with patch.object(release, "proxy_ready") as proxy, patch.object(release, "HTTPConnection") as local, \
                patch.object(release, "HTTPSConnection") as public:
            proxy.return_value = False
            with self.assertRaises(RuntimeError):
                release.check("public", "example.invalid")
            proxy.return_value = True
            for statuses in ((404, 401, 401, 401), (401, 404, 401, 401), (401, 401, 404, 401), (401, 401, 401, 404)):
                local.side_effect = [reply(n) for n in statuses[:2]]
                public.side_effect = [reply(n) for n in statuses[2:]]
                with self.assertRaises(RuntimeError):
                    release.check("public", "example.invalid")
            connections = [reply(401) for _ in range(4)]
            local.side_effect, public.side_effect = connections[:2], connections[2:]
            release.check("public", "example.invalid")
            for get, put in (connections[:2], connections[2:]):
                get.request.assert_called_once_with("GET", "/v1/apps")
                put.request.assert_called_once_with("PUT", "/v1/apps/telegram")


class Opening(unittest.TestCase):
    BLOCK = "# BEGIN PURELINE DEVICE JOIN\n{}\n# END PURELINE DEVICE JOIN\n"

    def test_only_our_part_of_the_shared_files_changes(self):
        text = "other.example {\n}\n" + self.BLOCK.format("old") + "last.example {\n}\n"
        changed = open_choices.with_block(text, self.BLOCK.format(r"new \1"))
        self.assertEqual(changed, text.replace("old", r"new \1"))
        for bad in ("nothing here\n", text + text):
            with self.assertRaises(RuntimeError):
                open_choices.with_block(bad, self.BLOCK.format("new"))
        unit = "[Service]\nExecStart=/usr/bin/python3 -B /srv/old/service.py --db /srv/devices --port 1\nRestart=always\n"
        self.assertEqual(open_choices.with_release(unit, "/srv/new"), unit.replace("/srv/old", "/srv/new"))
        with self.assertRaises(RuntimeError):
            open_choices.with_release("[Service]\n", "/srv/new")

    def test_a_failed_public_check_puts_everything_back(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            here = root / "new"
            here.mkdir()
            (here / "Caddyfile.block").write_text(self.BLOCK.format("new"))
            unit, caddy = root / "unit", root / "caddy"
            before = "ExecStart=/usr/bin/python3 -B /srv/old/service.py --port 1\n", "x\n" + self.BLOCK.format("old")
            unit.write_text(before[0])
            caddy.write_text(before[1])
            seen = []

            def check(stage, host):
                seen.append((stage, str(here) in unit.read_text(), "new" in caddy.read_text()))
                if stage == "public":
                    raise RuntimeError("closed")

            with patch.multiple(open_choices, HERE=here, BACK=root / "back", UNIT=unit, CADDY=caddy, check=check,
                                REGISTRY=root / "devices.sqlite3"), patch.object(open_choices.time, "sleep"), \
                    patch.object(open_choices.subprocess, "check_call") as run, \
                    patch.object(open_choices.os, "geteuid", return_value=0, create=True):
                open_choices.closing(open_choices.sqlite3.connect(root / "devices.sqlite3")).thing.close()
                with self.assertRaises(RuntimeError):
                    open_choices.main("open", "example.invalid")
            self.assertEqual((unit.read_text(), caddy.read_text()), before)
            self.assertEqual(seen[:3], [("proxy", False, False), ("service", True, False), ("public", True, True)])
            self.assertEqual(run.call_args_list[-1].args[0][:2], ["systemctl", "restart"])


OLD = "20261227-v19-renewal"
NEW = "20261227-v20-refused"
STALE = "20261227-v18-choices"


class Activation(unittest.TestCase):
    def exercise(self, previous, fail=None):
        with tempfile.TemporaryDirectory() as temp, contextlib.ExitStack() as stack:
            root = Path(temp)
            release = root / "releases" / NEW
            work = root / "modal-client/v20-refused-20261227"
            back = root / "rollback" / NEW
            main = root / "pureline-poc.service.d/90-verified-candidate.conf"
            relay = root / "pureline-modal-relay.service.d/90-v6-modal.conf"
            gate = root / "pureline-video-gate.service"
            join = root / "pureline-devices-join.service"
            net = root / "pureline-devices-net.service"
            caddy = root / "Caddyfile"
            db = root / "devices.sqlite3"
            sqlite3.connect(db).close()
            for path in (release, work, main.parent, relay.parent):
                path.mkdir(parents=True)
            catalog = root / "pureline-catalog.service"
            timer = root / "pureline-catalog.timer"
            smart = Path(__file__).resolve().parents[1] / "pureline-smart-compat"
            for unit in (catalog, timer):
                (release / unit.name).write_bytes((smart / unit.name).read_bytes())
                if previous == OLD:
                    unit.write_text("old " + unit.name)
            (release / "runtime-manifest.json").write_text('{"identity":"new"}')
            for name in ("staging", "production"):
                (work / f"{name}-receipt.json").write_text('{"passed":true,"integration":{"manifest":"new"}}')
            (work / "images-receipt.json").write_text('{"passed":true,"manifest":"new"}')
            block = "# BEGIN PURELINE DEVICE JOIN\njoin.example {\n}\n# END PURELINE DEVICE JOIN\n"
            (release / "Caddyfile.block").write_text(block)
            original = "other\n" + block.replace("join.example", "earlier.example")
            caddy.write_text(original)
            before = f"ExecStart=/usr/bin/python3 -B {root}/releases/{previous}/service.py --db keep\n"
            join.write_text(before)
            net.write_text("network")
            main.write_text(f"releases/{OLD}/")
            relay.write_text("relay")
            gate.write_text("gate")
            calls, pids = [], {}

            def control(args, **kwargs):
                if args[0] == "docker":
                    return 0
                self.assertEqual(args[0], "systemctl")
                if "pureline-catalog" in args[-1]:
                    calls.append(("catalog", args[1], args[-1]))
                if args[1] == "show":
                    return f"ActiveState=active\nMainPID={pids.get(args[2], 1)}\nNRestarts=0\n"
                if args[1] in ("restart", "stop", "start"):
                    self.assertNotEqual(args[2], net.name)
                    pids[args[2]] = pids.get(args[2], 1) + 1
                    calls.append((args[1], args[2], NEW in main.read_text()))
                return 0

            def run(args, **kwargs):
                code, out = 0, ""
                if args[0] == "systemctl":
                    control(args)
                    if args[1:3] == ["enable", "--now"] and args[-1] == timer.name and fail == "timer":
                        code = 1
                elif args[0] == "curl":
                    url = args[-1]
                    self.assertNotIn("-k", args)
                    out = "401"
                    if url.endswith("/v1/apps"):
                        where = "public" if url.startswith("https://join.example/") else "local"
                        current = NEW in main.read_text()
                        calls.append(("probe", where, current))
                        if (current and fail == where) or (NEW if current else OLD) not in join.read_text():
                            out = "404"
                elif args[0] == "runuser":
                    calls.append("proxy checked")
                    code = int(fail == "proxy")
                elif args[2] == str(back / "rollback.py"):
                    rollback()
                else:
                    self.assertEqual(args[2:], [str(release / "open_choices.py"), "open", "join.example"])
                    calls.append("open")
                    open_choices.main(*args[3:])
                return subprocess.CompletedProcess(args, code, out, "")

            def check_call(args, **kwargs):
                if args[0] == "/usr/bin/python3":
                    self.assertEqual(args[2:], [str(release / "open_choices.py"), "close"])
                    calls.append("close")
                    open_choices.main("close")
                else:
                    return control(args)

            def rollback():
                exec((back / "rollback.py").read_text(), {})

            def check(stage, host):
                if fail == "open" and stage == "public":
                    raise RuntimeError("public unavailable")

            stack.enter_context(patch.multiple(open_choices, HERE=release, BACK=back, UNIT=join, CADDY=caddy,
                                               REGISTRY=db, check=check))
            stack.enter_context(patch.object(open_choices.time, "sleep"))
            stack.enter_context(patch.object(os, "geteuid", return_value=0))
            stack.enter_context(patch.multiple(subprocess, run=run, check_call=check_call, check_output=control))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            script = (Path(__file__).resolve().parents[1] / "pureline-smart-compat/activate_smart_compat.py").read_text()
            script = script.replace("/srv/pureline-poc", temp).replace("/etc/systemd/system", temp)
            if fail:
                with self.assertRaises(SystemExit) as error:
                    exec(script, {})
                self.assertEqual(error.exception.code, 1)
            else:
                exec(script, {})
                self.assertEqual(join.read_text(), before.replace(previous, NEW))
                self.assertIn(f"PURELINE_OPENINGS_PATH={root}/cache/{NEW}/openings.json", main.read_text())
                self.assertIn(f"PURELINE_REFUSED_ADDRESSES_PATH={root}/diagnostics/{NEW}/refused.json", main.read_text())
                self.assertEqual(caddy.read_text(), "other\n" + block)
                self.assertIn(("probe", "local", True), calls)
                self.assertIn(("probe", "public", True), calls)
                self.assertIn(NEW + "/build_cloudflare_catalog.py", catalog.read_text())
                self.assertIn("OnCalendar=daily", timer.read_text())
                rollback()
            receipt = json.loads((back / "activation-receipt.json").read_text())
            self.assertEqual(receipt["state"], "rolled_back" if fail else "activated")
            self.assertEqual(receipt["previous_join_release"], previous)
            self.assertEqual((back / "original-join.service").read_text(), before)
            self.assertEqual(join.read_text(), before.replace(previous, OLD))
            self.assertEqual((main.read_text(), relay.read_text(), gate.read_text()), (f"releases/{OLD}/", "relay", "gate"))
            self.assertEqual(caddy.read_text(), original)
            for unit in (catalog, timer):
                if previous == OLD:
                    self.assertEqual(unit.read_text(), "old " + unit.name)
                else:
                    self.assertFalse(unit.exists())
            enabled = ("catalog", "enable", timer.name)
            if fail in (None, "timer"):
                self.assertLess(calls.index(("probe", "public", True)), calls.index(enabled))
                self.assertIn(("catalog", "disable", timer.name), calls)
                if previous == OLD:
                    self.assertIn(("catalog", "start", timer.name), calls)
            else:
                self.assertNotIn(enabled, calls)
            restore = calls.index(("restart", "pureline-poc.service", False))
            if fail == "proxy":
                self.assertNotIn("open", calls)
            else:
                self.assertLess(calls.index("proxy checked"), calls.index("open"))
                self.assertLess(calls.index("close"), restore)
            self.assertLess(calls.index(("stop", join.name, True)), restore)
            self.assertGreater(calls.index(("start", join.name, False)), restore)
            self.assertEqual([c for c in calls if c[0] == "probe"][-2:],
                             [("probe", "local", False), ("probe", "public", False)])

    def test_activation_and_standalone_rollback(self):
        for previous in (STALE, OLD):
            with self.subTest(previous=previous):
                self.exercise(previous)

    def test_automatic_rollback(self):
        for fail in ("proxy", "open", "local", "public", "timer"):
            for previous in (STALE, OLD):
                with self.subTest(fail=fail, previous=previous):
                    self.exercise(previous, fail)


if __name__ == "__main__":
    unittest.main()
