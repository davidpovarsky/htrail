"""Release checks use test doubles and loopback only, never the public join address."""
import argparse
import ast
import base64
import contextlib
import fcntl
import io
import hashlib
import importlib.util
from functools import cache
from http.client import HTTPConnection
import json
import os
import pwd
import shutil
import socket
import sys
import re
import runpy
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import check_app_release as release
from registry import app_catalog

SMART = Path(__file__).resolve().parents[1] / "pureline-smart-compat"
with patch.object(sys, "path", [str(SMART), *sys.path]):
    import release_names
    import release_ops
    import open_choices

OLD, NEW = release_names.PREVIOUS, release_names.NAME
LIVE_COMMIT = "cbc7861"


@cache
def live(name):
    return subprocess.check_output(["git", "show", f"{LIVE_COMMIT}:{name}"], cwd=SMART, text=True)


@contextlib.contextmanager
def serving(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def local_request(port, method, path, headers=None, body=None):
    with contextlib.closing(HTTPConnection("127.0.0.1", port, timeout=5)) as conn:
        conn.request(method, path, body, headers or {})
        reply = conn.getresponse()
        data = reply.read()
        return reply.status, json.loads(data) if reply.headers.get_content_type() == "application/json" else data


@contextlib.contextmanager
def caddy_on_loopback(root, block, port, upstream):
    origin = f"http://127.0.0.1:{port}"
    # Only change the two endpoints. Disable the admin listener and configuration persistence.
    block, count = re.subn(r"^[a-z0-9.-]+ \{$", origin + " {\n\tbind 127.0.0.1", block, count=1, flags=re.M)
    if count != 1 or block.count("127.0.0.1:18260") != 2:
        raise ValueError("unexpected staged join endpoints")
    config = root / "Caddyfile"
    config.write_text("{\n admin off\n persist_config off\n}\n" +
                      block.replace("127.0.0.1:18260", f"127.0.0.1:{upstream}"))
    with subprocess.Popen(["caddy", "run", "--config", config], cwd=root,
                          env=dict(os.environ, HOME=str(root)), stderr=subprocess.PIPE) as proc:
        try:
            deadline = time.monotonic() + 10
            while proc.poll() is None and time.monotonic() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=1):
                        break
                except ConnectionRefusedError:
                    time.sleep(.05)
            else:
                raise RuntimeError(proc.stderr.read().decode() if proc.poll() is not None else "Caddy start timed out")
            yield
        finally:
            proc.terminate()
            proc.communicate(timeout=10)


def app_handoff(store, identity, lifetime):
    from accounts import secret
    from provider import challenge

    verifier = secret()
    pending = store.start(False, challenge(verifier), lifetime)
    device, proof, lifetime, started = store.consume(*pending)
    cookie, _ = store.signin(*identity, device, proof=proof, lifetime=lifetime, started=started)
    return cookie, verifier


