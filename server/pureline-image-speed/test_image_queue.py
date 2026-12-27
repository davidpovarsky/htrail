"""Offline queue tests using the server pool and the repository's pipe protocol."""
import asyncio
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools/filter-quality")]
from downstream.process_pool import BoundedProcessPool, InspectionTimeout


def verdict(body):
    return {"content_hash": hashlib.sha256(body).hexdigest(),
            "decision": {"action": "allow", "modelEvidenceComplete": True}}


class Queue(unittest.IsolatedAsyncioTestCase):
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
