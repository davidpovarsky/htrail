"""python -B test_verdict_store.py (needs only `cryptography`)"""
import asyncio
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "downstream"))
from verdict_store import MAX_RECORD, VerdictStore

IMAGE, BLURRED = b"the original image", "Ymx1cnJlZCBjb3B5"


def answer(content=IMAGE, action="blur", complete=True, replacement=BLURRED):
    return {"content_hash": hashlib.sha256(content).hexdigest(), "response": {}, "cache_hit": False,
            "decision": {"action": action, "reasons": ["woman"], "modelEvidenceComplete": complete},
            "replacement": replacement, "replacement_mime_type": "image/jpeg", "remote_timings": {"rpc_ms": 9}}


class Store(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "verdicts/v.sqlite3"
        self.day = 100
        self.stores = []

    def tearDown(self):
        for store in self.stores:
            store.close()
        self.tmp.cleanup()

    def open(self, **options):
        self.stores.append(VerdictStore(self.path, today=lambda: self.day, **options))
        return self.stores[-1]

    def raw(self, sql, *args):
        db = sqlite3.connect(self.path)
        with db:
            rows = db.execute(sql, args).fetchall()
        db.close()
        return rows

    async def test_wal_is_counted_and_low_space_suspends_only_writes(self):
        import threading
        from unittest.mock import patch
        from types import SimpleNamespace
        from verdict_store import MIN_FREE, JOURNAL_LIMIT
        store = self.open()
        store.put("e", IMAGE, "image/jpeg", answer())
        self.assertTrue(await store.get("e", IMAGE, "image/jpeg"))
        self.assertEqual(store.db.execute("PRAGMA journal_size_limit").fetchone()[0], JOURNAL_LIMIT)
        files = [Path(str(self.path) + suffix) for suffix in ("", "-wal", "-shm")]
        self.assertGreater(files[1].stat().st_size, 0)
        self.assertEqual(store.metrics["disk_bytes"], sum(p.stat().st_blocks * 512 for p in files))
        loop_thread = threading.get_ident()
        def low(path):
            self.assertNotEqual(loop_thread, threading.get_ident())
            return SimpleNamespace(free=MIN_FREE - 1)
        self.day += 1
        store.next_space_check = 0
        with patch("verdict_store.shutil.disk_usage", side_effect=low) as usage:
            for _ in range(2):
                store.put("e", b"new", "image/jpeg", answer(b"new"))
                self.assertTrue(await store.get("e", IMAGE, "image/jpeg"))
                self.assertIsNone(await store.get("e", b"new", "image/jpeg"))
            self.assertEqual(usage.call_count, 1)
            self.assertEqual(self.raw("SELECT day FROM verdicts"), [(100,)])
            self.assertEqual(store.metrics["errors"], 0)
        store.next_space_check = 0
        store.put("e", b"new", "image/jpeg", answer(b"new"))
        self.assertTrue(await store.get("e", b"new", "image/jpeg"))

    async def test_space_sample_after_write_volume_and_disk_full(self):
        import errno
        from unittest.mock import patch
        from verdict_store import MIN_FREE
        store = self.open()
        await store.get("e", IMAGE, "image/jpeg")
        with patch("verdict_store.shutil.disk_usage") as usage:
            usage.return_value.free = MIN_FREE - 1
            store.bytes_written = 64 * 1024 * 1024 - 1
            store.put("e", IMAGE, "image/jpeg", answer())
            store.put("e", b"extra", "image/jpeg", answer(b"extra"))
            self.assertIsNone(await store.get("e", b"extra", "image/jpeg"))
            self.assertEqual(usage.call_count, 1)
            full = sqlite3.OperationalError("database full")
            full.sqlite_errorcode = sqlite3.SQLITE_FULL
            for error in (OSError(errno.ENOSPC, "disk full"), full):
                usage.reset_mock()
                store.writable = True
                with patch.object(store, "_write", side_effect=error):
                    store.put("e", b"bad", "image/jpeg", answer(b"bad"))
                    await store.get("e", IMAGE, "image/jpeg")
                store.put("e", b"extra", "image/jpeg", answer(b"extra"))
                self.assertIsNone(await store.get("e", b"extra", "image/jpeg"))
                self.assertEqual(usage.call_count, 1)
                self.assertTrue(await store.get("e", IMAGE, "image/jpeg"))

    async def test_low_space_startup_avoids_creation_and_reads_existing_rows(self):
        from unittest.mock import patch
        with patch("verdict_store.shutil.disk_usage") as usage:
            usage.return_value.free = 0
            store = self.open()
            store.put("e", IMAGE, "image/jpeg", answer())
            self.assertIsNone(await store.get("e", IMAGE, "image/jpeg"))
            self.assertFalse(self.path.parent.exists())
        store.next_space_check = 0
        store.put("e", IMAGE, "image/jpeg", answer())
        self.assertTrue(await store.get("e", IMAGE, "image/jpeg"))
        store.close()
        with patch("verdict_store.shutil.disk_usage") as usage:
            usage.return_value.free = 0
            reader = self.open()
            self.assertTrue(await reader.get("e", IMAGE, "image/jpeg"))
            self.assertTrue(reader.read_only)

    async def test_answer_survives_a_restart(self):
        store = self.open()
        self.assertIsNone(await store.get("engine-1", IMAGE, "image/jpeg"))
        store.put("engine-1", IMAGE, "image/jpeg", answer())
        store.close()
        found = await self.open().get("engine-1", IMAGE, "Image/JPEG ")
        self.assertEqual((found["decision"]["action"], found["replacement"]), ("blur", BLURRED))
        self.assertNotIn("remote_timings", found)

    async def test_other_engine_image_or_type_is_judged_again(self):
        store = self.open()
        store.put("engine-1", IMAGE, "image/jpeg", answer())
        for engine, content, mime in (("engine-2", IMAGE, "image/jpeg"), ("engine-1", IMAGE + b".", "image/jpeg"),
                                      ("engine-1", IMAGE, "image/svg+xml"), (None, IMAGE, "image/jpeg"), ("", IMAGE, "image/jpeg")):
            self.assertIsNone(await store.get(engine, content, mime))
        self.assertIsNotNone(await store.get("engine-1", IMAGE, "image/jpeg"))

    async def test_failures_are_not_remembered(self):
        store = self.open()
        store.put("e", IMAGE, "image/jpeg", answer(complete=False))
        store.put("e", IMAGE, "image/jpeg", answer(action="error"))
        store.put(None, IMAGE, "image/jpeg", answer())
        store.put("e", IMAGE, "image/jpeg", answer(b"another image"))
        store.put("e", b"big", "image/jpeg", answer(b"big", replacement="A" * MAX_RECORD))
        self.assertIsNone(await store.get("e", IMAGE, "image/jpeg"))
        self.assertEqual(self.raw("SELECT count(*) FROM verdicts"), [(0,)])

    async def test_disk_holds_nothing_readable(self):
        store = self.open()
        store.put("e", IMAGE, "image/jpeg", answer())
        await store.get("e", IMAGE, "image/jpeg")
        store.close()
        digest = hashlib.sha256(IMAGE)
        for file in self.path.parent.iterdir():
            data = file.read_bytes()
            for secret in (IMAGE, BLURRED.encode(), b"blur", b"woman", digest.digest(), digest.hexdigest().encode()):
                self.assertNotIn(secret, data)
        columns = [row[1] for row in self.raw("PRAGMA table_info(verdicts)")]
        self.assertEqual(columns, ["id", "day", "size", "sealed"])

    async def test_changed_or_swapped_answers_are_refused(self):
        store = self.open()
        store.put("e", IMAGE, "image/jpeg", answer())
        store.put("e", b"nice", "image/jpeg", answer(b"nice", "allow", replacement=None))
        self.assertEqual((await store.get("e", b"nice", "image/jpeg"))["decision"]["action"], "allow")
        # Give every row the sealed content of the "allow" row, the shorter one.
        self.raw("UPDATE verdicts SET sealed=(SELECT sealed FROM verdicts ORDER BY length(sealed) LIMIT 1)")
        self.assertIsNone(await store.get("e", IMAGE, "image/jpeg"))
        self.assertEqual(store.metrics["errors"], 1)

    async def test_corrupt_row_can_be_rejudged(self):
        store = self.open()
        store.put("e", IMAGE, "image/jpeg", answer())
        await store.get("e", IMAGE, "image/jpeg")
        self.raw("UPDATE verdicts SET sealed=zeroblob(length(sealed))")
        self.assertIsNone(await store.get("e", IMAGE, "image/jpeg"))
        store.put("e", IMAGE, "image/jpeg", answer())
        self.assertEqual((await store.get("e", IMAGE, "image/jpeg"))["replacement"], BLURRED)

    async def test_read_before_next_prune_does_not_revive_expired_answer(self):
        store = self.open()
        for name in (IMAGE, b"boundary"):
            store.put("e", name, "image/jpeg", answer(name))
        await store.get("e", IMAGE, "image/jpeg")
        self.day += 90
        self.assertIsNotNone(await store.get("e", b"boundary", "image/jpeg"))
        self.day += 1
        self.assertIsNone(await store.get("e", IMAGE, "image/jpeg"))
        store.put("e", IMAGE, "image/jpeg", answer())
        self.assertIsNotNone(await store.get("e", IMAGE, "image/jpeg"))

    async def test_failed_eviction_releases_the_write_lock(self):
        store = self.open(max_bytes=600)
        store.put("e", IMAGE, "image/jpeg", answer())
        await store.get("e", IMAGE, "image/jpeg")
        self.raw("CREATE TRIGGER stop BEFORE DELETE ON verdicts BEGIN SELECT RAISE(ABORT, 'stop'); END")
        store.put("e", b"other", "image/jpeg", answer(b"other"))
        await store.get("e", b"-", "image/jpeg")
        self.assertEqual(store.metrics["errors"], 1)
        self.assertFalse(store.db.in_transaction)
        self.raw("DROP TRIGGER stop")
        store.put("e", b"new", "image/jpeg", answer(b"new"))
        self.assertIsNotNone(await store.get("e", b"new", "image/jpeg"))
        self.assertLessEqual(self.raw("SELECT SUM(size) FROM verdicts")[0][0], 600)

    async def test_unused_answers_expire_and_used_ones_stay(self):
        store = self.open(idle_days=90)
        for name in (b"used", b"unused"):
            store.put("e", name, "image/jpeg", answer(name))
            await store.get("e", name, "image/jpeg")  # The write is done before the day changes.
        self.day = 180
        self.assertIsNotNone(await store.get("e", b"used", "image/jpeg"))
        store.close()
        self.day = 200
        store = self.open(idle_days=90)
        self.assertIsNotNone(await store.get("e", b"used", "image/jpeg"))
        self.assertIsNone(await store.get("e", b"unused", "image/jpeg"))

    async def test_size_stays_bounded_and_oldest_go_first(self):
        store = self.open(max_bytes=20_000)
        for n in range(60):
            self.day = 100 + n
            store.put("e", b"%d" % n, "image/jpeg", answer(b"%d" % n, replacement="A" * 700))
            await store.get("e", b"none", "image/jpeg")
        self.assertLessEqual(self.raw("SELECT sum(size) FROM verdicts")[0][0], 20_000)
        self.assertIsNone(await store.get("e", b"0", "image/jpeg"))
        self.assertIsNotNone(await store.get("e", b"59", "image/jpeg"))

    async def test_damaged_file_is_replaced(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"not a database" * 100)
        store = self.open()
        store.put("e", IMAGE, "image/jpeg", answer())
        self.assertIsNotNone(await store.get("e", IMAGE, "image/jpeg"))

    async def test_unusable_disk_is_only_a_miss(self):
        self.path.parent.write_text("a file where the folder should be")
        store = self.open()
        store.put("e", IMAGE, "image/jpeg", answer())
        self.assertIsNone(await store.get("e", IMAGE, "image/jpeg"))
        await asyncio.sleep(0)


if __name__ == "__main__":
    unittest.main()
