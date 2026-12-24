"""Atomic activation for 20261225-v13-devices with automatic rollback on failure."""
import datetime
import hashlib
import json
import os
import pathlib
import pwd
import shutil
import subprocess
import sys
import tempfile

B = pathlib.Path("/srv/pureline-poc")
REL = B / "releases/20261225-v13-devices"
S = B / "modal-client/v13-devices-20261225"
BACK = B / "rollback/20261225-v13-devices"
M = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
R = pathlib.Path("/etc/systemd/system/pureline-modal-relay.service.d/90-v6-modal.conf")

assert os.geteuid() == 0
manifest = json.loads((REL / "runtime-manifest.json").read_text())["identity"]
staging = json.loads((S / "staging-receipt.json").read_text())
assert staging["passed"] and staging["integration"]["manifest"] == manifest

# A second run would overwrite the saved configuration with the new one.
assert "20261225-v13-devices" not in M.read_text(), "already active"
assert shutil.which("wg"), "install wireguard-tools first"
assert (S / "images-receipt.json").exists(), "run check_images.py on this release first"
assert json.loads((S / "images-receipt.json").read_text()) == {"passed": True, "manifest": manifest}
BACK.mkdir(parents=True, exist_ok=True)
os.chmod(BACK, 0o700)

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

# Cold-start handling, Cloudflare catalog + Modal EU T4 V6 filtering engine (20261225-v13-devices).
[Service]
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=PURELINE_RUNTIME_MANIFEST_ID={manifest}
Environment=PURELINE_TRANSPORT_DIAGNOSTICS_PATH=/srv/pureline-poc/diagnostics/20261225-v13-devices/transport.json
Environment=PURELINE_DEVICES_DB=/srv/pureline-poc/devices/devices.sqlite3
# The new entrance needs this one device node; every other one stays closed.
PrivateDevices=no
DevicePolicy=closed
DeviceAllow=/dev/net/tun rw
Environment=PURELINE_TRANSPORT_LIFECYCLE_PATH=/srv/pureline-poc/diagnostics/20261225-v13-devices/transport-lifecycle.json
ExecStartPre=
ExecStartPre=/srv/pureline-poc/.venv/bin/python -B /srv/pureline-poc/releases/20261225-v13-devices/verify_release.py
ExecStart=
ExecStart=/srv/pureline-poc/.venv/bin/mitmdump --mode wireguard@51820 --mode regular@127.0.0.1:18530 --mode tun:pltun0 --listen-host 0.0.0.0 --set confdir=/srv/pureline-poc/wg-profile --set local_image_filter_config=/srv/pureline-poc/releases/20261225-v13-devices/production.toml --set flow_detail=0 --set connection_strategy=lazy --set ssl_insecure=false --set pureline_http3_mode=tcp --set pureline_quic_fast_reject=true -q -s /srv/pureline-poc/releases/20261225-v13-devices/device_addon.py -s /srv/pureline-poc/releases/20261225-v13-devices/media_route.py -s /srv/pureline-poc/releases/20261225-v13-devices/modal_addon.py -s /srv/pureline-poc/releases/20261225-v13-devices/video_addon.py -s /srv/pureline-poc/releases/20261225-v13-devices/network_policy.py -s /srv/pureline-poc/releases/20261225-v13-devices/transport_diagnostics_v3.py -s /srv/pureline-poc/releases/20261225-v13-devices/pureline_health.py -s /srv/pureline-poc/releases/20261225-v13-devices/wireguard_lifecycle.py
""".encode("utf-8")

proposed_relay = """[Unit]
StartLimitIntervalSec=600
StartLimitBurst=2
[Service]
Environment=MODAL_CONFIG_PATH=/home/chatgpt-agent/.modal.toml
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=
ExecStart=/srv/pureline-poc/modal-client/.venv/bin/python -B /srv/pureline-poc/releases/20261225-v13-devices/modal_relay.py
Restart=on-failure
RestartSec=20
MemoryMax=512M
CPUQuota=50%
TasksMax=120
TimeoutStopSec=10
TimeoutStartSec=135
ExecStartPost=/srv/pureline-poc/modal-client/.venv/bin/python -B /srv/pureline-poc/releases/20261225-v13-devices/relay_wait.py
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
WorkingDirectory=/srv/pureline-poc/releases/20261225-v13-devices
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/srv/pureline-poc/video-gate/venv-1/bin/python -B /srv/pureline-poc/releases/20261225-v13-devices/gateway.py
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

