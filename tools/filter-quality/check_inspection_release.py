#!/usr/bin/env python3
"""Owned-charge release signals with actual synthetic child processes, no models."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_cancellation import fixture, trace, until, running
from downstream.process_pool import InspectionTimeout, InspectionRejected, InspectionFailure, QueueCapacityExceeded

rows = []


def empty(pool):
    assert pool.admitted == 0 and pool.metrics["retained_request_bytes"] == 0
    assert not pool._owned_inspections and not pool._drain_leases


async def normal_and_rejected():
    async with fixture(workers=1, queued=0, timeout=2) as (_, pool):
        signals = []
        await pool.inspect(b"fast", "image/png", on_release=signals.append)
        assert len(signals) == 1 and signals[0].done()
        empty(pool)
        await pool.inspect(b"fast", "image/png", on_release=signals.append)
        assert len(signals) == 1  # A cached verdict never acquires another charge.
        for body in (b"", b"reject", b"fatal"):
            try:
                await pool.inspect(body, "image/png", on_release=signals.append)
                raise AssertionError("rejected input or fatal worker unexpectedly succeeded")
            except (InspectionRejected, InspectionFailure):
                pass
            assert signals[-1].done()
            empty(pool)
        rows.append({"id": "normal-cache-early-rejection-typed-rejection-fatal-release", "passed": True})


async def last_timeout():
    async with fixture(workers=1, queued=0, timeout=.06, cancel_ack_timeout=.8) as (_, pool):
        signals = []
        try:
            await pool.inspect(b"cleanup:0.25", "image/png", on_release=signals.append)
            raise AssertionError("timeout ignored")
        except InspectionTimeout:
            pass
        assert not signals[0].done() and pool.admitted == 1 and len(pool._owned_inspections) == 1
        await until(signals[0].done)
        empty(pool)
        assert pool.metrics["cancel_terminal_acks"] == 1 and not pool.metrics["cancel_hard_fallbacks"]
        rows.append({"id": "timeout-signal-remains-pending-through-real-terminal-ack", "passed": True})


async def duplicate_departure():
    async with fixture(workers=1, queued=1, timeout=2) as (root, pool):
        signals = [[], []]
        tasks = [asyncio.create_task(pool.inspect(b"run:0.25", "image/png", on_release=s.append)) for s in signals]
        await until(lambda: pool.metrics["coalesced"] == 1 and any(e["kind"] == "call" for e in trace(root)))
        tasks[0].cancel()
        assert isinstance((await asyncio.gather(tasks[0], return_exceptions=True))[0], asyncio.CancelledError)
        assert signals[0][0].done() and not signals[1][0].done() and pool.admitted == 1
        assert not pool.metrics["cancel_requests"]
        await tasks[1]
        assert signals[1][0].done() and pool.metrics["completed"] == 1
        empty(pool)
        rows.append({"id": "departing-duplicate-releases-without-waiting-for-live-survivor", "passed": True})


async def last_cancel_and_repeat_cancel():
    async with fixture(workers=1, queued=1, timeout=2, cancel_ack_timeout=.8) as (root, pool):
        signals = [[], []]
        tasks = [asyncio.create_task(pool.inspect(b"cleanup:0.25", "image/png", on_release=s.append)) for s in signals]
        await until(lambda: pool.metrics["coalesced"] == 1 and any(e["kind"] == "call" for e in trace(root)))
        tasks[0].cancel()
        await asyncio.gather(tasks[0], return_exceptions=True)
        tasks[1].cancel()
        asyncio.get_running_loop().call_soon(tasks[1].cancel)
        await asyncio.gather(tasks[1], return_exceptions=True)
        assert signals[0][0].done() and not signals[1][0].done()
        assert pool.admitted == 1 and not pool.inflight and not pool.cache
        await until(signals[1][0].done)
        empty(pool)
        rows.append({"id": "last-subscriber-signal-survives-repeated-cancellation", "passed": True})


async def rejection_while_prior_drain():
    async with fixture(workers=1, queued=0, timeout=2, cancel_ack_timeout=.8) as (root, pool):
        old, new = [], []
        task = asyncio.create_task(pool.inspect(b"cleanup:0.25", "image/png", on_release=old.append))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert not old[0].done()
        try:
            await pool.inspect(b"new", "image/png", on_release=new.append)
            raise AssertionError("standalone pool body bound ignored")
        except QueueCapacityExceeded:
            pass
        assert new[0].done() and not old[0].done() and pool.admitted == 1
        await until(old[0].done)
        empty(pool)
        rows.append({"id": "new-rejected-job-cannot-release-another-jobs-drain-charge", "passed": True})


async def killed_worker():
    async with fixture(workers=1, queued=0, timeout=2) as (root, pool):
        signals = []
        task = asyncio.create_task(pool.inspect(b"run:30", "image/png", on_release=signals.append))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        pid = pool.workers[0].process.pid
        pool.workers[0].process.kill()
        value = (await asyncio.gather(task, return_exceptions=True))[0]
        assert isinstance(value, InspectionFailure) and signals[0].done() and not running(pid)
        empty(pool)
        rows.append({"id": "worker-eof-reaps-process-before-charge-signal", "passed": True})


async def hard_fallback():
    async with fixture(workers=1, queued=0, timeout=.06, cancel_ack_timeout=.05) as (_, pool):
        pid = pool.workers[0].process.pid
        signals = []
        try:
            await pool.inspect(b"ignore:30", "image/png", on_release=signals.append)
            raise AssertionError("timeout ignored")
        except InspectionTimeout:
            pass
        assert not signals[0].done() and running(pid)
        await until(signals[0].done)
        assert not running(pid) and pool.metrics["cancel_hard_fallbacks"] == 1
        empty(pool)
        rows.append({"id": "hard-fallback-signal-follows-actual-process-reaping", "passed": True})


async def close_before_job_start():
    async with fixture(workers=1, queued=0, timeout=2) as (_, pool):
        signals, closings = [], []
        create = asyncio.create_task
        def close_first(coroutine, *args, **kwargs):
            if coroutine.cr_code.co_name == "_inspect_once":
                closings.append(create(pool.close()))
            return create(coroutine, *args, **kwargs)
        asyncio.create_task = close_first
        try:
            value = await asyncio.gather(pool.inspect(b"never-dispatched", "image/png", on_release=signals.append),
                                         return_exceptions=True)
        finally:
            asyncio.create_task = create
        await asyncio.gather(*closings)
        assert isinstance(value[0], asyncio.CancelledError) and signals[0].done()
        assert not pool.metrics["admitted"]
        empty(pool)
        rows.append({"id": "close-before-job-first-instruction-settles-uncharged-signal", "passed": True})


async def close_before_drain_start():
    async with fixture(workers=1, queued=0, timeout=2) as (root, pool):
        signals, closings = [], []
        defer = pool._defer_cancel
        def close_first(*args):
            closings.append(asyncio.create_task(pool.close()))
            return defer(*args)
        pool._defer_cancel = close_first
        task = asyncio.create_task(pool.inspect(b"run:30", "image/png", on_release=signals.append))
        await until(lambda: any(e["kind"] == "call" for e in trace(root)))
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.gather(*closings)
        assert signals[0].done()
        empty(pool)
        rows.append({"id": "close-before-drain-first-instruction-settles-charged-signal", "passed": True})


async def rejected_callback():
    async with fixture(workers=1, queued=0, timeout=2) as (_, pool):
        signals = []
        error = RuntimeError("fixture-registration-failed")
        def registration(signal):
            signals.append(signal)
            raise error
        try:
            await pool.inspect(b"never-dispatched", "image/png", on_release=registration)
            raise AssertionError("registration error hidden")
        except RuntimeError as observed:
            assert observed is error
        assert signals[0].done() and not pool.metrics["admitted"]
        empty(pool)
        rows.append({"id": "registration-failure-settles-unstarted-job-without-leak", "passed": True})


async def noncoalesced():
    async with fixture(workers=1, queued=0, timeout=.06, cancel_ack_timeout=.8, coalesce=False) as (_, pool):
        signals = []
        await pool.inspect(b"fast", "image/png", on_release=signals.append)
        assert signals[0].done()
        try:
            await pool.inspect(b"cleanup:0.25", "image/png", on_release=signals.append)
            raise AssertionError("timeout ignored")
        except InspectionTimeout:
            pass
        assert not signals[1].done()
        await until(signals[1].done)
        empty(pool)
        rows.append({"id": "noncoalesced-normal-and-deferred-release-contract", "passed": True})


async def main():
    report = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(), "passed": False,
              "actual_processes": True, "actual_models": False, "actual_network": False, "rows": rows}
    try:
        for case in [normal_and_rejected, last_timeout, duplicate_departure, last_cancel_and_repeat_cancel,
                     rejection_while_prior_drain, killed_worker, hard_fallback, close_before_job_start,
                     close_before_drain_start, rejected_callback, noncoalesced]:
            await case()
        report["passed"] = True
    except BaseException as error:
        report["failure_class"] = type(error).__name__
        raise
    finally:
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(), cases=len(rows),
                      source_sha256={name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                          for name in ["check_inspection_release.py", "downstream/process_pool.py",
                                       "tests/cancellable_pipeline_worker.py"]})
        out = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
        out.mkdir(parents=True, exist_ok=True)
        with (out / "inspection-release-signals.json").open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
        print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
