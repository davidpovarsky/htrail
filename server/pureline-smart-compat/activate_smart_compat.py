"""Atomic activation for 20261227-v21-refused with automatic rollback on failure."""
import datetime
import hashlib
import json
import os
import pathlib
import pwd
import re
import subprocess
import sys
import tempfile

B = pathlib.Path("/srv/pureline-poc")
REL = B / "releases/20261227-v21-refused"
PREV = B / "releases/20261227-v20-gateway"
STATE = B / "tls-state"
S = B / "modal-client/v21-refused-20261227"
BACK = B / "rollback/20261227-v21-refused"
M = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
R = pathlib.Path("/etc/systemd/system/pureline-modal-relay.service.d/90-v6-modal.conf")

assert os.geteuid() == 0
manifest = json.loads((REL / "runtime-manifest.json").read_text())["identity"]
staging = json.loads((S / "staging-receipt.json").read_text())
assert staging["passed"] and staging["integration"]["manifest"] == manifest

# A second run would overwrite the saved configuration with the new one.
assert "20261227-v21-refused" not in M.read_text(), "already active"
assert f"releases/{PREV.name}/" in M.read_text(), f"this release only follows {PREV.name}"
if not re.search(r"(?m)^ExecStart=\S+ -B " + re.escape(str(PREV / "modal_relay.py")) + r"$", R.read_text()):
    raise RuntimeError("rollback requires the previous release's own relay")
assert (S / "images-receipt.json").exists(), "run check_images.py on this release first"
assert json.loads((S / "images-receipt.json").read_text()) == {"passed": True, "manifest": manifest}
BACK.mkdir(parents=True, exist_ok=True)
os.chmod(BACK, 0o700)

def prepare_state():
    # A release switch must never replace or recursively chown an existing state tree.
    user = pwd.getpwnam("chatgpt-agent")
    try:
        STATE.mkdir(mode=0o700)
    except FileExistsError:
        created = False
    else:
        created = True
    fd = os.open(STATE, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if created:
            os.fchown(fd, user.pw_uid, user.pw_gid)
        if os.fstat(fd).st_uid != user.pw_uid:
            raise RuntimeError("unexpected TLS state owner")
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def install_atomic(src_bytes, dst):
    fd, name = tempfile.mkstemp(dir=dst.parent, prefix=".pureline-smart-")
    with os.fdopen(fd, "wb") as f:
        f.write(src_bytes)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(name, 0o644)
    os.replace(name, dst)

def status(unit):
    out = subprocess.check_output(
        ["systemctl", "show", unit, "-p", "MainPID", "-p", "ActiveState", "-p", "NRestarts", "-p", "MemoryCurrent"],
        text=True,
    )
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)

def run(args, timeout):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{args[0]} failed ({r.returncode}): {(r.stderr or r.stdout)[-400:]}")
    return r.stdout

# Backup current production drop-ins
prev_main = M.read_bytes()
prev_relay = R.read_bytes()
(BACK / "previous-pureline.conf").write_bytes(prev_main)
(BACK / "previous-relay.conf").write_bytes(prev_relay)

