#!/usr/bin/env python3
"""Fair admission and shared verdict ownership with real worker processes."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from downstream.fair_admission import (
    FairAdmission, AdmissionFull, AdmissionCancelled, AdmissionTimeout,
)
from downstream.process_pool import BoundedProcessPool, InspectionTimeout, InspectionFailure, QueueCapacityExceeded

COMMAND = [sys.executable, str(HERE / "tests/fake_pipeline_worker.py")]
rows = []


async def wait_until(predicate):
    for _ in range(200):
        if predicate():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("condition did not become true")


async def main():
    admission = FairAdmission(2)
    order = []
    async def request(index):
        await admission.acquire(str(index), "page", timeout=3)
        order.append(index)
        await asyncio.sleep(0.001)
        admission.release(str(index))
    await asyncio.gather(*(request(i) for i in range(200)))
    assert order == list(range(200))
    assert not admission.active and not admission.pending
    assert admission.metrics["peak_active"] == 2
    rows.append({"id": "200-payload-free-waiters-finish", "completed": 200,
                 "metrics": dict(admission.metrics)})

    admission = FairAdmission(1)
    assert admission.try_acquire("held", "holder")
    order = []
    async def fair(key, owner):
        await admission.acquire(key, owner, timeout=2)
        order.append(key)
        admission.release(key)
    tasks = [asyncio.create_task(fair(k, o)) for k, o in
             [("a1", "a"), ("a2", "a"), ("a3", "a"), ("b1", "b"), ("b2", "b")]]
    await asyncio.sleep(0)
    assert not admission.try_acquire("overtake", "c")
    admission.release("held")
    await asyncio.gather(*tasks)
    assert order == ["a1", "b1", "a2", "b2", "a3"], order
    rows.append({"id": "connection-round-robin-no-overtaking", "order": order})

    admission = FairAdmission(1, maximum_waiters=2)
    assert admission.try_acquire("held", "a")
    first = asyncio.create_task(admission.acquire("first", "b", timeout=1))
    second = asyncio.create_task(admission.acquire("second", "b", timeout=1))
    await asyncio.sleep(0)
    try:
        await admission.acquire("overflow", "c", timeout=1)
        raise AssertionError("waiter bound ignored")
    except AdmissionFull:
        pass
    admission.cancel_owner("b")
    values = await asyncio.gather(first, second, return_exceptions=True)
    assert all(isinstance(x, AdmissionCancelled) for x in values)
    admission.release("held")
    admission.release("held")
    assert not admission.active and not admission.pending and not admission.owners
    rows.append({"id": "waiter-bound-disconnect-and-idempotent-release", "passed": True})

    admission = FairAdmission(1)
    assert admission.try_acquire("held", "a")
    try:
        await admission.acquire("expired", "b", timeout=0.01)
        raise AssertionError("queue deadline ignored")
    except AdmissionTimeout:
        pass
    assert not admission.pending
    admission.release("held")
    assert not admission.active
    rows.append({"id": "waiter-timeout-removes-future-and-owner", "passed": True})

    admission = FairAdmission(1)
    assert admission.try_acquire("held", "a")
    waiting = asyncio.create_task(admission.acquire("race", "b", timeout=1))
    await asyncio.sleep(0)
    admission.release("held")
    admission.cancel("race")  # grant delivered, waiting coroutine not resumed
    result = (await asyncio.gather(waiting, return_exceptions=True))[0]
    assert isinstance(result, AdmissionCancelled)
    assert not admission.active and not admission.pending
    rows.append({"id": "reset-after-grant-never-resurrects-lease", "passed": True})

    pool = BoundedProcessPool(COMMAND, workers=2, queued=8, timeout=2)
    await pool.warm_up(timeout=5)
    answers = await asyncio.gather(*(pool.inspect(b"sleep:0.04", "image/png") for _ in range(100)))
    assert len(answers) == 100 and pool.metrics["completed"] == 1
    assert pool.metrics["coalesced"] == 99 and pool.admitted == 0 and not pool.inflight
    cached = await pool.inspect(b"sleep:0.04", "image/png")
    assert cached["cache_hit"] and pool.metrics["completed"] == 1
    await pool.inspect(b"sleep:0.04", "image/jpeg")
    assert pool.metrics["completed"] == 2
    rows.append({"id": "100-identical-requests-one-verdict-mime-scoped", "metrics": dict(pool.metrics)})
    await pool.close()

    pool = BoundedProcessPool(COMMAND, workers=1, queued=1, timeout=2)
    await pool.warm_up(timeout=5)
    leader = asyncio.create_task(pool.inspect(b"sleep:0.15", "image/png"))
    follower = asyncio.create_task(pool.inspect(b"sleep:0.15", "image/png"))
    await wait_until(lambda: pool.metrics["active"] == 1 and pool.metrics["coalesced"] == 1)
    pid = pool.workers[0].process.pid
    leader.cancel()
    cancelled, allowed = await asyncio.gather(leader, follower, return_exceptions=True)
    assert isinstance(cancelled, asyncio.CancelledError)
    assert allowed["pid"] == pid and pool.metrics["completed"] == 1 and pool.admitted == 0
    rows.append({"id": "disconnected-leader-preserves-live-follower", "passed": True})
    await pool.close()

    pool = BoundedProcessPool(COMMAND, workers=1, queued=1, timeout=2)
    await pool.warm_up(timeout=5)
    first = asyncio.create_task(pool.inspect(b"sleep:0.1", "image/png", timeout=0.02))
    second = asyncio.create_task(pool.inspect(b"sleep:0.1", "image/png", timeout=0.3))
    a, b = await asyncio.gather(first, second, return_exceptions=True)
    assert isinstance(a, InspectionTimeout) and b["decision"]["action"] == "allow"
    assert pool.metrics["completed"] == 1 and pool.admitted == 0
    rows.append({"id": "subscriber-deadlines-independent", "passed": True})
    await pool.close()

    pool = BoundedProcessPool(COMMAND, workers=1, queued=1, timeout=2)
    await pool.warm_up(timeout=5)
    a = asyncio.create_task(pool.inspect(b"sleep:30", "image/png"))
    b = asyncio.create_task(pool.inspect(b"sleep:30", "image/png"))
    await wait_until(lambda: pool.metrics["active"] == 1 and pool.metrics["coalesced"] == 1)
    cancelled_pid = pool.workers[0].process.pid
    a.cancel(); b.cancel()
    results = await asyncio.gather(a, b, return_exceptions=True)
    assert all(isinstance(x, asyncio.CancelledError) for x in results)
    # A different process may now be warming proactively; the cancelled one
    # must still have been reaped and no inspection lease may survive.
    assert not Path(f"/proc/{cancelled_pid}").exists() and not pool.inflight and pool.admitted == 0
    assert not pool.cache
    rows.append({"id": "last-subscriber-cancel-reaps-worker", "passed": True})
    await pool.close()

    pool = BoundedProcessPool(COMMAND, workers=1, queued=1, timeout=2,
                              result_cache_bytes=900, result_cache_entries=2)
    await pool.warm_up(timeout=5)
    for body in [b"one", b"two", b"three", b"four"]:
        await pool.inspect(body, "image/png")
    assert pool.cache_bytes <= 900 and len(pool.cache) <= 2
    assert pool.metrics["parent_cache_evictions"] >= 2
    for _ in range(2):
        try:
            await pool.inspect(b"crash", "image/png")
            raise AssertionError("failed verdict cached as allow")
        except InspectionFailure:
            pass
    assert pool.metrics["failed"] == 2
    rows.append({"id": "cache-byte-entry-bounds-and-failure-not-cached", "passed": True})
    await pool.close()

    pool = BoundedProcessPool(COMMAND, workers=1, queued=1, timeout=2)
    await pool.warm_up(timeout=5)
    tasks = [asyncio.create_task(pool.inspect(b"sleep:0.1|" + str(i).encode(), "image/png"))
             for i in range(100)]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    assert sum(isinstance(x, QueueCapacityExceeded) for x in results) == 98
    assert pool.metrics["peak_admitted"] == 2 and not pool.inflight
    rows.append({"id": "distinct-work-stays-bounded-before-task-creation", "passed": True})
    await pool.close()

    report = {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
              "passed": True, "cases": len(rows), "real_processes": True,
              "actual_models": False, "accuracy_samples_added": 0, "rows": rows,
              "sources": {name: hashlib.sha256((HERE / "downstream" / name).read_bytes()).hexdigest()
                          for name in ["fair_admission.py", "process_pool.py"]}}
    evidence = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "queue-admission-v7.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
