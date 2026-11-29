#!/usr/bin/env python3
"""Actual addon hooks plus deterministic child-worker/header admission races.

No model session, image inference, network listener or production service is used.
The test-only gate delays the existing drain coroutine before terminal proof; it
does not change the production timeout, capacity, worker protocol or body bound.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from downstream.pureline_addon_candidate import PurelineVerifiedFilter
from downstream.fair_admission import FairAdmission, BODYLESS_KEY, TERMINAL_KEY
from downstream.process_pool import InspectionTimeout, InspectionFailure
from downstream.service_budget import ServicePolicy
from mitmproxy import http
from mitmproxy.test import tflow
from check_cancellation import fixture, trace, until, running

rows = []


def app(pool):
    addon = PurelineVerifiedFilter()
    addon.pool = pool
    addon.bounds = SimpleNamespace()
    addon.header_capacity = pool.capacity
    addon.header_timeout = 2
    addon.queue_timeout = 2
    addon.service_policy = ServicePolicy(2, 4)
    addon.admission = FairAdmission(pool.capacity)
    return addon


def flow(key, owner="client", accept="image/png"):
    request = tflow.tflow(req=http.Request.make("GET", "https://fixture.invalid/image",
                                               headers={"accept": accept}))
    request.id = key
    request.client_conn.id = owner
    request.metadata[BODYLESS_KEY] = True
    return request


async def inspect(addon, request, body):
    try:
        return await addon.inspect(body, "image/png", request)
    finally:
        # This is the actual response hook's final release, also executed when
        # the client task is cancelled before a model result can be delivered.
        addon._release(request.id)


def gated_drain(pool):
    entered, proceed = asyncio.Event(), asyncio.Event()
    original = pool._drain_cancel
    async def hold(lease):
        entered.set()
        await proceed.wait()
        return await original(lease)
    pool._drain_cancel = hold
    return entered, proceed


async def settled(addon):
    await until(lambda: not addon.active_inspections and not addon.inspection_releases
                and not addon.release_requested and not addon.reserved_images)
    assert not addon.admission.active and not addon.admission.pending and not addon.request_waiters
    assert addon.pool.admitted == 0 and not addon.pool._owned_inspections
    assert not addon.pool.metrics["retained_request_bytes"]


async def critical_is_independent(addon):
    request = flow("critical", "document", "application/javascript")
    await addon.requestheaders(request)
    assert request.request.stream and request.id not in addon.admission.active
    assert request.id not in addon.reserved_images and not request.response


async def cancelled_then_immediate_arrival(mode):
    async with fixture(workers=1, queued=0, timeout=2, cancel_ack_timeout=.8) as (root, pool):
        addon = app(pool)
        entered, proceed = gated_drain(pool)
        first, second = flow("first"), flow("second", "other")
        await addon.requestheaders(first)
        task = asyncio.create_task(inspect(addon, first, b"run:30"))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        pid = pool.workers[0].process.pid
        if mode == "stream-reset":
            addon._cancel_flow(first.id)
        else:
            task.cancel()
        value = (await asyncio.gather(task, return_exceptions=True))[0]
        assert isinstance(value, asyncio.CancelledError)
        await entered.wait()
        waiting = asyncio.create_task(addon.requestheaders(second))
        await until(lambda: second.id in addon.request_waiters)
        addon._cancel_flow(first.id)  # A repeated reset cannot free the charge.
        assert not waiting.done() and first.id in addon.admission.active
        assert second.id not in addon.reserved_images and pool.admitted == 1
        await critical_is_independent(addon)
        proceed.set()
        await waiting
        assert first.id not in addon.admission.active and second.id in addon.admission.active
        result = await inspect(addon, second, b"next")
        assert result.response["fixturePid"] == pid
        assert not pool.metrics["capacity_rejections"] and pool.metrics["peak_admitted"] == 1
        assert pool.metrics["cancel_terminal_acks"] == 1
        await settled(addon)
        rows.append({"id": mode + "-keeps-header-until-terminal-before-immediate-arrival",
                     "capacity": 1, "peak_pool_admitted": 1, "capacity_placeholders": 0,
                     "critical_resource_unblocked": True, "passed": True})


async def timeout_then_immediate_arrival():
    async with fixture(workers=1, queued=0, timeout=2, cancel_ack_timeout=.8) as (root, pool):
        addon = app(pool)
        entered, proceed = gated_drain(pool)
        first, second = flow("first"), flow("second", "other")
        addon.service_policy = ServicePolicy(.04, .06)
        await addon.requestheaders(first)
        try:
            await inspect(addon, first, b"run:30")
            raise AssertionError("deadline ignored")
        except InspectionTimeout:
            pass
        await entered.wait()
        addon.service_policy = ServicePolicy(2, 4)
        waiting = asyncio.create_task(addon.requestheaders(second))
        await until(lambda: second.id in addon.request_waiters)
        assert not waiting.done() and first.id in addon.admission.active
        assert pool.admitted == 1 and pool.metrics["retained_request_bytes"] > 0
        proceed.set()
        await waiting
        await inspect(addon, second, b"next")
        assert not pool.metrics["capacity_rejections"]
        await settled(addon)
        rows.append({"id": "timeout-response-does-not-release-header-before-drain", "passed": True})


async def duplicate_survivor():
    async with fixture(workers=1, queued=1, timeout=2) as (_, pool):
        addon = app(pool)
        first, survivor, new = flow("first"), flow("survivor", "peer"), flow("new", "other")
        await addon.requestheaders(first)
        await addon.requestheaders(survivor)
        ready, proceed = asyncio.Event(), asyncio.Event()
        exchange = pool.workers[0].exchange
        first_exchange = True
        async def hold_result(message):
            nonlocal first_exchange
            value = await exchange(message)
            if first_exchange:
                first_exchange = False
                ready.set()
                await proceed.wait()
            return value
        pool.workers[0].exchange = hold_result
        a = asyncio.create_task(inspect(addon, first, b"shared"))
        b = asyncio.create_task(inspect(addon, survivor, b"shared"))
        await ready.wait()
        await until(lambda: pool.metrics["coalesced"] == 1)
        addon._cancel_flow(first.id)
        await asyncio.gather(a, return_exceptions=True)
        await addon.requestheaders(new)
        assert first.id not in addon.admission.active and survivor.id in addon.admission.active
        assert not b.done() and not pool.metrics["cancel_requests"] and pool.admitted == 1
        addon._release(new.id)
        proceed.set()
        result = await b
        assert result.response["fixtureCalls"] == 1 and pool.metrics["completed"] == 1
        await settled(addon)
        rows.append({"id": "departing-duplicate-permit-is-independent-of-surviving-job", "passed": True})


async def disconnect_with_waiters():
    async with fixture(workers=1, queued=0, timeout=2, cancel_ack_timeout=.8) as (root, pool):
        addon = app(pool)
        entered, proceed = gated_drain(pool)
        active, pending, other = flow("active", "gone"), flow("pending", "gone"), flow("other", "live")
        await addon.requestheaders(active)
        task = asyncio.create_task(inspect(addon, active, b"run:30"))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        gone_waiter = asyncio.create_task(addon.requestheaders(pending))
        live_waiter = asyncio.create_task(addon.requestheaders(other))
        await until(lambda: len(addon.request_waiters) == 2)
        addon.client_disconnected(SimpleNamespace(id="gone"))
        await asyncio.gather(task, gone_waiter, return_exceptions=True)
        await entered.wait()
        assert pending.metadata[TERMINAL_KEY] == "image-admission-cancelled"
        assert pending.id not in addon.admission.pending and not live_waiter.done()
        assert active.id in addon.admission.active
        proceed.set()
        await live_waiter
        await inspect(addon, other, b"next")
        await settled(addon)
        rows.append({"id": "disconnect-removes-payload-free-waiters-but-keeps-active-charge", "passed": True})


async def close_during_deferred_header():
    async with fixture(workers=1, queued=0, timeout=2) as (root, pool):
        addon = app(pool)
        entered, _ = gated_drain(pool)
        first, second = flow("first"), flow("waiting", "other")
        await addon.requestheaders(first)
        task = asyncio.create_task(inspect(addon, first, b"run:30"))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        addon._cancel_flow(first.id)
        await asyncio.gather(task, return_exceptions=True)
        await entered.wait()
        waiting = asyncio.create_task(addon.requestheaders(second))
        await until(lambda: second.id in addon.request_waiters)
        await addon.done()
        await waiting
        assert second.metadata[TERMINAL_KEY] == "image-admission-cancelled"
        await settled(addon)
        assert pool.closed and not pool._draining and not pool._exchanges
        rows.append({"id": "close-before-drain-body-settles-deferred-header-and-waiter", "passed": True})


async def hard_fallback_releases_after_reap():
    async with fixture(workers=1, queued=0, timeout=2, cancel_ack_timeout=.05) as (root, pool):
        addon = app(pool)
        first, second = flow("first"), flow("second", "other")
        await addon.requestheaders(first)
        task = asyncio.create_task(inspect(addon, first, b"ignore:30"))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        pid = pool.workers[0].process.pid
        addon._cancel_flow(first.id)
        await asyncio.gather(task, return_exceptions=True)
        waiting = asyncio.create_task(addon.requestheaders(second))
        await waiting
        assert not running(pid) and pool.metrics["cancel_hard_fallbacks"] == 1
        await until(lambda: pool.available.qsize() == 1)
        result = await inspect(addon, second, b"next")
        assert result.response["fixturePid"] != pid and not pool.metrics["capacity_rejections"]
        await settled(addon)
        rows.append({"id": "hard-fallback-frees-header-only-after-old-worker-reaped", "passed": True})


async def main():
    report = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(), "passed": False,
              "actual_addon_hooks": True, "actual_child_processes": True, "actual_models": False,
              "actual_network": False, "rows": rows}
    try:
        for mode in ("stream-reset", "caller-cancel"):
            await cancelled_then_immediate_arrival(mode)
        for case in [timeout_then_immediate_arrival, duplicate_survivor, disconnect_with_waiters,
                     close_during_deferred_header, hard_fallback_releases_after_reap]:
            await case()
        report["passed"] = True
    except BaseException as error:
        report["failure_class"] = type(error).__name__
        raise
    finally:
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(), cases=len(rows),
            source_sha256={name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                for name in ["check_header_pool_ownership.py", "downstream/pureline_addon_candidate.py",
                             "downstream/process_pool.py", "downstream/fair_admission.py",
                             "tests/cancellable_pipeline_worker.py"]})
        out = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
        out.mkdir(parents=True, exist_ok=True)
        with (out / "header-pool-ownership.json").open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
        print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
