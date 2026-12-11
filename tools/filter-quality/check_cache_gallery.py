#!/usr/bin/env python3
"""Actual parent cache and addon failure timings; deterministic worker only."""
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
from downstream.process_pool import BoundedProcessPool
from downstream.fair_admission import FairAdmission, BODYLESS_KEY
from check_runtime_http import ready, flow, assert_placeholder

COMMAND = [sys.executable, str(HERE / "tests/fake_pipeline_worker.py")]
rows = []


async def main():
    pool = BoundedProcessPool(COMMAND)
    await pool.warm_up(timeout=5)
    assert pool.cache_entries == 512
    assert pool.cache_limit == 16 * 1024 * 1024 and pool.cache_seconds == 300
    gate = asyncio.Semaphore(pool.capacity)
    async def inspect(index):
        async with gate:
            return await pool.inspect(f"gallery:{index}".encode(), "image/png")
    cold = await asyncio.gather(*(inspect(i) for i in range(200)))
    assert all(not item["cache_hit"] for item in cold)
    assert pool.metrics["completed"] == 200 and len(pool.cache) == 200
    warm = await asyncio.gather(*(inspect(i) for i in range(200)))
    assert all(item["pureline_timings"]["cache_state"] == "parent-hit" for item in warm)
    assert pool.metrics["completed"] == 200 and pool.metrics["parent_cache_hits"] == 200
    rows.append({"id": "200-distinct-gallery-second-pass-all-parent-hits",
                 "cold_worker_computations": 200, "warm_parent_hits": 200,
                 "warm_worker_computations": 0, "cache_bytes": pool.cache_bytes,
                 "entry_limit": pool.cache_entries, "encoded_byte_limit": pool.cache_limit})
    # 513 distinct results cross the entry ceiling even though their encoded
    # byte count is small. The oldest result is evicted, not silently retained.
    await asyncio.gather(*(inspect(i) for i in range(200, 513)))
    assert len(pool.cache) == 512 and pool.metrics["parent_cache_evictions"] == 1
    before = pool.metrics["completed"]
    result = await inspect(0)
    assert not result["cache_hit"] and pool.metrics["completed"] == before + 1
    assert len(pool.cache) == 512 and pool.cache_bytes <= pool.cache_limit
    assert pool.cache_bytes == sum(size for _, size, _ in pool.cache.values())
    rows.append({"id": "512-entry-lru-evicts-oldest", "entries": len(pool.cache),
                 "evictions": pool.metrics["parent_cache_evictions"],
                 "evicted_entry_recomputed": True})
    await pool.close()

    pool = BoundedProcessPool(COMMAND)
    await pool.warm_up(timeout=5)
    for index in range(16):
        await pool.inspect(f"cache-output:1048576|{index}".encode(), "image/png")
        assert pool.cache_bytes <= 16 * 1024 * 1024
        assert pool.cache_bytes == sum(size for _, size, _ in pool.cache.values())
    assert len(pool.cache) < 16 and pool.metrics["parent_cache_evictions"] > 0
    assert pool.metrics["peak_parent_cache_bytes"] <= 16 * 1024 * 1024
    rows.append({"id": "large-verdicts-hit-16mib-ceiling-before-entry-limit",
                 "entries": len(pool.cache), "cache_bytes": pool.cache_bytes,
                 "peak_bytes": pool.metrics["peak_parent_cache_bytes"],
                 "evictions": pool.metrics["parent_cache_evictions"]})
    await pool.close()

    for cancellation in [False, True]:
        addon = await ready(timeout=2)
        addon.admission = FairAdmission(1)
        addon.queue_timeout = 0.04 if not cancellation else 2
        assert addon.admission.try_acquire("held", "other")
        item = flow(b"never-expose", encoding=None)
        item.response = None
        item.metadata[BODYLESS_KEY] = True
        started = time.monotonic()
        task = asyncio.create_task(addon.requestheaders(item))
        if cancellation:
            while item.id not in addon.admission.pending:
                await asyncio.sleep(0)
            await asyncio.sleep(0.03)
            task.cancel()
        await task  # A cancelled hook completes normally for mitmproxy.
        elapsed_ms = (time.monotonic() - started) * 1000
        await addon.response(item)
        reason = "image-admission-cancelled" if cancellation else "image-admission-timeout"
        assert_placeholder(item, reason)
        measured = float(item.response.headers["x-pureline-queue-ms"])
        assert 20 <= measured <= elapsed_ms + 5, (measured, elapsed_ms)
        assert not addon.admission.pending and not addon.reserved_images
        assert not item.killed and b"never-expose" not in item.response.raw_content
        rows.append({"id": reason + "-reports-real-wait", "queue_ms": measured,
                     "observed_elapsed_ms": round(elapsed_ms, 3), "safe_placeholder": True})
        addon.admission.release("held")
        await addon.pool.close()

    report = {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
              "passed": True, "cases": len(rows), "real_processes": True,
              "actual_mitmproxy_objects": True, "actual_models": False,
              "accuracy_samples_added": 0, "rows": rows,
              "sources": {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                          for name in ["downstream/process_pool.py", "downstream/pureline_addon_candidate.py",
                                       "downstream/fair_admission.py", "tests/fake_pipeline_worker.py",
                                       "check_cache_gallery.py"]}}
    evidence = Path(os.environ.get("PURELINE_EVIDENCE_DIR", HERE / "evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "cache-gallery-v8.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    asyncio.run(main())
