#!/usr/bin/env python3
"""Recovery, truthful readiness, and shutdown with actual bounded subprocesses."""
import asyncio
from contextlib import contextmanager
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
from downstream.process_pool import BoundedProcessPool, InspectionTimeout


def ready(pool):
    return (not pool.closed and bool(pool.workers) and all(
        w.ready_info and w.process is not None and w.process.returncode is None and not w.poisoned
        for w in pool.workers))


def events(root):
    path = root / "events.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def configure(root, **value):
    path = root / "control-next.json"
    path.write_text(json.dumps(value))
    path.replace(root / "control.json")


def gone(pid):
    return not Path(f"/proc/{pid}").exists()


async def until(predicate, timeout=3):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= end:
            raise AssertionError("bounded recovery condition did not become true")
        await asyncio.sleep(0.005)


@contextmanager
def fixture(**settings):
    with tempfile.TemporaryDirectory(prefix="pureline-recovery-controls-") as directory:
        root = Path(directory)
        configure(root, mode="ready")
        command = [sys.executable, str(HERE / "tests/recovery_pipeline_worker.py"), str(root)]
        pool = BoundedProcessPool(command, recovery_timeout=1, recovery_backoff=0.03,
                                  recovery_cooldown=0.2, **settings)
        yield root, pool
        trace = events(root)
        assert not any(e["event"] == "slot_overlap" for e in trace), trace
        assert not any(e.get("previous_pid_exists") for e in trace), trace
        assert all(gone(e["pid"]) for e in trace if e["event"] == "spawn"), trace


async def cancel_active(pool, count):
    tasks = [asyncio.create_task(pool.inspect(f"hang:{i}".encode(), "image/png")) for i in range(count)]
    await until(lambda: pool.metrics["active"] == count)
    old = [w.process.pid for w in pool.workers]
    for task in tasks:
        task.cancel()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    assert all(isinstance(value, asyncio.CancelledError) for value in results)
    assert all(gone(pid) for pid in old)
    return old


