#!/usr/bin/env python3
"""Actual addon DoneHook plus synthetic child-worker lifecycle controls.

No model session, network listener, production service or fixture image is used.
The existing cancellation process fixture supplies only bounded synthetic work.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from downstream.pureline_addon_candidate import PurelineVerifiedFilter
from downstream.fair_admission import FairAdmission, AdmissionCancelled
from check_cancellation import fixture, trace, until

rows = []


def addon_with(pool=None):
    addon = PurelineVerifiedFilter()
    addon.admission = FairAdmission(1)
    addon.pool = pool
    return addon


def released(pool):
    assert pool.closed and pool.admitted == 0
    assert pool.metrics["active"] == 0
    assert pool.metrics["retained_request_bytes"] == 0
    assert not pool._draining and not pool._drain_leases and not pool._exchanges
    assert not pool._inspection_tasks and not pool._warming_tasks
    assert not pool._recoveries and not pool._unavailable and not pool.inflight
    assert not pool.cache and pool.cache_bytes == 0
    assert all(worker.closed and worker.process is None for worker in pool.workers)


async def controls():
    addon = addon_with()
    assert addon.admission.try_acquire("held", "one")
    waiting = asyncio.create_task(addon.admission.acquire("waiting", "two", timeout=2))
    await until(lambda: bool(addon.admission.pending))
    await addon.done()
    assert addon.admission.closed and not addon.admission.active and not addon.admission.pending
    result = (await asyncio.gather(waiting, return_exceptions=True))[0]
    assert isinstance(result, AdmissionCancelled)
    rows.append({"id": "unready-shutdown-closes-admission-and-notifies-waiters", "passed": True})

    class DelayedPool:
        def __init__(self):
            self.entered = asyncio.Event()
            self.allow_return = asyncio.Event()
            self.finished = False
            self.emergencies = 0

        async def close(self):
            assert addon.admission.closed
            self.entered.set()
            await self.allow_return.wait()
            self.finished = True

        def close_now(self):
            self.emergencies += 1

    pool = DelayedPool()
    addon = addon_with(pool)
    done = asyncio.create_task(addon.done())
    await pool.entered.wait()
    assert not done.done() and pool.emergencies == 0
    pool.allow_return.set()
    await done
    assert pool.finished and pool.emergencies == 0
    rows.append({"id": "normal-hook-awaits-close-after-admission-stop", "passed": True})

    class ExpectedCloseFailure(Exception):
        pass

    class ExpectedEmergencyFailure(Exception):
        pass

    for emergency_failure in (False, True):
        original = ExpectedCloseFailure()

        class FailingPool:
            emergencies = 0

            async def close(self):
                raise original

            def close_now(self):
                self.emergencies += 1
                if emergency_failure:
                    raise ExpectedEmergencyFailure()

        pool = FailingPool()
        addon = addon_with(pool)
        try:
            await addon.done()
            raise AssertionError("close failure was hidden")
        except ExpectedCloseFailure as error:
            assert error is original and pool.emergencies == 1 and addon.admission.closed
            if emergency_failure:
                assert error.__notes__ == ["Pureline emergency worker cleanup also failed: ExpectedEmergencyFailure"]
        rows.append({"id": "close-failure-preserved" + ("-when-emergency-also-fails" if emergency_failure else ""), "passed": True})

    pool = DelayedPool()
    addon = addon_with(pool)
    done = asyncio.create_task(addon.done())
    await pool.entered.wait()
    done.cancel()
    value = (await asyncio.gather(done, return_exceptions=True))[0]
    assert isinstance(value, asyncio.CancelledError) and pool.emergencies == 1
    assert not pool.finished and addon.admission.closed
    rows.append({"id": "interrupted-hook-emergency-cleans-and-propagates-cancellation", "passed": True})

    async with fixture(workers=1, queued=1, timeout=3) as (directory, pool):
        addon = addon_with(pool)
        first = asyncio.create_task(pool.inspect(b"run:30", "image/png"))
        second = asyncio.create_task(pool.inspect(b"queued-distinct", "image/png"))
        await until(lambda: pool.admitted == 2 and any(e["kind"] == "call" for e in trace(directory)))
        before = {"admitted": pool.admitted, "active": pool.metrics["active"],
                  "retained_bytes": pool.metrics["retained_request_bytes"]}
        assert before["active"] == 1 and before["retained_bytes"] > 0
        await addon.done()
        values = await asyncio.gather(first, second, return_exceptions=True)
        assert all(isinstance(value, asyncio.CancelledError) for value in values)
        released(pool)
        rows.append({"id": "actual-hook-reaps-active-and-queued-synthetic-work", "before": before, "leaked_bytes": 0})

    async with fixture(workers=1, queued=0, timeout=3) as (directory, pool):
        addon = addon_with(pool)
        pending = asyncio.create_task(pool.inspect(b"cleanup:1", "image/png"))
        await until(lambda: any(e["kind"] == "call" for e in trace(directory)))
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
        await until(lambda: pool.metrics["cancel_requests"] == 1)
        assert pool._drain_leases and pool.metrics["retained_request_bytes"] > 0
        await addon.done()
        released(pool)
        rows.append({"id": "overlapping-last-subscriber-cancel-and-hook-own-retained-drain", "leaked_bytes": 0})

    async with fixture(workers=1, queued=0, timeout=3) as (directory, pool):
        addon = addon_with(pool)
        closings = []
        original_defer = pool._defer_cancel

        def hook_before_first_drain_step(*args):
            closings.append(asyncio.create_task(addon.done()))
            return original_defer(*args)

        pool._defer_cancel = hook_before_first_drain_step
        pending = asyncio.create_task(pool.inspect(b"run:30", "image/png"))
        await until(lambda: any(e["kind"] == "call" for e in trace(directory)))
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
        await asyncio.gather(*closings)
        released(pool)
        rows.append({"id": "actual-hook-before-drain-first-step-retains-idempotent-lease-ownership", "leaked_bytes": 0})


async def main():
    report = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(),
              "passed": False, "actual_addon_hook": True, "actual_child_processes": True,
              "actual_models": False, "actual_network": False, "rows": rows}
    try:
        await controls()
        report["passed"] = True
    except BaseException as error:
        report["failure_class"] = type(error).__name__
        raise
    finally:
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(), cases=len(rows),
                      source_sha256={name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                          for name in ["downstream/pureline_addon_candidate.py", "downstream/process_pool.py",
                                       "downstream/fair_admission.py", "downstream/worker_service.py",
                                       "downstream/worker_protocol.py", "downstream/cancellation.py",
                                       "tests/cancellable_pipeline_worker.py", "check_addon_shutdown.py"]})
        destination = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
        destination.mkdir(parents=True, exist_ok=True)
        with (destination / "addon-async-shutdown.json").open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
        print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
