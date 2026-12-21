#!/usr/bin/env python3
"""Opt-in four-forward qualification; no network or production-model changes."""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sys
import time

PACKAGE = Path(__file__).resolve().parent
sys.path.insert(0, str(PACKAGE))
from downstream.process_pool import BoundedProcessPool


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def trace(root):
    path = root / "events.jsonl"
    if not path.exists():
        return []
    data = path.read_text()
    assert len(data) < 32768
    complete = data.rsplit("\n", 1)[0]
    return [json.loads(line) for line in complete.splitlines()]


async def until(predicate, timeout):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= end:
            raise AssertionError("diagnostic observation deadline")
        await asyncio.sleep(0.002)


async def finish_report(pool, report, output):
    # If the outer watchdog terminates a stuck close, it retains an explicitly
    # incomplete receipt instead of an earlier inference-only success.
    pending = {**report, "passed": False, "shutdown_pending": True}
    (output / "receipt-incomplete.json").write_text(json.dumps(pending, indent=2, allow_nan=False) + "\n")
    def emergency_close():
        try:
            pool.close_now()
        except BaseException as error:
            report["emergency_close_failure_category"] = type(error).__name__
    try:
        await pool.close()
    except BaseException as error:
        report["passed"] = False
        report["shutdown_failure"] = {"category": type(error).__name__, "detail": str(error)[:500]}
        emergency_close()
    report["metrics"] = dict(pool.metrics)
    report["admitted_after_close"] = pool.admitted
    report["all_workers_reaped"] = all(worker.process is None for worker in pool.workers)
    report["shutdown_ownership_empty"] = (pool.admitted == 0 and pool.metrics["active"] == 0
        and pool.metrics["retained_request_bytes"] == 0 and not pool._draining
        and not pool._drain_leases and not pool._exchanges and not pool._inspection_tasks
        and not pool._recoveries and not pool._warming_tasks)
    if not report["all_workers_reaped"] or not report["shutdown_ownership_empty"]:
        report["passed"] = False
        report.setdefault("shutdown_failure", {"category": "retained-process-or-owned-resource"})
        emergency_close()
    try:
        report["events"] = trace(output)
    except BaseException as error:
        report["passed"] = False
        report["trace_failure_category"] = type(error).__name__
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    (output / "receipt.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


async def qualify(plan_path, output):
    assert os.environ.get("PURELINE_ACTUAL_MODEL_QUALIFICATION") == "cancellation-ack-v1"
    assert not output.exists(), "preserve every prior run"
    plan = json.loads(plan_path.read_text())
    assert plan["schema"] == 1 and plan["actual_model_opt_in"] is True
    required = {"downstream/process_pool.py", "downstream/cancellation.py", "downstream/worker_service.py",
        "downstream/worker_protocol.py", "runtime_contract.py", "runtime-contract.json",
        "tests/real_ort_cancellation_worker.py", "qualify_real_ort_cancellation.py"}
    assert required <= set(plan["source_sha256"])
    for name, expected in plan["source_sha256"].items():
        path = (PACKAGE / name).resolve()
        assert path.is_relative_to(PACKAGE) and sha(path) == expected
    for entry in [plan["config"], plan["fixture"], *plan["model_assets"]]:
        assert sha(entry["path"]) == entry["sha256"]
    assert len(plan["model_assets"]) == 3
    assert 0 < Path(plan["fixture"]["path"]).stat().st_size <= 4_194_304
    output.mkdir(parents=True)
    report = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(), "passed": False,
        "actual_models": True, "quality_samples_added": 0, "filtering_verdicts": False,
        "plan_sha256": sha(plan_path), "source_sha256": plan["source_sha256"],
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "request_timeout_seconds": 18, "cancel_ack_timeout_seconds": 2,
        "maximum_real_forwards_including_warmup": 4, "maximum_model_loads": 1}
    pool = BoundedProcessPool([sys.executable, str(PACKAGE / "tests/real_ort_cancellation_worker.py"),
        str(plan_path), str(output)], workers=1, queued=0, timeout=18,
        coalesce=False, result_cache_bytes=0, cancel_ack_timeout=2)
    try:
        await pool.warm_up(timeout=45)
        worker = pool.workers[0]
        pid, generation = worker.process.pid, worker.generation
        baseline = await pool.inspect(b"baseline", "application/x-pureline-diagnostic")
        task = asyncio.create_task(pool.inspect(b"cancel", "application/x-pureline-diagnostic"))
        await until(lambda: any(e["kind"] == "run-start" and e.get("phase") == "cancel" for e in trace(output)), 18)
        await asyncio.sleep(0.020)
        assert not any(e["kind"] in {"run-return", "run-error"} and e.get("phase") == "cancel" for e in trace(output)), \
            "actual raw call completed before cancellation; preserve this unqualified result"
        cancel_ns = time.monotonic_ns()
        task.cancel()
        result = await asyncio.gather(task, return_exceptions=True)
        client_ms = (time.monotonic_ns()-cancel_ns)/1e6
        assert isinstance(result[0], asyncio.CancelledError)
        await until(lambda: not pool._draining, 2.25)
        report["client_cancel_return_ms"] = round(client_ms, 3)
        report["drain_observation_ms"] = round((time.monotonic_ns()-cancel_ns)/1e6, 3)
        events = trace(output)
        errors = [e for e in events if e["kind"] == "run-error" and e.get("phase") == "cancel"]
        assert len(errors) == 1 and errors[0]["terminate"] and errors[0]["monotonic_ns"] >= cancel_ns
        assert pool.metrics["cancel_requests"] == 1 and pool.metrics["cancel_terminal_acks"] == 1
        assert not pool.metrics["cancel_hard_fallbacks"] and worker.spawn_count == 1
        assert worker.process.pid == pid and worker.generation == generation and worker.ready_info
        assert pool.admitted == 0 and pool.metrics["active"] == 0 and pool.metrics["retained_request_bytes"] == 0
        assert not pool.cache and not pool._drain_leases
        after = await pool.inspect(b"after", "application/x-pureline-diagnostic")
        before_values, after_values = baseline["response"]["embedding"], after["response"]["embedding"]
        assert len(before_values) == len(after_values) == 512
        assert all(math.isfinite(value) for value in before_values + after_values)
        maximum_difference = max(abs(left-right) for left, right in zip(before_values, after_values, strict=True))
        assert maximum_difference == 0.0, "same CPU session must reproduce its frozen input exactly"
        assert baseline["response"]["input_sha256"] == after["response"]["input_sha256"]
        assert after["response"]["calls"] == 4 and after["response"]["options"] == 3
        assert worker.process.pid == pid and worker.generation == generation and worker.spawn_count == 1
        report.update(passed=True, pid=pid, generation=generation,
            maximum_embedding_absolute_difference=maximum_difference,
            baseline=baseline, after=after, raw_ort_interruption=True,
            actual_forwards_including_warmup=4, model_loads=1, fresh_request_options=3)
    except BaseException as error:
        report["failure_category"] = type(error).__name__
        report["failure_detail"] = str(error)[:500]
    finally:
        await finish_report(pool, report, output)
    print(json.dumps({key: report.get(key) for key in
        ["passed", "failure_category", "actual_forwards_including_warmup", "client_cancel_return_ms", "drain_observation_ms"]}))
    return 0 if report["passed"] else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    return asyncio.run(qualify(args.plan.resolve(), args.output.resolve()))


if __name__ == "__main__":
    raise SystemExit(main())
