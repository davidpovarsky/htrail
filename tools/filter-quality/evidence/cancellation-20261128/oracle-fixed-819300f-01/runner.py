#!/usr/bin/env python3
"""One bounded, sequential no-model process-control receipt on the owned host."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

SOURCE = "819300fd0b6a77d3970e96bbde372ba6f8d38dbb"
BASELINE = "168dfed8b72bce5a0d9b969759a9ea035a7f8627"
WORKTREE = Path("/mnt/development/projects/pureline-cancellation-20261128")
PACKAGE = WORKTREE / "tools/filter-quality"
OUTPUT = Path(sys.argv[1]).resolve()
assert OUTPUT.is_relative_to(PACKAGE / "evidence/cancellation-20261128")
assert subprocess.check_output(["git", "-C", str(WORKTREE), "rev-parse", "HEAD"], text=True).strip() == SOURCE


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


cgroup_line = next(line for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::"))
CGROUP = Path("/sys/fs/cgroup") / cgroup_line[3:].lstrip("/")
assert "pureline-cancel-controls-20261128-01.service" in str(CGROUP)


def resources():
    values = {}
    for name in ["memory.current", "memory.peak", "memory.events", "cpu.stat", "pids.current", "pids.peak"]:
        path = CGROUP / name
        if path.exists():
            values[name] = path.read_text().strip()
    return values


report = {"schema": 1, "source_commit": SOURCE, "baseline_commit": BASELINE,
    "runner_sha256": sha(__file__), "started_utc": datetime.now(timezone.utc).isoformat(),
    "actual_models": False, "actual_processes": True, "request_timeout_changed": False,
    "python": platform.python_version(), "platform": platform.platform(), "phases": [],
    "cgroup": str(CGROUP), "bounds": {"CPUQuota": "100%", "MemoryMax": "512M", "RuntimeMaxSec": 90,
                                    "OOMScoreAdjust": 700}, "resources_before": resources()}


def save():
    (OUTPUT / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")


def run(name, command):
    log = OUTPUT / (name + ".log")
    entry = {"name": name, "started_utc": datetime.now(timezone.utc).isoformat(), "command": command}
    report["phases"].append(entry)
    save()
    started = time.monotonic()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PURELINE_EVIDENCE_DIR=str(OUTPUT / "controls"))
    env.pop("PURELINE_TEST_START_DELAY", None)
    with log.open("w") as stream:
        try:
            result = subprocess.run(command, cwd=PACKAGE, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=20)
            entry["exit_code"] = result.returncode
        except subprocess.TimeoutExpired:
            entry["exit_code"] = 124
            stream.write("\nOwned phase watchdog expired; preserved as failure.\n")
    entry.update(elapsed_ms=round((time.monotonic()-started)*1000, 3), log_sha256=sha(log), resources=resources())
    # No other project process may belong to this dedicated transient unit.
    other = [int(pid) for pid in (CGROUP / "cgroup.procs").read_text().split() if int(pid) != os.getpid()]
    entry["retained_unit_pids_after_phase"] = other
    save()
    if other:
        report["stopped"] = "owned phase left child processes; unit teardown must reap them"
        save()
        raise RuntimeError(report["stopped"])


try:
    for script in ["check_cancellation.py", "check_process_bounds.py", "check_process_recovery.py"]:
        run(script, [sys.executable, str(PACKAGE / script)])
    with tempfile.TemporaryDirectory(prefix="pureline-frozen-recovery-baseline-") as directory:
        baseline = Path(directory)
        for relative in ["downstream/process_pool.py", "downstream/worker_protocol.py", "tests/fake_pipeline_worker.py"]:
            data = subprocess.check_output(["git", "-C", str(WORKTREE), "show", BASELINE + ":tools/filter-quality/" + relative])
            destination = baseline / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        for phase, package in [("baseline-before", baseline), ("candidate", PACKAGE), ("baseline-after", baseline)]:
            run(phase, [sys.executable, str(PACKAGE / "diagnose_recovery_deadline.py"),
                "--package", str(package), "--phase", phase,
                "--pool-sha256", sha(package / "downstream/process_pool.py"),
                "--fixture-sha256", sha(package / "tests/fake_pipeline_worker.py"),
                "--output", str(OUTPUT / (phase + ".json"))])
    report["passed"] = len(report["phases"]) == 6 and all(row["exit_code"] == 0 for row in report["phases"])
except BaseException as error:
    report["passed"] = False
    report["failure_category"] = type(error).__name__
    report["failure_detail"] = str(error)[:500]
finally:
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    report["resources_after"] = resources()
    save()
print(json.dumps({"passed": report.get("passed"), "phases": len(report["phases"]), "output": str(OUTPUT)}))
raise SystemExit(0 if report.get("passed") else 1)