def installer(folder, caddy, *, previous=False):
    for name in ("Caddyfile.block", "Caddyfile.accounts.block", "open_join.sh"):
        source = "deploy/pureline-devices-join/" + name
        text = live(source) if previous else (SMART.parents[1] / source).read_text()
        text = text.replace("/srv/pureline-poc/rollback/active", str(caddy.parent / "rollback/active"))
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

    def test_validation_pipes_the_whole_file_on_a_full_disk(self):
        data = b"other\r\n" + self.BLOCK.format("unchanged").encode()
        with patch.object(tempfile, "TemporaryFile", side_effect=OSError(28, "full")), \
                patch.object(subprocess, "run") as docker:
            open_choices.validate(data)
        self.assertEqual(docker.call_args.kwargs["input"], data)
        self.assertTrue(docker.call_args.kwargs["check"])
        self.assertEqual(docker.call_args.kwargs["timeout"], 30)

    def test_torn_write_is_repaired_only_from_the_exact_synced_images(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            live = root / "Caddyfile"
            manual = installer(root, live)
            plain = (root / "Caddyfile.block").read_bytes()
            long = (root / "Caddyfile.accounts.block").read_bytes()
            before, after = [b"other\r\n" + b + b"neighbor\n" for b in (long, plain)]
            (root / "rollback-join.service").write_text(f"ExecStart=/usr/bin/python3 -B {root}/service.py --db db")
            (root / "rollback-join.caddy").write_bytes(plain)
            with patch.multiple(open_choices, HERE=root, CADDY=live), patch.object(os, "geteuid", return_value=0), \
                    patch.object(subprocess, "run"), patch.object(subprocess, "check_call") as docker:
                for n in (len(after) // 2, len(after)):
                    release_ops.save_caddy(root, before, after)
                    live.write_bytes(after[:n] + before[n:])
                    inode = live.stat().st_ino
                    open_choices.main("restore-public", "-", root)
                    self.assertEqual((live.read_bytes(), live.stat().st_ino), (after, inode))
                release_ops.save_caddy(root, before, after)
                other = (after + before[len(after):])[:-1] + b"!"
                live.write_bytes(other)
                docker.reset_mock()
                with self.assertRaises(RuntimeError):
                    open_choices.main("restore-public", "-", root)
                self.assertEqual(live.read_bytes(), other)
                docker.assert_not_called()
                (release_ops.caddy_folder(root) / "caddy-before").write_bytes(b"damaged")
                with self.assertRaisesRegex(RuntimeError, "damaged"):
                    open_choices.main("restore-public", "-", root)
                foreign = plain.replace(b" {\n", b" {\n# foreign\n", 1)
                live.write_bytes(foreign)
                self.assertIn(b"unknown join block", manual("accounts")[1])
                self.assertEqual(live.read_bytes(), foreign)

    def caddy_pair(self):
        block = "deploy/pureline-devices-join/Caddyfile.accounts.block"
        return tuple(b'a.test { respond "first" }\r\n' + data + b'b.test { respond "second" }\r\n'
                     for data in (live(block).encode(), (SMART.parents[1] / block).read_bytes()))

    @contextlib.contextmanager
    def caddy_attempt(self, old, new, refreshed):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root, here, path = base / "release/attempt", base / "new", base / "Caddyfile"
            root.mkdir(parents=True)
            here.mkdir()
            (base / "active").write_text(str(root))
            (here / "Caddyfile.block").write_bytes(open_choices.marked(new))
            (base / "Caddyfile.block").write_bytes(open_choices.marked(old))
            unit = root / "rollback-join.service"
            unit.write_text(f"ExecStart=/usr/bin/python3 -B {base}/service.py --db db")
            (root / "rollback-join.caddy").write_bytes(open_choices.marked(old))
            if refreshed:
                release_ops.save_caddy(root, old + b"# earlier\n", new + b"# earlier\n")
                release_ops.finish_caddy(root)
            release_ops.save_caddy(root, old, new)
            self.assertEqual(release_ops.caddy_folder(root) != root, refreshed)
            digest = hashlib.sha256(unit.read_bytes()).hexdigest()
            plan = {"new": str(here), "old": str(base), "files": {unit.name: ["", "", digest]}}
            (root / "complete.json").write_text(json.dumps(plan))
            with patch.multiple(open_choices, CADDY=path, HERE=here, UNIT=unit), patch.object(os, "geteuid", return_value=0), \
                    patch.object(open_choices, "validate") as validate, patch.object(subprocess, "check_call") as reload:
                yield root, path, validate, reload

    def test_whole_pending_block_preserves_later_neighbor_edits_after_confirmation(self):
        old, new = self.caddy_pair()
        for forward in (True, False):
            for refreshed in (False, True):
                for cut in ("before", "after", "failed"):
                    with self.subTest(forward=forward, refreshed=refreshed, cut=cut), \
                            self.caddy_attempt(old, new, refreshed) as (root, path, validate, reload):
                        release_ops.finish_caddy(root)
                        prior = b"other site\r\n" if refreshed else b""
                        path.write_bytes(prior + (old if forward else new))
                        inode = path.stat().st_ino
                        error = subprocess.CalledProcessError(1, "reload") if cut == "failed" else KeyboardInterrupt()
                        with patch.object(open_choices, "finish_caddy", wraps=open_choices.finish_caddy) as finish:
                            (finish if cut == "after" else reload).side_effect = error
                            with self.assertRaises(type(error)):
                                open_choices.install_caddy(path.read_bytes(), open_choices.marked(new if forward else old), root)
                        self.assertIsNotNone(release_ops.pending_caddy(root))
                        self.assertEqual(release_ops.caddy_folder(root) != root, refreshed)
                        self.assertEqual(path.read_bytes(), prior + (new if forward else old))
                        edit = b"# later neighbor edit\r\n"
                        with path.open("ab") as f:
                            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            f.write(edit)
                        reload.side_effect = None
                        reload.reset_mock()
                        with self.assertRaisesRegex(open_choices.CaddyChanged, "shared file differs"):
                            open_choices.main("restore-public", "-", root)
                        self.confirm_file(root, path, validate, reload, prior + (new if forward else old) + edit)
                        open_choices.main("restore-public", "-", root)
                        self.assertEqual((path.read_bytes(), path.stat().st_ino), (prior + old + edit, inode))
                        validate.assert_called_with(prior + old + edit)
                        reload.assert_called_once()
                        self.assertIsNone(release_ops.pending_caddy(root))

    def confirm_file(self, root, path, validate, reload, data):
        inode = path.stat().st_ino
        open_choices.main("confirm-checked-file", str(root))
        validate.assert_called_with(data)
        reload.assert_not_called()
        self.assertEqual((path.read_bytes(), path.stat().st_ino), (data, inode))
        self.assertIsNone(release_ops.pending_caddy(root))
        copy = release_ops.caddy_folder(root) / "caddy-before"
        self.assertEqual(copy.read_bytes(), data)
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)

    def test_whole_block_inside_an_interrupted_shared_file(self):
        before, after = map(open_choices.marked, self.caddy_pair())
        site = b'http://127.0.0.1:18786 {\n\trespond "neighbor"\n}\n'
        # On shrink, the stale tail starts at the neighbor's closing brace, even as routes grow.
        tail = b"#" + b"X" * (len(after) - len(before) - 4) + b"\n"
        for leading in (False, True):
            first = site.replace(b"18786", b"18785") if leading else b""
            prefix = first + b"#" + b"x" * (4096 - len(after) - len(first) - 2) + b"\n"
            for growing in (True, False):
                suffix = site if growing else b"#" + b"q" * 150 + b"\n" + site + tail
                old, new = (prefix + block + suffix for block in (before, after))
                for refreshed in (False, True):
                    with self.subTest(leading=leading, growing=growing, refreshed=refreshed), \
                            self.caddy_attempt(old, new, refreshed) as (root, path, validate, reload):
                        if growing:
                            self.assertEqual(len(prefix + after), 4096)
                            torn = new[:4096]
                        else:
                            release_ops.finish_caddy(root)
                            open_choices.begin_caddy(root, new, old)
                            self.assertEqual(new[len(old):], b"}\n" + tail)
                            torn = old + new[len(old):]
                        # Even one unexplained byte beyond the marked block must stop the return.
                        path.write_bytes(torn + b"!")
                        with self.assertRaisesRegex(open_choices.CaddyChanged, "shared file differs"):
                            open_choices.main("restore-public", "-", root)
                        self.assertEqual(path.read_bytes(), torn + b"!")
                        reload.assert_not_called()
                        path.write_bytes(torn)
                        inode = path.stat().st_ino
                        loaded = []
                        reload.side_effect = lambda *a, **kw: loaded.append(path.read_bytes())
                        open_choices.main("restore-public", "-", root)
                        validate.assert_called_once_with(old)
                        self.assertEqual(loaded, [old])
                        self.assertEqual((path.read_bytes(), path.stat().st_ino), (old, inode))
                        self.assertIsNone(release_ops.pending_caddy(root))

    def test_confirmation_requires_a_known_valid_locked_file(self):
        old, new = self.caddy_pair()
        with self.caddy_attempt(old, new, True) as (root, path, validate, reload):
            marker = release_ops.pending_caddy(root)
            for data in (new[:len(new)//2], new + old, self.BLOCK.format("unknown").encode(), new):
                path.write_bytes(data)
                validate.side_effect = subprocess.CalledProcessError(1, "validate") if data == new else None
                with self.assertRaises(open_choices.CaddyChanged):
                    open_choices.main("confirm-checked-file", str(root))
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(release_ops.pending_caddy(root), marker)
            validate.assert_called_once_with(new)
            validate.side_effect = None
            with path.open() as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                with self.assertRaisesRegex(open_choices.CaddyChanged, "temporarily unavailable"):
                    open_choices.main("confirm-checked-file", str(root))
            validate.side_effect = lambda _: path.write_bytes(new + b"# concurrent edit")
            with self.assertRaisesRegex(open_choices.CaddyChanged, "changed"):
                open_choices.main("confirm-checked-file", str(root))
            self.assertEqual(path.read_bytes(), new + b"# concurrent edit")
            self.assertEqual(release_ops.pending_caddy(root), marker)
            reload.assert_not_called()

    def test_damaged_caddy_pair_needs_explicit_confirmation(self):
        old, new = self.caddy_pair()
        # The hash file is renamed for a write, an undo and each recorded reversal.
        files = ("caddy-current", "caddy-before", "caddy-after", "caddy-hashes.json",
                 "caddy-write.json", "caddy-undo.json", "caddy-write-1200.json", "caddy-undo-1200.json")
        edit = b"# newer neighbor edit\n"
        for refreshed in (False, True):
            for name in files:
                pointer = name == "caddy-current"
                if pointer and not refreshed:
                    continue
                for damage in ("missing", "empty", "truncated", "other"):
                    with self.subTest(refreshed=refreshed, name=name, damage=damage), \
                            self.caddy_attempt(old, new, refreshed) as (root, path, validate, reload):
                        folder = release_ops.caddy_folder(root)
                        if name.endswith(".json"):
                            (folder / "caddy-write.json").replace(folder / name)
                        bad = (root if pointer else folder) / name
                        if damage == "missing":
                            bad.unlink()
                        elif damage == "truncated":
                            bad.write_bytes(bad.read_bytes()[:-1] if pointer else bad.read_bytes()[:1])
                        else:
                            bad.write_bytes(b"" if damage == "empty" else b"unrelated text")
                        path.write_bytes(new + edit)
                        inode = path.stat().st_ino

                        def state():
                            return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

                        before = state()
                        with self.assertRaisesRegex(release_ops.CaddyChanged, "Compare.*confirm-checked-file"):
                            release_ops.finish_caddy(root)
                        with self.assertRaises(open_choices.CaddyChanged) as error:
                            open_choices.main("restore-public", "-", root)
                        message = str(error.exception)
                        for item in (path, root / "caddy-current", folder / "caddy-before", folder / "caddy-after",
                                     "Compare", "by hand", "keep newer edits", "validate", "confirm-checked-file"):
                            self.assertIn(str(item), message)
                        self.assertIn("missing" if damage == "missing" and name.endswith(".json") else str(bad), message)
                        self.assertNotIn("unrelated text", message)
                        self.assertEqual(state(), before)
                        self.assertEqual((path.read_bytes(), path.stat().st_ino), (new + edit, inode))
                        validate.assert_not_called()
                        self.confirm_file(root, path, validate, reload, new + edit)
                        open_choices.main("restore-public", "-", root)
                        self.assertEqual(path.read_bytes(), old + edit)
                        reload.assert_called_once()

    def test_lost_pointer_after_growth_cannot_drop_the_next_site(self):
        old, new = map(open_choices.marked, self.caddy_pair())
        site = b'http://127.0.0.1:18786 {\n\trespond "neighbor"\n}\n'
        prefix = site.replace(b"18786", b"18785") + b"#" + b"x" * (4094 - len(new) - len(site)) + b"\n"
        old, new = (prefix + block + site for block in (old, new))
        with self.caddy_attempt(old, new, True) as (root, path, validate, reload):
            path.write_bytes(new[:4096])
            self.assertEqual(path.read_bytes(), new[:-len(site)])
            (root / "caddy-current").unlink()
            with self.assertRaisesRegex(open_choices.CaddyChanged, "missing.*caddy-current"):
                open_choices.main("restore-public", "-", root)
            self.assertEqual(path.read_bytes(), new[:4096])
            validate.assert_not_called()
            path.write_bytes(new)
            self.confirm_file(root, path, validate, reload, new)
            open_choices.main("restore-public", "-", root)
            self.assertEqual(path.read_bytes(), old)

    def test_refresh_survives_exit_at_each_publication_step(self):
        old, new = self.caddy_pair()
        neighbor = b"changed.example {}\r\n"
        for cut in range(1, 50):
            with tempfile.TemporaryDirectory() as folder, self.subTest(cut=cut):
                root = Path(folder)
                path = root / "Caddyfile"
                release_ops.save_caddy(root, old, new)
                release_ops.finish_caddy(root)
                path.write_bytes(new + neighbor)
                with patch.object(open_choices, "CADDY", path), patch.object(open_choices, "validate"), \
                        patch.object(subprocess, "check_call"):
                    pid = os.fork()
                    if pid == 0:
                        steps = []
                        def boundary(fn):
                            def call(*args, **kwargs):
                                result = fn(*args, **kwargs)
                                steps.append(fn.__name__)
                                if len(steps) == cut:
                                    os._exit(71)
                                return result
                            return call
                        fdopen = os.fdopen
                        def writer(*args):
                            file = fdopen(*args)
                            file.write = boundary(file.write)
                            file.flush = boundary(file.flush)
                            return file
                        try:
                            os.fdopen = writer
                            os.fsync = boundary(os.fsync)
                            os.replace = boundary(os.replace)
                            open_choices.install_caddy(new + neighbor, open_choices.marked(old), root)
                            os._exit(0)
                        except BaseException:
                            os._exit(72)
                    status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
                    self.assertIn(status, (0, 71))
                    for _ in range(2):
                        current = open_choices.repair_image(root, path.read_bytes())
                        open_choices.install_caddy(current, open_choices.marked(old), root)
                        self.assertEqual(path.read_bytes(), old + neighbor)
                    if not status:
                        self.assertGreater(cut, 5)
                        return
        self.fail("did not exhaust publication boundaries")

    def test_short_write_compensation_is_checked_and_resumable(self):
        old, new = self.caddy_pair()
        for source, target in ((old, new), (new, old)):
            for cut in ("edit", 0, 100, 1050, 1200, len(source)):
                with tempfile.TemporaryDirectory() as folder, self.subTest(size=len(source), cut=cut):
                    root = Path(folder)
                    path = root / "Caddyfile"
                    path.write_bytes(source)
                    release_ops.save_caddy(root, old, new)
                    release_ops.finish_caddy(root)
                    partial = target[:1200] + source[1200:]
                    original_open = Path.open
                    def interrupt(file, mode="r", *args, **kwargs):
                        raw = original_open(file, mode, *args, **kwargs)
                        if file != path or mode != "r+b":
                            return raw
                        def write(data):
                            if data == target:
                                count = raw.write(data[:1200])
                                if cut == "edit":
                                    os.pwrite(raw.fileno(), b"!", 0)
                                return count
                            if cut == "edit":
                                return raw.write(data)
                            raw.write(data[:cut])
                            os._exit(71)
                        proxy = Mock(wraps=raw)
                        proxy.write.side_effect = write
                        return contextlib.closing(proxy)
                    with patch.object(open_choices, "CADDY", path), patch.object(open_choices, "validate"), \
                            patch.object(subprocess, "check_call"), patch.object(tempfile, "mkstemp", side_effect=OSError(28, "full")):
                        pid = os.fork()
                        if not pid:
                            try:
                                with patch.object(Path, "open", interrupt):
                                    open_choices.install_caddy(source, open_choices.marked(target), root)
                            except open_choices.CaddyChanged:
                                os._exit(73)
                            except BaseException:
                                os._exit(72)
                            os._exit(0)
                        status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
                        if cut == "edit":
                            self.assertEqual(path.read_bytes(), b"!" + partial[1:])
                            self.assertEqual(status, 73)
                            continue
                        self.assertEqual(status, 71)
                        torn = source[:cut] + partial[cut:]
                        self.assertEqual(path.read_bytes(), torn)
                        with self.assertRaises(open_choices.CaddyChanged):
                            open_choices.repair_image(root, torn[:-1] + b"!")
                        for _ in range(2):
                            current = open_choices.repair_image(root, path.read_bytes())
                            open_choices.install_caddy(current, open_choices.marked(old), root)
                            self.assertEqual(path.read_bytes(), old)

    def test_edit_after_validation_stops_before_write_or_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            live = Path(folder) / "Caddyfile"
            before = self.BLOCK.format("old").encode()
            live.write_bytes(before)
            with patch.object(open_choices, "CADDY", live), patch.object(subprocess, "run",
                    side_effect=lambda *a, **kw: live.write_bytes(before + b"other")) as docker:
                with self.assertRaises(open_choices.CaddyChanged):
                    open_choices.install_caddy(before, self.BLOCK.format("new").encode())
                self.assertEqual(docker.call_count, 1)
                self.assertEqual(live.read_bytes(), before + b"other")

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
                    patch.object(os, "geteuid", return_value=0), patch.object(subprocess, "run"), \
                    patch.object(subprocess, "check_call") as run:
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
                    subprocess, "check_call", side_effect=while_python_holds_lock) as docker, patch.object(
                        subprocess, "run", side_effect=docker):
                open_choices.install_caddy(plain, enabled)
                self.assertEqual(docker.call_count, 2)

            # The fake Docker process runs inside the real installer's critical section.
            (root / "docker").write_text(f"""#!/usr/bin/python3 -B
import sys
from pathlib import Path
sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
sys.path.insert(0, {str(SMART)!r})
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
            with patch.object(open_choices, "CADDY", caddy), patch.object(Path, "open", short), patch.object(open_choices, "validate"):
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
                    patch.object(subprocess, "run"), patch.object(open_choices.subprocess, "check_call") as run, \
                    patch.object(open_choices.os, "geteuid", return_value=0, create=True):
                open_choices.closing(open_choices.sqlite3.connect(root / "devices.sqlite3")).thing.close()
                with self.assertRaises(RuntimeError):
                    open_choices.main("open", "example.invalid")
            self.assertEqual((unit.read_text(), caddy.read_text()), before)
            self.assertEqual(seen[:3], [("proxy", False, False), ("service", True, False), ("public", True, True)])
            commands = [call.args[0] for call in run.call_args_list]
            verified = commands.index(["/usr/bin/python3", "-B", str(root / "check_app_release.py"), "proxy"])
            self.assertEqual(commands[verified + 1][:2], ["systemctl", "reset-failed"])
            self.assertEqual(commands[verified + 2][:2], ["systemctl", "restart"])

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
                    patch.object(subprocess, "run"), patch.object(os, "geteuid", return_value=0):
                with self.assertRaisesRegex(RuntimeError, "Caddyfile changed"):
                    open_choices.main("open", "example.invalid")
            self.assertEqual(caddy.read_bytes(), old + b"other site\r\n")
            self.assertFalse(any("reload" in c.args[0] for c in run.call_args_list))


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

    @contextlib.contextmanager
    def release_imports(self, folder, deps=None):
        # Each service gets a fresh import of its own local modules.
        with patch.dict(sys.modules, deps or {}), patch.object(sys, "path", [str(folder), *sys.path]):
            for path in folder.glob("*.py"):
                sys.modules.pop(path.stem, None)
            yield

    def database(self, path):
        # Keep column names even for empty tables, and compare every value including SQLite's sequences.
        with contextlib.closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            tables = {}
            for name, in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                cursor = conn.execute(f'SELECT rowid AS _id, * FROM "{name}" ORDER BY rowid')
                rows = cursor.fetchall()
                tables[name] = {col[0]: [row[i] for row in rows] for i, col in enumerate(cursor.description)}
            return tables

    def household(self, older, db, account_db, public_key, main):
        # Hold expiry countdowns still while the fake service manager advances its own clock.
        def clock():
            return 1_800_000_000

        waiting = ("itorah", "itorah-account:" + "b" * 43)
        with self.release_imports(older):
            from accounts import Accounts
            from registry import Registry, app_catalog

            for name in ("accounts", "registry"):
                self.assertEqual(Path(sys.modules[name].__file__), older / (name + ".py"))
            registry = Registry(db, clock)
            store = Accounts(account_db, registry)
            identity = ("itorah", "itorah-account:" + "a" * 43)
            self.assertIsNone(store.signin(*identity, False))
            customer = store.approve(next(store.listing())[1])
            sessions = [store.signin(*identity, device)[0] for device in (False, True)]
            self.assertIsNone(store.signin(*waiting, False))
            store.start(False)
            store.remember_place(*identity)
            person = registry.add_person(customer, "Child")
            adult = registry.add_person(customer, "Adult")
            code = registry.make_code(person)
            device = registry.enroll(code, base64.b64encode(os.urandom(32)).decode(), "Tablet", "ios", app_choices=True)
            registry.record_joined(device["device"], code)
            registry.make_code(person)
            code = registry.make_code(adult)
            free = registry.enroll(code, base64.b64encode(os.urandom(32)).decode(), "Phone", "android")
            registry.record_joined(free["device"], code)
            registry.make_code(adult)
            managed, personal = list(app_catalog())[:2]
            registry.set_person_choice(person, managed, "block")
            registry.set_device_choice(device["device"], personal, "open")
            choices = registry.apps(device["address"])
            families = [store.request(token, "family") for token in sessions]
            listing = list(store.listing())
            self.assertEqual([row[0] for row in listing], ["waiting", "customer"])

        original = {path: self.database(path) for path in (db, account_db)}
        self.assertNotIn("leave", original[db]["people"])
        self.assertNotIn("number", original[account_db]["waiting"])
        self.assertNotIn("app_sessions", original[account_db])
        self.assertNotIn("app_pending", original[account_db])
        self.assertEqual(len(original[db]["codes"]["code"]), 2)
        upgraded = {}
        tokens = []
        rules = ["free", "free"]
        state = db.parents[1] / "tls-state"
        state.mkdir(mode=0o700)
        self.route(SMART, main, learn=True)
        saved = {p: p.read_bytes() for p in (public_key, *state.iterdir())}

        def check(unit, proxy, enabled, run_path):
            folder, argv = open_choices.join_command(unit)
            parse = argparse.ArgumentParser.parse_args

            def check_family(current):
                self.assertEqual(list(current.listing()), listing)
                expected = families
                if folder.name == NEW:
                    people = [row | {"leave": rule} for row, rule in zip(families[0][0]["people"], rules, strict=True)]
                    expected = [({"people": people, "fresh": 600}, False), families[1]]
                self.assertEqual([current.request(token, "family") for token in sessions], expected)
                return expected[0][0]

            def check_http(website, registry, family):
                devices = service["Devices"](registry, None, "", "")
                handler = service["handler_for"](devices, website)
                with serving(service["JoinServer"](("127.0.0.1", 0), handler)) as port:
                    def get(path, **headers):
                        return local_request(port, "GET", path, headers)

                    for enrolled, rule in ((device, "approval"), (free, "free")):
                        row = registry.device_by_token(enrolled["token"])
                        self.assertEqual(row.get("leave"), rule if folder.name == NEW else None)
                        self.assertEqual(get("/v1/device", Authorization="Bearer " + enrolled["token"]), (200, row))
                    if not enabled:
                        self.assertEqual(get("/v1/account")[0], 404)
                        return
                    cookie = sys.modules["account_http"].SESSION + "="
                    self.assertEqual(get("/v1/account", Cookie=cookie + sessions[0]), (200, family))
                    for token in tokens:
                        denied = (401, {"error": "signed_out"})
                        self.assertEqual(get("/v1/account", Cookie=cookie + token), denied)
                        reply = get("/v1/account", Authorization="Bearer " + token)
                        if folder.name == OLD:
                            # v24 ignores the app tables. Neither digest can authorize a browser session.
                            self.assertEqual(reply, denied)
                        elif token == tokens[0]:
                            self.assertEqual(reply, (200, family))
                        else:
                            scoped = family["people"][0] | {"codes": []}
                            self.assertEqual(reply, (200, {"people": [scoped], "fresh": 600}))
                    if folder.name == OLD:
                        headers = {"Cookie": cookie + sessions[0], "Origin": website.public, "Content-Type": "application/json"}
                        self.assertEqual(local_request(port, "PUT", f"/v1/account/people/{adult}", headers,
                                                       b'{"level":"high"}'), (404, {"error": "not_found"}))

            def parse_only(parser):
                args = parse(parser, argv)
                self.assertEqual(args.db, str(db))
                self.assertEqual(args.public_key, str(public_key) if enabled else None)
                registry = service["Registry"](args.db, clock)
                website = service["configured"](args, registry)
                self.assertEqual(website is not None, enabled)
                # With the website disabled, open the dormant household with this release's management code.
                current = website.store if enabled else sys.modules["accounts"].Accounts(account_db, registry)
                self.assertEqual(current.path, account_db)
                self.assertEqual(registry.device_by_token(device["token"])["address"], device["address"])
                self.assertEqual(registry.apps(device["address"]), choices)
                if not upgraded:
                    check_family(current)
                    self.assertEqual(folder.name, NEW)
                    for path, tables in original.items():
                        migrated = self.database(path)
                        for name, columns in tables.items():
                            self.assertEqual({key: migrated[name][key] for key in columns}, columns, name)
                    self.assertEqual(registry.read("SELECT connected FROM devices"), [(1,), (1,)])
                    number = current.signin(*waiting, False)
                    self.assertIn(number, range(1000, 10000))
                    self.assertEqual(list(current.listing()), listing)
                    child, signed_out = current.request(sessions[0], "people", "New child")
                    self.assertFalse(signed_out)
                    self.assertEqual(child, dict(id=child["id"], name="New child", level="high"))
                    for family, _ in families:
                        family["people"].append(dict(child, devices=[], codes=[]))
                    rules.append("approval")
                    check_family(current)
                    self.assertEqual(current.request(sessions[0], "leave", (person, "approval")), ({}, False))
                    rules[0] = "approval"
                    second = current.signin("itorah", "itorah-account:" + "c" * 43, False)
                    self.assertIn(second, range(1000, 10000))
                    self.assertNotEqual(number, second)
                    requests = list(current.listing())
                    self.assertEqual(requests[1][0], "waiting")
                    self.assertEqual(requests[:1] + requests[2:], listing)
                    listing.insert(1, requests[1])
                    from accounts import ONCE_SECONDS, SESSION_SECONDS, secret
                    from provider import challenge

                    for lifetime in (SESSION_SECONDS, ONCE_SECONDS):
                        cookie, verifier = app_handoff(current, identity, lifetime)
                        name = current.ticket(cookie, "GET")["handoff"]
                        ticket = current.ticket(cookie, "POST", name, lambda: None)["ticket"]
                        body = dict(ticket=ticket, verifier=verifier)
                        if lifetime == ONCE_SECONDS:
                            body["device"] = device["token"]
                        tokens.append(current.exchange(body, lambda: None)["token"])
                    current.start(False, challenge(secret()), ONCE_SECONDS)
                    self.assertEqual(current.request(tokens[0], "level", (adult, "none"), bearer=True), ({}, False))
                    for family, _ in families:
                        family["people"][1]["level"] = "none"
                    upgraded.update({path: self.database(path) for path in original})
                    saved.update({path: path.read_bytes() for path in upgraded})
                    self.assertEqual(upgraded[account_db]["waiting"]["number"], [number, second])
                    self.assertEqual(upgraded[account_db]["app_sessions"]["device"], [None, device["device"]])
                    self.assertEqual(len(upgraded[account_db]["app_pending"]["state"]), 1)
                check_http(website, registry, check_family(current))
                raise StopIteration

            with self.release_imports(folder):
                service = run_path(str(folder / "service.py"))
                for name in ("accounts", "registry"):
                    self.assertEqual(Path(sys.modules[name].__file__), folder / (name + ".py"))
                with patch.object(argparse.ArgumentParser, "parse_args", parse_only), self.assertRaises(StopIteration):
                    service["main"]()
                proxy_db = re.search(r"^Environment=PURELINE_DEVICES_DB=(.+)$", proxy, re.M)[1]
                self.assertEqual(proxy_db, str(db))
                levels = sys.modules["registry"].Levels(proxy_db)
                try:
                    levels.refresh()
                    self.assertEqual(levels.get(free["address"]), "none")
                    self.assertEqual(levels.get(device["address"]), "high")
                    self.assertEqual(levels.choices[device["address"]], {managed: "block", personal: "open"})
                    self.assertEqual(levels.undecided[device["address"]], "block")
                finally:
                    if levels.db:
                        levels.db.close()
            for path, tables in upgraded.items():
                self.assertEqual(self.database(path), tables, path)
            for path, data in saved.items():
                self.assertEqual(path.read_bytes(), data, path)
            # The probe's own shutdown normally rewrites the openings timestamp.
            with patch("opening_store.write_private"):
                self.route(SMART, main)

        return check

    def check_gate(self, unit, folder, run_path):
        gateway = Path(release_ops.command(unit)[-1])
        self.assertEqual(gateway, folder / "gateway.py")
        self.assertIn(f"WorkingDirectory={folder}", unit.splitlines())
        # The devices suite can run outside the decoder venv. Import the real gate and its local modules.
        deps = {}
        for name in ("av", "numpy", "yarl", "aiohttp"):
            if importlib.util.find_spec(name):
                importlib.import_module(name)  # Native modules must outlive the per-release import cache.
            else:
                deps[name] = Mock()
        if "aiohttp" in deps:
            deps["aiohttp"].abc.AbstractResolver = object
        with self.release_imports(folder, deps):
            module = run_path(str(gateway))
            cleaner = sys.modules["cleaner"]
            self.assertIs(module["Mp4Cleaner"], cleaner.Mp4Cleaner)
            self.assertEqual(Path(cleaner.__file__), folder / "cleaner.py")
            for path in (gateway, Path(cleaner.__file__)):
                source = "server/pureline-video-apps/" + path.name
                expected = live(source) if folder.name == OLD else (SMART.parents[1] / source).read_text()
                self.assertEqual(path.read_text(), expected)

    def exercise(self, fail=None, *, prior_catalog=True, preserve=False, fault=None, gate_state="active", matrix=None,
                 catalog_running=False, accounts=True, address_fault=None, manual_mode=False, glitch=None,
                 changed=False, full=False, race=None):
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
            db = root / "devices/devices.sqlite3"
            db.parent.mkdir()
            sqlite3.connect(db).close()
            for path in (release, work, main.parent, relay.parent):
                path.mkdir(parents=True)
            catalog = root / "pureline-catalog.service"
            timer = root / "pureline-catalog.timer"
            smart = SMART
            shutil.copy(smart / "recover_release.py", release)
            shutil.copy(smart / "release_ops.py", release)
            for unit in (catalog, timer):
                (release / unit.name).write_bytes((smart / unit.name).read_bytes().replace(b"@RELEASE@", NEW.encode()))
                if prior_catalog:
                    unit.write_text(live("server/pureline-smart-compat/" + unit.name).replace("@RELEASE@", OLD))
            venv = root / ".venv-tested"
            for folder in (venv, root / ".venv-20261226b", root / "modal-client/.venv", root / "video-gate/venv-2"):
                (folder / "bin").mkdir(parents=True)
                for binary in ("python", "mitmdump"):
                    (folder / "bin" / binary).symlink_to(sys.executable)
            older = root / "releases" / OLD
            older.mkdir()
            names = {}
            exec(live("server/pureline-smart-compat/release_names.py"), names)
            self.assertEqual(names["NAME"], OLD, "update LIVE_COMMIT to match PREVIOUS")
            manual = installer(release, caddy)
            live_manual = installer(older, caddy, previous=True)
            if changed:
                path = release / "Caddyfile.accounts.block"
                path.write_bytes(path.read_bytes().replace(b" {\n", b" {\n\t# next release\n", 1))
            for name in ("service.py", "check_app_release.py", "accounts.py", "account_http.py", "provider.py",
                         "registry.py", "tunnel.py"):
                (older / name).write_text(live("server/pureline-devices/" + name))
                shutil.copy(Path(__file__).with_name(name), release)
            if preserve:
                for name in ("tls_compatibility.py", "opening_store.py", "refusal_store.py", "tls-compatibility.json",
                             "cloudflare-do-not-inspect.json", "company-families.json", "unfiltered-apps.json"):
                    (older / name).write_text(live("server/pureline-smart-compat/" + name))
                    shutil.copy(smart / name, release)
            if fail == "unreadable":
                service = (release / "service.py").read_text()
                (release / "service.py").write_text(service.replace("    a = p.parse_args()", "    more_options(p)\n    a = p.parse_args()"))
            plain = (older / "Caddyfile.block").read_text()
            account_block = (older / "Caddyfile.accounts.block").read_text()
            old_block, opposite = (account_block, plain) if accounts else (plain, account_block)
            observed = opposite if fail == "account-block" else old_block
            opposite = (release / ("Caddyfile.block" if accounts else "Caddyfile.accounts.block")).read_text()
            if fail == "unknown":
                observed = observed.replace(" {\n", " {\n# another writer\n")
            caddy.write_bytes(b"other\r\n" + observed.encode() + b"last\r\n")
            original = b"other\r\n" + old_block.encode() + b"last\r\n"
            candidate = (release / ("Caddyfile.accounts.block" if accounts else "Caddyfile.block")).read_bytes()
            activated = b"other\r\n" + candidate + b"last\r\n"
            if changed:
                self.assertNotEqual(activated, original)
            inode = caddy.stat().st_ino
            previous = "unexpected" if fail == "wrong-release" else OLD
            if fail in ("draft-proxy", "draft-join"):
                draft = subprocess.check_output(
                    ["git", "show", "5e83032:server/pureline-smart-compat/stage_candidate.py"], cwd=SMART, text=True)
                draft_name = re.search(r'^NAME = "([^"]+)"', draft, re.M)[1]
                self.assertNotEqual(draft_name, OLD)
                if fail == "draft-join":
                    previous = draft_name
            (root / "key").touch()
            (root / "cert").touch()
            account_db = db.with_name("accounts.sqlite3")
            public_key = root / "etc/pureline/itorah-public.pem"
            public_key.parent.mkdir(parents=True)
            public_key.write_bytes(Ed25519PrivateKey.generate().public_key().public_bytes(
                Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
            host = re.search(r"^([a-z0-9.-]+) \{$", account_block, re.M)[1]
            account_args = (f" --accounts-db {account_db} --public https://{host} --client-id {'c' * 43}"
                            f" --public-key {public_key} --signups invited")
            source = live("server/pureline-smart-compat/activate_smart_compat.py")
            join_line = re.search(r'line = f"(ExecStart=.*service.py .*?)"', source)[1]
            base = join_line.format(REL=older.with_name(previous), arguments=(
                f"--db {db} --key-file {root}/key --certificate {root}/cert --endpoint example --listen 18260 --wg /bin/true"))
            before = base + (account_args if accounts else "") + "\n"
            if fail == "wg":
                before = before.replace("/bin/true", str(root / "missing-wg"))
            if fail == "registry":
                before = before.replace(str(db), str(root / "other"))
            if fail == "listen":
                before = before.replace("18260", "18261")
            if fail == "bad-new":
                before = before.replace("invited", "invalid")
            if fail == "bad-old":
                service = (older / "service.py").read_text()
                (older / "service.py").write_text(service.replace('"--signups", choices=("invited", "open")',
                                                                    '"--signups", choices=("open",)'))
            if fail == "bad-block":
                (older / ("Caddyfile.accounts.block" if accounts else "Caddyfile.block")).write_text("not marked\n")
            join.write_text(before)
            net.write_text("network")
            # Render the live commit's own unit templates in the temporary installation.
            def template(name, manifest=""):
                text = source.split("proposed_" + name + " = ", 1)[1].split('"""')[1]
                return text.replace("/srv/pureline-poc", temp).format(
                    NAME=OLD, REL=older, STATE=root / "tls-state", venv=root / ".venv-20261226b",
                    manifest=manifest, engine="a" * 64)

            previous_relay, previous_gate = template("relay"), template("gate")
            relay.write_text(previous_relay)
            app = "pureline-siglip2-private-t4-svg-20261227"

            def seal(folder):
                for path in re.findall(r"/releases/" + OLD + r"/([a-z_.0-9]+)", template("main") + previous_relay + previous_gate):
                    (folder / path).touch()
                stage = "server/pureline-smart-compat/stage_candidate.py"
                script = live(stage) if folder == older else (smart / "stage_candidate.py").read_text()
                apps = ast.literal_eval(re.search(r"^APPS = (\[.*?\])", script, re.M | re.S)[1])
                for name in apps:
                    path = "server/pureline-video-apps/" + name
                    (folder / name).write_text(live(path) if folder == older else (smart.parents[1] / path).read_text())
                wrong = fail == ("old-app" if folder == older else "new-app")
                (folder / "modal_relay.py").write_text('NAME="' + ("other" if wrong else app) + '"')
                files = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in folder.iterdir()}
                identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                (folder / "runtime-manifest.json").write_text(json.dumps(dict(identity=identity, files=files, gpu_app=app)))
                return identity

            old_id, new_id = seal(older), seal(release)
            for name in ("staging", "production"):
                fingerprint = ("b" if name == "production" and fail == "engine" else "a") * 64
                (work / f"{name}-receipt.json").write_text(json.dumps(
                    {"passed": True, "environment": str(venv), "integration": {"manifest": new_id, "engine": fingerprint}}))
            (work / "images-receipt.json").write_text(json.dumps({"passed": True, "manifest": new_id}))
            if gate_state != "absent":
                gate.write_text(previous_gate)
            calls = []
            active = root / "rollback/active"
            # Model the live attempt up to its supersession check. Its own predecessor is never started.
            prior = active.parent / OLD / "attempt-live"
            prior.mkdir(parents=True)
            active.write_text(str(prior))
            for name, target in (("recover_release.py", "rollback.py"), ("release_ops.py", "release_ops.py")):
                (prior / target).write_text(live("server/pureline-smart-compat/" + name))
            (prior / "recovery-ready").touch()
            (prior / "proposed-join.caddy").write_text(plain)
            (prior / "complete.json").write_text(json.dumps(dict(
                old=str(older.with_name(names["PREVIOUS"])), new=str(older), files={}, flags={})))
            (prior / "activation-receipt.json").write_text(json.dumps(dict(state="activated", manifest=old_id)))
            if preserve and accounts:
                caddy.write_bytes(b"other\r\n" + plain.encode() + b"last\r\n")
                self.assertEqual(live_manual("accounts"), (0, b""))
                self.assertEqual((prior / "caddy-after").read_bytes(), original)
            prior_files = {p: p.read_bytes() for p in prior.iterdir()}

            proxy, engine = "pureline-poc.service", "pureline-modal-relay.service"
            units = {proxy: main, engine: relay, gate.name: gate, join.name: join, timer.name: timer, catalog.name: catalog}
            previous_main = template("main", old_id)
            if fail == "draft-proxy":
                previous_main = previous_main.replace(OLD, draft_name)
            if fail in ("openings", "refused"):
                previous_main = previous_main.replace(f"/{fail}.json", "/elsewhere.json")
            main.write_text(previous_main)
            if preserve:
                check_household = self.household(older, db, account_db, public_key, main)
                checked = []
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
            if fail == "missing":
                (root / ".venv-20261226b/bin/mitmdump").unlink()
            if fail in ("old-map", "new-map"):
                ((older if fail == "old-map" else release) / "network_policy.py").write_text("changed")
            if fail == "process":
                running[proxy] = running[proxy].replace(OLD, "other")
            if fail == "loaded":
                loaded[join.name] += " "
                loaded[join.name] = loaded[join.name].replace("--db", "--other")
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
                    if full:
                        # All subsequent atomic writes fail, including retries in the return helper.
                        stack.enter_context(patch.object(tempfile, "mkstemp", side_effect=OSError(28, "full")))
                        return
                    raise OSError("fixture failure at " + label)

            queries = []
            queued = []
            elapsed = 0
            def advance(seconds):
                nonlocal elapsed
                elapsed += seconds
            stack.enter_context(patch.object(release_ops.time, "monotonic", lambda: elapsed))
            def control(args, **kwargs):
                self.assertGreater(kwargs["timeout"], 0)
                if args[0] == "docker":
                    hit("Caddy " + ("validate" if "validate" in args else "reload"))
                    if fail == "docker":
                        raise OSError("docker unavailable")
                    if recovering and fault == "caddy":
                        raise OSError
                    return 0
                self.assertEqual(args[0], "systemctl")
                action, name = args[1], args[-1]
                hit(" ".join(args[1:3] if action == "show" else args[1:]))
                if name in (catalog.name, timer.name):
                    calls.append(("catalog", action, name))
                if action == "show":
                    u = args[2]
                    if recovering:
                        queries.append((u, args[4]))
                        if glitch == len(queries):
                            advance(kwargs["timeout"])
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
                    if u == "pureline-switch.service":
                        if recovering and glitch == "wrong-owner":
                            return "Transient=yes\nMainPID=0\nKillMode=control-group\n"
                        return f"Transient=yes\nMainPID={os.getpid()}\nKillMode=control-group\n"
                    text = loaded.get(u, "")
                    props = dict(ActiveState="active" if u in running else "inactive", MainPID=pids.get(u, 0),
                                 NRestarts=0, LoadState="loaded", FragmentPath=root / u, NeedDaemonReload="no",
                                 Job="", User="chatgpt-agent", DropInPaths=units[u] if u in (engine, proxy) else "",
                                 Environment=" ".join(re.findall("^Environment=(.*)$", text, re.M)),
                                 UnsetEnvironment="PURELINE_BATCH_CROPS PURELINE_FP16")
                    for field in ("ExecStart", "ExecStartPre", "ExecStartPost"):
                        if field + "=" in text:
                            props[field] = "argv[]=" + " ".join(release_ops.command(text, field)) + " ;"
                    if (glitch == "loading" and recovering and u == proxy and "-pActiveState" in args
                            and OLD in running.get(proxy, "") and "loading" not in calls):
                        calls.append("loading")
                        props["ActiveState"] = "activating"
                    if recovering and fault == "pending" and u == catalog.name:
                        props.update(Job="87", TimeoutStartUSec="5min", TimeoutStopUSec="10s")
                    if u == proxy and queued and fail == "late-proxy":
                        props.update(Job=queued.pop(), TimeoutStartUSec="1min 30s", TimeoutStopUSec="10s")
                    if u == join.name and queued and fail == "late-stop":
                        props["Job"] = queued.pop()
                        if not queued:
                            running.pop(join.name)
                    if u == proxy and fail in ("pending", "override", "job"):
                        props[{"pending": "NeedDaemonReload", "override": "DropInPaths", "job": "Job"}[fail]] = "yes"
                    return "".join(f"{k}={v}\n" for k, v in props.items())
                if action == "start" and name == timer.name and fail == "timer" and not recovering:
                    raise subprocess.CalledProcessError(1, args)
                if action == "daemon-reload":
                    loaded.clear()
                    loaded.update({u: path.read_text() for u, path in units.items() if path.exists()})
                if action == "enable" and not (recovering and name == timer.name and fault == "timer-state"):
                    enabled_units.add(name)
                if action == "disable":
                    enabled_units.discard(name)
                if "--now" in args:
                    action = "stop" if action == "disable" else "start"
                if action in ("restart", "stop", "start"):
                    self.assertEqual(active.read_text(), str(back))
                    self.assertTrue((back / "complete.json").is_file())
                    self.assertNotEqual(name, net.name)
                    if fail == "late-proxy" and action == "restart" and name == proxy and not recovering:
                        running.pop(proxy)
                        if glitch != "overlap":
                            queued.extend([""] + ["75"] * (112 if glitch == "edge" else 14))
                        advance(kwargs["timeout"])
                        raise subprocess.TimeoutExpired(args, kwargs["timeout"])
                    if recovering and glitch == "overlap" and name == engine and action == "restart":
                        self.assertIn(OLD, running.pop(proxy))  # Clean exit, no automatic restart.
                        advance(8)
                    if fail in ("slow", "both-slow") and name == engine and action == "restart":
                        running.pop(engine, None)
                        advance(min(115, kwargs["timeout"]))
                        if kwargs["timeout"] < 115:
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
                        if not recovering or fail == "both-slow":
                            raise subprocess.CalledProcessError(1, args)
                    if fail == "late-stop" and action == "stop" and name == join.name and not recovering:
                        queued.extend(["", "42"])
                        raise subprocess.TimeoutExpired(args, kwargs["timeout"])
                    if recovering and action == "restart" and name == fault:
                        running.pop(name, None)  # systemd can lose the old PID before a start fails.
                    if recovering and ((action == "restart" and name == fault)
                                       or (action == "stop" and fault == "stop " + name)):
                        raise OSError
                    if action == "stop":
                        running.pop(name, None)
                        if recovering and name == join.name and fault == "stopped":
                            raise OSError
                    else:
                        if name == proxy and not recovering:
                            self.assertNotIn(timer.name, running)
                            self.assertNotIn(join.name, running)
                        if name == join.name:
                            self.assertIn(str(Path(loaded[name].split(" -B ")[1].split()[0]).parent) + "/", running[proxy])
                        running[name] = loaded[name]
                        pids[name] = max(pids.values()) + 1
                    calls.append((action, name, OLD not in main.read_text()))
                return 0

            switches = []
            def switch_mode(returning):
                if race == ("switch", returning) and not switches:
                    installer = live_manual if returning else manual
                    switches.append(installer() if accounts else installer("accounts"))

            def run(args, **kwargs):
                nonlocal back, recovering
                code, out = 0, ""
                if args[0] == "docker":
                    return control(args, **kwargs)
                if args[0] == "systemctl":
                    if args[1].startswith("is-"):
                        hit(" ".join(args[1:]))
                    if args[1] == "is-active":
                        code = 0 if args[-1] in running else 3
                    elif args[1] == "is-enabled":
                        code = 0 if args[-1] in enabled_units else 1
                    else:
                        control(args, **kwargs)
                elif args[0] == "curl":
                    url = args[-1]
                    hit("GET " + url)
                    self.assertNotIn("-k", args)
                    out = "401"
                    if url.endswith("/v1/account"):
                        self.assertEqual(url, f"https://{host}/v1/account")
                        out = "401" if accounts else "404"
                        if race == ("answer", recovering) and not switches:
                            switches.append("wrong mode")
                            out = "404" if accounts else "401"
                        if race == ("locked", recovering):
                            installer = live_manual if recovering else manual
                            switches.append(installer() if accounts else installer("accounts"))
                    if url.endswith("/v1/apps"):
                        where = "public" if url.startswith("https://") else "local"
                        current = release.name in main.read_text()
                        calls.append(("probe", where, current))
                        if ((current and fail == where) or (not current and fail == "public-before")
                                or (release.name if current else OLD) not in join.read_text()):
                            out = "404"
                elif args[0] == "runuser":
                    if args[-1].endswith("/verify_release.py"):
                        self.assertEqual(args[1:6], ["-u", "chatgpt-agent", "--", "env", "-i"])
                        new = args[-1].startswith(str(release) + "/")
                        self.assertIn("PURELINE_RUNTIME_MANIFEST_ID=" + (new_id if new else old_id), args)
                        self.assertEqual(args[-3], str((venv if new else root / ".venv-20261226b") / "bin/python"))
                        hit("verify release")
                        return subprocess.CompletedProcess(args, int(fail == ("verify-new" if new else "verify-old")), "", "")
                    hit("production probes")
                    calls.append("proxy checked")
                    code = int(fail == "proxy")
                elif args[2].endswith("/check_app_release.py"):
                    self.assertEqual(args[3], "routes")
                    where = "public" if "--host" in args else "local"
                    if where == "public":
                        self.assertIn(args[-1] + " {", caddy.read_text())
                        switch_mode(True)
                    hit(where + " routes")
                    calls.append(("probe", where, False))
                    code = int(fault == where or (where == "public" and fault == "relay-exited"))
                else:
                    self.assertEqual(args[2], str(release / "open_choices.py"))
                    if args[3] == "restore-public":
                        self.assertIn(OLD, running[proxy])
                        self.assertGreater(kwargs["timeout"], 2 * 30)
                        if fault == "helper-exit":
                            return subprocess.CompletedProcess(args, 1, "", "unexpected private traceback")
                        if fault == "helper-timeout":
                            raise subprocess.TimeoutExpired(args, 75)
                    if args[3] == "open":
                        self.assertLessEqual(kwargs["timeout"], release_ops.FORWARD)
                    if args[3] == "prepare":
                        back = Path(args[-1])
                        recovering = False
                    hit(args[3])
                    calls.append(args[3])
                    try:
                        with contextlib.redirect_stdout(io.StringIO()):
                            open_choices.main(*args[3:])
                    except open_choices.CaddyChanged as error:
                        if args[3] != "restore-public":
                            raise
                        return subprocess.CompletedProcess(args, 1, "", str(error))
                    except OSError:
                        code = 1
                return subprocess.CompletedProcess(args, code, out, "")

            def disturb_address():
                if address_fault == "foreign":
                    caddy.write_bytes(caddy.read_bytes().replace(host.encode(), b"foreign_edit"))
                elif address_fault == "locked":
                    locked = stack.enter_context(caddy.open())
                    fcntl.flock(locked, fcntl.LOCK_EX)
                    return locked
                elif address_fault == "saved":
                    (back / "rollback-join.caddy").write_text(opposite)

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
                    if preserve:
                        assert_set(NEW)  # Timer failure after the new join and gate are serving.
                    recovering = True
                    if address_fault:
                        caddy.write_bytes(b"other\r\n" + opposite.encode() + b"last\r\n")
                        held = disturb_address()
                    return run_path(path, **kwargs)
                hit("check manifest")
                if glitch in ("enrolling", "loading"):
                    checks = 0
                    def ready(*, choices_only):
                        nonlocal checks
                        checks += 1
                        if choices_only and checks <= 3:
                            if glitch == "enrolling" and checks == 1:
                                running.pop(proxy)
                            return False
                        return OLD in running.get(proxy, "")
                    return {"proxy_ready": ready}
                return {"proxy_ready": lambda *, choices_only: ((choices_only or fault != "health") and fault != "manifest"
                        and str(Path(path).parent) + "/" in running.get(proxy, ""))}

            read_bytes = Path.read_bytes
            def cmdline(path):
                if path.parent.parent == Path("/proc"):
                    [unit] = [u for u in running if pids[u] == int(path.parent.name)]
                    hit("running " + unit)
                    return b"\0".join(a.encode() for a in release_ops.command(running[unit])) + b"\0"
                if recovering and path.name.startswith(".attempt-"):
                    hit("verify " + path.name.removeprefix("." + back.name + "-"))
                return read_bytes(path)
            stack.enter_context(patch.object(Path, "read_bytes", cmdline))
            def engine_check(base, expected_app, expected_engine, gate_active):
                self.assertEqual((base, expected_app, expected_engine), (root, app, "a" * 64))
                if not recovering:
                    self.assertFalse(active.exists() and active.read_text() == str(back))
                    if fail == "cold":
                        raise RuntimeError("GPU failed to wake")
                if recovering and fault == "gate-health":
                    raise RuntimeError("video gate unavailable")
            stack.enter_context(patch.object(release_ops, "engine_ready", engine_check))

            def check(stage, host):
                hit("check " + stage)
                calls.append(("check", stage))
                if stage == "public":
                    switch_mode(False)
                if fail == "open" and stage == "public":
                    raise RuntimeError("public unavailable")

            locked_records = []
            def check_lock(name):
                with caddy.open() as other, self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked_records.append(name)

            replace = Path.replace
            def restore(path, destination):
                if race == ("locked", True) and destination == active:
                    check_lock("active")
                hit("publish " + destination.name)
                if fault == "join-file" and recovering and destination == join:
                    raise OSError("replacement failed")
                return replace(path, destination)

            atomic, unlink = os.replace, Path.unlink
            def install(src, dst, **kwargs):
                if not isinstance(src, Path):
                    hit("install " + Path(dst).name)
                    if race == ("locked", recovering):
                        if dst == back / "recovery.json":
                            check_lock("results")
                        elif dst == back / "activation-receipt.json":
                            state = json.loads(Path(src).read_bytes())["state"]
                            if state in ("activated", "rolled_back"):
                                check_lock(state)
                return atomic(src, dst, **kwargs)

            def remove(path, *args, **kwargs):
                if path == active or path in units.values():
                    hit("remove " + path.name)
                return unlink(path, *args, **kwargs)

            if matrix is not None or (race and race[0] == "locked"):
                stack.enter_context(patch.object(os, "replace", install))
            if matrix is not None:
                stack.enter_context(patch.object(os, "fsync", lambda fd: None))
                stack.enter_context(patch.object(Path, "unlink", remove))
            stack.enter_context(patch.object(Path, "replace", restore))
            stack.enter_context(patch.object(runpy, "run_path", previous_check))
            stack.enter_context(patch.object(release_ops, "CADDY", caddy))
            stack.enter_context(patch.multiple(open_choices, HERE=release, BACK=back, UNIT=join, CADDY=caddy,
                                               REGISTRY=db, check=check))
            stack.enter_context(patch.object(open_choices.time, "sleep", advance))
            stack.enter_context(patch.object(pwd, "getpwnam", return_value=pwd.getpwuid(os.getuid())))
            stack.enter_context(patch.object(os, "geteuid", return_value=0))
            stack.enter_context(patch.multiple(subprocess, run=run, check_call=control, check_output=control))
            output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            script = (smart / "activate_smart_compat.py").read_text()
            script = script.replace("/srv/pureline-poc", temp).replace("/etc/systemd/system", temp)
            def assert_set(version, *, public=True):
                for name in (proxy, engine, gate.name, join.name):
                    if name != gate.name or gate_state == "active" or version == NEW:
                        self.assertIn(str(root / "releases" / version) + "/", running.get(name, ""), name)

                expected = before.replace(OLD, version)
                self.assertEqual(join.read_text(), expected)
                self.assertEqual(running[join.name], expected)
                if public:
                    self.assertEqual(caddy.read_bytes(), original if version == OLD else activated)
                    self.assertEqual(caddy.stat().st_ino, inode)
                    self.assertEqual(active.read_text(), str(prior if version == OLD else back))
                self.assertEqual({p: p.read_bytes() for p in prior.iterdir()}, prior_files)
                if preserve:
                    check_household(running[join.name], running[proxy], accounts, run_path)
                    self.check_gate(running[gate.name], root / "releases" / version, run_path)
                    checked.append(version)

            def refuse_replay(path):
                count = sum(map(len, operations.values()))
                with self.assertRaisesRegex(SystemExit, "finished or superseded"):
                    rollback(path)
                self.assertEqual(sum(map(len, operations.values())), count)

            if fail in ("cold", "openings", "refused", "account-block", "registry", "wg", "listen", "pending", "loaded",
                        "process", "override", "job", "missing", "old-app", "new-app", "old-map", "new-map", "verify-new",
                        "verify-old", "public-before", "docker", "small-disk", "bad-new", "bad-old", "bad-block", "unknown", "unreadable",
                        "wrong-release", "draft-proxy", "draft-join"):
                message = {"unreadable": "cannot read join parser", "small-disk": "MB free",
                           "draft-proxy": f"this release only follows {OLD}",
                           "draft-join": "unexpected previous join release"}.get(fail, ".")
                if fail == "small-disk":
                    room = SimpleNamespace(free=release_ops.ROOM - 1)
                    stack.enter_context(patch.object(shutil, "disk_usage", return_value=room))
                with self.assertRaisesRegex(RuntimeError, message):
                    exec(script, {})
                self.assertEqual(active.read_text(), str(prior))
                self.assertFalse(any(c[0] in ("stop", "start", "restart", "catalog") for c in calls))
                return
            if matrix is not None:
                command = None
                initial_pids = pids.copy()
                try:
                    exec(script, {})
                except (OSError, RuntimeError):
                    self.assertIsNotNone(injected)
                    self.assertEqual(active.read_text(), str(prior))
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
                if not full and injected == "stop " + join.name and matrix[0] == "activate":
                    self.assertEqual(pids[join.name], initial_pids[join.name])
                if command:
                    self.assertFalse(full, "the first return must finish with no space for new files")
                    self.assertEqual(command, release_ops.switch_command(back / "rollback.py"))
                    self.assertIn(OLD, running[proxy])
                    healthy = {u: pids[u] for u in (proxy, engine, join.name, gate.name) if OLD in running.get(u, "")}
                    rollback(Path(command.split()[-1]))
                    for name in healthy:
                        self.assertEqual(pids[name], healthy[name], name)
                assert_set(OLD)
                self.assertEqual(enabled_units, initial_enabled)
                self.assertEqual(loaded, {name: path.read_text() for name, path in units.items() if path.exists()})
                self.assertEqual(running.get(timer.name), timer.read_text() if prior_catalog else None)
                self.assertEqual(catalog.name in running, catalog_running)
                self.assertEqual(gate.name in running, gate_state == "active")
                return operations

            if race:
                kind, returning = race
                if fail or (not returning and kind != "locked"):
                    with self.assertRaises(SystemExit):
                        exec(script, {})
                    receipt = json.loads((back / "activation-receipt.json").read_text())
                    incomplete = returning and kind != "locked"
                    self.assertEqual(receipt["state"], "rollback_incomplete" if incomplete else "rolled_back")
                else:
                    exec(script, {})
                    assert_set(NEW)
                    incomplete = kind != "locked"
                    if incomplete:
                        with self.assertRaisesRegex(SystemExit, "Resume with"):
                            rollback()
                    else:
                        rollback()
                if kind == "switch":
                    self.assertEqual(switches, [(0, b"")])
                elif kind == "locked":
                    self.assertEqual(len(switches), 1)
                    self.assertIn(b"locked", switches[0][1])
                    expected = ["results", "active"] if returning else ["activated"]
                    self.assertEqual(locked_records, expected + (["rolled_back"] if fail else []))
                else:
                    self.assertEqual(switches, ["wrong mode"])
                if incomplete:
                    self.assertEqual(active.read_text(), str(back))
                    self.assertNotIn("ROLLBACK_COMPLETE", output.getvalue())
                    self.assertNotEqual(set(json.loads((back / "recovery.json").read_text()).values()), {"ok"})
                    assert_set(OLD, public=False)
                    rollback()
                assert_set(OLD)
                return
            if fault == "pointer-sync":
                sync = release_ops.sync
                def fail_after_move(path):
                    if recovering and path == active.parent and active.read_text() == str(prior):
                        raise OSError(5, "directory sync failed")
                    sync(path)

                with patch.object(release_ops, "sync", fail_after_move):
                    if fail:
                        with self.assertRaises(SystemExit) as error:
                            exec(script, {})
                        receipt = json.loads((back / "activation-receipt.json").read_text())
                        self.assertEqual(receipt["state"], "rolled_back")
                        self.assertNotIn("resume", receipt)
                        message = receipt["warning"]
                    else:
                        exec(script, {})
                        with self.assertRaises(SystemExit) as error:
                            rollback()
                        message = str(error.exception)
                self.assertNotEqual(error.exception.code, 0)
                self.assertIn("return complete", message.lower())
                self.assertIn("directory", message)
                self.assertTrue(message.endswith("sync"))
                self.assertNotIn("resume", (message + output.getvalue()).lower())
                self.assertEqual(set(json.loads((back / "recovery.json").read_text()).values()), {"ok"})
                assert_set(OLD)
                refuse_replay(back / "rollback.py")
                return
            if fault in ("missing-image", "bad-intent", "lost-selector", "empty-selector", "absent-pair",
                         "helper-exit", "helper-timeout"):
                exec(script, {})
                assert_set(NEW)
                folder = back
                if fault in ("missing-image", "bad-intent"):
                    marker = (back / "caddy-hashes.json").replace(back / "caddy-write.json")
                    if fault == "missing-image":
                        (back / "caddy-before").unlink()
                    else:
                        marker.write_bytes(b"{")
                elif not fault.startswith("helper"):
                    # A return from plain to accounts has overwritten the last site at the END marker.
                    release_ops.save_caddy(back, b"other\r\n" + plain.encode() + b"last\r\n", original)
                    folder = release_ops.caddy_folder(back)
                    caddy.write_bytes(original[:-len(b"last\r\n")])
                    pointer = back / "caddy-current"
                    if fault == "lost-selector":
                        pointer.unlink()
                    else:
                        pointer.write_bytes(b"" if fault == "empty-selector" else b"caddy-pair-notfound")
                stopped = caddy.read_bytes()
                with self.assertRaisesRegex(SystemExit, "Resume with") as error:
                    rollback()
                report = json.loads(output.getvalue().splitlines()[-1])["restore public"]
                cause = {"missing-image": "No such file", "bad-intent": "invalid Caddy write hashes",
                         "lost-selector": "missing", "empty-selector": "invalid", "absent-pair": "missing",
                         "helper-exit": "status 1", "helper-timeout": "timed out"}
                self.assertIn(cause[fault], report)
                for item in (caddy, back / "caddy-current", folder / "caddy-before", folder / "caddy-after",
                             "Compare", "by hand", "keep newer edits", "validate"):
                    self.assertIn(str(item), report)
                self.assertNotIn("private traceback", report)
                self.assertNotIn("route unavailable", report)
                command = f"/usr/bin/python3 -B {release}/open_choices.py confirm-checked-file {back}"
                self.assertTrue(report.endswith(command))
                self.assertTrue(str(error.exception).endswith(release_ops.switch_command(back / "rollback.py")))
                assert_set(OLD, public=False)
                self.assertEqual(caddy.read_bytes(), stopped)
                self.assertEqual(active.read_text(), str(back))
                fault = None
                caddy.write_bytes(activated)  # Operator restores the complete site before confirming.
                open_choices.main(*command.split()[3:])
                self.assertEqual(caddy.read_bytes(), activated)
                rollback()
                assert_set(OLD)
                refuse_replay(back / "rollback.py")
                with self.assertRaisesRegex(open_choices.CaddyChanged, "finished or superseded"):
                    open_choices.main(*command.split()[3:])
                return
            if fault == "damaged-preflight":
                save = open_choices.save_caddy
                def damage(folder, old, new):
                    save(folder, old, new)
                    (folder / "caddy-after").write_bytes(b"damaged")
                with patch.object(open_choices, "save_caddy", damage), self.assertRaisesRegex(RuntimeError, "damaged"):
                    exec(script, {})
                self.assertNotIn("stop " + join.name, operations["activate"])
                assert_set(OLD)
                return
            if fault in ("torn-forward", "torn-return", "before-truncate", "foreign-return", "damaged-return"):
                exec(script, {})
                assert_set(NEW)
                stack.enter_context(patch.object(tempfile, "mkstemp", side_effect=OSError(28, "full")))
                if fault in ("torn-forward", "torn-return", "before-truncate"):
                    source = activated
                    if fault == "torn-forward":
                        # Recreate the pending forward write from the actual attempt's synced images.
                        (back / "caddy-hashes.json").replace(back / "caddy-write.json")
                        cut = len(original) * 3 // 4
                        source = activated[:cut] + original[cut:]
                        caddy.write_bytes(source)
                    n = len(original) if fault == "before-truncate" else len(original) // 2
                    # Simulate process death before truncate, including loss of the compensating write.
                    real_open = Path.open
                    def interrupt(path, mode="r", *args, **kwargs):
                        file = real_open(path, mode, *args, **kwargs)
                        if path != caddy or mode != "r+b":
                            return file
                        writer = Mock(wraps=file)
                        def crash(data):
                            if data == original:
                                file.write(data[:n])
                            raise KeyboardInterrupt
                        writer.write.side_effect = crash
                        return contextlib.closing(writer)
                    with patch.object(Path, "open", interrupt), self.assertRaises(KeyboardInterrupt):
                        rollback()
                    torn = original[:n] + source[n:]
                    self.assertEqual(caddy.read_bytes(), torn)
                    caddy.write_bytes(torn[:-1] + b"!")
                    with self.assertRaisesRegex(SystemExit, "Resume with") as error:
                        rollback()
                    report = output.getvalue() + str(error.exception)
                    self.assertIn("shared file differs", report)
                    for file in (caddy, back / "caddy-before", back / "caddy-after"):
                        self.assertIn(str(file), report)
                    for step in ("Compare", "by hand", "keep newer edits", "validate", "confirm-checked-file"):
                        self.assertIn(step, report)
                    self.assertIn(f"{release}/open_choices.py confirm-checked-file {back}", report)
                    self.assertNotIn(host + " {", report)
                    self.assertTrue(report.endswith(release_ops.switch_command(back / "rollback.py")))
                    self.assertEqual(caddy.read_bytes(), torn[:-1] + b"!")
                    self.assertNotIn("Caddy reload", operations["recover"])
                    caddy.write_bytes(torn)
                else:
                    target = caddy if fault == "foreign-return" else back / "caddy-before"
                    intact = target.read_bytes()
                    damaged = intact.replace(host.encode(), b"foreign.example")
                    target.write_bytes(damaged)
                    with self.assertRaisesRegex(SystemExit, "Resume with"):
                        rollback()
                    reason = ("join address changed outside activation" if fault == "foreign-return"
                              else f"damaged Caddy write backup {target}")
                    self.assertIn(reason, output.getvalue())
                    self.assertNotIn("foreign.example", output.getvalue())
                    self.assertEqual(target.read_bytes(), damaged)
                    self.assertNotIn("Caddy reload", operations["recover"])
                    target.write_bytes(intact)
                assert_set(OLD, public=False)
                healthy = pids.copy()
                rollback()
                self.assertEqual(pids, healthy)
                assert_set(OLD)
                refuse_replay(back / "rollback.py")
                return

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
            if glitch is not None:
                if fail:
                    with self.assertRaises(SystemExit):
                        exec(script, {})
                else:
                    exec(script, {})
                    running.pop(proxy)
                    if glitch == "wrong-owner":
                        with self.assertRaisesRegex(SystemExit, "rollback incomplete"):
                            rollback()
                        self.assertEqual(operations["recover"], ["show pureline-switch.service"])
                        return
                    rollback()
                assert_set(OLD)
                steps = operations["recover"]
                self.assertEqual(steps.count("restart " + proxy), 2 if glitch in ("overlap", "enrolling") else 1)
                if glitch == "overlap":
                    before_join = steps[:steps.index("show " + join.name)]
                    last_start = before_join.index("restart " + proxy, before_join.index("restart " + engine))
                    for unit in (proxy, engine, gate.name):
                        self.assertIn("running " + unit, before_join[last_start:])
                if glitch == "edge":
                    self.assertEqual(elapsed, 182 + 1)  # One final pass after the restart.
                    self.assertEqual(queued, [])
                return queries
            if fail in ("late-stop", "late-proxy", "slow", "both-slow"):
                with self.assertRaises(SystemExit):
                    exec(script, {})
                if fail == "late-proxy":
                    self.assertEqual(elapsed, 84 + 1)
                if fail in ("slow", "both-slow"):
                    self.assertEqual(operations["activate"].count("restart " + engine), 1)
                    if fail == "slow":
                        self.assertEqual(elapsed, 230 + 1)
                        self.assertEqual(operations["recover"].count("restart " + engine), 1)
                    else:
                        self.assertEqual(elapsed, release_ops.FORWARD + release_ops.RETURN)
                        self.assertGreater(operations["recover"].count("restart " + engine), 1)
                        self.assertNotIn(engine, running)
                        self.assertEqual(active.read_text(), str(back))
                        self.assertIn(OLD, running[proxy])
                        return
                self.assertEqual(queued, [])
                assert_set(OLD)
                return
            if fault in ("copies", "pending", "missing-join"):
                exec(script, {})
                running.pop(proxy)
                plan = json.loads((back / "complete.json").read_text())
                self.assertTrue((back / "recovery-ready").exists())
                if fault == "copies":
                    # Only installed relay, staged gate and saved join still match.
                    relay.write_text(previous_relay)
                    Path(plan["files"][engine][1]).unlink()
                    (back / "previous-relay.conf").unlink()
                    (back / "previous-gate.service").unlink()
                    Path(plan["files"][join.name][1]).write_bytes(b"damaged")
                    with patch.object(release_ops, "install_atomic", side_effect=OSError(28, "full")), \
                            contextlib.redirect_stderr(io.StringIO()) as log:
                        rollback()
                    self.assertIn("cannot write recovery.json", log.getvalue())
                    self.assertTrue((back / "recovering").exists())
                    assert_set(OLD)
                    return
                if fault == "missing-join":
                    (older / "service.py").unlink()
                with self.assertRaisesRegex(SystemExit, "Resume with"):
                    rollback()
                for unit in (proxy, engine, gate.name):
                    self.assertIn(OLD, running[unit])
                steps = operations["recover"]
                if fault == "pending":
                    self.assertLess(steps.index("restart " + gate.name), steps.index("show " + catalog.name))
                    self.assertIn("87", (back / "recovery.json").read_text())
                else:
                    self.assertNotIn(join.name, running)
                return
            if fault in ("lost", "empty", "stale"):
                exec(script, {})
                caddy.write_bytes(caddy.read_bytes().replace(host.encode(), b"foreign.example"))
                with self.assertRaisesRegex(SystemExit, "Resume with"):
                    rollback()
                log = back / "recovery.json"
                if fault == "lost":
                    log.unlink()
                if fault == "empty":
                    log.write_text("{")
                # Lose the timer and an installed file after the progress record reached disk.
                running.pop(timer.name)
                enabled_units.discard(timer.name)
                join.write_text(before.replace(OLD, NEW))
                loaded[join.name] = running[join.name] = join.read_text()
                caddy.write_bytes(original)
                rollback()
                assert_set(OLD)
                self.assertIn(timer.name, running)
                self.assertIn(timer.name, enabled_units)
                return
            if address_fault or manual_mode:
                if fail:
                    with self.assertRaises(SystemExit):
                        exec(script, {})
                    receipt = json.loads((back / "activation-receipt.json").read_text())
                    self.assertEqual(receipt["state"], "rollback_incomplete")
                    self.assertEqual(receipt["resume"], release_ops.switch_command(back / "rollback.py"))
                else:
                    exec(script, {})
                    assert_set(NEW)
                    join.write_text(base.replace(OLD, NEW) + ("" if accounts else account_args) + "\n")
                    loaded[join.name] = running[join.name] = join.read_text()
                    self.assertEqual(manual() if accounts else manual("accounts"), (0, b""))
                    self.assertEqual(open_choices.marked(caddy.read_bytes()), opposite.encode())
                    self.assertEqual((release_ops.caddy_folder(back) / "caddy-after").read_bytes(), caddy.read_bytes())
                    if address_fault:
                        held = disturb_address()
                        with self.assertRaisesRegex(SystemExit, "Resume with"):
                            rollback()
                if address_fault:
                    assert_set(OLD, public=False)
                    progress = json.loads((back / "recovery.json").read_text())
                    self.assertEqual([k for k, v in progress.items() if v != "ok"], ["restore public"])
                    self.assertEqual(progress["local routes"], "ok")
                    self.assertNotIn("public routes", progress)
                    self.assertEqual(active.read_text(), str(back))
                    if held:
                        held.close()
                    if address_fault == "foreign":
                        self.assertIn(b"foreign_edit", caddy.read_bytes())
                        caddy.write_bytes(caddy.read_bytes().replace(b"foreign_edit", host.encode()))
                    if address_fault == "saved":
                        (back / "rollback-join.caddy").write_text(old_block)
                    self.assertEqual(open_choices.marked(caddy.read_bytes()), opposite.encode())
                    healthy, checkpoint = pids.copy(), len(calls)
                rollback()
                assert_set(OLD)
                if address_fault:
                    self.assertEqual(pids, healthy)
                    self.assertEqual(calls[checkpoint:], [("probe", "local", False), "restore-public", ("probe", "public", False)])
                return
            if fail:
                with self.assertRaises(SystemExit) as error:
                    exec(script, {})
                self.assertEqual(error.exception.code, 1)
                if fault == "stopped":
                    self.assertEqual(active.read_text(), str(prior))
                    fault = None
                if fault:
                    receipt = json.loads((back / "activation-receipt.json").read_text())
                    self.assertEqual(receipt["state"], "rollback_incomplete")
                    self.assertIn(str(back / "rollback.py"), receipt["resume"])
                    if fault in (engine, gate.name):
                        self.assertEqual(elapsed, release_ops.FORWARD + release_ops.RETURN)
                        self.assertNotIn("restore-public", operations["recover"])
                        self.assertGreater(operations["recover"].count("restart " + fault), 1)
                    self.assertEqual(join.name in running, fault not in ("manifest", "join-file"))
                    for unit in (proxy, engine, gate.name, join.name):
                        if unit in running:
                            expected = NEW if unit == join.name and fault in ("stop " + unit, engine, gate.name) else OLD
                            self.assertIn(expected, running[unit])
                    if fault == "relay-exited":
                        del running[engine]
                    healthy = {u: pids[u] for u in (proxy, engine, gate.name, join.name) if OLD in running.get(u, "")}
                    before_retry = len(calls)
                    partial = fault
                    fault = None
                    rollback(Path(receipt["resume"].split()[-1]))
                    if partial == "public":
                        self.assertIn("restore-public", calls[before_retry:])
                    self.assertEqual(healthy, {u: pids[u] for u in healthy})
            else:
                exec(script, {})
                assert_set(NEW)
                marker = back / "complete.json"
                complete = marker.read_bytes()
                marker.unlink()
                count = len(calls)
                with self.assertRaisesRegex(SystemExit, "incomplete backup"):
                    rollback()
                self.assertEqual(len(calls), count)
                marker.write_bytes(complete)
                if preserve:
                    refuse_replay(prior / "rollback.py")
                    staged = Path(json.loads(complete)["files"][engine][1])
                    staged.write_bytes(b"damaged")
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
                self.assertEqual((back / "rollback-join.caddy").read_text(), old_block)
                self.assertIn(("check", "public"), calls)
                self.assertIn(("check", "service"), calls)
                self.assertIn(("probe", "local", True), calls)
                self.assertIn(("probe", "public", True), calls)
                self.assertIn(NEW + "/build_cloudflare_catalog.py", catalog.read_text())
                self.assertIn("OnCalendar=daily", timer.read_text())
                rollback()
                if preserve:
                    assert_set(OLD)
                    first_back = back
                    with (active.parent / ".lock").open("a") as lock:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        with self.assertRaises(BlockingIOError):
                            exec(script, {})
                    exec(script, {})
                    self.assertNotEqual(first_back, back)
                    refuse_replay(first_back / "rollback.py")
                    self.assertTrue((first_back / "complete.json").exists())
                    assert_set(NEW)
                    rollback()
            refuse_replay(back / "rollback.py")
            receipt = json.loads((back / "activation-receipt.json").read_text())
            self.assertEqual(receipt["state"], "rollback_incomplete" if "resume" in receipt else "rolled_back" if fail else "activated")
            self.assertEqual(receipt["previous_join_release"], previous)
            plan = json.loads((back / "complete.json").read_text())
            self.assertEqual(plan["old"], str(older))
            self.assertEqual(plan["service"], hashlib.sha256(live("server/pureline-devices/service.py").encode()).hexdigest())
            self.assertEqual((back / "original-join.service").read_text(), before)
            assert_set(OLD)
            if preserve:
                self.assertEqual(checked, [NEW, OLD] if fail else [NEW, OLD, NEW, OLD])
            self.assertEqual((main.read_text(), relay.read_text()), (previous_main, previous_relay))
            self.assertEqual((running[proxy], running[engine], running[join.name]), (main.read_text(), previous_relay, join.read_text()))
            self.assertEqual(enabled_units, initial_enabled)
            self.assertEqual(gate.exists(), gate_state != "absent")
            self.assertEqual(running.get(gate.name), previous_gate if gate_state == "active" else None)
            self.assertEqual(loaded, {name: path.read_text() for name, path in units.items() if path.exists()})
            self.assertEqual(running.get(timer.name), timer.read_text() if prior_catalog else None)
            for unit in (catalog, timer):
                if prior_catalog:
                    self.assertEqual(unit.read_text(), live("server/pureline-smart-compat/" + unit.name).replace("@RELEASE@", OLD))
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
            if preserve and fail == "timer":
                # Retry the upgrade after automatic recovery, this time with a working timer.
                fail = None
                exec(script, {})
                assert_set(NEW)
                rollback()
                assert_set(OLD)
                self.assertEqual(checked, [NEW, OLD, NEW, OLD])

    def test_proxy_exits_during_relay_restart_or_enrollment(self):
        for fail in (None, "late-proxy"):
            for glitch in ("overlap", "enrolling", "loading"):
                with self.subTest(automatic=bool(fail), glitch=glitch):
                    self.exercise(fail, glitch=glitch)

    def test_one_status_timeout_at_each_return_query(self):
        for fail in (None, "late-proxy"):
            queries = self.exercise(fail, glitch=0)
            for index, query in enumerate(queries, 1):
                with self.subTest(automatic=bool(fail), index=index, query=query):
                    self.exercise(fail, glitch=index)

    def test_job_outliving_second_180_and_confirmed_wrong_owner(self):
        self.exercise("late-proxy", glitch="edge")
        self.exercise(glitch="wrong-owner")

    def test_late_jobs_and_slow_starts_share_the_clock(self):
        for failure in ("late-stop", "late-proxy", "slow", "both-slow"):
            with self.subTest(failure=failure):
                self.exercise(failure)

    def test_dead_proxy_has_priority_even_on_a_full_disk(self):
        for fault in ("pending", "copies", "missing-join"):
            with self.subTest(fault=fault):
                self.exercise(fault=fault)

    def test_mode_must_match_through_success_record(self):
        for accounts in (True, False):
            for phase in ("activation", "automatic", "manual"):
                for kind in ("switch", "answer", "locked"):
                    with self.subTest(accounts=accounts, phase=phase, kind=kind):
                        self.exercise("timer" if phase == "automatic" else None, accounts=accounts,
                                      race=(kind, phase != "activation"))

    def test_failed_sync_after_pointer_move_only_needs_sync(self):
        for fail in (None, "timer"):
            with self.subTest(automatic=bool(fail)):
                self.exercise(fail, fault="pointer-sync")

    def test_return_instructions_for_missing_image_and_truncated_intent(self):
        for fault in ("missing-image", "bad-intent", "lost-selector", "empty-selector", "absent-pair",
                      "helper-exit", "helper-timeout"):
            with self.subTest(fault=fault):
                self.exercise(fault=fault, changed=True)

    def test_changed_block_on_a_full_disk(self):
        for fault in ("copies", "damaged-preflight", "torn-forward", "torn-return", "before-truncate",
                      "foreign-return", "damaged-return"):
            with self.subTest(fault=fault):
                self.exercise(fault=fault, changed=True)

    def test_disk_fills_at_each_step_with_different_blocks(self):
        table = self.exercise(matrix=(None, None), changed=True, full=True)
        for phase, steps in table.items():
            for index, name in enumerate(steps, 1):
                with self.subTest(phase=phase, index=index, operation=name):
                    self.exercise(matrix=(phase, index), changed=True, full=True)

    def test_recheck_installed_files_and_timer_even_if_progress_is_lost(self):
        for fault in ("lost", "empty", "stale"):
            with self.subTest(fault=fault):
                self.exercise(fault=fault)

    def test_address_failure_only_retries_the_address(self):
        for cause in ("foreign", "locked", "saved"):
            with self.subTest(cause=cause, recovery="automatic"):
                self.exercise("timer", address_fault=cause)
            with self.subTest(cause=cause, recovery="manual"):
                self.exercise(address_fault=cause)

    def test_return_restores_mode_after_manual_account_switch(self):
        for enabled in (True, False):
            with self.subTest(accounts=enabled):
                self.exercise(accounts=enabled, manual_mode=True)

    def test_preflight_rejects_disagreement_before_stops(self):
        for failure in ("cold", "openings", "refused", "account-block", "registry", "wg", "listen", "pending", "loaded", "process", "override",
                        "job", "missing", "old-app", "new-app", "old-map", "new-map", "verify-new", "verify-old", "public-before", "docker",
                        "small-disk"):
            with self.subTest(failure=failure):
                self.exercise(failure)

    def test_invalid_join_inputs_stop_before_services(self):
        for fail in ("bad-new", "bad-old", "bad-block", "unknown", "unreadable", "wrong-release"):
            with self.subTest(fail=fail):
                self.exercise(fail)

    def test_unsafe_draft_cannot_be_the_base_or_return_release(self):
        self.assertEqual((LIVE_COMMIT, OLD), ("cbc7861", "20261227-v24-muse"))
        for fail in ("draft-proxy", "draft-join"):
            with self.subTest(fail=fail):
                self.exercise(fail)

    @unittest.skipUnless(shutil.which("caddy"), "put Caddy on PATH for the loopback ticket check")
    def test_staged_ticket_cancellation_through_caddy(self):
        # Reuse the staging sandbox so the block, handler and approval page come from one sealed tree.
        with patch.object(sys, "path", [str(SMART), *sys.path]):
            from test_stage_candidate import Staging
        staging = Staging()
        self.addCleanup(staging.doCleanups)
        staging.setUp()
        folder = staging.stage()
        with self.release_imports(folder):
            from account_http import APP, Website
            from accounts import Accounts, ONCE_SECONDS
            from registry import Registry
            from service import JoinServer, handler_for

            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            origin = f"http://127.0.0.1:{port}"
            root = staging.root
            store = Accounts(root / "accounts.db", Registry(root / "devices.db"), "open")
            website = Website(store, origin, None)
            reached, bodies = [], []

            class Handler(handler_for(None, website)):
                def body(self, **kwargs):
                    data = super().body(**kwargs)
                    bodies.append(data)
                    return data

                def parse_request(self):
                    if super().parse_request():
                        reached.append((self.command, self.path))
                        return True
                    return False

            with serving(JoinServer(("127.0.0.1", 0), Handler)) as upstream:
                unit = f"ExecStart=/usr/bin/python3 -B {folder}/service.py --accounts-db db --public {origin} --client-id id"
                block = open_choices.block_for(unit).decode()
                with caddy_on_loopback(root, block, port, upstream):
                    for path, file in (("/app", "app.html"), ("/app.js", "app.js")):
                        self.assertEqual(local_request(port, "GET", path), (200, (folder / "site" / file).read_bytes()))
                    ticket = "/v1/account/ticket"
                    for method in ("POST", "DELETE"):
                        cookie, _ = app_handoff(store, ("test", "parent"), ONCE_SECONDS)
                        headers = {"Cookie": APP + "=" + cookie, "Origin": origin, "Content-Type": "application/json"}
                        status, info = local_request(port, "GET", ticket, headers)
                        self.assertEqual(status, 200)
                        body = json.dumps({"handoff": info["handoff"]}).encode()
                        reached.clear()
                        for verb, path in (("PUT", ticket), ("PATCH", ticket), ("HEAD", ticket), ("OPTIONS", ticket),
                                           ("DELETE", ticket.upper()), ("DELETE", ticket + "/1"),
                                           ("DELETE", ticket + "/"), ("DELETE", ticket + "?x"),
                                           ("DELETE", "/v1/account/token"), ("DELETE", "/app"),
                                           ("DELETE", "/v1/account/people/1"), ("DELETE", "/ticket")):
                            self.assertEqual(local_request(port, verb, path, headers, body)[0], 404, (verb, path))
                        self.assertEqual(reached, [])
                        status, result = local_request(port, method, ticket, headers, body)
                        self.assertEqual(reached, [(method, ticket)])
                        self.assertEqual(status, 200)
                        self.assertEqual(bodies.pop(), {"handoff": info["handoff"]})
                        if method == "DELETE":
                            self.assertEqual(result, {"signed_out": True})
                        else:
                            self.assertIn("ticket", result)
                        self.assertEqual(local_request(port, "GET", ticket, headers)[0], 401)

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

    def test_failed_stops_do_not_block_the_previous_filter(self):
        for catalog in (True, False):
            for fault in ("stop pureline-catalog.service", "stop pureline-devices-join.service", "stopped"):
                with self.subTest(catalog=catalog, fault=fault):
                    self.exercise("timer", fault=fault, prior_catalog=catalog)

    def test_recovery_is_independent_and_resumable(self):
        for fault in ("pureline-modal-relay.service", "pureline-video-gate.service", "manifest",
                      "join-file", "caddy", "public", "local", "relay-exited", "health", "gate-health", "timer-state"):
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

    def test_switch_and_return_preserve_household_and_video_pair(self):
        for enabled in (True, False):
            for fail in (None, "timer"):
                with self.subTest(accounts=enabled, automatic=bool(fail)):
                    self.exercise(fail, accounts=enabled, preserve=True)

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
