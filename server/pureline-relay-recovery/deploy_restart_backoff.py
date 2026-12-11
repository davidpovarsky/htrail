#!/usr/bin/env python3
"""Prepare/apply/rollback one Pureline systemd drop-in. Never restart services.

Default action is read-only. Apply requires independently reviewed, current
zero-spend evidence. Run only through the authorized Oracle administration
route. This helper is not authority to change financial or host permissions.
"""
import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import tempfile

UNIT = "pureline-modal-relay.service"
APP = "ap-OUVGoSShdfXUw4XePoKyam"
WORKSPACE = "davidpovarski1"
MAXIMUM_USAGE_USD = Decimal("30")
CANDIDATE_SHA = "db59c2106f03e69475ccd78fdef2b6ebfce1fdf3eb853ccd141b845e7a9a6ca3"
BASELINE = {
    "pureline-modal-relay.service": "c9c2b0bea6ff1ee8a57940be95ed22054bd083dceda72335e5e66128b3564617",
    "pureline-modal-relay.service.d/90-v6-modal.conf": "e63e4e7cf51c6e856b7fb7256aeda811912103da4980bf0e2fe8e80a99df0cdb",
}
TARGET = "pureline-modal-relay.service.d/95-restart-backoff.conf"
SYSTEM = Path("/etc/systemd/system")
BACKUP = Path("/srv/pureline-poc/rollback/relay-backoff-4cc72eec-20261211")
PROPS = "MainPID,ActiveState,SubState,NRestarts,Restart,RestartUSec,RestartSteps,RestartMaxDelayUSec,StartLimitIntervalUSec,StartLimitBurst,DropInPaths,NeedDaemonReload"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def check_file(path, expected, *, require_root=True):
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode), f"Not a regular file: {path}")
    require(not require_root or s.st_uid == 0, f"Not root-owned: {path}")
    require(not require_root or not s.st_mode & 0o022, f"Group/world-writable file: {path}")
    require(digest(path) == expected, f"Hash drift: {path}")
    return {"sha256": expected, "mode": stat.S_IMODE(s.st_mode), "uid": s.st_uid,
            "gid": s.st_gid, "mtime_ns": s.st_mtime_ns, "size": s.st_size}


def check_baseline(system=SYSTEM, *, require_root=True):
    rows = {name: check_file(system / name, sha, require_root=require_root)
            for name, sha in BASELINE.items()}
    dropdir = system / (UNIT + ".d")
    require(not dropdir.is_symlink(), "Drop-in directory is a symlink")
    names = sorted(p.name for p in dropdir.glob("*.conf"))
    require(names in [["90-v6-modal.conf"], ["90-v6-modal.conf", "95-restart-backoff.conf"]],
            "Unexpected drop-in configuration")
    target = system / TARGET
    if target.exists() or target.is_symlink():
        check_file(target, CANDIDATE_SHA, require_root=require_root)
    return rows


def verify_cost_guard(receipt, now=None):
    now = now or datetime.now(timezone.utc)
    require(receipt.get("verified") is True, "Cost guard has not been verified")
    require(receipt.get("workspace_name") == WORKSPACE and receipt.get("app_id") == APP,
            "Cost guard is for a different deployment")
    require(receipt.get("source") == "Modal Usage & Billing" and bool(receipt.get("evidence_reference")),
            "Missing independent billing-page evidence")
    observed = datetime.fromisoformat(receipt["observed_utc"].replace("Z", "+00:00"))
    require(observed.tzinfo is not None and 0 <= (now - observed).total_seconds() <= 3600,
            "Cost guard must be observed within the last hour")
    try:
        cap = Decimal(str(receipt["net_spend_limit_usd"]))
        credit = Decimal(str(receipt["remaining_applicable_credit_usd"]))
        usage = Decimal(str(receipt["workspace_usage_limit_usd"]))
        valid = all(x.is_finite() for x in (cap, credit, usage)) and cap == 0 and credit > 0 and 0 < usage <= MAXIMUM_USAGE_USD
    except (KeyError, InvalidOperation, ValueError):
        valid = False
    require(valid, "Verified zero net-spend cap, positive credit and usage limit at most $30 are required")


def state():
    r = subprocess.run(["systemctl", "show", UNIT, "--property=" + PROPS],
                       capture_output=True, text=True, timeout=10, check=True)
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)


