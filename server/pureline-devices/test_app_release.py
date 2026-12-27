"""Release checks use only fake connections here, never the public join address."""
import argparse
import contextlib
import fcntl
import io
from functools import cache
import json
import os
import pwd
import shlex
import shutil
import sys
import re
import runpy
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import check_app_release as release
import open_choices
from registry import app_catalog

SMART = Path(__file__).resolve().parents[1] / "pureline-smart-compat"
with patch.object(sys, "path", [str(SMART), *sys.path]):
    import release_names

OLD, NEW = release_names.PREVIOUS, release_names.NAME
ACCOUNT_ARGS = ' --accounts-db "/data/parent accounts" --public=https://join.example --client-id ID --public-key /key --signups invited'


@cache
def pinned(ref, name):
    return subprocess.check_output(["git", "show", f"{ref}:{name}"], cwd=SMART, text=True)


def installer(folder, caddy):
    for name in ("Caddyfile.block", "Caddyfile.accounts.block", "open_join.sh"):
        text = (SMART.parents[1] / "deploy/pureline-devices-join" / name).read_text()
        (folder / name).write_text(text.replace("/pds/caddy/etc/caddy/Caddyfile", str(caddy)))
    docker = folder / "docker"
    docker.write_text("#!/bin/sh\ncat >/dev/null\n")
    docker.chmod(0o700)

    def run(*args):
        # Use the actual shell installer even inside the fake service manager.
        with subprocess.Popen(["bash", folder / "open_join.sh", *args], cwd=folder,
                              env=dict(os.environ, PATH=f"{folder}:/usr/bin:/bin"),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as proc:
            try:
                _, error = proc.communicate(timeout=105)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
        return proc.returncode, error

    return run


class Release(unittest.TestCase):
    def test_public_routes_match_the_app_service(self):
        path = Path(__file__).resolve().parents[2] / "deploy/pureline-devices-join/Caddyfile.block"
        block = path.read_text()
        expression = next(line for line in block.splitlines() if "@device expression" in line)
        self.assertIn("path('/v1/enroll', '/v1/device')", expression)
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
            for bad in range(7):
                connections = [reply(401) for _ in range(6)]
                for post in connections[2::3]:
                    post.getresponse.return_value.status = 400
                    post.getresponse.return_value.read.return_value = b'{"error":"bad_public_key"}'
                local.side_effect, public.side_effect = connections[:3], connections[3:]
                if bad < 6:
                    connections[bad].getresponse.return_value.status = 404
                    with self.assertRaises(RuntimeError):
                        release.check("public", "example.invalid")
                else:
                    release.check("public", "example.invalid")
            for get, put, post in (connections[:3], connections[3:]):
                get.request.assert_called_once_with("GET", "/v1/apps")
                put.request.assert_called_once_with("PUT", "/v1/apps/telegram")
                post.request.assert_called_once_with("POST", "/v1/enroll", b'{"public_key":"!"}',
                                                     {"Content-Type": "application/json"})
            with self.assertRaises(RuntimeError):
                release.check_routes(iter([reply(401), reply(401), reply(400)]).__next__)


class Opening(unittest.TestCase):
    BLOCK = "# BEGIN PURELINE DEVICE JOIN\n{}\n# END PURELINE DEVICE JOIN\n"

    def test_only_our_part_of_the_shared_files_changes(self):
        text = b"other.example {\r\n}\r\n" + self.BLOCK.format("old").encode() + b"last.example {\n}\r\n\xff"
        changed = open_choices.with_block(text, self.BLOCK.format(r"new \1").encode())
        self.assertEqual(changed, text.replace(b"old", rb"new \1"))
        for bad in (b"nothing here\n", text + text, b"# BEGIN PURELINE DEVICE JOIN\n" + text):
            with self.assertRaises(RuntimeError):
                open_choices.with_block(bad, self.BLOCK.format("new").encode())
        unit = "[Service]\nExecStart=/usr/bin/python3 -B /srv/old/service.py --db /srv/devices --port 1\nRestart=always\n"
        self.assertEqual(open_choices.with_release(unit, "/srv/new"), unit.replace("/srv/old", "/srv/new"))
        with self.assertRaises(RuntimeError):
            open_choices.with_release("[Service]\n", "/srv/new")

    def test_accounts_require_three_nonempty_values(self):
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            installer(here, here / "Caddyfile")
            base = f"ExecStart=/usr/bin/python3 -B {here}/service.py --signups invited --public-key /key"
            required = [' --accounts-db "/data/parent accounts"', " --public=https://join.example", " --client-id ID"]
            for mask in range(8):
                unit = base + "".join(arg for i, arg in enumerate(required) if mask & (1 << i))
                expected = "Caddyfile.accounts.block" if mask == 7 else "Caddyfile.block"
                self.assertEqual(open_choices.block_for(unit), (here / expected).read_bytes(), mask)
            self.assertEqual(open_choices.block_for(unit + " --client-id="), (here / "Caddyfile.block").read_bytes())

    def test_close_and_restore_recognize_only_the_two_releases(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old, new, caddy = root / "old", root / "new", root / "Caddyfile"
            old.mkdir()
            new.mkdir()
            unit = f"ExecStart=/usr/bin/python3 -B {old}/service.py --port 1\n"
            for kind in ("previous", "rollback"):
                (root / f"{kind}-join.service").write_text(unit)
                (root / f"{kind}-join.caddy").write_text(self.BLOCK.format("old"))
            blocks = []
            for directory in (old, new):
                for suffix in ("", ".accounts"):
                    blocks.append(self.BLOCK.format(directory.name + suffix).encode())
                    (directory / f"Caddyfile{suffix}.block").write_bytes(blocks[-1])
            with patch.multiple(open_choices, HERE=new, CADDY=caddy, UNIT=root / "unit"), \
                    patch.object(os, "geteuid", return_value=0), patch.object(subprocess, "check_call") as run:
                for action in ("close", "restore-public"):
                    for block in blocks:
                        caddy.write_bytes(block)
                        open_choices.main(action, "-", root)
                        self.assertEqual(caddy.read_bytes(), blocks[0])
                    foreign = self.BLOCK.format("foreign").encode()
                    caddy.write_bytes(foreign)
                    run.reset_mock()
                    with self.assertRaisesRegex(RuntimeError, "outside activation"):
                        open_choices.main(action, "-", root)
                    if action == "close":
                        run.assert_called_with(["systemctl", "restart", "unit"], timeout=90)
                    else:
                        run.assert_not_called()
                    self.assertEqual(caddy.read_bytes(), foreign)
                caddy.write_bytes(blocks[0])
                with caddy.open() as locked:
                    fcntl.flock(locked, fcntl.LOCK_EX)
                    with self.assertRaises(RuntimeError):
                        open_choices.main("close", "-", root)
                    run.assert_called_with(["systemctl", "restart", "unit"], timeout=90)
                run.reset_mock()
                (root / "previous-join.caddy").write_bytes(foreign)
                with self.assertRaisesRegex(RuntimeError, "unrecognized saved"):
                    open_choices.main("close", "-", root)
                run.assert_called_with(["systemctl", "restart", "unit"], timeout=90)
                self.assertEqual(caddy.read_bytes(), blocks[0])

    def test_shell_and_python_hold_the_same_lock_through_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            caddy = root / "Caddyfile"
            manual = installer(root, caddy)
            plain = (root / "Caddyfile.block").read_bytes()
            enabled = (root / "Caddyfile.accounts.block").read_bytes()
            caddy.write_bytes(plain)

            def while_python_holds_lock(cmd, **kwargs):
                self.assertEqual(kwargs["timeout"], 30)
                code, error = manual()
                self.assertNotEqual(code, 0)
                self.assertIn(b"locked", error)

            with patch.object(open_choices, "CADDY", caddy), patch.object(
                    subprocess, "check_call", side_effect=while_python_holds_lock) as docker:
                open_choices.install_caddy(plain, enabled)
                self.assertEqual(docker.call_count, 2)

            # The fake Docker process runs inside the real installer's critical section.
            (root / "docker").write_text(f"""#!/usr/bin/python3 -B
import sys
from pathlib import Path
sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
import open_choices as choices
sys.stdin.buffer.read()
choices.CADDY = Path({str(caddy)!r})
choices.subprocess.check_call = lambda *a, **kw: sys.exit(2)
try:
    data = choices.CADDY.read_bytes()
    choices.install_caddy(data, data)
except BlockingIOError:
    sys.exit(0)
sys.exit(1)
""")
            self.assertEqual(manual(), (0, b""))
            self.assertEqual(caddy.read_bytes(), plain)

    def test_short_caddy_write_preserves_original_inode_and_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            caddy = Path(folder) / "Caddyfile"
            before = self.BLOCK.format("old").encode()
            after = self.BLOCK.format("new").encode()
            caddy.write_bytes(before)
            inode = caddy.stat().st_ino
            real_open = Path.open
            def short(path, mode, **kwargs):
                target = real_open(path, mode, **kwargs)
                if mode == "r+b":
                    writer = Mock(wraps=target)
                    def write(data):
                        if data == after:
                            return target.write(data[:1])
                        return target.write(data)
                    writer.write.side_effect = write
                    return contextlib.closing(writer)
                return target
            with patch.object(open_choices, "CADDY", caddy), patch.object(Path, "open", short):
                with self.assertRaises(OSError):
                    open_choices.install_caddy(before, after)
            self.assertEqual((caddy.stat().st_ino, caddy.read_bytes()), (inode, before))

    def test_a_failed_public_check_puts_everything_back(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            here = root / "new"
            here.mkdir()
            (here / "Caddyfile.block").write_text(self.BLOCK.format("new"))
            unit, caddy = root / "unit", root / "caddy"
            (root / "Caddyfile.block").write_text(self.BLOCK.format("old"))
            before = f"ExecStart=/usr/bin/python3 -B {root}/service.py --port 1\n", "x\n" + self.BLOCK.format("old")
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
            commands = [call.args[0] for call in run.call_args_list]
            verified = commands.index(["/usr/bin/python3", "-B", str(root / "check_app_release.py"), "proxy"])
            self.assertEqual(commands[verified + 1][:2], ["systemctl", "restart"])

    def test_intervening_edit_during_service_probe_survives(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            caddy, unit = root / "Caddyfile", root / "unit"
            old = self.BLOCK.format("old").replace("\n", "\r\n").encode()
            caddy.write_bytes(old)
            (root / "Caddyfile.block").write_text(self.BLOCK.format("new"))
            (root / "old").mkdir()
            (root / "old/Caddyfile.block").write_bytes(old)
            unit.write_text(f"ExecStart=/usr/bin/python3 -B {root}/old/service.py --port 1\n")
            sqlite3.connect(root / "db").close()

            def edit(stage, host):
                if stage == "service":
                    caddy.write_bytes(old + b"other site\r\n")

            with patch.multiple(open_choices, HERE=root, BACK=root / "back", UNIT=unit, CADDY=caddy,
                                REGISTRY=root / "db", check=edit), patch.object(subprocess, "check_call") as run, \
                    patch.object(os, "geteuid", return_value=0):
                with self.assertRaisesRegex(RuntimeError, "Caddyfile changed"):
                    open_choices.main("open", "example.invalid")
            self.assertEqual(caddy.read_bytes(), old + b"other site\r\n")
            self.assertFalse(any(c.args[0][0] == "docker" for c in run.call_args_list))


class Activation(unittest.TestCase):
    def route(self, smart, main, learn=False):
        with patch.object(sys, "path", [str(smart), *sys.path]):
            from tls_compatibility import TLSCompatibility
        env = dict(re.findall(r"^Environment=(PURELINE_\w+_PATH)=(.+)$", main.read_text(), re.M))
        with patch.dict(os.environ, env):
            tls = TLSCompatibility(smart / "tls-compatibility.json", resolver=lambda h: {"8.8.8.8"},
                                   catalog=smart / "cloudflare-do-not-inspect.json", apps=smart / "unfiltered-apps.json")
        host = "appstoreconnect.apple.com"
        client = SimpleNamespace(id="c", sni=host, peername=("10.0.0.2", 1), transport_protocol="tcp")
        ctx = SimpleNamespace(client=client, server=SimpleNamespace(address=("8.8.8.8", 443)))
        data = SimpleNamespace(conn=client, context=ctx)
        tls.start()
        try:
            tls.observe(host, ["8.8.8.8"])
            if learn:
                self.assertEqual(tls.decision(ctx, host), "inspect")
                self.assertTrue(tls.failure(data, "unknown_ca"))
                client.sni = "new.independent.example"
                for client.id in ("1", "2"):
                    self.assertFalse(tls.failure(data, "unknown_ca"))
                client.sni = host
            self.assertEqual(tls.decision(ctx, host), "adaptive_opaque")
        finally:
            tls.stop()
        rows = json.loads(Path(env["PURELINE_REFUSED_ADDRESSES_PATH"]).read_text())["data"]
        self.assertIn("new.independent.example", rows)

    def exercise(self, fail=None, *, prior_catalog=True, upgrade=False, fault=None, gate_state="active", matrix=None,
                 catalog_running=False, accounts=False, address_fault=None, manual_mode=None):
        with tempfile.TemporaryDirectory() as temp, contextlib.ExitStack() as stack:
            root = Path(temp)
            release = root / "releases" / NEW
            work = root / "modal-client" / release_names.work_name(NEW)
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
            smart = SMART
            shutil.copy(smart / "recover_release.py", release)
            for unit in (catalog, timer):
                (release / unit.name).write_bytes((smart / unit.name).read_bytes().replace(b"@RELEASE@", NEW.encode()))
                if prior_catalog:
                    unit.write_text("old " + unit.name)
            (release / "runtime-manifest.json").write_text('{"identity":"new"}')
            for name in ("staging", "production"):
                fingerprint = ("b" if name == "production" and fail == "engine" else "a") * 64
                (work / f"{name}-receipt.json").write_text(json.dumps(
                    {"passed": True, "integration": {"manifest": "new", "engine": fingerprint}}))
            (work / "images-receipt.json").write_text('{"passed":true,"manifest":"new"}')
            block = "# BEGIN PURELINE DEVICE JOIN\njoin.example {\n}\n# END PURELINE DEVICE JOIN\n"
            older = root / "releases" / OLD
            older.mkdir()
            old_block = block.replace("join.example", "earlier.example")
            service = (Path(__file__).parent / "service.py").read_text()
            old_service = pinned("38ae8e5", "server/pureline-devices/service.py")
            if accounts or upgrade or manual_mode:
                old_block = pinned("38ae8e5", "deploy/pureline-devices-join/Caddyfile.block")
                manual = installer(release, caddy)
                block = (release / "Caddyfile.block").read_text()
                self.assertEqual(block, old_block)
                account_block = (release / "Caddyfile.accounts.block").read_text()
            else:
                (release / "Caddyfile.block").write_text(block)
            (older / "service.py").write_text(old_service)
            (older / "Caddyfile.block").write_text(old_block)
            if fail == "unreadable":
                service = service.replace("    a = p.parse_args()", "    more_options(p)\n    a = p.parse_args()")
            (release / "service.py").write_text(service)
            observed = account_block if accounts else old_block
            if fail == "unknown":
                observed = observed.replace(" {\n", " {\n# another writer\n")
            caddy.write_bytes(b"other\r\n" + observed.encode() + b"last\r\n")
            original = "other\n" + old_block + "last\n"
            previous = "unexpected" if fail == "wrong-release" else OLD
            base = (f"ExecStart=/usr/bin/python3 -B {root}/releases/{previous}/service.py"
                    " --db keep --key-file key --certificate cert --endpoint example --listen 18260 --wg /bin/true")
            before = base + (ACCOUNT_ARGS if accounts else "") + "\n"
            if fail == "bad-new":
                before = before.replace("invited", "invalid")
            if fail == "bad-old":
                (older / "service.py").write_text(service.replace('"--signups", choices=("invited", "open")',
                                                                    '"--signups", choices=("open",)'))
            if fail == "bad-block":
                (older / "Caddyfile.block").write_text("not marked\nearlier.example {\n}\n")
            join.write_text(before)
            net.write_text("network")
            previous_relay = f"ExecStart=/usr/bin/python3 -B {root}/releases/{OLD}/modal_relay.py\n"
            relay.write_text(previous_relay)
            previous_gate = f"{root}/releases/{OLD}/gateway.py"
            if gate_state != "absent":
                gate.write_text(previous_gate)
            calls = []
            active = root / "rollback/active"
            prior_proxy = OLD

            proxy, engine = "pureline-poc.service", "pureline-modal-relay.service"
            units = {proxy: main, engine: relay, gate.name: gate, join.name: join, timer.name: timer, catalog.name: catalog}
            previous_main = (f"{root}/releases/{OLD}/\n"
                             f"Environment=PURELINE_OPENINGS_PATH={root}/tls-state/openings.json\n"
                             f"Environment=PURELINE_REFUSED_ADDRESSES_PATH={root}/tls-state/refused.json\n")
            main.write_text(previous_main)
            loaded = {name: path.read_text() for name, path in units.items() if path.exists()}
            running = {**loaded, net.name: "network"}
            enabled_units = {timer.name} if timer.exists() else set()
            if not catalog_running:
                running.pop(catalog.name, None)
            if gate_state == "active":
                enabled_units.add(gate.name)
            else:
                running.pop(gate.name, None)
            pids = {unit: i for i, unit in enumerate(running, 10)}
            initial_enabled = enabled_units.copy()
            recovering = False
            operations = {"activate": [], "recover": []}
            injected = None

            def hit(label):
                nonlocal injected
                phase = "recover" if recovering else "activate"
                steps = operations[phase]
                steps.append(label)
                if matrix == (phase, len(steps)):
                    injected = label
                    raise OSError("fixture failure at " + label)

            def control(args, **kwargs):
                if args[0] == "docker":
                    hit("Caddy " + args[4])
                    if recovering and fault == "caddy":
                        raise OSError
                    return 0
                self.assertEqual(args[0], "systemctl")
                action, name = args[1], args[-1]
                hit(" ".join(args[1:3] if action == "show" else args[1:]))
                if name in (catalog.name, timer.name):
                    calls.append(("catalog", action, name))
                if action == "show":
                    unit = args[2]
                    state = "active" if unit in running else "inactive"
                    return f"ActiveState={state}\nMainPID={pids.get(unit, 1)}\nNRestarts=0\nExecStart={running.get(unit, '')}\n"
                if action == "daemon-reload":
                    loaded.clear()
                    loaded.update({u: path.read_text() for u, path in units.items() if path.exists()})
                if action == "enable":
                    enabled_units.add(name)
                if action == "disable":
                    enabled_units.discard(name)
                if "--now" in args:
                    action = "stop" if action == "disable" else "start"
                if action in ("restart", "stop", "start"):
                    self.assertEqual(active.read_text(), str(back))
                    self.assertTrue((back / "complete.json").is_file())
                    self.assertNotEqual(name, net.name)
                    if recovering and ((action == "restart" and name == fault)
                                       or (action == "stop" and fault == "stop " + name)):
                        raise OSError
                    if action == "stop":
                        running.pop(name, None)
                        if recovering and name == join.name and fault == "stopped":
                            raise OSError
                    else:
                        if name == proxy:
                            self.assertNotIn(timer.name, running)
                            self.assertNotIn(join.name, running)
                        if name == join.name:
                            self.assertIn(str(Path(loaded[name].split(" -B ")[1].split()[0]).parent) + "/", running[proxy])
                        running[name] = loaded[name]
                        pids[name] = max(pids.values()) + 1
                    calls.append((action, name, OLD not in main.read_text()))
                return 0

            def run(args, **kwargs):
                nonlocal back, recovering
                code, out = 0, ""
                if args[0] == "systemctl":
                    if args[1].startswith("is-"):
                        hit(" ".join(args[1:]))
                    if args[1] == "is-active":
                        code = 0 if args[-1] in running else 3
                    elif args[1] == "is-enabled":
                        code = 0 if args[-1] in enabled_units else 1
                    else:
                        control(args)
                    if args[1:3] == ["enable", "--now"] and args[-1] == timer.name and fail == "timer":
                        code = 1
                elif args[0] == "curl":
                    url = args[-1]
                    hit("GET " + url)
                    self.assertNotIn("-k", args)
                    out = "401"
                    if url.endswith("/v1/apps"):
                        where = "public" if url.startswith("https://") else "local"
                        current = release.name in main.read_text()
                        calls.append(("probe", where, current))
                        if (current and fail == where) or (release.name if current else prior_proxy) not in join.read_text():
                            out = "404"
                elif args[0] == "runuser":
                    hit("production probes")
                    calls.append("proxy checked")
                    code = int(fail == "proxy")
                elif args[2].endswith("/check_app_release.py"):
                    self.assertEqual(args[3], "routes")
                    where = "public" if "--host" in args else "local"
                    if where == "public":
                        self.assertIn(args[-1] + " {", caddy.read_text())
                    hit(where + " routes")
                    calls.append(("probe", where, False))
                    code = int(fault == where or (where == "public" and fault == "relay-exited"))
                else:
                    self.assertEqual(args[2], str(release / "open_choices.py"))
                    if args[3] == "restore-public":
                        self.assertGreater(kwargs["timeout"], 2 * 30)
                    if args[3] == "open":
                        self.assertGreater(kwargs["timeout"], 3 + 30 + 90 + 2 * 30 + 15 * (18 + 48) + 28)
                    if args[3] == "prepare":
                        back = Path(args[-1])
                        recovering = False
                    hit(args[3])
                    calls.append(args[3])
                    try:
                        with contextlib.redirect_stdout(io.StringIO()):
                            open_choices.main(*args[3:])
                    except OSError:
                        code = 1
                return subprocess.CompletedProcess(args, code, out, "")

            def disturb_address():
                if address_fault == "foreign":
                    caddy.write_bytes(caddy.read_bytes().replace(b"log_skip", b"foreign_edit"))
                elif address_fault == "locked":
                    locked = stack.enter_context(caddy.open())
                    fcntl.flock(locked, fcntl.LOCK_EX)
                    return locked
                elif address_fault == "saved":
                    (back / "rollback-join.caddy").write_text(account_block)

            def rollback(script_path=None):
                nonlocal recovering
                recovering = True
                script_path = script_path or back / "rollback.py"
                exec(script_path.read_text(), {"__file__": str(script_path)})

            held = None
            run_path = runpy.run_path
            def previous_check(path, **kwargs):
                nonlocal recovering, held
                if Path(path).name == "rollback.py":
                    recovering = True
                    held = disturb_address()
                    return run_path(path, **kwargs)
                hit("check manifest")
                return {"proxy_ready": lambda *, choices_only: (choices_only and fault != "manifest"
                        and str(Path(path).parent) + "/" in running.get(proxy, ""))}

            read_bytes = Path.read_bytes
            def cmdline(path):
                if path.parent.parent == Path("/proc"):
                    [unit] = [u for u in running if pids[u] == int(path.parent.name)]
                    hit("running " + unit)
                    return running[unit].encode()
                if recovering and path.name.startswith(".attempt-"):
                    hit("verify " + path.name.removeprefix("." + back.name + "-"))
                return read_bytes(path)
            stack.enter_context(patch.object(Path, "read_bytes", cmdline))

            def check(stage, host):
                hit("check " + stage)
                calls.append(("check", stage))
                if fail == "open" and stage == "public":
                    raise RuntimeError("public unavailable")

            replace = Path.replace
            def restore(path, destination):
                hit("publish " + destination.name)
                if fault == "join-file" and recovering and destination == join:
                    raise OSError("replacement failed")
                return replace(path, destination)

            atomic, unlink = os.replace, Path.unlink
            def install(src, dst, **kwargs):
                if not isinstance(src, Path):
                    hit("install " + Path(dst).name)
                return atomic(src, dst, **kwargs)

            def remove(path, *args, **kwargs):
                if path == active or path in units.values():
                    hit("remove " + path.name)
                return unlink(path, *args, **kwargs)

            if matrix is not None:
                stack.enter_context(patch.object(os, "replace", install))
                stack.enter_context(patch.object(Path, "unlink", remove))
            stack.enter_context(patch.object(Path, "replace", restore))
            stack.enter_context(patch.object(runpy, "run_path", previous_check))
            stack.enter_context(patch.multiple(open_choices, HERE=release, BACK=back, UNIT=join, CADDY=caddy,
                                               REGISTRY=db, check=check))
            stack.enter_context(patch.object(open_choices.time, "sleep"))
            stack.enter_context(patch.object(pwd, "getpwnam", return_value=pwd.getpwuid(os.getuid())))
            stack.enter_context(patch.object(os, "geteuid", return_value=0))
            stack.enter_context(patch.multiple(subprocess, run=run, check_call=control, check_output=control))
            output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            script = (smart / "activate_smart_compat.py").read_text()
            script = script.replace("/srv/pureline-poc", temp).replace("/etc/systemd/system", temp)
            def assert_set(version):
                for name in (proxy, engine, gate.name, join.name):
                    if name != gate.name or gate_state == "active" or version == NEW:
                        self.assertIn(str(root / "releases" / version) + "/", running.get(name, ""), name)

            def refuse_replay(path):
                count = sum(map(len, operations.values()))
                with self.assertRaisesRegex(SystemExit, "finished or superseded"):
                    rollback(path)
                self.assertEqual(sum(map(len, operations.values())), count)

            if fail in ("bad-new", "bad-old", "bad-block", "unknown", "unreadable", "wrong-release"):
                message = "cannot read join parser" if fail == "unreadable" else "."
                with self.assertRaisesRegex(RuntimeError, message):
                    exec(script, {})
                self.assertFalse(active.exists())
                self.assertFalse(any(c[0] in ("stop", "start", "restart") for c in calls))
                return
            if matrix is not None:
                command = None
                initial_pids = pids.copy()
                try:
                    exec(script, {})
                except OSError:
                    self.assertIsNotNone(injected)
                    self.assertFalse(active.exists())
                except SystemExit as error:
                    self.assertEqual(error.code, 1)
                    receipt = json.loads(output.getvalue())
                    command = receipt.get("resume")
                else:
                    assert_set(NEW)
                    try:
                        rollback()
                    except SystemExit as error:
                        command = str(error).split("Resume with ")[-1]
                if matrix != (None, None):
                    self.assertIsNotNone(injected)
                if injected == "stop " + join.name and matrix[0] == "activate":
                    self.assertEqual(pids[join.name], initial_pids[join.name])
                if command:
                    self.assertEqual(command, f"python3 -B {back}/rollback.py")
                    current = NEW if NEW in running.get(proxy, "") else OLD
                    assert_set(current)
                    if injected == "stop " + join.name:
                        self.assertEqual(current, NEW)
                    if injected == "stop " + catalog.name:
                        self.assertEqual(current, OLD)
                    before_retry = pids.copy()
                    rollback(Path(command.split()[-1]))
                    if current == OLD:
                        for name in (proxy, engine, join.name, gate.name):
                            if name in running:
                                self.assertEqual(pids[name], before_retry[name], name)
                assert_set(OLD)
                self.assertFalse(active.exists())
                self.assertEqual(enabled_units, initial_enabled)
                self.assertEqual(caddy.read_text(), original)
                self.assertEqual(loaded, {name: path.read_text() for name, path in units.items() if path.exists()})
                self.assertEqual(running.get(timer.name), "old " + timer.name if prior_catalog else None)
                self.assertEqual(catalog.name in running, catalog_running)
                self.assertEqual(gate.name in running, gate_state == "active")
                return operations

            if fail == "state-link":
                (root / "tls-state").symlink_to(work)
                mode = work.stat().st_mode
                with self.assertRaises(OSError):
                    exec(script, {})
                self.assertEqual(work.stat().st_mode, mode)
                self.assertEqual(relay.read_text(), previous_relay)
                return
            if fail == "preflight":
                real_replace = os.replace
                def short(src, dst):
                    if Path(dst).name.startswith(".attempt-"):
                        raise OSError("disk full")
                    real_replace(src, dst)
                with patch.object(os, "replace", short), self.assertRaises(OSError):
                    exec(script, {})
                self.assertFalse((back / "complete.json").exists())
                self.assertFalse(list(root.rglob(".pureline-smart-*")))
                self.assertFalse(any(c[0] in ("restart", "stop", "start") for c in calls))
                return
            if address_fault or manual_mode:
                if fail:
                    with self.assertRaises(SystemExit):
                        exec(script, {})
                    receipt = json.loads((back / "activation-receipt.json").read_text())
                    self.assertEqual(receipt["state"], "rollback_incomplete")
                    self.assertEqual(receipt["resume"], f"python3 -B {back}/rollback.py")
                else:
                    exec(script, {})
                    assert_set(NEW)
                    plain = join.read_text()
                    self.assertEqual(open_choices.marked(caddy.read_bytes()), old_block.encode())
                    join.write_text(plain.rstrip() + ACCOUNT_ARGS + "\n")
                    loaded[join.name] = running[join.name] = join.read_text()
                    self.assertEqual(manual("accounts"), (0, b""))
                    self.assertEqual(open_choices.marked(caddy.read_bytes()), account_block.encode())
                    if manual_mode == "off":
                        self.assertEqual(manual(), (0, b""))
                        join.write_text(plain)
                        loaded[join.name] = running[join.name] = plain
                        self.assertEqual(open_choices.marked(caddy.read_bytes()), old_block.encode())
                    if address_fault:
                        held = disturb_address()
                        with self.assertRaisesRegex(SystemExit, "Resume with"):
                            rollback()
                if address_fault:
                    assert_set(OLD)
                    self.assertEqual(running[join.name], base + "\n")
                    progress = json.loads((back / "recovery.json").read_text())
                    self.assertEqual([k for k, v in progress.items() if v != "ok"], ["restore public"])
                    self.assertEqual(progress["local routes"], "ok")
                    self.assertNotIn("public routes", progress)
                    self.assertEqual(active.read_text(), str(back))
                    if held:
                        held.close()
                    if address_fault == "foreign":
                        self.assertIn(b"foreign_edit", caddy.read_bytes())
                        caddy.write_bytes(caddy.read_bytes().replace(b"foreign_edit", b"log_skip"))
                    if address_fault == "saved":
                        (back / "rollback-join.caddy").write_text(old_block)
                    self.assertEqual(open_choices.marked(caddy.read_bytes()), account_block.encode())
                    healthy, checkpoint = pids.copy(), len(calls)
                rollback()
                assert_set(OLD)
                self.assertEqual(running[join.name], base + "\n")
                self.assertEqual(caddy.read_text(), original)
                self.assertFalse(active.exists())
                if address_fault:
                    self.assertEqual(pids, healthy)
                    self.assertEqual(calls[checkpoint:], ["restore-public", ("probe", "public", False)])
                return
            if fail:
                with self.assertRaises(SystemExit) as error:
                    exec(script, {})
                self.assertEqual(error.exception.code, 1)
                if fault == "stopped":
                    self.assertFalse(active.exists())
                    fault = None
                if fault:
                    receipt = json.loads((back / "activation-receipt.json").read_text())
                    self.assertEqual(receipt["state"], "rollback_incomplete")
                    self.assertIn(str(back / "rollback.py"), receipt["resume"])
                    self.assertEqual(join.name in running, fault != "manifest")
                    current = NEW if fault in ("join-file", "stop " + join.name) else OLD
                    if fault == "stop " + join.name:
                        self.assertIn(NEW, main.read_text())
                        self.assertEqual(running[join.name], join.read_text())
                        self.assertEqual(running[gate.name], gate.read_text())
                        self.assertEqual(running[engine], relay.read_text())
                    for unit in (proxy, engine, gate.name, join.name):
                        if unit in running:
                            self.assertIn(current, running[unit])
                    if fault == "relay-exited":
                        del running[engine]
                    healthy = {u: pids[u] for u in (proxy, engine, gate.name, join.name) if u in running}
                    before_retry = len(calls)
                    partial = fault
                    fault = None
                    rollback(Path(receipt["resume"].split()[-1]))
                    if partial == "public":
                        self.assertEqual(calls[before_retry:], [("probe", "public", False)])
                    if current == OLD:
                        self.assertEqual(healthy, {u: pids[u] for u in healthy})
            else:
                exec(script, {})
                self.assertEqual(join.read_text(), before.replace(previous, NEW))
                marker = back / "complete.json"
                complete = marker.read_bytes()
                marker.unlink()
                count = len(calls)
                with self.assertRaisesRegex(SystemExit, "incomplete backup"):
                    rollback()
                self.assertEqual(len(calls), count)
                marker.write_bytes(complete)
                if upgrade:
                    staged = Path(json.loads(complete)["files"][engine][1])
                    valid = staged.read_bytes()
                    staged.write_bytes(b"damaged")
                    with self.assertRaisesRegex(SystemExit, "incomplete"):
                        rollback()
                    staged.write_bytes(valid)
                    with (active.parent / ".lock").open("a") as lock:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        with self.assertRaises(BlockingIOError):
                            rollback()
                    self.assertEqual(len(calls), count)
                recovering = False
                state = root / "tls-state"
                self.assertEqual(state.stat().st_mode & 0o777, 0o700)
                self.assertEqual(state.stat().st_uid, os.getuid())
                self.assertIn("PURELINE_EXPECTED_ENGINE=" + "a" * 64, main.read_text())
                self.assertIn(f"PURELINE_OPENINGS_PATH={state}/openings.json", main.read_text())
                self.assertIn(f"PURELINE_REFUSED_ADDRESSES_PATH={state}/refused.json", main.read_text())
                self.assertIn(f"{release}/modal_relay.py", relay.read_text())
                for unit in (main, relay):
                    self.assertIn("UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16", unit.read_text())
                expected = account_block if accounts else block
                self.assertEqual(caddy.read_bytes(), b"other\r\n" + expected.encode() + b"last\r\n")
                self.assertEqual((back / "rollback-join.caddy").read_text(), old_block)
                self.assertIn(("check", "public"), calls)
                self.assertIn(("check", "service"), calls)
                self.assertIn(("probe", "local", True), calls)
                self.assertIn(("probe", "public", True), calls)
                self.assertIn(NEW + "/build_cloudflare_catalog.py", catalog.read_text())
                self.assertIn("OnCalendar=daily", timer.read_text())
                if upgrade:
                    self.route(smart, main, learn=True)
                    # Enable accounts by hand after activation, as the sign-in runbook requires.
                    enabled = join.read_text().rstrip() + ACCOUNT_ARGS + "\n"
                    join.write_text(enabled)
                    loaded[join.name] = running[join.name] = enabled
                    self.assertEqual(manual("accounts"), (0, b""))
                    self.assertEqual(open_choices.marked(caddy.read_bytes()), account_block.encode())
                    first_release, first_back = release, back
                    later = "20261228-v23-fixture"
                    release, back = root / "releases" / later, root / "rollback" / later
                    shutil.copytree(first_release, release)
                    shutil.copytree(work, root / "modal-client" / release_names.work_name(later))
                    prior_proxy = NEW
                    with patch.multiple(open_choices, HERE=release, BACK=back), \
                            patch.multiple(release_names, NAME=later, PREVIOUS=NEW):
                        with (active.parent / ".lock").open("a") as lock:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            with self.assertRaises(BlockingIOError):
                                exec(script, {})
                        exec(script, {})
                        self.assertEqual(join.read_text(), enabled.replace(NEW, later))
                        self.assertEqual((back / "rollback-join.caddy").read_text(), account_block)
                        self.assertEqual(open_choices.marked(caddy.read_bytes()), account_block.encode())
                        refuse_replay(first_back / "rollback.py")
                        self.route(smart, main)
                        # Turn accounts off by hand on the later release before recovering the enabled one.
                        self.assertEqual(manual(), (0, b""))
                        join.write_text(base.replace(OLD, later) + "\n")
                        loaded[join.name] = running[join.name] = join.read_text()
                        rollback()
                        self.assertEqual(open_choices.marked(caddy.read_bytes()), account_block.encode())
                        self.assertEqual(join.read_text(), enabled)
                    release, back, prior_proxy = first_release, first_back, OLD
                    self.route(smart, main)
                    contents = {f: f.read_bytes() for f in state.iterdir()}
                rollback()
                if upgrade:
                    self.assertEqual(join.read_text(), base + "\n")
                    self.assertEqual(caddy.read_bytes(), b"other\r\n" + old_block.encode() + b"last\r\n")
                    self.assertEqual({f: f.read_bytes() for f in state.iterdir()}, contents)
                    self.route(smart, main)
                    original = original.replace("other", "intervening")
                    caddy.write_text(original)
                    exec(script, {})
                    self.assertNotEqual(first_back, back)
                    refuse_replay(first_back / "rollback.py")
                    self.assertTrue((first_back / "complete.json").exists())
                    self.route(smart, main)
                    rollback()
            refuse_replay(back / "rollback.py")
            receipt = json.loads((back / "activation-receipt.json").read_text())
            self.assertEqual(receipt["state"], "rollback_incomplete" if "resume" in receipt else "rolled_back" if fail else "activated")
            self.assertEqual(receipt["previous_join_release"], previous)
            self.assertEqual((back / "original-join.service").read_text(), before)
            self.assertEqual(join.read_text(), base + "\n")
            if accounts or upgrade or manual_mode:
                self.check_v21(older, join.read_text(), run_path)
            self.assertEqual((main.read_text(), relay.read_text()), (previous_main, previous_relay))
            self.assertEqual((running[proxy], running[engine], running[join.name]), (main.read_text(), previous_relay, join.read_text()))
            self.assertEqual(enabled_units, initial_enabled)
            self.assertEqual(gate.exists(), gate_state != "absent")
            self.assertEqual(running.get(gate.name), previous_gate if gate_state == "active" else None)
            self.assertEqual(loaded, {name: path.read_text() for name, path in units.items() if path.exists()})
            self.assertEqual(running.get(timer.name), "old " + timer.name if prior_catalog else None)
            self.assertEqual(caddy.read_text(), original)
            for unit in (catalog, timer):
                if prior_catalog:
                    self.assertEqual(unit.read_text(), "old " + unit.name)
                else:
                    self.assertFalse(unit.exists())
            enabled = ("catalog", "enable", timer.name)
            if fail in (None, "timer"):
                self.assertLess(calls.index(("probe", "public", True)), calls.index(enabled))
                self.assertIn(("catalog", "disable", timer.name), calls)
                if prior_catalog:
                    self.assertIn(("catalog", "start", timer.name), calls)
            elif not prior_catalog:
                self.assertNotIn(enabled, calls)
            restore = calls.index(("restart", "pureline-poc.service", False))
            if fail in ("proxy", "engine"):
                self.assertNotIn("open", calls)
            else:
                self.assertLess(calls.index("proxy checked"), calls.index("open"))
                self.assertIn("restore-public", calls[restore + 1:])
            self.assertTrue(any(c[:2] == ("stop", join.name) for c in calls[:restore]))
            self.assertIn(("start", join.name, False), calls[restore + 1:])
            for where in ("local", "public"):
                self.assertIn(("probe", where, False), calls[restore:])

    def check_v21(self, older, unit, run_path):
        # Run the deployed parser itself and stop before it reads the key file.
        main = run_path(str(older / "service.py"))["main"]
        parse = argparse.ArgumentParser.parse_args
        args = shlex.split(unit.split("/service.py ", 1)[1])

        def parse_only(parser):
            self.assertEqual(parse(parser, args).db, "keep")
            raise StopIteration

        with patch.object(argparse.ArgumentParser, "parse_args", parse_only), self.assertRaises(StopIteration):
            main()

    def test_address_failure_only_retries_the_address(self):
        for cause in ("foreign", "locked", "saved"):
            with self.subTest(cause=cause, recovery="automatic"):
                self.exercise("timer", accounts=True, address_fault=cause)
            with self.subTest(cause=cause, recovery="manual"):
                self.exercise(manual_mode="on", address_fault=cause)

    def test_manual_account_switches_before_v21_rollback(self):
        for mode in ("on", "off"):
            with self.subTest(mode=mode):
                self.exercise(manual_mode=mode)

    def test_account_arguments_already_in_snapshot(self):
        self.exercise(accounts=True)

    def test_invalid_join_inputs_stop_before_services(self):
        for fail in ("bad-new", "bad-old", "bad-block", "unknown", "unreadable", "wrong-release"):
            with self.subTest(fail=fail):
                self.exercise(fail, accounts=True)

    def test_every_activation_and_recovery_operation_fails_once(self):
        table = self.exercise(matrix=(None, None))
        for phase, steps in table.items():
            for index, name in enumerate(steps, 1):
                with self.subTest(phase=phase, index=index, operation=name):
                    self.exercise(matrix=(phase, index))
        for catalog, state in ((True, "disabled"), (False, "absent")):
            options = dict(gate_state=state, prior_catalog=catalog, catalog_running=catalog)
            alternate = self.exercise(matrix=(None, None), **options)
            for index, name in enumerate(alternate["recover"], 1):
                if name not in table["recover"]:
                    with self.subTest(gate=state, operation=name):
                        self.exercise(matrix=("recover", index), **options)

    def test_failed_stops_keep_a_matched_set_with_and_without_prior_timer(self):
        for catalog in (True, False):
            for fault in ("stop pureline-catalog.service", "stop pureline-devices-join.service", "stopped"):
                with self.subTest(catalog=catalog, fault=fault):
                    self.exercise("timer", fault=fault, prior_catalog=catalog)

    def test_recovery_is_independent_and_resumable(self):
        for fault in ("pureline-modal-relay.service", "pureline-video-gate.service", "manifest",
                      "join-file", "caddy", "public", "local", "relay-exited"):
            with self.subTest(fault=fault):
                self.exercise("timer", fault=fault)

    def test_prepare_failure_and_inactive_gate(self):
        self.exercise("preflight")
        for state in ("disabled", "absent"):
            self.exercise(gate_state=state)

    def test_staged_release_and_engine_identity(self):
        server = SMART.parent
        engine = "pureline-siglip2-private-t4-svg-20261227"
        stage = (SMART / "stage_candidate.py").read_text()
        self.assertIn(f'"gpu_app": "{engine}"', stage)
        self.assertIn(f'NAME="{engine}"', (server / "pureline-relay-recovery/modal_relay.py").read_text())
        gpu = (server / "pureline-siglip2/pureline_gpu.py").read_text()
        self.assertIn(f'NAME=os.environ.get("PURELINE_ENGINE_APP","{engine}")', gpu)

    def test_activation_next_release_and_rollback_preserve_address_state(self):
        self.exercise(upgrade=True)

    def test_activation_never_follows_state_directory_link(self):
        self.exercise(fail="state-link")

    def test_activation_and_standalone_rollback(self):
        for catalog in (False, True):
            with self.subTest(catalog=catalog):
                self.exercise(prior_catalog=catalog)

    def test_automatic_rollback(self):
        for fail in ("proxy", "engine", "open", "local", "public", "timer"):
            for catalog in (False, True):
                with self.subTest(fail=fail, catalog=catalog):
                    self.exercise(fail, prior_catalog=catalog)


if __name__ == "__main__":
    unittest.main()
