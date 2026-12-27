"""Exercise staging in an isolated release tree without root or package installation."""
import base64
import contextlib
import grp
import fcntl
import hashlib
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import release_names
import release_ops
import switch_environment

SERVER = Path(__file__).resolve().parents[1]
MODULES = ("accounts.py", "account_http.py", "provider.py")
ASSETS = ("app.html", "app.js", "index.html", "join.html", "connect.html", "account.css", "account.js", "join.js", "connect.js", "qr.js")


class Staging(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "server"
        shutil.copytree(SERVER, self.src, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        self.devices = self.src / "pureline-devices"
        self.join = self.root / "deploy/pureline-devices-join"
        shutil.copytree(SERVER.parent / "deploy" / self.join.name, self.join)
        wireguard = "pureline-wireguard-20261128"
        (self.join.parent / wireguard).symlink_to(SERVER.parent / "deploy" / wireguard)
        self.old = self.root / "releases" / release_names.PREVIOUS
        (self.old / "downstream").mkdir(parents=True)
        (self.old / "Caddyfile.accounts.block").write_bytes(b"stale")
        (self.old / "site").mkdir()
        (self.old / "site/old.js").write_text("stale")
        (self.old / "site/account.js").write_text("stale")
        (self.old / "runtime-manifest.json").write_text(json.dumps(dict.fromkeys(
            ("backend", "filter_base", "gpu_compute_region", "routing_region"), "fixture")))
        gate = self.root / "video-gate/venv-2"
        gate.mkdir(parents=True)
        (gate / "ready").touch()
        (self.root / "90-verified-candidate.conf").write_text(str(self.old))

    def stage(self):
        script = (self.src / "pureline-smart-compat/stage_candidate.py").read_text()
        script = script.replace("/srv/pureline-poc", str(self.root)).replace(
            "/etc/systemd/system/pureline-poc.service.d", str(self.root))
        with patch.object(sys, "argv", ["stage_candidate.py", str(self.src)]), \
                patch.object(os, "geteuid", return_value=0), patch.object(os, "chown"), \
                patch.object(pwd, "getpwnam"), patch.object(grp, "getgrnam"), \
                patch.object(subprocess, "check_output", return_value="fixture"), contextlib.redirect_stdout(io.StringIO()):
            exec(script, {})
        return self.root / "releases" / release_names.NAME

    def test_lock_and_unfinished_attempt_protect_stage_and_environment(self):
        rollback = self.root / "rollback"
        attempt = rollback / release_names.PREVIOUS / "attempt-1"
        attempt.mkdir(parents=True)
        staged = self.root / "releases" / release_names.NAME
        staged.mkdir()
        marker = staged / "in-use"
        marker.touch()
        with patch.object(switch_environment, "B", self.root), patch.object(switch_environment, "switch") as switch:
            def blocked(reason):
                with self.assertRaises(reason):
                    self.stage()
                self.assertTrue(marker.exists())
                with self.assertRaises(reason):
                    switch_environment.main("old", "new", "work")
                switch.assert_not_called()
            with (rollback / ".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                blocked(BlockingIOError)
            (rollback / "active").write_text(str(attempt))
            (attempt / "complete.json").write_text("{}")
            receipt = attempt / "activation-receipt.json"
            receipt.write_text('{"state":"opening-choices"}')
            blocked(RuntimeError)
            receipt.write_text('{"state":"activated"}')
            (attempt / "recovery.json").touch()
            blocked(RuntimeError)

    def test_environment_undo_rechecks_lock_and_generation(self):
        conf = self.root / "config"
        conf.write_text("new")
        script = switch_environment.ROLLBACK.format(base=str(self.root), conf=str(conf), after="new",
                                                    before=b"old", unit="proxy.service")
        with patch.object(release_ops, "control") as control:
            with release_ops.release_lock(self.root), self.assertRaises(BlockingIOError):
                exec(script, {})
            conf.write_text("intervening")
            with self.assertRaisesRegex(RuntimeError, "configuration changed"):
                exec(script, {})
            control.assert_not_called()
            self.assertEqual(conf.read_text(), "intervening")
            conf.write_text("new")
            exec(script, {})
            self.assertEqual(conf.read_text(), "old")
            control.assert_called_with("restart", "proxy.service")

    def test_engine_and_gate_health_must_both_match(self):
        (self.root / "modal-client").mkdir()
        (self.root / "modal-client/relay.token").write_text("fixture")
        with patch("http.client.HTTPConnection") as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{}'
            with self.assertRaisesRegex(RuntimeError, "wrong picture engine"):
                release_ops.engine_ready(self.root, "app", "engine")
            method, route, image = conn.return_value.request.call_args.args
            self.assertEqual((method, route), ("POST", "/filter"))
            self.assertEqual(conn.return_value.request.call_args.kwargs["headers"]["X-Image-Mime"], "image/png")
            engine = json.dumps(dict(ok=True, app="app", engine="engine",
                                     outcome=dict(content_hash=hashlib.sha256(image).hexdigest())))
            reply.read.side_effect = [engine, b'{"ready":false}', engine, b'{"ready":true}']
            with self.assertRaisesRegex(RuntimeError, "video gate"):
                release_ops.engine_ready(self.root, "app", "engine")
            release_ops.engine_ready(self.root, "app", "engine")

    def test_switch_owner_and_job_deadline(self):
        with patch.object(release_ops, "show", return_value={"MainPID": "0"}):
            with self.assertRaisesRegex(RuntimeError, "systemd-run --unit=pureline-switch"):
                release_ops.require_switch_unit("activate_smart_compat.py")
        with patch.object(subprocess, "check_call", side_effect=subprocess.TimeoutExpired("stop", 30)), \
                patch.object(release_ops, "show", side_effect=[{"Job": "7"}, {"Job": ""}]) as show, \
                patch.object(release_ops.time, "sleep") as pause:
            with self.assertRaises(subprocess.TimeoutExpired):
                release_ops.control("stop", "join.service", timeout=30)
            self.assertEqual(show.call_count, 2)
            pause.assert_called_once()
            show.side_effect = None
            show.return_value = {"Job": "7"}
            with self.assertRaises(release_ops.PendingJob):
                release_ops.control("stop", "join.service", timeout=30)

    def test_client_timeout_counts_towards_the_manager_job_deadline(self):
        elapsed = 0
        def advance(seconds):
            nonlocal elapsed
            elapsed += seconds

        def client(args, timeout):
            advance(timeout)
            raise subprocess.TimeoutExpired(args, timeout)

        props = dict(Job="75", TimeoutStartUSec="5min", TimeoutStopUSec="1min 30s")
        with patch.object(release_ops.time, "monotonic", lambda: elapsed), \
                patch.object(release_ops.time, "sleep", advance), patch.object(subprocess, "check_call", client), \
                patch.object(release_ops, "show", return_value=props) as show:
            with self.assertRaises(subprocess.TimeoutExpired):
                release_ops.control("stop", "join.service", timeout=30, forward=True)
            show.assert_not_called()
            with self.assertRaisesRegex(release_ops.PendingJob, "join.service job 75"):
                release_ops.settle("join.service")
            self.assertEqual(elapsed, 90)

    def test_retry_is_short_and_cannot_borrow_return_time(self):
        with patch.object(release_ops.time, "monotonic", return_value=0) as clock, \
                patch.object(release_ops.time, "sleep"), patch.object(subprocess, "check_call") as call:
            call.side_effect = [0, subprocess.CalledProcessError(1, "restart"), 0, 0]
            with release_ops.budget(0, release_ops.FORWARD):
                release_ops.control("restart", "relay.service", forward=True)
                self.assertEqual(call.call_args.kwargs["timeout"], 10)
                clock.return_value = release_ops.FORWARD - 2
                self.assertEqual(release_ops.limit(90), 2)
                clock.return_value += 2
                with self.assertRaises(TimeoutError):
                    release_ops.control("restart", "relay.service")
            with release_ops.budget(0, release_ops.FORWARD + release_ops.RETURN):
                self.assertEqual(release_ops.limit(999), release_ops.RETURN)

    def test_start_limit_reset_and_retry_after_lost_process(self):
        for action in ("start", "restart"):
            with patch.object(subprocess, "check_call", side_effect=[0, subprocess.CalledProcessError(1, action),
                                                                    0, 0]) as call, patch.object(release_ops.time, "sleep") as pause:
                release_ops.control(action, "relay.service")
                self.assertEqual([c.args[0][1] for c in call.call_args_list], ["reset-failed", action] * 2)
                pause.assert_called_once()

    def test_release_paths_and_no_inherited_site_without_accounts(self):
        for name in MODULES:
            (self.devices / name).unlink(missing_ok=True)
        (self.devices / "service.py").write_text("# no website")
        with patch.object(release_names, "NAME", "20261229-next"):
            release = self.stage()
            self.assertFalse((release / "site").exists())
            self.assertFalse((release / "Caddyfile.accounts.block").exists())
            self.assertTrue((self.old / "site/old.js").exists())
            config = (release / "production.toml").read_text()
            self.assertIn(f"/cache/{release.name}/decisions.sqlite3", config)
            self.assertIn(f"/diagnostics/{release.name}", config)
            self.assertIn(f"/{release.name}/build_cloudflare_catalog.py", (release / "pureline-catalog.service").read_text())
            work = self.root / "modal-client" / release_names.work_name(release.name)
            suite = (work / "smart_compat_test_suite.py").read_text()
            self.assertIn(f"releases/{release.name}", suite)
            self.assertIn(f"modal-client/{work.name}", suite)

    def test_staged_service_refuses_connected_supervised_device_leave(self):
        release = self.stage()
        # An earlier test may have imported the source modules under the same names.
        with patch.dict(sys.modules), patch.object(sys, "path", [str(release), *sys.path]):
            for name in ("service", "registry", "account_http", "accounts", "provider", "tunnel", "check_app_release"):
                sys.modules.pop(name, None)
            import service

            self.assertEqual(Path(service.__file__), release / "service.py")
            self.assertEqual(Path(sys.modules["registry"].__file__), release / "registry.py")
            registry = service.Registry(self.root / "devices.sqlite3")
            person = registry.add_person(registry.add_customer(), "Child")
            key = base64.b64encode(os.urandom(32)).decode()
            joined = registry.enroll(registry.make_code(person), key, "Tablet", "ios")
            tunnel = Mock()
            tunnel.handshakes.return_value = {key: 123}
            devices = service.Devices(registry, tunnel, "host:1", "PEM")
            with service.JoinServer(("127.0.0.1", 0), service.handler_for(devices)) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with contextlib.closing(HTTPConnection(*server.server_address, timeout=5)) as conn:
                        conn.request("DELETE", "/v1/device", headers={"Authorization": "Bearer " + joined["token"]})
                        reply = conn.getresponse()
                        self.assertEqual((reply.status, json.load(reply)), (403, {"error": "needs_approval"}))
                finally:
                    server.shutdown()
                    thread.join()
            self.assertEqual(registry.read("SELECT connected FROM devices"), [(1,)])
            self.assertEqual(registry.device_by_token(joined["token"])["leave"], "approval")
            tunnel.sync.assert_not_called()

    def test_accounts_need_all_sources_and_ship_only_the_public_files(self):
        (self.devices / "service.py").write_text("from account_http import configured")
        site = self.devices / "site"
        (site / "stand-in.js").touch()
        files = [self.devices / name for name in MODULES] + [site / name for name in ASSETS]
        for path in files:
            with self.subTest(missing=path.name):
                original = path.read_bytes()
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    self.stage()
                path.write_bytes(original)
        block = self.join / "Caddyfile.accounts.block"
        source = block.read_bytes()
        block.unlink()
        with self.assertRaisesRegex(FileNotFoundError, block.name):
            self.stage()
        block.write_bytes(source)
        for path, data in ((site / "app.html", b"older"), (site / "app.js", b"older"),
                           (site / "account.js", b""), (site / "index.html", b"older"), (block, b"")):
            with self.subTest(changed=path.name):
                original = path.read_bytes()
                path.write_bytes(data)
                with self.assertRaisesRegex(RuntimeError, path.name):
                    self.stage()
                path.write_bytes(original)
        release = self.stage()
        for name in ("Caddyfile.block", block.name):
            self.assertEqual((release / name).read_bytes(), (self.join / name).read_bytes())
        self.assertEqual({p.name for p in (release / "site").iterdir()}, set(ASSETS))
        manifest = json.loads((release / "runtime-manifest.json").read_text())
        for path in files:
            name = str(path.relative_to(self.devices))
            self.assertEqual((release / name).read_bytes(), path.read_bytes())
            self.assertEqual(manifest["files"][name], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_quic_refusal_is_taken_from_source_even_when_previous_release_is_stale(self):
        name = "pureline_quic_fallback.py"
        (self.old / name).write_text("# stale")
        release = self.stage()
        source = (self.join.parent / "pureline-wireguard-20261128" / name).read_bytes()
        self.assertEqual((release / name).read_bytes(), source)
        manifest = json.loads((release / "runtime-manifest.json").read_text())
        self.assertEqual(manifest["files"][name], hashlib.sha256(source).hexdigest())
