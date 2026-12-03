#!/usr/bin/env python3
"""Root-reviewed one-shot unit launcher and external terminal receipt, no models."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    args = parser.parse_args()
    assert hashlib.sha256(args.plan.read_bytes()).hexdigest() == args.plan_sha256
    plan = json.loads(args.plan.read_text())
    lab = Path(plan["output"]).parent
    claim = {"at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
             "plan_sha256": args.plan_sha256, "unit": plan["unit"], "owner": "/root/network"}
    with (lab / "execution-start.json").open("x") as stream:
        json.dump(claim, stream, indent=2)
    command = ["systemd-run", "--unit=" + plan["unit"], "--wait", "--pipe", "--collect",
               "--property=User=ubuntu", "--property=Group=ubuntu", "--property=CPUQuota=150%",
               "--property=CPUQuotaPeriodSec=100ms", "--property=AllowedCPUs=0,1",
               "--property=MemoryMax=2147483648", "--property=MemorySwapMax=0", "--property=TasksMax=128",
               "--property=RuntimeMaxSec=90",
               "--property=TimeoutStopSec=5", "--property=KillMode=control-group",
               "--property=Restart=no", "--property=WorkingDirectory=" + plan["workspace"]]
    for name, value in plan["environment"].items():
        command.append("--setenv=" + name + "=" + value)
    command.extend([plan["python"], plan["driver"], "--plan", str(args.plan), "--plan-sha256", args.plan_sha256])
    launch = {"command": command, "started_at": claim["at"], "no_automatic_retry": True}
    try:
        result = subprocess.run(command, text=True, capture_output=True, timeout=115)
        launch.update(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
    except subprocess.TimeoutExpired as error:
        launch.update(error_type=type(error).__name__, driver_timeout=True)
        # Stop only this uniquely claimed unit, then retain the failure. A
        # controller timeout never licenses another initialization attempt.
        stopped = subprocess.run(["systemctl", "stop", plan["unit"]], text=True, capture_output=True, timeout=15)
        launch["owned_stop"] = {"returncode": stopped.returncode, "stdout": stopped.stdout, "stderr": stopped.stderr}
    finally:
        launch["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        (lab / "launch.json").write_text(json.dumps(launch, indent=2) + "\n")
    show = subprocess.run(["systemctl", "show", plan["unit"], "--no-pager",
        "--property=LoadState,ActiveState,SubState,MainPID,ControlGroup,Result,ExecMainStatus,MemoryPeak,CPUUsageNSec"],
        text=True, capture_output=True, timeout=10)
    properties = dict(line.split("=", 1) for line in show.stdout.splitlines() if "=" in line)
    cgroup = properties.get("ControlGroup") or "/system.slice/" + plan["unit"] + ".service"
    cgroup_path = Path("/sys/fs/cgroup") / cgroup.lstrip("/")
    cgroup_processes = (cgroup_path / "cgroup.procs").read_text().split() if cgroup_path.exists() else []
    owned = []
    needles = [str(Path(plan["workspace"]) / "tools/filter-quality/capacity_http_candidate" / name)
               for name in ("probe_capacity_http.py", "audited_worker.py", "capacity_probe_addon.py")]
    for item in Path("/proc").iterdir():
        if not item.name.isdigit():
            continue
        try:
            command_line = (item / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            if any(needle in command_line for needle in needles):
                owned.append({"pid": int(item.name), "command": command_line})
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
    terminal = {"schema": 1, "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "unit": plan["unit"], "show_returncode": show.returncode, "show_stderr": show.stderr,
                "properties": properties, "cgroup_path": str(cgroup_path), "cgroup_exists": cgroup_path.exists(),
                "cgroup_processes": cgroup_processes, "matching_processes": owned,
                "terminal": properties.get("MainPID", "0") == "0" and
                    properties.get("ActiveState") in ("inactive", "failed") and not cgroup_processes and not owned}
    (lab / "terminal.json").write_text(json.dumps(terminal, indent=2) + "\n")
    print(json.dumps({"launch_returncode": launch.get("returncode"), "terminal": terminal["terminal"],
                      "unit": plan["unit"], "model_retry": False}))
    return 0 if launch.get("returncode") == 0 and terminal["terminal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