proposed_main = f"""[Unit]
Wants=pureline-modal-relay.service pureline-video-gate.service pureline-devices-net.service
After=pureline-modal-relay.service pureline-video-gate.service pureline-devices-net.service

# Cold-start handling, Cloudflare catalog + Modal EU T4 V6 filtering engine (20261227-v21-refused).
[Service]
Environment=PYTHONDONTWRITEBYTECODE=1
UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16
Environment=PURELINE_RUNTIME_MANIFEST_ID={manifest}
Environment=PURELINE_TRANSPORT_DIAGNOSTICS_PATH=/srv/pureline-poc/diagnostics/20261227-v21-refused/transport.json
Environment=PURELINE_OPENINGS_PATH={STATE}/openings.json
Environment=PURELINE_REFUSED_ADDRESSES_PATH={STATE}/refused.json
Environment=PURELINE_DEVICES_DB=/srv/pureline-poc/devices/devices.sqlite3
# The new entrance needs this one device node; every other one stays closed.
PrivateDevices=no
DevicePolicy=closed
DeviceAllow=/dev/net/tun rw
Environment=PURELINE_TRANSPORT_LIFECYCLE_PATH=/srv/pureline-poc/diagnostics/20261227-v21-refused/transport-lifecycle.json
ExecStartPre=
ExecStartPre=/srv/pureline-poc/.venv-20261226b/bin/python -B /srv/pureline-poc/releases/20261227-v21-refused/verify_release.py
ExecStart=
ExecStart=/srv/pureline-poc/.venv-20261226b/bin/mitmdump --mode wireguard@51820 --mode regular@127.0.0.1:18530 --mode tun:pltun0 --listen-host 0.0.0.0 --set confdir=/srv/pureline-poc/wg-profile --set local_image_filter_config=/srv/pureline-poc/releases/20261227-v21-refused/production.toml --set flow_detail=0 --set connection_strategy=lazy --set ssl_insecure=false --set pureline_http3_mode=tcp --set pureline_quic_fast_reject=true -q -s /srv/pureline-poc/releases/20261227-v21-refused/device_addon.py -s /srv/pureline-poc/releases/20261227-v21-refused/media_route.py -s /srv/pureline-poc/releases/20261227-v21-refused/modal_addon.py -s /srv/pureline-poc/releases/20261227-v21-refused/video_addon.py -s /srv/pureline-poc/releases/20261227-v21-refused/network_policy.py -s /srv/pureline-poc/releases/20261227-v21-refused/transport_diagnostics_v3.py -s /srv/pureline-poc/releases/20261227-v21-refused/pureline_health.py -s /srv/pureline-poc/releases/20261227-v21-refused/wireguard_lifecycle.py
""".encode("utf-8")

proposed_relay = """[Unit]
StartLimitIntervalSec=600
StartLimitBurst=2
[Service]
Environment=MODAL_CONFIG_PATH=/home/chatgpt-agent/.modal.toml
Environment=PYTHONDONTWRITEBYTECODE=1
UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16
ExecStart=
ExecStart=/srv/pureline-poc/modal-client/.venv/bin/python -B /srv/pureline-poc/releases/20261227-v21-refused/modal_relay.py
Restart=on-failure
RestartSec=20
MemoryMax=512M
CPUQuota=50%
TasksMax=120
TimeoutStopSec=10
TimeoutStartSec=135
ExecStartPost=/srv/pureline-poc/modal-client/.venv/bin/python -B /srv/pureline-poc/releases/20261227-v21-refused/relay_wait.py
""".encode("utf-8")

G = pathlib.Path("/etc/systemd/system/pureline-video-gate.service")
previous_gate = G.read_bytes() if G.exists() else None
proposed_gate = """[Unit]
Description=Pureline loopback video filter for native apps
After=network-online.target pureline-modal-relay.service

[Service]
Type=simple
User=chatgpt-agent
Group=chatgpt-agent
WorkingDirectory=/srv/pureline-poc/releases/20261227-v21-refused
Environment=PYTHONDONTWRITEBYTECODE=1
UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16
ExecStart=/srv/pureline-poc/video-gate/venv-2/bin/python -B /srv/pureline-poc/releases/20261227-v21-refused/gateway.py
Restart=always
RestartSec=2
TimeoutStopSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
MemoryMax=1200M
CPUQuota=100%
CPUWeight=50
TasksMax=64
LimitNOFILE=4096
OOMScoreAdjust=700
StandardOutput=null
StandardError=journal

[Install]
WantedBy=multi-user.target
""".encode("utf-8")

timer = G.with_name("pureline-catalog.timer")
catalog = timer.with_suffix(".service")
saved_catalog = BACK / "catalog-state.json"
saved_catalog.unlink(missing_ok=True)


def install_catalog():
    state = {}
    for unit in (catalog, timer):
        if unit.is_symlink():
            raise RuntimeError("unexpected catalog unit link")
        if unit.exists():
            (BACK / unit.name).write_bytes(unit.read_bytes())
            state[unit.name] = {kind: subprocess.run(["systemctl", "is-" + kind, "--quiet", unit.name],
                                                     timeout=15).returncode == 0 for kind in ("active", "enabled")}
    saved_catalog.write_text(json.dumps(state))
    if timer.name in state:
        run(["systemctl", "stop", timer.name], 30)
    if catalog.name in state:
        run(["systemctl", "stop", catalog.name], 30)
    for unit in (catalog, timer):
        install_atomic((REL / unit.name).read_bytes(), unit)
    run(["systemctl", "daemon-reload"], 15)
    run(["systemctl", "enable", "--now", timer.name], 30)
    run(["systemctl", "is-active", "--quiet", timer.name], 15)