def verify_state(values, installed):
    expected = {"ActiveState": "active", "SubState": "running", "Restart": "on-failure",
                "RestartUSec": "20s", "StartLimitIntervalUSec": "10min", "StartLimitBurst": "2",
                "RestartSteps": "1" if installed else "0",
                "RestartMaxDelayUSec": "10min 10s" if installed else "infinity"}
    require(all(values.get(k) == v for k, v in expected.items()), "Effective unit differs from the reviewed policy")
    require(int(values.get("MainPID", "0")) > 0, "Relay is not running; no restart is authorized by this helper")
    expected_dropins = {str(SYSTEM / (UNIT + ".d/90-v6-modal.conf"))}
    if installed:
        expected_dropins.add(str(SYSTEM / TARGET))
    require(set(values.get("DropInPaths", "").split()) == expected_dropins, "Unexpected effective drop-in path")


def write_once(path, data, mode):
    """Create an immutable owned file, or accept the same existing content."""
    if path.exists() or path.is_symlink():
        require(path.is_file() and not path.is_symlink() and path.read_bytes() == data,
                f"Refusing to overwrite an existing file: {path}")
        return False
    fd, temporary = tempfile.mkstemp(prefix=".pureline-backoff-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.link(temporary, path)  # Atomic no-clobber publication.
    finally:
        os.unlink(temporary)
    return True


def backup_baseline(rows):
    if BACKUP.exists() or BACKUP.is_symlink():
        require(BACKUP.is_dir() and not BACKUP.is_symlink() and BACKUP.stat().st_uid == 0,
                "Unexpected backup owner or path type")
        require(stat.S_IMODE(BACKUP.stat().st_mode) == 0o700, "Backup directory must be private")
    else:
        BACKUP.mkdir(mode=0o700, parents=False)
    for name, sha in BASELINE.items():
        destination = BACKUP / Path(name).name
        write_once(destination, (SYSTEM / name).read_bytes(), 0o600)
        require(digest(destination) == sha, "Backup verification failed")
    write_once(BACKUP / "baseline-metadata.json", (json.dumps(rows, sort_keys=True, indent=2) + "\n").encode(), 0o600)


def run(action, candidate, cost_guard=None):
    require(socket.gethostname() == "torah-social", "This plan is bound to the verified Oracle host")
    check_file(candidate, CANDIDATE_SHA, require_root=False)
    rows = check_baseline()
    target = SYSTEM / TARGET
    installed = target.exists()
    before = state()
    pending_reload = before.get("NeedDaemonReload") == "yes"
    effective_installed = before.get("RestartSteps") == "1"
    verify_state(before, effective_installed)
    require(installed == effective_installed or pending_reload, "Unexpected disk/effective policy difference")
    if action == "plan":
        return {"action": action, "installed": installed, "pending_reload": pending_reload, "baseline": rows, "before": before,
                "activation": "BLOCKED until independently verified current cost guard", "changed": False}
    require(os.geteuid() == 0, "Use the existing authorized Oracle administration route")
    if action == "apply":
        require(cost_guard is not None, "A cost-guard receipt is required")
        verify_cost_guard(json.loads(cost_guard.read_text()))
        backup_baseline(rows)
        check_baseline()
        changed = write_once(target, candidate.read_bytes(), 0o644)
    else:
        changed = installed
        if changed or effective_installed:
            require((BACKUP / "baseline-metadata.json").is_file(), "Missing ownership backup; refuse rollback")
            for name, sha in BASELINE.items():
                check_file(BACKUP / Path(name).name, sha)
        if changed:
            check_file(target, CANDIDATE_SHA)
            target.unlink()  # Only the exact owned candidate is removed.
    if changed or pending_reload:
        subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=15)
    after = state()
    verify_state(after, action == "apply")
    require(after["MainPID"] == before["MainPID"] and after["NRestarts"] == before["NRestarts"],
            "Service changed concurrently; inspect live state, do not restart or reset counters")
    return {"action": action, "changed": changed, "before": before, "after": after,
            "service_restarted": False, "backup": str(BACKUP)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "apply", "rollback"], nargs="?", default="plan")
    parser.add_argument("--cost-guard", type=Path)
    args = parser.parse_args()
    try:
        result = run(args.action, Path(__file__).with_name("95-restart-backoff.conf"), args.cost_guard)
    except Exception as error:
        print(json.dumps({"ok": False, "action": args.action, "error": str(error)}))
        raise SystemExit(1)
    print(json.dumps({"ok": True, **result}, indent=2))


if __name__ == "__main__":
    main()