async def main():
    rows = []
    with fixture(workers=2, queued=2, timeout=2) as (root, pool):
        try:
            await pool.warm_up(timeout=3)
            await pool.inspect(b"cached-verdict", "image/png")
            configure(root, mode="gate", permit_ready=False)
            old = await cancel_active(pool, 2)
            await until(lambda: sum(e["event"] == "spawn" for e in events(root)) == 4)
            assert not ready(pool) and pool.available.empty()
            assert all(w.ready_info is None for w in pool.workers)
            assert len(pool._recoveries) == 2 and pool.admitted == 0 and not pool.inflight
            for _ in range(20):
                assert (await pool.inspect(b"cached-verdict", "image/png"))["cache_hit"]
            assert not ready(pool) and pool.metrics["recovery_attempts"] == 2
            configure(root, mode="ready", permit_ready=True)
            # No image request is made to cause either worker to restart.
            await until(lambda: ready(pool) and not pool._recoveries)
            assert pool.available.qsize() == 2 and pool.metrics["recovery_successes"] == 2
            assert sum(e["event"] == "inspect" for e in events(root)) <= 3
            rows.append({"id": "cancel-all-recovers-without-new-images", "old_pids_reaped": len(old),
                         "ready_only_after_ack": True, "peak_recovering": pool.metrics["peak_recovering"],
                         "worker_processes": len(pool.workers), "inspections_after_cancellation": 0})
            rows.append({"id": "cache-only-traffic-does-not-hide-unready-workers", "cache_hits": 20,
                         "false_readiness_before_ack": False, "extra_recovery_attempts": 0})
        finally:
            await pool.close()

    with fixture(workers=1, queued=1, timeout=0.1, coalesce=False) as (root, pool):
        try:
            await pool.warm_up(timeout=3)
            old = pool.workers[0].process.pid
            try:
                await pool.inspect(b"hang:deadline", "image/png")
                raise AssertionError("deadline ignored")
            except InspectionTimeout:
                pass
            await until(lambda: ready(pool) and not pool._recoveries)
            assert gone(old) and pool.available.qsize() == 1
            rows.append({"id": "deadline-recovers-without-new-images", "recovered": True,
                         "admitted_after": pool.admitted})
        finally:
            await pool.close()

    with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        try:
            await pool.warm_up(timeout=3)
            await pool.inspect(b"cached-verdict", "image/png")
            configure(root, mode="exit")
            await cancel_active(pool, 1)
            await until(lambda: pool.metrics["recovery_exhausted"] == 1 and not pool._recoveries)
            assert pool.metrics["recovery_attempts"] == 2 and pool.metrics["recovery_failures"] == 2
            assert pool.available.empty() and not ready(pool)
            count = len([e for e in events(root) if e["event"] == "spawn"])
            for _ in range(20):
                assert (await pool.inspect(b"cached-verdict", "image/png"))["cache_hit"]
            assert len([e for e in events(root) if e["event"] == "spawn"]) == count
            await asyncio.sleep(0.23)
            assert pool.metrics["recovery_attempts"] == 2  # no idle busy retry loop
            configure(root, mode="gate", permit_ready=False)
            try:
                await pool.inspect(b"expired", "image/png", timeout=0)
                raise AssertionError("expired request accepted")
            except InspectionTimeout:
                pass
            assert pool.metrics["recovery_attempts"] == 2 and not pool._recoveries
            assert (await pool.inspect(b"cached-verdict", "image/png"))["cache_hit"]
            await until(lambda: pool.metrics["recovery_attempts"] == 3)
            assert not ready(pool) and pool.available.empty()
            configure(root, mode="ready", permit_ready=True)
            await until(lambda: ready(pool) and not pool._recoveries)
            rows.append({"id": "failed-recovery-bounded-and-request-retry-after-cooldown",
                         "failed_attempts": 2, "attempts_during_cooldown": 0,
                         "idle_automatic_attempts_after_exhaustion": 0,
                         "expired_request_starts": 0, "cache_hit_triggered_controlled_retry": True})
        finally:
            await pool.close()

    with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        pool.recovery_timeout = 0.05
        try:
            await pool.warm_up(timeout=3)
            configure(root, mode="hang")
            began = time.monotonic()
            await cancel_active(pool, 1)
            await until(lambda: pool.metrics["recovery_exhausted"] == 1 and not pool._recoveries)
            assert pool.workers[0].process is None and pool.workers[0].ready_info is None
            assert pool.metrics["recovery_attempts"] == 2 and not ready(pool)
            elapsed = time.monotonic() - began
            assert elapsed < 1.5
            rows.append({"id": "startup-ack-deadline-reaps-each-failed-child",
                         "attempts": 2, "elapsed_ms": round(elapsed * 1000), "ready": False})
        finally:
            await pool.close()

    with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        original = asyncio.create_subprocess_exec
        created, release = asyncio.Event(), asyncio.Event()
        spawned = []
        async def delayed_spawn(*args, **kwargs):
            process = await original(*args, **kwargs)
            spawned.append(process.pid)
            created.set()
            await release.wait()
            return process
        try:
            await pool.warm_up(timeout=3)
            configure(root, mode="gate", permit_ready=False)
            asyncio.create_subprocess_exec = delayed_spawn
            await cancel_active(pool, 1)
            await asyncio.wait_for(created.wait(), 2)
            closing = asyncio.create_task(pool.close())
            await asyncio.sleep(0.02)
            assert not closing.done()  # ownership retained until creation is resolved
            release.set()
            await asyncio.wait_for(closing, 2)
            assert pool.closed and not pool._recoveries and all(gone(pid) for pid in spawned)
            assert all(w.process is None and w.ready_info is None for w in pool.workers)
            rows.append({"id": "shutdown-during-recovery-spawn-retains-and-reaps-child",
                         "spawned_during_race": len(spawned), "all_reaped": True})
        finally:
            release.set()
            asyncio.create_subprocess_exec = original
            await pool.close()

    with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        pool.recovery_backoff = 0.5
        try:
            await pool.warm_up(timeout=3)
            configure(root, mode="exit")
            await cancel_active(pool, 1)
            await until(lambda: pool.metrics["recovery_failures"] == 1)
            before = pool.metrics["recovery_attempts"]
            pool.close_now()
            await asyncio.sleep(0.06)
            await pool.close()
            assert pool.metrics["recovery_attempts"] == before and not ready(pool)
            rows.append({"id": "close-now-during-backoff-prevents-respawn", "new_attempts": 0})
        finally:
            await pool.close()

    with fixture(workers=1, queued=0, timeout=2, coalesce=False) as (root, pool):
        try:
            configure(root, mode="gate", permit_ready=False)
            request = asyncio.create_task(pool.inspect(b"request", "image/png"))
            await until(lambda: pool.workers[0].process is not None)
            pid = pool.workers[0].process.pid
            await pool.close()
            value = (await asyncio.gather(request, return_exceptions=True))[0]
            assert isinstance(value, asyncio.CancelledError) and gone(pid)
            assert pool.admitted == 0 and not pool._inspection_tasks
            rows.append({"id": "shutdown-owns-noncoalesced-startup-inspection", "reaped": True})
        finally:
            await pool.close()

    report = {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
              "passed": True, "cases": len(rows), "actual_processes": True, "actual_models": False,
              "source_sha256": hashlib.sha256((HERE / "downstream/process_pool.py").read_bytes()).hexdigest(),
              "rows": rows}
    destination = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "process-recovery-v1.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