NET = G.with_name("pureline-devices-net.service")
JOIN = G.with_name("pureline-devices-join.service")
[public_host] = re.findall(r"^([a-z0-9.-]+) \{$", (REL / "Caddyfile.block").read_text(), re.M)
old_join = JOIN.read_text()
[old_folder] = re.findall(r"^ExecStart=/usr/bin/python3 -B (\S+)/service\.py ", old_join, re.M)
if pathlib.Path(old_folder) not in (PREV, B / "releases/20261227-v19-renewal"):
    raise RuntimeError("unexpected previous join release")
# Keep the original for diagnosis. Rollback must pair enrollment with the previous proxy.
(BACK / "original-join.service").write_text(old_join)
(BACK / "rollback-join.service").write_text(old_join.replace(old_folder + "/service.py ", str(PREV / "service.py") + " "))
expected_join = old_join.replace(old_folder + "/service.py ", str(REL / "service.py") + " ")

def probe(url):
    return run(["curl", "-q", "--noproxy", "*", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                "--max-time", "10", url], 15)

def entrance():
    return {"services": [status(u.name)["ActiveState"] for u in (NET, JOIN)],
            "without_a_token": probe("http://127.0.0.1:18260/v1/device"), "network_unit": sha(NET)}

if previous_gate is not None:
    (BACK / "previous-gate.service").write_bytes(previous_gate)
else:
    (BACK / "previous-gate.service").unlink(missing_ok=True)
(BACK / "proposed-pureline.conf").write_bytes(proposed_main)
(BACK / "proposed-relay.conf").write_bytes(proposed_relay)

# Write standalone rollback helper
rollback_script = """#!/usr/bin/env python3
\"\"\"Restore the previous release's systemd drop-ins and restart services.\"\"\"
import json, os, pathlib, subprocess, tempfile, time
BACK = pathlib.Path("/srv/pureline-poc/rollback/20261227-v21-refused")
M = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
R = pathlib.Path("/etc/systemd/system/pureline-modal-relay.service.d/90-v6-modal.conf")
assert os.geteuid() == 0
def install(src, dst):
    fd, name = tempfile.mkstemp(dir=dst.parent, prefix=".pureline-rb-")
    with os.fdopen(fd, "wb") as f:
        f.write(src.read_bytes()); f.flush(); os.fsync(f.fileno())
    os.chmod(name, 0o644); os.replace(name, dst)
release = pathlib.Path("/srv/pureline-poc/releases/20261227-v21-refused")
join = pathlib.Path("/etc/systemd/system/pureline-devices-join.service")
saved_catalog = BACK / "catalog-state.json"
if (BACK / "previous-join.caddy").exists():
    subprocess.check_call(["/usr/bin/python3", "-B", str(release / "open_choices.py"), "close"])
# The saved Caddy block can already expose choices. Hold enrollment closed across the proxy restart.
subprocess.check_call(["systemctl", "stop", join.name])
install(BACK / "rollback-join.service", join)
install(BACK / "previous-relay.conf", R)
install(BACK / "previous-pureline.conf", M)
gate = pathlib.Path("/etc/systemd/system/pureline-video-gate.service")
if (BACK / "previous-gate.service").exists():
    install(BACK / "previous-gate.service", gate)
else:
    subprocess.run(["systemctl", "disable", "--now", gate.name])
    gate.unlink(missing_ok=True)
subprocess.check_call(["systemctl", "daemon-reload"])
if gate.exists():
    subprocess.check_call(["systemctl", "restart", gate.name])
subprocess.check_call(["systemctl", "restart", "pureline-modal-relay.service"])
subprocess.check_call(["systemctl", "restart", "pureline-poc.service"])
subprocess.check_call(["systemctl", "start", join.name])
for url in ("http://127.0.0.1:18260/v1/apps", "https://PUBLIC_HOST/v1/apps"):
    for attempt in range(15):
        result = subprocess.run(["curl", "-q", "--noproxy", "*", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                                 "--max-time", "10", url], capture_output=True, text=True)
        if not result.returncode and result.stdout == "401":
            break
        time.sleep(1)
    else:
        raise SystemExit("rollback app route unavailable")
if saved_catalog.exists():
    state = json.loads(saved_catalog.read_text())
    for name in ("pureline-catalog.timer", "pureline-catalog.service"):
        unit = join.with_name(name)
        if unit.exists():
            subprocess.check_call(["systemctl", "stop", name])
            if name.endswith(".timer"):
                subprocess.check_call(["systemctl", "disable", name])
        if name in state:
            install(BACK / name, unit)
        else:
            unit.unlink(missing_ok=True)
    subprocess.check_call(["systemctl", "daemon-reload"])
    for name, flags in state.items():
        if flags["enabled"]:
            subprocess.check_call(["systemctl", "enable", name])
        if flags["active"]:
            subprocess.check_call(["systemctl", "start", name])
print("ROLLBACK_COMPLETE")
"""
rb_path = BACK / "rollback.py"
rb_path.write_text(rollback_script.replace("PUBLIC_HOST", public_host))
os.chmod(rb_path, 0o700)

