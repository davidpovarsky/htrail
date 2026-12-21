"""A hot expired verdict must not displace a live verdict under cache pressure."""
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from downstream import process_pool


class ParentCacheExpiry(unittest.IsolatedAsyncioTestCase):
    async def check_pressure(self, pressure):
        pool = process_pool.BoundedProcessPool(
            [sys.executable, str(HERE / "fake_pipeline_worker.py")],
            workers=1, queued=1, result_cache_entries=2 if pressure == "entries" else 512,
            result_cache_seconds=10)
        self.addAsyncCleanup(pool.close)
        await pool.warm_up(timeout=5)
        # Advance the pool's monotonic clock without sleeping or changing
        # asyncio's clock. The synthetic worker completes normally over pipes.
        tick = time.monotonic()
        async def inspect(label):
            return (await pool.inspect(label.encode(), "image/png"))["pureline_timings"]["cache_state"]

        with patch.object(process_pool, "time", SimpleNamespace(monotonic=lambda: tick)):
            self.assertEqual(await inspect("A"), "miss")
            tick += 5
            self.assertEqual(await inspect("B"), "miss")
            self.assertEqual(await inspect("A"), "parent-hit")  # A is now MRU.
            if pressure == "bytes":
                pool.cache_limit = pool.cache_bytes + 64  # Room for just two results.
            tick += 5  # A has expired at the exact TTL boundary. B is still valid.
            self.assertEqual(await inspect("C"), "miss")
            self.assertEqual(await inspect("B"), "parent-hit")
            self.assertEqual(pool.metrics["completed"], 3)
            self.assertEqual(await inspect("A"), "miss")  # A must be inspected afresh.
            self.assertEqual(await inspect("B"), "parent-hit")  # Normal live-entry LRU.
            self.assertEqual(await inspect("C"), "miss")
            self.assertEqual(pool.metrics["completed"], 5)
            self.assertLessEqual(len(pool.cache), pool.cache_entries)
            self.assertLessEqual(pool.cache_bytes, pool.cache_limit)
            self.assertEqual(pool.cache_bytes, sum(size for _, size, _ in pool.cache.values()))

    async def test_entry_pressure(self):
        await self.check_pressure("entries")

    async def test_byte_pressure(self):
        await self.check_pressure("bytes")


if __name__ == "__main__":
    unittest.main()
