"""Build the immutable release next to the live one. Does not touch running services."""
import grp
import hashlib
import json
import os
import pwd
import shutil
import subprocess
import sys
from pathlib import Path

from release_ops import release_lock, require
from release_names import NAME, PREVIOUS, work_name

B = Path("/srv/pureline-poc")
PREV = B / "releases" / PREVIOUS
REL = B / "releases" / NAME
WORK = B / "modal-client" / work_name(NAME)
SMART = ["tls-compatibility.json", "cloudflare-do-not-inspect.json", "unfiltered-apps.json", "tls_compatibility.py", "network_policy.py",
         "company-families.json", "build_cloudflare_catalog.py", "pureline-catalog.service", "pureline-catalog.timer",
         "recover_release.py", "release_ops.py", "refused_addresses.py", "refusal_store.py", "opening_store.py",
         "production.toml", "transport_diagnostics_v3.py", "modal_addon.py", "pureline_health.py",
         "downstream/pureline_addon_candidate.py", "downstream/pureline_addon_v2.py",
         "downstream/http_input.py", "downstream/modal_pipe_worker.py"]
SIGLIP_STAGE = ["downstream/svg_worker.py"]
RELAY = ["modal_relay.py", "relay_recovery.py"]
SPEED = ["downstream/scroll_admission.py", "downstream/relay_pool.py", "downstream/process_pool.py"]
MEMORY = ["downstream/verdict_store.py"]
DEVICES = ["device_addon.py", "registry.py", "tunnel.py", "service.py", "manage.py", "check_live.py", "check_app_release.py", "open_choices.py"]
ACCOUNTS = ["accounts.py", "account_http.py", "provider.py"]
ACCOUNT_BLOCK = "Caddyfile.accounts.block"
SITE = ["index.html", "connect.html", "join.html", "app.html", "app.js", "account.js", "connect.js", "join.js", "account.css", "qr.js"]
VIDEO = ["video_addon.py", "video_guard.js", "image_guard.js"]
APPS = ["media_route.py", "gateway.py", "cleaner.py", "ts_cleaner.py", "mp4_index.py", "h264_blank.py", "h265_blank.py",
        "still_blank.py", "dash.py", "policy.py", "ump.py", "webm.py"]
# Video decoding stays out of the proxy's own environment.
GATE_ENV = B / "video-gate/venv-2"
GATE_PINS = ["av==19.1.0", "numpy==2.3.5", "aiohttp==3.14.5", "pillow==13.0.0"]


def copy_source(source, target):
    if source.name in ("production.toml", "pureline-catalog.service", "smart_compat_test_suite.py"):
        data = source.read_bytes().replace(b"@RELEASE@", NAME.encode()).replace(b"@WORK@", WORK.name.encode())
        target.write_bytes(data)
    else:
        shutil.copyfile(source, target)


def device_files(devices):
    service = (devices / "service.py").read_text()
    if not ("account_http" in service or "--accounts-db" in service or any((devices / f).exists() for f in ACCOUNTS)):
        return DEVICES
    files = DEVICES + ACCOUNTS + ["site/" + name for name in SITE]
    for name in files:
        if not (devices / name).is_file():
            raise FileNotFoundError(devices / name)
    return files


def ignore_previous(folder, names):
    skip = {"__pycache__", "runtime-manifest.json"}
    if Path(folder) == PREV:
        skip.update(["site", ACCOUNT_BLOCK, *ACCOUNTS])
    return skip.intersection(names)


