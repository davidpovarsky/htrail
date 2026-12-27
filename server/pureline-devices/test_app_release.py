"""Release checks use only fake connections here, never the public join address."""
import json
import re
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


if __name__ == "__main__":
    unittest.main()
