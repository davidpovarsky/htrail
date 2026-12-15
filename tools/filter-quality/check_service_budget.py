#!/usr/bin/env python3
"""Immutable service clocks with actual synthetic child workers, never models.

Durations are scaled in the controls. Production policy remains 100/120/18/18
seconds; these cases exercise boundaries and ownership rather than benchmark CPU.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from downstream.service_budget import (ServiceBudget, ServicePolicy, ARRIVAL_KEY,
                                       DISPATCH_KEY, FINISH_KEY)
from downstream.fair_admission import FairAdmission, AdmissionTimeout
from downstream.process_pool import InspectionTimeout
from check_cancellation import fixture, trace, until

rows = []


def envelope(dispatch=1, finish=1.5, *, now=None):
    return ServicePolicy(dispatch, finish).start(now)


def empty(pool):
    assert pool.admitted == 0 and pool.metrics["active"] == 0
    assert pool.metrics["retained_request_bytes"] == 0
    assert not pool._owned_inspections and not pool._draining and not pool._drain_leases
    assert not pool._inspection_tasks and not pool._exchanges


def budget_validation():
    policy = ServicePolicy.reviewed({})
    assert policy == ServicePolicy(100, 120)
    original = policy.start(1000)
    metadata = {}
    original.store(metadata)
    original.store(metadata)
    assert ServiceBudget.load(metadata) == original
    assert original.acquisition_deadline(1001, 18) == 1019
    assert original.acquisition_deadline(1099, 18) == 1100
    rejected = 0
    for operation in [
        lambda: ServiceBudget(True, 1, 2),
        lambda: ServiceBudget(0, float("nan"), 1),
        lambda: ServiceBudget(2, 1, 3),
        lambda: ServiceBudget(0, 100, 120.001),
        lambda: ServiceBudget.load({ARRIVAL_KEY: 0}),
        lambda: ServiceBudget(1001, 1101, 1121).store(metadata),
        lambda: original.acquisition_deadline(1001, 19),
        lambda: ServicePolicy.reviewed({"image_dispatch_timeout_seconds": 101}),
        lambda: ServicePolicy(2, 1),
        lambda: ServicePolicy(float("inf"), float("inf")),
    ]:
        try:
            operation()
            raise AssertionError("invalid/renewed clock accepted")
        except ValueError:
            rejected += 1
    assert metadata == {ARRIVAL_KEY: 1000, DISPATCH_KEY: 1100, FINISH_KEY: 1120}
    rows.append({"id": "immutable-finite-reviewed-policy-and-acquisition-clamp",
                 "rejected_invalid_inputs": rejected, "passed": True})


async def admission_boundaries():
    admission = FairAdmission(1)
    assert admission.try_acquire("held", "first")
    pending = asyncio.create_task(admission.acquire("late", "second", timeout=2,
                                                    deadline=time.monotonic() + .025))
    await until(lambda: "late" in admission.pending)
    # Deliberately prevent the scheduled timeout callback from running. The
    # drain itself must reject the expired waiter before granting a body permit.
    time.sleep(.04)
    admission.release("held")
    value = (await asyncio.gather(pending, return_exceptions=True))[0]
    assert isinstance(value, AdmissionTimeout)
    assert not admission.active and not admission.pending and not admission.owners
    assert admission.metrics["admitted"] == 1

    assert admission.try_acquire("held2", "first")
    pending = asyncio.create_task(admission.acquire("resumes-late", "second", timeout=2,
                                                    deadline=time.monotonic() + .025))
    await until(lambda: "resumes-late" in admission.pending)
    admission.release("held2")  # Grant precedes expiry, but caller has not resumed.
    time.sleep(.04)
    value = (await asyncio.gather(pending, return_exceptions=True))[0]
    assert isinstance(value, AdmissionTimeout)
    assert not admission.active and not admission.pending and not admission.owners
    rows.append({"id": "absolute-admission-boundary-survives-delayed-timeout-and-grant-resume",
                 "late_body_permits": 0, "passed": True})


async def queued_work_keeps_execution_budget():
    async with fixture(workers=1, queued=3, timeout=.30) as (root, pool):
        timings = [[] for _ in range(4)]
        tasks = [pool.inspect(f"run:{.12 + index * .001}".encode(), "image/png",
                    budget=envelope(1.5, 2), on_timing=timings[index].append)
                 for index in range(4)]
        values = await asyncio.gather(*tasks)
        assert len(values) == 4 and pool.metrics["completed"] == 4
        assert len([row for row in trace(root) if row["kind"] == "call"]) == 4
        assert timings[-1][0]["pool_wait_ms"] > 300, timings
        assert all(0 < item[0]["worker_ms"] < 300 for item in timings), timings
        assert pool.workers[0].spawn_count == 1 and not pool.metrics["cancel_requests"]
        empty(pool)
        rows.append({"id": "retained-queue-residence-longer-than-active-limit-still-completes",
            "scaled_execution_limit_ms": 300, "timings": [item[0] for item in timings], "passed": True})


async def dispatch_checks_actual_assignment():
    async with fixture(workers=1, queued=1, timeout=.30) as (root, pool):
        get = pool.available.get
        async def delayed_assignment():
            worker = await get()
            time.sleep(.04)  # Dispatch callback is now late despite ready worker.
            return worker
        pool.available.get = delayed_assignment
        try:
            await pool.inspect(b"must-not-dispatch", "image/png", budget=envelope(.025, .5))
            raise AssertionError("expired dispatch forwarded work")
        except InspectionTimeout:
            pass
        assert not [row for row in trace(root) if row["kind"] == "call"]
        assert pool.workers[0].spawn_count == 1 and pool.available.qsize() == 1
        assert not pool.metrics["cancel_requests"]
        empty(pool)
        rows.append({"id": "expired-subscribers-cannot-dispatch-after-event-loop-delay",
                     "worker_forwards": 0, "worker_restarts": 0, "passed": True})


async def queued_subscriber_expiry_preserves_survivor():
    async with fixture(workers=1, queued=1, timeout=.30) as (root, pool):
        worker = pool.available.get_nowait()
        releases = [[], []]
        early = asyncio.create_task(pool.inspect(b"shared-queued", "image/png", budget=envelope(.04, .6),
                                                  on_release=releases[0].append))
        survivor = asyncio.create_task(pool.inspect(b"shared-queued", "image/png", budget=envelope(.8, 1),
                                                     on_release=releases[1].append))
        await until(lambda: pool.metrics["coalesced"] == 1)
        value = (await asyncio.gather(early, return_exceptions=True))[0]
        assert isinstance(value, InspectionTimeout) and value.phase == "dispatch"
        assert releases[0][0].done() and not releases[1][0].done()
        assert pool.admitted == 1 and not survivor.done() and not pool.metrics["cancel_requests"]
        pool.available.put_nowait(worker)
        result = await survivor
        assert result["response"]["fixtureCalls"] == 1 and releases[1][0].done()
        assert len([row for row in trace(root) if row["kind"] == "call"]) == 1
        empty(pool)
        rows.append({"id": "queued-subscriber-dispatch-expiry-preserves-valid-shared-subscriber",
                     "worker_forwards": 1, "passed": True})


async def late_duplicate_cannot_renew_queue():
    async with fixture(workers=1, queued=1, timeout=.15) as (root, pool):
        worker = pool.available.get_nowait()
        releases = [[], []]
        first = asyncio.create_task(pool.inspect(b"bounded-shared-queue", "image/png",
            budget=envelope(1, 1.2), on_release=releases[0].append))
        await until(lambda: pool.admitted == 1)
        began = time.monotonic()
        await asyncio.sleep(.10)
        later = asyncio.create_task(pool.inspect(b"bounded-shared-queue", "image/png",
            budget=envelope(1.5, 1.7), on_release=releases[1].append))
        values = await asyncio.gather(first, later, return_exceptions=True)
        elapsed = time.monotonic() - began
        pool.available.put_nowait(worker)
        assert all(isinstance(value, InspectionTimeout) and value.phase == "pool-queue" for value in values), values
        assert elapsed < .24, elapsed
        assert all(item[0].done() for item in releases)
        assert not [row for row in trace(root) if row["kind"] == "call"] and not pool.cache
        empty(pool)
        rows.append({"id": "later-subscriber-cannot-renew-immutable-aggregate-queue-bound",
                     "scaled_queue_limit_ms": 150, "observed_ms": round(elapsed * 1000, 3), "passed": True})


async def execution_limit_and_charge():
    async with fixture(workers=1, queued=1, timeout=.06, cancel_ack_timeout=.8) as (root, pool):
        signals, timings = [], []
        try:
            await pool.inspect(b"cleanup:0.18", "image/png", budget=envelope(.5, .7),
                               on_release=signals.append, on_timing=timings.append)
            raise AssertionError("active execution limit ignored")
        except InspectionTimeout as error:
            assert error.phase == "execution", error.phase
        assert timings[0]["timeout_phase"] == "execution"
        assert not signals[0].done() and pool.admitted == 1
        assert pool.metrics["retained_request_bytes"] > 0 and not pool.cache
        await until(signals[0].done)
        assert pool.metrics["cancel_terminal_acks"] == 1 and pool.workers[0].spawn_count == 1
        empty(pool)
        rows.append({"id": "long-service-envelope-keeps-active-limit-and-charge-through-ack",
                     "timing": timings[0], "passed": True})


async def service_expiry_preserves_later_active_subscriber():
    async with fixture(workers=1, queued=1, timeout=.5) as (root, pool):
        releases = [[], []]
        early = asyncio.create_task(pool.inspect(b"run:0.18", "image/png", budget=envelope(.06, .08),
                                                  on_release=releases[0].append))
        await until(lambda: any(row["kind"] == "call" for row in trace(root)))
        survivor = asyncio.create_task(pool.inspect(b"run:0.18", "image/png", budget=envelope(.5, .8),
                                                     on_release=releases[1].append))
        await until(lambda: pool.metrics["coalesced"] == 1)
        value = (await asyncio.gather(early, return_exceptions=True))[0]
        assert isinstance(value, InspectionTimeout) and value.phase == "service"
        assert releases[0][0].done() and not releases[1][0].done()
        assert not survivor.done() and not pool.metrics["cancel_requests"]
        result = await survivor
        assert result["response"]["fixtureCalls"] == 1 and pool.metrics["completed"] == 1
        empty(pool)
        rows.append({"id": "overall-expiry-does-not-cancel-later-active-subscriber",
                     "worker_forwards": 1, "passed": True})


async def final_service_limit_and_cache():
    async with fixture(workers=1, queued=1, timeout=.5, cancel_ack_timeout=.8) as (_, pool):
        signals = []
        try:
            await pool.inspect(b"cleanup:0.15", "image/png", budget=envelope(.04, .07), on_release=signals.append)
            raise AssertionError("overall finish limit ignored")
        except InspectionTimeout as error:
            assert error.phase == "service"
        assert not signals[0].done() and not pool.cache
        await until(signals[0].done)
        empty(pool)
        await pool.inspect(b"screened-cache-value", "image/png", budget=envelope())
        count = pool.metrics["completed"]
        now = time.monotonic()
        # Completed cache evidence needs no new dispatch, but still obeys finish.
        result = await pool.inspect(b"screened-cache-value", "image/png",
                                    budget=ServiceBudget(now - .2, now - .1, now + .2))
        assert result["cache_hit"] and pool.metrics["completed"] == count
        try:
            await pool.inspect(b"screened-cache-value", "image/png",
                               budget=ServiceBudget(now - .4, now - .3, now - .2))
            raise AssertionError("cache renewed overall deadline")
        except InspectionTimeout as error:
            assert error.phase == "service"
        assert pool.metrics["completed"] == count
        rows.append({"id": "overall-finish-cancels-last-subscriber-and-cache-never-renews-it", "passed": True})


async def close_settles_queued_dispatch_and_charge():
    async with fixture(workers=1, queued=2, timeout=.5) as (root, pool):
        releases = [[], [], []]
        tasks = [asyncio.create_task(pool.inspect(body, "image/png", budget=envelope(2, 3),
                     on_release=releases[index].append))
                 for index, body in enumerate((b"run:30", b"queued-a", b"queued-b"))]
        await until(lambda: pool.admitted == 3 and any(row["kind"] == "call" for row in trace(root)))
        dispatched = [job.dispatched for job in pool.inflight.values()]
        await pool.close()  # The same owned close invoked by a host guard stop.
        values = await asyncio.gather(*tasks, return_exceptions=True)
        assert all(isinstance(value, BaseException) for value in values)
        assert all(signal.done() for signal in dispatched)
        assert all(item[0].done() for item in releases)
        assert not pool.inflight and not pool.cache
        empty(pool)
        rows.append({"id": "owned-stop-settles-active-and-queued-dispatch-and-charge", "passed": True})


async def main():
    report = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(), "passed": False,
              "actual_processes": True, "actual_models": False, "actual_network": False,
              "scaled_durations": True, "rows": rows}
    try:
        budget_validation()
        for case in [admission_boundaries, queued_work_keeps_execution_budget,
                     dispatch_checks_actual_assignment, queued_subscriber_expiry_preserves_survivor,
                     late_duplicate_cannot_renew_queue, execution_limit_and_charge,
                     service_expiry_preserves_later_active_subscriber, final_service_limit_and_cache,
                     close_settles_queued_dispatch_and_charge]:
            await case()
        report["passed"] = True
    except BaseException as error:
        report["failure_class"] = type(error).__name__
        raise
    finally:
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(), cases=len(rows),
            source_sha256={name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                for name in ["check_service_budget.py", "downstream/service_budget.py",
                             "downstream/process_pool.py", "downstream/fair_admission.py",
                             "tests/cancellable_pipeline_worker.py"]})
        out = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
        out.mkdir(parents=True, exist_ok=True)
        with (out / "service-budget-controls.json").open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
        print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