units = ["pureline-poc.service", "pureline-modal-relay.service"]
receipt = {
    "state": "preflight",
    "manifest": manifest,
    "previous_join_release": pathlib.Path(old_folder).name,
    "old_main_sha": sha(M),
    "old_relay_sha": sha(R),
    "new_main_sha": hashlib.sha256(proposed_main).hexdigest(),
    "new_relay_sha": hashlib.sha256(proposed_relay).hexdigest(),
    "before": {u: status(u) for u in units},
    "entrance_before": entrance(),
}

def save():
    receipt["at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    tmp = BACK / "activation-receipt.tmp"
    tmp.write_text(json.dumps(receipt, indent=2) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(BACK / "activation-receipt.json")

assert all(x["ActiveState"] == "active" for x in receipt["before"].values())
assert receipt["entrance_before"]["services"] == ["active"] * 2 and receipt["entrance_before"]["without_a_token"] == "401"
prepare_state()
save()
changed = False
try:
    changed = True
    install_atomic(proposed_relay, R)
    install_atomic(proposed_main, M)
    install_atomic(proposed_gate, G)
    run(["systemctl", "daemon-reload"], 15)
    run(["systemctl", "enable", G.name], 15)
    run(["systemctl", "restart", G.name], 30)
    receipt["state"] = "relay-starting"
    save()
    run(["systemctl", "restart", "pureline-modal-relay.service"], 150)
    assert status(units[1])["ActiveState"] == "active"
    receipt["state"] = "proxy-starting"
    save()
    run(["systemctl", "restart", "pureline-poc.service"], 70)
    receipt["state"] = "validating"
    save()
    run(["runuser", "-u", "chatgpt-agent", "--", "/srv/pureline-poc/.venv-20261226b/bin/python", "-B",
         str(S / "smart_compat_test_suite.py"), "production"], 180)
    prod = json.loads((S / "production-receipt.json").read_text())
    assert prod["passed"] and prod["integration"]["manifest"] == manifest
    receipt["production_checks"] = prod
    receipt["after"] = {u: status(u) for u in units}
    assert all(x["ActiveState"] == "active" and x["NRestarts"] == "0" for x in receipt["after"].values())
    assert all(receipt["before"][u]["MainPID"] != receipt["after"][u]["MainPID"] for u in units)
    receipt["state"] = "opening-choices"
    save()
    run(["/usr/bin/python3", "-B", str(REL / "open_choices.py"), "open", public_host], 600)
    receipt["entrance_after"] = entrance()
    if receipt["entrance_after"] != receipt["entrance_before"] or JOIN.read_text() != expected_join:
        raise RuntimeError("unexpected device entrance change")
    receipt["apps"] = {"local": probe("http://127.0.0.1:18260/v1/apps"),
                       "public": probe(f"https://{public_host}/v1/apps")}
    if receipt["apps"] != {"local": "401", "public": "401"}:
        raise RuntimeError("app choices unavailable")
    install_catalog()
    receipt["state"] = "activated"
    save()
except BaseException as e:
    receipt["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    if changed:
        try:
            run(["/usr/bin/python3", "-B", str(rb_path)], 650)
            receipt["after"] = {u: status(u) for u in units}
            receipt["state"] = "rolled_back" if all(x["ActiveState"] == "active" for x in receipt["after"].values()) else "rollback_incomplete"
        except Exception as x:
            receipt["state"] = "rollback_failed"
            receipt["rollback_error"] = f"{type(x).__name__}: {str(x)[:200]}"
    save()
    print(json.dumps(receipt, indent=2), flush=True)
    sys.exit(1)

print(json.dumps({
    "state": receipt["state"],
    "manifest": receipt["manifest"],
    "before": receipt["before"],
    "after": receipt["after"],
    "production_passed": receipt["production_checks"]["passed"],
    "rollback_script": str(rb_path),
}, indent=2), flush=True)