DATA = B / "devices"
PORT, JOIN = 51822, 18260
DEVICE_UNITS = {
    "pureline-devices-net.service": f"""[Unit]
Description=Pureline network of all devices (WireGuard entrance {PORT})
After=network-online.target docker.service
Before=pureline-poc.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/python3 -B {REL}/tunnel.py up --port {PORT} --user chatgpt-agent
ExecStop=/usr/bin/python3 -B {REL}/tunnel.py down --port {PORT} --user chatgpt-agent

[Install]
WantedBy=multi-user.target
""",
    "pureline-devices-join.service": f"""[Unit]
Description=Pureline join service for devices, loopback only
Requires=pureline-devices-net.service
After=pureline-devices-net.service

[Service]
Type=simple
User=chatgpt-agent
Group=chatgpt-agent
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/usr/bin/python3 -B {REL}/service.py --db {DATA}/devices.sqlite3 --key-file {DATA}/server.key --certificate {B}/wg-profile/mitmproxy-ca-cert.pem --endpoint 130.110.238.163:{PORT} --port {PORT} --listen {JOIN}
Restart=always
RestartSec=5
AmbientCapabilities=CAP_NET_ADMIN
CapabilityBoundingSet=CAP_NET_ADMIN
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ReadWritePaths={DATA}
MemoryMax=200M
TasksMax=48
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
""",
}

def start_devices():
    user = pwd.getpwnam("chatgpt-agent")
    DATA.mkdir(exist_ok=True)
    key = DATA / "server.key"
    if not key.exists():  # every joined device trusts this key, so it is made only once
        old = os.umask(0o077)
        key.write_text(run(["wg", "genkey"], 10))
        os.umask(old)
    os.chmod(DATA, 0o700)
    for p in (DATA, *DATA.iterdir()):
        os.chown(p, user.pw_uid, user.pw_gid)
    for name, text in DEVICE_UNITS.items():
        install_atomic(text.encode(), pathlib.Path("/etc/systemd/system") / name)
    run(["systemctl", "daemon-reload"], 15)
    for name in DEVICE_UNITS:
        run(["systemctl", "enable", name], 15)
        run(["systemctl", "restart", name], 40)

def stop_devices():
    # Joined devices and the key stay on disk for the next attempt.
    for name in reversed(DEVICE_UNITS):
        subprocess.run(["systemctl", "disable", "--now", name], capture_output=True)
        (pathlib.Path("/etc/systemd/system") / name).unlink(missing_ok=True)
    run(["systemctl", "daemon-reload"], 15)

def restore_gate():
    if previous_gate is None:
        subprocess.run(["systemctl", "disable", "--now", G.name], capture_output=True)
        G.unlink(missing_ok=True)
    else:
        install_atomic(previous_gate, G)
    run(["systemctl", "daemon-reload"], 15)
    if previous_gate is not None:
        run(["systemctl", "restart", G.name], 30)

if previous_gate is not None:
    (BACK / "previous-gate.service").write_bytes(previous_gate)
(BACK / "proposed-pureline.conf").write_bytes(proposed_main)
(BACK / "proposed-relay.conf").write_bytes(proposed_relay)

