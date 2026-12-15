#!/usr/bin/env python3
"""Observe the unchanged 250 ms recovery control; never extend its deadline.

Run in a fresh interpreter for each frozen A/B/A package. This is a process-only
diagnostic using the existing deterministic worker, not a model benchmark.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def running(pid):
    path = Path(f"/proc/{pid}/stat")
    return path.exists() and path.read_text().split(") ", 1)[1][0] != "Z"


async def observe(args):
    assert "PURELINE_TEST_START_DELAY" not in os.environ, "no artificial startup-delay override"
    package = Path(args.package).resolve()
    assert sha(package / "downstream/process_pool.py") == args.pool_sha256
    assert sha(package / "tests/fake_pipeline_worker.py") == args.fixture_sha256
    sys.path.insert(0, str(package))
    from downstream import process_pool as module

    began = time.monotonic()
    events = []
    def record(kind, **values):
        assert len(events) < 128, "diagnostic event bound"
        events.append({"kind": kind, "ms": round((time.monotonic() - began) * 1000, 3), **values})

    original_spawn = asyncio.create_subprocess_exec
    original_read = module.read_async_message
    async def spawning(*values, **kwargs):
        started = time.monotonic()
        record("spawn-begin")
        result = await original_spawn(*values, **kwargs)
        record("spawn-return", pid=result.pid, duration_ms=round((time.monotonic()-started)*1000, 3))
        return result
    async def reading(stream):
        started = time.monotonic()
        record("read-begin")
        try:
            result = await original_read(stream)
        except BaseException as error:
            record("read-failure", category=type(error).__name__, duration_ms=round((time.monotonic()-started)*1000, 3))
            raise
        record("read-return", ready=isinstance(result, dict) and result.get("ready") is True,
               duration_ms=round((time.monotonic()-started)*1000, 3))
        return result
    asyncio.create_subprocess_exec = spawning
    module.read_async_message = reading
    pool = module.BoundedProcessPool(
        [sys.executable, str(package / "tests/fake_pipeline_worker.py")],
        workers=1, queued=1, timeout=0.25,
    )
    report = {"schema": 1, "phase": args.phase, "created_utc": datetime.now(timezone.utc).isoformat(),
        "actual_models": False, "actual_processes": True, "request_timeout_seconds": 0.25,
        "harness_sha256": sha(__file__),
        "source_sha256": {name: sha(package / name) for name in
            ["downstream/process_pool.py", "downstream/worker_protocol.py", "tests/fake_pipeline_worker.py"]},
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "loadavg_before": os.getloadavg()}, "passed": False, "events": events}
    try:
        record("warm-begin")
        await pool.warm_up(timeout=5)
        old_pid = pool.workers[0].process.pid
        record("warm-ready", pid=old_pid)
        started = time.monotonic()
        try:
            await pool.inspect(b"sleep:30", "image/png")
            raise AssertionError("original deadline was not enforced")
        except module.InspectionTimeout:
            record("initial-request-timeout", elapsed_ms=round((time.monotonic()-started)*1000, 3))
        assert time.monotonic()-started < 1.5 and not running(old_pid)
        report["initial_worker_reaped"] = True
        started = time.monotonic()
        record("recovery-request-begin")
        try:
            result = await pool.inspect(b"recovered", "image/png")
            assert result["pid"] != old_pid
            report["passed"] = True
            record("recovery-request-result", pid=result["pid"], elapsed_ms=round((time.monotonic()-started)*1000, 3))
        except module.InspectionTimeout:
            record("recovery-request-timeout", elapsed_ms=round((time.monotonic()-started)*1000, 3))
            report["failure"] = "unchanged-250ms-recovery-request-deadline"
            report["metrics_at_failure"] = dict(pool.metrics)
            # Observation only: the failed request stays failed. Do not submit
            # another request or alter the request/recovery timeout to pass it.
            deadline = time.monotonic() + 2.0
            while pool.available.empty() and time.monotonic() < deadline:
                await asyncio.sleep(0.005)
            record("post-failure-readiness-observation", ready=not pool.available.empty())
        report["metrics_before_close"] = dict(pool.metrics)
    except BaseException as error:
        report["failure"] = type(error).__name__
        record("diagnostic-failure", category=type(error).__name__)
    finally:
        await pool.close()
        record("closed", admitted=pool.admitted, active=pool.metrics["active"],
               all_workers_reaped=all(worker.process is None for worker in pool.workers))
        asyncio.create_subprocess_exec = original_spawn
        module.read_async_message = original_read
        report["environment"]["loadavg_after"] = os.getloadavg()
        report["finished_utc"] = datetime.now(timezone.utc).isoformat()
        report["elapsed_ms"] = round((time.monotonic()-began)*1000, 3)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", required=True)
    parser.add_argument("--pool-sha256", required=True)
    parser.add_argument("--fixture-sha256", required=True)
    parser.add_argument("--phase", choices=["baseline-before", "candidate", "baseline-after"], required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output)
    assert not output.exists(), "preserve every prior receipt"
    result = asyncio.run(observe(args))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
