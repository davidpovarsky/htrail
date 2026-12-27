"""Exercise staging in an isolated release tree without root or package installation."""
import contextlib
import grp
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import release_names

SERVER = Path(__file__).resolve().parents[1]
MODULES = ("accounts.py", "account_http.py", "provider.py")
ASSETS = ("index.html", "join.html", "connect.html", "account.css", "account.js", "join.js", "connect.js", "qr.js")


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

    def test_accounts_need_all_sources_and_ship_only_the_public_files(self):
        (self.devices / "service.py").write_text("from account_http import configured")
        site = self.devices / "site"
        if site.exists():
            shutil.rmtree(site)
        for name in MODULES:
            (self.devices / name).write_bytes(b"# new")
        with self.assertRaises(FileNotFoundError):
            self.stage()
        site.mkdir()
        (site / "stand-in.js").touch()
        files = [self.devices / name for name in MODULES] + [site / name for name in ASSETS]
        for name in ASSETS:
            (site / name).write_bytes(b"# new")
        for path in files:
            with self.subTest(missing=path.name):
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    self.stage()
                path.write_bytes(b"# new")
        block = self.join / "Caddyfile.accounts.block"
        block.unlink(missing_ok=True)
        with self.assertRaisesRegex(FileNotFoundError, block.name):
            self.stage()
        block.write_bytes(subprocess.check_output(["git", "show", "6871f1d:deploy/pureline-devices-join/" + block.name], cwd=SERVER))
        release = self.stage()
        for name in ("Caddyfile.block", block.name):
            self.assertEqual((release / name).read_bytes(), (self.join / name).read_bytes())
        self.assertEqual({p.name for p in (release / "site").iterdir()}, set(ASSETS))
        manifest = json.loads((release / "runtime-manifest.json").read_text())
        for path in files:
            name = str(path.relative_to(self.devices))
            self.assertEqual((release / name).read_bytes(), path.read_bytes())
            self.assertEqual(manifest["files"][name], hashlib.sha256(path.read_bytes()).hexdigest())
