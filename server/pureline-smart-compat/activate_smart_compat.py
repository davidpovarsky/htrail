"""Atomic activation for 20261224-v6-cold-start-catalog with automatic rollback on failure."""
import datetime
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

B = pathlib.Path("/srv/pureline-poc")
REL = B / "releases/20261224-v6-cold-start-catalog"
S = B / "modal-client/v6-cold-start-catalog-20261224"
BACK = B / "rollback/20261224-v6-cold-start-catalog"
M = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
R = pathlib.Path("/etc/systemd/system/pureline-modal-relay.service.d/90-v6-modal.conf")

assert os.geteuid() == 0
manifest = json.loads((REL / "runtime-manifest.json").read_text())["identity"]
staging = json.loads((S / "staging-receipt.json").read_text())
assert staging["passed"] and staging["integration"]["manifest"] == manifest

# A second run would overwrite the saved configuration with the new one.
assert "20261224-v6-cold-start-catalog" not in M.read_text(), "already active"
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
Wants=pureline-modal-relay.service
After=pureline-modal-relay.service

# Cold-start handling, Cloudflare catalog + Modal EU T4 V6 filtering engine (20261224-v6-cold-start-catalog).
[Service]
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=PURELINE_RUNTIME_MANIFEST_ID={manifest}
Environment=PURELINE_TRANSPORT_DIAGNOSTICS_PATH=/srv/pureline-poc/diagnostics/20261224-v6-cold-start-catalog/transport.json
Environment=PURELINE_TRANSPORT_LIFECYCLE_PATH=/srv/pureline-poc/diagnostics/20261224-v6-cold-start-catalog/transport-lifecycle.json
ExecStartPre=
ExecStartPre=/srv/pureline-poc/.venv/bin/python -B /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/verify_release.py
ExecStart=
ExecStart=/srv/pureline-poc/.venv/bin/mitmdump --mode wireguard@51820 --mode regular@127.0.0.1:18530 --listen-host 0.0.0.0 --set confdir=/srv/pureline-poc/wg-profile --set local_image_filter_config=/srv/pureline-poc/releases/20261224-v6-cold-start-catalog/production.toml --set flow_detail=0 --set connection_strategy=lazy --set ssl_insecure=false --set pureline_http3_mode=tcp --set pureline_quic_fast_reject=true -q -s /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/modal_addon.py -s /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/network_policy.py -s /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/transport_diagnostics_v3.py -s /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/pureline_health.py -s /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/wireguard_lifecycle.py
""".encode("utf-8")

proposed_relay = """[Unit]
StartLimitIntervalSec=600
StartLimitBurst=2
[Service]
Environment=MODAL_CONFIG_PATH=/home/chatgpt-agent/.modal.toml
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=
ExecStart=/srv/pureline-poc/modal-client/.venv/bin/python -B /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/modal_relay.py
Restart=on-failure
RestartSec=20
MemoryMax=512M
CPUQuota=50%
TasksMax=80
TimeoutStopSec=10
TimeoutStartSec=135
ExecStartPost=/srv/pureline-poc/modal-client/.venv/bin/python -B /srv/pureline-poc/releases/20261224-v6-cold-start-catalog/relay_wait.py
""".encode("utf-8")

(BACK / "proposed-pureline.conf").write_bytes(proposed_main)
(BACK / "proposed-relay.conf").write_bytes(proposed_relay)

# Write standalone rollback helper
rollback_script = """#!/usr/bin/env python3
\"\"\"Restore the previous 20261206 release systemd drop-ins and restart services.\"\"\"
import os, pathlib, subprocess, tempfile
BACK = pathlib.Path("/srv/pureline-poc/rollback/20261224-v6-cold-start-catalog")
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
subprocess.check_call(["systemctl", "daemon-reload"])
subprocess.check_call(["systemctl", "restart", "pureline-modal-relay.service"])
subprocess.check_call(["systemctl", "restart", "pureline-poc.service"])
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
    install_atomic(proposed_relay, R)
    install_atomic(proposed_main, M)
    run(["systemctl", "daemon-reload"], 15)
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
            run(["systemctl", "daemon-reload"], 15)
            run(["systemctl", "restart", "pureline-modal-relay.service"], 150)
            run(["systemctl", "restart", "pureline-poc.service"], 70)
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
