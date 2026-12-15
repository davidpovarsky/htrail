#!/usr/bin/env python3
"""Matched-token and actual child-process cancellation/ownership controls."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from downstream.cancellation import (CancellationController, CancellableORTSession,
                                     InspectionCancelled, WorkerControlFault)
from downstream.process_pool import BoundedProcessPool, InspectionTimeout, InspectionFailure, InspectionRejected
from downstream.worker_protocol import encode_message

rows = []


def trace(root):
    path = root / "events.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def running(pid):
    path = Path(f"/proc/{pid}/stat")
    return path.exists() and path.read_text().split(") ", 1)[1][0] != "Z"


async def until(predicate, timeout=3):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= end:
            raise AssertionError("condition deadline expired")
        await asyncio.sleep(0.002)


@asynccontextmanager
async def fixture(**options):
    with tempfile.TemporaryDirectory(prefix="pureline-cancel-ack-") as directory:
        root = Path(directory)
        pool = BoundedProcessPool([sys.executable, str(HERE / "tests/cancellable_pipeline_worker.py"), str(root)],
            recovery_backoff=0.01, recovery_cooldown=0.02, **options)
        try:
            await pool.warm_up(timeout=3)
            yield root, pool
        finally:
            await pool.close()
            assert pool.admitted == 0 and pool.metrics["retained_request_bytes"] == 0
            assert not pool._draining and not pool._inspection_tasks
            assert not pool._drain_leases and not pool._exchanges
            assert all(not running(event["pid"]) for event in trace(root) if event["kind"] == "spawn")


def token_controls():
    generation = "a" * 32
    controller = CancellationController(generation)
    controller.cancel({"type": "cancel", "generation": generation, "id": 1})
    try:
        with controller.inspection(generation, 1):
            raise AssertionError("early cancellation not applied")
    except InspectionCancelled:
        pass
    with controller.inspection(generation, 2) as token:
        controller.cancel({"type": "cancel", "generation": generation, "id": 1})
        token.checkpoint()  # The prior ID cannot cancel this request.
        try:
            controller.cancel({"type": "cancel", "generation": "b" * 32, "id": 2})
            raise AssertionError("wrong generation accepted")
        except ValueError:
            pass
        token.checkpoint()
    for identity in [(generation, 2), (generation, True), ("b" * 32, 3)]:
        try:
            with controller.inspection(*identity):
                raise AssertionError("bad identity accepted")
        except WorkerControlFault:
            pass
    rows.append({"id": "pending-stale-duplicate-generation-and-boolean-token-controls", "passed": True})


async def main():
    token_controls()
    async with fixture(workers=1, queued=1, timeout=0.06, cancel_ack_timeout=0.8) as (root, pool):
        pid = pool.workers[0].process.pid
        began = time.monotonic()
        try:
            await pool.inspect(b"cleanup:0.22", "image/png")
            raise AssertionError("deadline ignored")
        except InspectionTimeout:
            pass
        elapsed = time.monotonic() - began
        assert elapsed < 0.16
        assert pool.admitted == 1 and pool.available.empty() and pool.metrics["retained_request_bytes"] > 0
        assert len(pool._draining) == 1 and not pool.cache
        await until(lambda: not pool._draining)
        assert pool.admitted == 0 and pool.available.qsize() == 1 and pool.metrics["retained_request_bytes"] == 0
        result = await pool.inspect(b"next", "image/png")
        assert result["response"]["fixturePid"] == pid and pool.workers[0].spawn_count == 1
        assert result["response"]["distinctOptions"] == 2 and not pool.metrics["cancel_hard_fallbacks"]
        rows.append({"id": "client-deadline-precedes-safe-drain-and-same-process-reuse", "client_ms": round(elapsed*1000, 3),
            "retained_until_ack": True, "models_reloaded": 0, "fresh_options": 2})

    async with fixture(workers=1, queued=2, timeout=2) as (root, pool):
        pid = pool.workers[0].process.pid
        first = asyncio.create_task(pool.inspect(b"run:0.12", "image/png"))
        second = asyncio.create_task(pool.inspect(b"run:0.12", "image/png"))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        first.cancel()
        assert isinstance((await asyncio.gather(first, return_exceptions=True))[0], asyncio.CancelledError)
        result = await second
        assert result["response"]["fixturePid"] == pid and not pool.metrics["cancel_requests"]
        assert result["response"]["fixtureCalls"] == 1
        assert (await pool.inspect(b"run:0.12", "image/png"))["cache_hit"]
        rows.append({"id": "single-subscriber-cancel-preserves-shared-verdict", "worker_cancel_requests": 0, "computations": 1})

    async with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        tasks = [asyncio.create_task(pool.inspect(b"run:30", "image/png")) for _ in range(2)]
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        for task in tasks:
            task.cancel()
        values = await asyncio.gather(*tasks, return_exceptions=True)
        assert all(isinstance(value, asyncio.CancelledError) for value in values)
        await until(lambda: not pool._draining)
        assert pool.metrics["cancel_requests"] == 1 and pool.metrics["cancel_terminal_acks"] == 1
        assert not pool.cache and pool.admitted == 0 and pool.workers[0].spawn_count == 1
        rows.append({"id": "last-subscriber-only-cancels-one-owned-job", "cancel_requests": 1, "partial_cache_entries": 0})

    for command in [b"ignore:30", b"descendant:30", b"bad-ack:30"]:
        async with fixture(workers=1, queued=1, timeout=0.06, cancel_ack_timeout=0.04) as (root, pool):
            pid = pool.workers[0].process.pid; generation = pool.workers[0].generation
            try:
                await pool.inspect(command, "image/png")
                raise AssertionError("deadline ignored")
            except InspectionTimeout:
                pass
            await until(lambda: not pool._draining and pool.available.qsize() == 1)
            assert not running(pid) and pool.metrics["cancel_hard_fallbacks"] == 1
            assert pool.workers[0].generation != generation
            assert all(not running(e["child"]) for e in trace(root) if e["kind"] == "descendant")
            assert (await pool.inspect(b"next", "image/png"))["response"]["fixturePid"] != pid
            rows.append({"id": command.decode().split(":")[0]+"-hard-fallback", "old_generation_rejected": True,
                "worker_and_descendants_reaped": True})

    async with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        pid = pool.workers[0].process.pid
        try:
            await pool.inspect(b"reject", "image/png")
            raise AssertionError("bounded rejection accepted")
        except InspectionRejected:
            pass
        assert (await pool.inspect(b"next", "image/png"))["response"]["fixturePid"] == pid
        assert pool.workers[0].spawn_count == 1
        rows.append({"id": "typed-bounded-input-rejection-keeps-warm-worker", "models_reloaded": 0})

    for command in [b"fatal", b"provider-error-cancel-text", b"stale-id", b"stale-generation", b"boolean-id", b"unknown-rejection"]:
        async with fixture(workers=1, queued=1, timeout=2) as (root, pool):
            pid = pool.workers[0].process.pid
            try:
                await pool.inspect(command, "image/png")
                raise AssertionError("fatal response accepted")
            except InspectionFailure:
                pass
            assert not running(pid)
            await until(lambda: pool.available.qsize() == 1)
            assert (await pool.inspect(b"next", "image/png"))["response"]["fixturePid"] != pid
            rows.append({"id": command.decode()+"-is-fatal", "no_exception_string_guessing": True})

    async with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        pid = pool.workers[0].process.pid
        await pool.inspect(b"duplicate", "image/png")
        try:
            await pool.inspect(b"different-image", "image/png")
            raise AssertionError("prior response reused for another input")
        except InspectionFailure:
            pass
        assert not running(pid)
        rows.append({"id": "duplicate-terminal-cannot-be-next-request-result", "stale_response_delivered": False})

    async with fixture(workers=2, queued=1, timeout=2, cancel_ack_timeout=0.8) as (root, pool):
        tasks = [asyncio.create_task(pool.inspect(command, "image/png"))
                 for command in [b"cleanup:0.25", b"cleanup:0.3"]]
        await until(lambda: sum(e["kind"] == "call" for e in trace(root)) == 2)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        assert len(pool._draining) == 2 and pool.metrics["peak_draining"] == 2
        await pool.close()
        assert pool.metrics["draining"] == 0 and pool.metrics["retained_request_bytes"] == 0
        rows.append({"id": "shutdown-owns-all-drains-with-worker-count-bound", "peak_draining": 2, "leaked_bytes": 0})

    async with fixture(workers=1, queued=0, timeout=2) as (root, pool):
        closings = []
        original = pool._defer_cancel
        def close_before_drain_step(*args):
            # Queue close first, then create the drain task. close cancels the
            # latter before its coroutine can execute even one instruction.
            closings.append(asyncio.create_task(pool.close()))
            return original(*args)
        pool._defer_cancel = close_before_drain_step
        task = asyncio.create_task(pool.inspect(b"run:30", "image/png"))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.gather(*closings)
        assert pool.admitted == 0 and pool.metrics["active"] == 0
        assert pool.metrics["retained_request_bytes"] == 0
        assert not pool._draining and not pool._drain_leases and not pool._exchanges
        rows.append({"id": "close-before-drain-first-step-releases-explicit-lease-and-reader", "leaked_bytes": 0})

    report = {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(), "passed": True,
        "actual_processes": True, "actual_models": False, "cases": len(rows), "rows": rows,
        "source_sha256": {name: hashlib.sha256((HERE / "downstream" / name).read_bytes()).hexdigest()
            for name in ["process_pool.py", "cancellation.py", "worker_service.py", "worker_protocol.py"]}}
    destination = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "cancellation-ack-v1.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