# Write standalone rollback helper
rollback_script = """#!/usr/bin/env python3
\"\"\"Restore the previous release's systemd drop-ins and restart services.\"\"\"
import os, pathlib, subprocess, tempfile
BACK = pathlib.Path("/srv/pureline-poc/rollback/20261225-v13-devices")
M = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
R = pathlib.Path("/etc/systemd/system/pureline-modal-relay.service.d/90-v6-modal.conf")
assert os.geteuid() == 0
def install(src, dst):
    fd, name = tempfile.mkstemp(dir=dst.parent, prefix=".pureline-rb-")
    with os.fdopen(fd, "wb") as f:
        f.write(src.read_bytes()); f.flush(); os.fsync(f.fileno())
    os.chmod(name, 0o644); os.replace(name, dst)
install(BACK / "previous-relay.conf", R)
install(BACK / "previous-pureline.conf", M)
gate = pathlib.Path("/etc/systemd/system/pureline-video-gate.service")
if (BACK / "previous-gate.service").exists():
    install(BACK / "previous-gate.service", gate)
else:
    subprocess.run(["systemctl", "disable", "--now", gate.name])
    gate.unlink(missing_ok=True)
subprocess.check_call(["systemctl", "daemon-reload"])
subprocess.check_call(["systemctl", "restart", "pureline-modal-relay.service"])
subprocess.check_call(["systemctl", "restart", "pureline-poc.service"])
# Last, so that today's entrance is back first. Joined devices stay on disk.
for name in ("pureline-devices-join.service", "pureline-devices-net.service"):
    subprocess.run(["systemctl", "disable", "--now", name])
    pathlib.Path("/etc/systemd/system", name).unlink(missing_ok=True)
subprocess.check_call(["systemctl", "daemon-reload"])
print("ROLLBACK_COMPLETE")
"""
rb_path = BACK / "rollback.py"
rb_path.write_text(rollback_script)
os.chmod(rb_path, 0o700)

units = ["pureline-poc.service", "pureline-modal-relay.service"]
receipt = {
    "state": "preflight",
    "manifest": manifest,
    "old_main_sha": sha(M),
    "old_relay_sha": sha(R),
    "new_main_sha": hashlib.sha256(proposed_main).hexdigest(),
    "new_relay_sha": hashlib.sha256(proposed_relay).hexdigest(),
    "before": {u: status(u) for u in units},
}

def save():
    receipt["at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    tmp = BACK / "activation-receipt.tmp"
    tmp.write_text(json.dumps(receipt, indent=2) + "\n")
    os.chmod(tmp, 0o600)
    tmp.replace(BACK / "activation-receipt.json")

assert all(x["ActiveState"] == "active" for x in receipt["before"].values())
save()
changed = False
try:
    changed = True
    start_devices()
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
    run(["runuser", "-u", "chatgpt-agent", "--", str(B / ".venv/bin/python"), "-B",
         str(S / "smart_compat_test_suite.py"), "production"], 180)
    prod = json.loads((S / "production-receipt.json").read_text())
    assert prod["passed"] and prod["integration"]["manifest"] == manifest
    receipt["production_checks"] = prod
    receipt["new_entrance"] = json.loads(run(["python3", "-B", str(REL / "check_live.py"), str(DATA / "devices.sqlite3"),
                                              str(B / "wg-profile/mitmproxy-ca-cert.pem"), str(PORT), str(JOIN)], 150).splitlines()[-1])
    receipt["after"] = {u: status(u) for u in units}
    assert all(x["ActiveState"] == "active" and x["NRestarts"] == "0" for x in receipt["after"].values())
    assert all(receipt["before"][u]["MainPID"] != receipt["after"][u]["MainPID"] for u in units)
    receipt["state"] = "activated"
    save()
except BaseException as e:
    receipt["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    if changed:
        try:
            install_atomic(prev_relay, R)
            install_atomic(prev_main, M)
            restore_gate()
            run(["systemctl", "restart", "pureline-modal-relay.service"], 150)
            run(["systemctl", "restart", "pureline-poc.service"], 70)
            stop_devices()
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