require(os.geteuid() == 0, "run staging as root")
src = Path(sys.argv[1]).resolve()
with release_lock(B):
    live = Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf").read_text()
    active = B / "rollback/active"
    require(NAME not in live and (not active.exists() or Path(active.read_text()).parent.name != NAME),
            "refusing to modify the live release")
    devices = device_files(src / "pureline-devices")
    join = src.parent / "deploy/pureline-devices-join"
    blocks = ["Caddyfile.block"]
    if "accounts.py" in devices:
        blocks.append(ACCOUNT_BLOCK)
    for name in blocks:
        if not (join / name).is_file():
            raise FileNotFoundError(join / name)
    pinned = {}
    if ACCOUNT_BLOCK in blocks:
        # The archive has no .git directory. Check the reviewed list before replacing a staged tree.
        for line in (src / "pureline-devices/site.sha256").read_text().splitlines():
            digest, name = line.split()
            pinned[name] = digest
        require(set(pinned) == set(blocks) | {"site/" + name for name in SITE}, "incomplete website hashes")
        for name, digest in pinned.items():
            path = (join if name in blocks else src / "pureline-devices") / name
            data = path.read_bytes()
            require(data and hashlib.sha256(data).hexdigest() == digest, f"empty or changed website file: {name}")
    if REL.exists():
        shutil.rmtree(REL)  # An earlier staging attempt; checked above that it is not live.
    shutil.copytree(PREV, REL, ignore=ignore_previous)
    if "accounts.py" in devices:
        (REL / "site").mkdir()
    for folder, names in (("pureline-smart-compat", SMART), ("pureline-siglip2", SIGLIP_STAGE), ("pureline-relay-recovery", RELAY), ("pureline-image-speed", SPEED), ("pureline-video", VIDEO),
                          ("pureline-video-apps", APPS), ("pureline-verdict-cache", MEMORY), ("pureline-devices", devices)):
        for name in names:
            copy_source(src / folder / name, REL / name)
    for name in ("wireguard_lifecycle.py", "pureline_quic_fallback.py"):
        shutil.copyfile(src.parent / "deploy/pureline-wireguard-20261128" / name, REL / name)
    for name in blocks:
        shutil.copyfile(join / name, REL / name)
    for p in [REL, *REL.rglob("*")]:
        os.chown(p, 0, 0)
        os.chmod(p, 0o755 if p.is_dir() else 0o644)

    uid, gid = pwd.getpwnam("chatgpt-agent").pw_uid, grp.getgrnam("chatgpt-agent").gr_gid
    for d in (B / "cache" / NAME, B / "diagnostics" / NAME, WORK):
        d.mkdir(parents=True, exist_ok=True)
        os.chown(d, uid, gid)
        os.chmod(d, 0o750)
    for name in ("smart_compat_test_suite.py", "test_crl_renewal.py", "test_tls_catalog.py"):
        copy_source(src / "pureline-smart-compat" / name, WORK / name)
        os.chmod(WORK / name, 0o644)

    if not (GATE_ENV / "ready").exists():
        require(not GATE_ENV.exists(), "existing video environment has no ready marker")
        GATE_ENV.parent.mkdir(mode=0o755, exist_ok=True)
        subprocess.check_call(["python3", "-m", "venv", str(GATE_ENV)])
        subprocess.check_call([str(GATE_ENV / "bin/pip"), "install", "-q", "--no-cache-dir", "--only-binary=:all:", *GATE_PINS])
        (GATE_ENV / "ready").touch()

    py = os.environ.get("PURELINE_VENV", "/srv/pureline-poc/.venv-20261226b") + "/bin/python"
    for p in REL.rglob("*.py"):
        compile(p.read_text(), str(p), "exec")
    print("POLICY_VALID:", subprocess.check_output([py, "-B", str(REL / "tls_compatibility.py")], text=True).strip())

    files = {p.relative_to(REL).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(REL.rglob("*")) if p.is_file()}
    require(pinned.items() <= files.items(), "website changed during staging")
    identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    prev = json.loads((PREV / "runtime-manifest.json").read_text())
    policy = json.loads((REL / "tls-compatibility.json").read_text())
    manifest = {"schema": 1, "identity": identity, "files": files,
                **{k: prev[k] for k in ("backend", "filter_base", "gpu_compute_region", "routing_region")},
                "gpu_app": "pureline-siglip2-private-t4-svg-20261227",
                "tls_compatibility": {k: policy[k] for k in ("schema", "revision", "source")}}
    (REL / "runtime-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    os.chmod(REL / "runtime-manifest.json", 0o644)
    env = dict(os.environ, PURELINE_RUNTIME_MANIFEST_ID=identity, PYTHONDONTWRITEBYTECODE="1")
    print("VERIFY_RELEASE:", subprocess.check_output([py, "-B", str(REL / "verify_release.py")], env=env, text=True).strip())
    print("MANIFEST_IDENTITY:", identity)
