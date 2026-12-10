"""Bounded real-systemd check of relay restart-rate policy; no network/GPU.
Run with administrative permission on an isolated development host only.
Creates two uniquely named transient services and removes them in finally.
"""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

PROPERTIES = ("LoadState,ActiveState,SubState,Result,MainPID,NRestarts,RestartUSec,"
              "RestartSteps,RestartMaxDelayUSec,RestartUSecNext,"
              "StartLimitIntervalUSec,StartLimitBurst")
FIXTURE = """import json, pathlib, sys, time
p=pathlib.Path(sys.argv[1])
count=int(p.read_text())+1 if p.exists() else 1
p.write_text(str(count))
print(json.dumps({'attempt':count,'at_monotonic':time.monotonic()}),flush=True)
if count<=2:raise SystemExit(75)
time.sleep(30)
"""

def run(args, timeout=5):
    return subprocess.run(args, text=True, capture_output=True, timeout=timeout)

def show(unit):
    r = run(["systemctl", "show", unit, "--property=" + PROPERTIES])
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)

def exercise(unit, backoff, folder):
    count = folder / ("candidate.count" if backoff else "baseline.count")
    fixture = folder / "fixture.py"
    fixture.write_text(FIXTURE)
    properties = [
        "Restart=on-failure", "RestartSec=100ms",
        "StartLimitIntervalSec=3s", "StartLimitBurst=2",
        "RuntimeMaxSec=10s", "MemoryMax=64M", "CPUQuota=10%",
        "NoNewPrivileges=yes", "PrivateNetwork=yes", "ProtectSystem=strict",
        "ReadWritePaths=" + str(folder)]
    if backoff:
        properties += ["RestartSteps=1", "RestartMaxDelaySec=3100ms"]
    command = ["systemd-run", "--quiet", "--unit=" + unit]
    for prop in properties:
        command.append("--property=" + prop)
    command += ["/usr/bin/python3", "-B", str(fixture), str(count)]
    receipt = {"unit": unit, "kind": "backoff" if backoff else "baseline",
               "properties": properties}
    started = time.monotonic()
    try:
        created = run(command)
        receipt["create_rc"] = created.returncode
        if created.returncode:
            raise RuntimeError(created.stderr[:300])
        # One bounded observation window. Baseline is observed past its
        # start-limit window, proving that expiry alone does not restart it.
        until = started + (6 if backoff else 4.2)
        while time.monotonic() < until:
            snapshot = show(unit)
            attempts = int(count.read_text()) if count.exists() else 0
            if backoff and attempts == 3 and snapshot.get("ActiveState") == "active":
                break
            time.sleep(.1)
        receipt["observed"] = show(unit)
        receipt["attempts"] = int(count.read_text()) if count.exists() else 0
        receipt["elapsed_seconds"] = round(time.monotonic() - started, 3)
        journal = run(["journalctl", "-u", unit, "-o", "cat", "--no-pager"])
        receipt["rate_limit_event"] = "Start request repeated too quickly." in journal.stdout
        receipt["attempt_events"] = [
            json.loads(line) for line in journal.stdout.splitlines()
            if line.startswith('{"attempt":')]
        snapshot = receipt["observed"]
        receipt["passed"] = (
            receipt["attempts"] == 3 and snapshot.get("ActiveState") == "active"
            and snapshot.get("SubState") == "running"
            if backoff else
            receipt["attempts"] == 2 and snapshot.get("ActiveState") == "failed"
            and receipt["rate_limit_event"])
    finally:
        stopped = run(["systemctl", "stop", unit])
        final = show(unit)
        # Reset only this owned transient test unit after capturing failure.
        reset = run(["systemctl", "reset-failed", unit])
        receipt["cleanup"] = {"stop_rc": stopped.returncode,
                              "after_stop": final,
                              "reset_owned_unit_rc": reset.returncode}
        receipt["cleanup_passed"] = final.get("MainPID", "0") == "0" and final.get("ActiveState") != "active"
    return receipt

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--unit-prefix", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"pureline-relay-qa-[a-z0-9-]{5,48}", args.unit_prefix):
        raise SystemExit("Use an isolated Pureline QA unit prefix.")
    if os.geteuid() != 0:
        raise SystemExit("Administrative development-host permission required.")
    for suffix in ("baseline", "backoff"):
        unit = args.unit_prefix + "-" + suffix + ".service"
        if show(unit).get("LoadState") != "not-found":
            raise SystemExit("An existing unit owns this name: " + unit)
    version = run(["systemctl", "--version"]).stdout.splitlines()[0]
    receipt = {
        "scope": "real systemd on isolated GCP; fake process exits75 twice; no Modal SDK, GPU, network, production mutation or rate-limit reset on production",
        "systemd": version,
        "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "scale": {"test_interval_seconds": 3, "production_interval_seconds": 600,
                  "test_initial_restart_seconds": .1, "production_initial_restart_seconds": 20,
                  "test_max_restart_seconds": 3.1, "production_max_restart_seconds": 610,
                  "burst_unchanged": 2},
    }
    with tempfile.TemporaryDirectory(prefix="pureline-relay-policy-") as folder:
        receipt["baseline"] = exercise(args.unit_prefix + "-baseline.service", False, Path(folder))
        receipt["candidate"] = exercise(args.unit_prefix + "-backoff.service", True, Path(folder))
    receipt["passed"] = all(receipt[k]["passed"] and receipt[k]["cleanup_passed"]
                            for k in ("baseline", "candidate"))
    receipt["ended_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    print(json.dumps(receipt, indent=2), flush=True)
    raise SystemExit(0 if receipt["passed"] else 1)

if __name__ == "__main__":
    main()
