"""Offline queue tests using the server pool and the repository's pipe protocol."""
import asyncio
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools/filter-quality")]
from downstream import process_pool
from downstream.process_pool import BoundedProcessPool, InspectionTimeout
from downstream.relay_pool import RelayPool


def verdict(body):
    return {"content_hash": hashlib.sha256(body).hexdigest(),
            "decision": {"action": "allow", "modelEvidenceComplete": True}}


class Queue(unittest.IsolatedAsyncioTestCase):
    async def test_damaged_and_swapped_memory_entries_require_fresh_inspection(self):
        pool = BoundedProcessPool((), workers=1)
        self.addAsyncCleanup(pool.close)
        hidden = verdict(b"hidden")
        hidden["decision"]["action"] = "replace"
        worker = pool.workers[0]
        worker.exchange = AsyncMock(side_effect=[hidden, verdict(b"other"), hidden, hidden])
        await pool.inspect(b"hidden", "image/png")
        await pool.inspect(b"other", "image/png")
        first, second = pool.cache
        # Still valid JSON, with the same byte count and content hash.
        entry = pool.cache[first]
        damaged = entry[2].replace(b'"replace"', b'"allow"  ')
        pool.cache[first] = (*entry[:2], damaged, *entry[3:])
        with self.subTest("damaged"):
            result = await pool.inspect(b"hidden", "image/png")
            self.assertEqual(result["decision"]["action"], "replace")
        pool.cache[first], pool.cache[second] = pool.cache[second], pool.cache[first]
        with self.subTest("swapped"):
            result = await pool.inspect(b"hidden", "image/png")
            self.assertEqual(result["decision"]["action"], "replace")
        self.assertEqual(worker.exchange.await_count, 4)
        self.assertEqual(pool.cache_bytes, sum(entry[1] for entry in pool.cache.values()))

    async def test_damaged_record_cannot_bypass_the_cache_byte_limit(self):
        for damage in ("size", "truncated", "expiry", "payload"):
            for removal in ("lookup", "eviction"):
                with self.subTest(damage=damage, removal=removal):
                    pool = BoundedProcessPool((), workers=1, result_cache_bytes=350)
                    self.addAsyncCleanup(pool.close)
                    worker = pool.workers[0]
                    second = b"a" if removal == "lookup" else b"b"
                    worker.exchange = AsyncMock(side_effect=[verdict(b"a"), verdict(second), verdict(b"c")])
                    await pool.inspect(b"a", "image/png")
                    key, = pool.cache
                    expires, size, value, integrity = pool.cache[key]
                    pool.cache[key] = {
                        "size": (expires, 9999, value, integrity),
                        "truncated": (expires, size, value),
                        "expiry": (None, size, value, integrity),
                        "payload": (expires, size, None, integrity),
                    }[damage]
                    await pool.inspect(second, "image/png")
                    await pool.inspect(b"c", "image/png")
                    self.assertEqual(worker.exchange.await_count, 3)
                    self.assertEqual(len(pool.cache), 1)
                    actual = sum(len(entry[2]) for entry in pool.cache.values())
                    self.assertEqual(pool.cache_bytes, actual)
                    self.assertEqual(pool.metrics["parent_cache_bytes"], actual)
                    self.assertLessEqual(actual, pool.cache_limit)

    async def test_memory_eviction_keeps_new_verdict_and_correct_byte_count(self):
        pool = BoundedProcessPool((), workers=1, result_cache_entries=1)
        self.addAsyncCleanup(pool.close)
        pool.workers[0].exchange = AsyncMock(side_effect=[verdict(b"first"), verdict(b"next")])
        await pool.inspect(b"first", "image/png")
        await pool.inspect(b"next", "image/png")
        self.assertEqual(pool.metrics["parent_cache_evictions"], 1)
        self.assertTrue((await pool.inspect(b"next", "image/png"))["cache_hit"])
        self.assertEqual(pool.cache_bytes, sum(entry[1] for entry in pool.cache.values()))

    async def test_expiry_during_memory_decode_requires_a_new_verdict(self):
        pool = BoundedProcessPool((), workers=1)
        self.addAsyncCleanup(pool.close)
        worker = pool.workers[0]
        worker.exchange = AsyncMock(side_effect=[verdict(b"image"), verdict(b"image")])
        decode = json.loads
        with patch.object(process_pool, "time") as clock:
            clock.monotonic.return_value = 10
            await pool.inspect(b"image", "image/png")

            def expire(value):
                clock.monotonic.return_value += pool.cache_seconds
                return decode(value)

            with patch.object(json, "loads", expire):
                await pool.inspect(b"image", "image/png")
        self.assertEqual(worker.exchange.await_count, 2)

    async def test_deadline_includes_delivery_of_worker_and_cache_results(self):
        pool = BoundedProcessPool((), workers=1)
        self.addAsyncCleanup(pool.close)
        worker = pool.workers[0]
        worker.exchange = AsyncMock(return_value=verdict(b"image"))

        loop = asyncio.get_running_loop()
        clock = loop.time

        def delayed(function):
            def run(value):
                result = function(value)
                nonlocal elapsed
                elapsed += 2  # No event-loop turn during synchronous delivery.
                return result
            return run

        for module, name in ((copy, "deepcopy"), (json, "loads")):
            elapsed = 0
            with self.subTest(name=name), patch.object(loop, "time", lambda: clock() + elapsed):
                with patch.object(module, name, delayed(getattr(module, name))):
                    with self.assertRaises(InspectionTimeout):
                        await pool.inspect(b"image", "image/png", timeout=1)
            self.assertTrue(pool.cache)
        self.assertTrue((await pool.inspect(b"image", "image/png"))["cache_hit"])
        self.assertEqual(worker.exchange.await_count, 1)

    async def test_engine_switch_during_cancellation_reuses_the_new_verdict(self):
        with patch.object(Path, "read_text", return_value=""):
            pool = RelayPool("unused", slots=2, timeout=5)
        self.addAsyncCleanup(pool.close)
        pool.engine = "old"
        started, stopping, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def exchange(slot, content, mime):
            slot.engine = pool.engine
            if slot.engine == "old":
                started.set()
                try:
                    await asyncio.Future()
                finally:
                    stopping.set()
                    await stopped.wait()
            result = verdict(content)
            result["decision"]["action"] = "replace"
            return result

        pool._exchange_after_restart = AsyncMock(side_effect=exchange)
        first = asyncio.create_task(pool.inspect(b"same", "image/png"))
        await asyncio.wait_for(started.wait(), 2)
        first.cancel()
        await asyncio.wait_for(stopping.wait(), 2)
        try:
            waiting = asyncio.create_task(pool.inspect(b"same", "image/png"))
            await asyncio.sleep(0)
            pool.engine = "new"
            await pool.inspect(b"same", "image/png")
        finally:
            stopped.set()
        with self.assertRaises(asyncio.CancelledError):
            await first
        result = await waiting
        self.assertEqual(result["decision"]["action"], "replace")
        self.assertEqual(pool._exchange_after_restart.await_count, 2)
        self.assertTrue(result["cache_hit"])

    async def test_new_subscribers_during_last_cancellation(self):
        pool = BoundedProcessPool((), workers=1, queued=0)
        self.addAsyncCleanup(pool.close)
        worker = pool.workers[0]
        started, stopping, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def exchange(request):
            if not started.is_set():
                started.set()
                await asyncio.Future()
            return verdict(b"same")

        async def stop():
            stopping.set()
            await stopped.wait()

        worker.exchange = AsyncMock(side_effect=exchange)
        worker.stop = stop
        first = asyncio.create_task(pool.inspect(b"same", "image/png"))
        await asyncio.wait_for(started.wait(), 2)
        first.cancel()
        await asyncio.wait_for(stopping.wait(), 2)
        try:
            arrivals = [asyncio.create_task(pool.inspect(b"same", "image/png")) for _ in range(10)]
            await asyncio.sleep(0)
            with self.assertRaises(InspectionTimeout):
                await pool.inspect(b"same", "image/png", timeout=.01)
            self.assertEqual(worker.exchange.await_count, 1)
        finally:
            stopped.set()
        with self.assertRaises(asyncio.CancelledError):
            await first
        results = await asyncio.gather(*arrivals, return_exceptions=True)
        self.assertTrue(all(isinstance(r, dict) and r["decision"]["action"] == "allow"
                            for r in results), results)
        self.assertEqual(worker.exchange.await_count, 2)
        self.assertEqual((pool.admitted, pool.available.qsize(), len(pool.inflight)), (0, 1, 0))


if __name__ == "__main__":
    unittest.main()
