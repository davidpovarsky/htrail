"""Run on the filter server: python -B test_image_speed.py <release dir>"""
import asyncio
import io
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASE = Path(sys.argv.pop(1)).resolve()
sys.path.insert(0, str(RELEASE))
from runtime_contract import prepare_runtime
prepare_runtime()
import downstream
downstream.__path__ = [str(HERE / "downstream"), str(HERE.parent / "pureline-verdict-cache/downstream"), str(RELEASE / "downstream")]

import numpy as np
from PIL import Image
from downstream import fast_decode, gpu_turn, relay_pool, strong_blur
from downstream.process_pool import InspectionRejected, InspectionTimeout
from downstream.scroll_admission import ScrollAdmission, Waves
from downstream.verdict_store import VerdictStore
from local_image_filter.inference.nudenet_decoder import NudeNetYoloV8Decoder
from local_image_filter.inference.yolox_decoder import YoloXDecoder


class FastDecode(unittest.TestCase):
    """The faster path must return exactly the detections of the pinned decoder."""

    def pair(self, cls, size, classes, threshold, output, keep):
        info = [types.SimpleNamespace(name="x", type="tensor(float)")]
        session = types.SimpleNamespace(inputs=info, outputs=info, run=lambda *a: [output])
        make = lambda: cls(session, input_size=size, class_count=classes,
                           confidence_threshold=threshold, iou_threshold=.45)
        fast = make()
        fast.session = fast_decode.FilteredSession(fast.session, keep, fast)
        return make(), fast

    def outputs(self, seed):
        rnd = np.random.default_rng(seed)
        nude = np.empty((1, 22, 2100), np.float32)
        nude[0, :4] = rnd.uniform(-20, 340, (4, 2100))
        nude[0, 4:] = rnd.beta(.1, 4, (18, 2100))
        nude[0, 4, :50] = np.nextafter(np.float32(.2), rnd.choice([0, 1], 50).astype(np.float32))
        person = np.empty((1, 3549, 85), np.float32)
        person[0, :, :4] = rnd.uniform(-20, 440, (3549, 4))
        person[0, :, 4:] = rnd.beta(.2, 3, (3549, 81))
        return ((NudeNetYoloV8Decoder, 320, 18, .2, nude, fast_decode.nudenet_rows),
                (YoloXDecoder, 416, 80, .3, person, fast_decode.yolox_rows))

    def test_identical_detections(self):
        image, found = Image.new("RGB", (500, 333)), 0
        for seed in range(6):
            for case in self.outputs(seed):
                slow, fast = self.pair(*case)
                expected = slow.detect(image)
                found += len(expected)
                self.assertEqual(expected, fast.detect(image))
        self.assertGreater(found, 100)

    def test_bad_model_output_still_fails(self):
        for value in (np.nan, 1.5):
            for case in self.outputs(1):
                case[4][0, 4:, 7:9] = value
                for decoder in self.pair(*case):
                    with self.assertRaises(Exception):
                        decoder.detect(Image.new("RGB", (50, 50)))


class GpuTurn(unittest.TestCase):
    def test_never_two_computations_at_once(self):
        active, peak = [], []
        def run():
            active.append(1)
            peak.append(len(active))
            time.sleep(.01)
            active.pop()
        sessions = [gpu_turn.TurnSession(types.SimpleNamespace(run=run)) for _ in range(3)]
        threads = [threading.Thread(target=s.run) for s in sessions * 3]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual((len(peak), max(peak)), (9, 1))

    def test_driver_failure_is_remembered(self):
        def run():
            raise RuntimeError("CUDA failure 700")
        with self.assertRaises(RuntimeError):
            gpu_turn.TurnSession(types.SimpleNamespace(run=run)).run()
        self.assertTrue(gpu_turn.broken.is_set())
        gpu_turn.broken.clear()


class Blur(unittest.TestCase):
    def test_hides_detail_and_keeps_size(self):
        rnd = np.random.default_rng(3)
        for size in ((1200, 800), (320, 480), (90, 90)):
            source = Image.fromarray(rnd.integers(0, 256, (size[1] // 6 + 1, size[0] // 6 + 1, 3), np.uint8))
            source = source.resize(size, Image.Resampling.NEAREST)
            out, radius = strong_blur.blur(source, 32.0)
            self.assertEqual(out.size, size)
            self.assertEqual(radius, max(32.0, min(size) * .25))
            steps = np.abs(np.diff(np.asarray(out, np.int16), axis=1))
            self.assertLessEqual(int(steps.max()), 4)


class Order(unittest.IsolatedAsyncioTestCase):
    async def order(self, arrivals, capacity=1):
        now = [100.0]
        admission = ScrollAdmission(capacity, waves=Waves(lambda: now[0]))
        got = []
        async def one(name):
            await admission.acquire(name, "c", timeout=5)
            got.append(name)
        await admission.acquire("busy", "c", timeout=5)
        tasks = []
        for at, name in arrivals:
            now[0] = 101 + at
            tasks.append(asyncio.create_task(one(name)))
            await asyncio.sleep(0)
        admission.release("busy")
        for i in range(len(arrivals)):
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            admission.release(got[i])
        await asyncio.gather(*tasks)
        self.assertFalse(admission.pending or admission.owners or admission.wave_of)
        return got

    async def test_new_screen_first_top_down_and_old_not_starved(self):
        got = await self.order([(i * .01, f"a{i}") for i in range(6)] + [(3 + i * .01, f"b{i}") for i in range(6)])
        self.assertEqual([n for n in got if n[0] == "b"], [f"b{i}" for i in range(6)])
        self.assertEqual([n for n in got if n[0] == "a"], [f"a{i}" for i in range(6)])
        self.assertGreaterEqual(sum(n[0] == "b" for n in got[:7]), 5)
        self.assertIn("a0", got[:4])

    async def test_cancelled_waiter_is_forgotten(self):
        admission = ScrollAdmission(1)
        await admission.acquire("x", "c", timeout=1)
        waiting = asyncio.create_task(admission.acquire("y", "c", timeout=5))
        await asyncio.sleep(0)
        admission.cancel("y")
        with self.assertRaises(Exception):
            await waiting
        admission.release("x")
        self.assertFalse(admission.pending or admission.owners or admission.active or admission.wave_of)


class Pool(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.seen, self.closed = [], asyncio.Event()
        self.reply = None
        async def serve(reader, writer):
            head = (await reader.readuntil(b"\r\n\r\n")).decode()
            self.seen.append(head)
            if self.reply is None:  # never answer; notice the disconnect
                await reader.read()
                self.closed.set()
            else:
                writer.write(self.reply)
                await writer.drain()
            writer.close()
        self.serve = serve
        self.server = await asyncio.start_server(serve, "127.0.0.1", 0)
        relay_pool.os.environ["PURELINE_RELAY_PORT"] = str(self.server.sockets[0].getsockname()[1])
        token = HERE / ".test-token"
        token.write_text("t" * 40)
        self.pool = relay_pool.RelayPool(token, slots=3, timeout=5)
        token.unlink()

    async def asyncTearDown(self):
        self.server.close()

    async def test_cancelled_image_closes_the_relay_call(self):
        relay_pool.WAVE.set(77)
        task = asyncio.create_task(self.pool.inspect(b"image", "image/png"))
        await asyncio.sleep(.1)
        task.cancel()
        await asyncio.wait_for(self.closed.wait(), 1)
        self.assertIn("X-Pureline-Wave: 77", self.seen[0])
        self.assertEqual((self.pool.available.qsize(), self.pool.metrics["active"]), (3, 0))

    async def test_wrong_identity_and_errors_are_rejected(self):
        body = b'{"ok":true,"backend":"modal-t4-v6-opt","outcome":{"content_hash":"0"}}'
        for status, data in ((b"200 OK", body), (b"503 Busy", body), (b"200 OK", b"[]"), (b"200 OK", b"{")):
            self.reply = b"HTTP/1.1 " + status + b"\r\nContent-Length: %d\r\n\r\n" % len(data) + data
            with self.assertRaises(InspectionRejected):
                await self.pool.inspect(b"image" + data + status, "image/png")

    async def test_images_wait_for_a_restarting_relay(self):
        port = self.server.sockets[0].getsockname()[1]
        self.server.close()
        await self.server.wait_closed()
        digest = relay_pool.hashlib.sha256(b"image").hexdigest()
        data = relay_pool.json.dumps({"ok": True, "backend": relay_pool.BACKEND, "outcome": {
            "content_hash": digest, "decision": {"action": "blur", "modelEvidenceComplete": True}}}).encode()
        self.reply = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(data) + data
        task = asyncio.create_task(self.pool.inspect(b"image", "image/png"))
        await asyncio.sleep(.8)
        self.assertFalse(task.done())
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", port)
        out = await asyncio.wait_for(task, 3)
        self.assertEqual(out["decision"]["action"], "blur")

    async def test_relay_that_never_returns_still_fails_closed(self):
        self.server.close()
        await self.server.wait_closed()
        self.pool.timeout = 1
        with self.assertRaises(InspectionTimeout):
            await self.pool.inspect(b"image", "image/png")
        self.assertEqual((self.pool.available.qsize(), self.pool.metrics["active"]), (3, 0))

    async def test_image_that_breaks_the_relay_is_given_up(self):
        self.reply = b""
        with self.assertRaises(InspectionRejected):
            await self.pool.inspect(b"image", "image/png")
        self.assertEqual(len(self.seen), relay_pool.MAX_DROPPED_CALLS)

    async def test_header_injection_is_rejected(self):
        with self.assertRaises(InspectionRejected):
            await self.pool.inspect(b"image", "image/png\r\nX-Pureline-Wave: 9")
        self.assertFalse([h for h in self.seen if "Wave: 9" in h])

    async def test_frame_leaves_image_places_and_cache_alone(self):
        images = [asyncio.create_task(self.pool.inspect(b"%d" % i, "image/png")) for i in range(3)]
        await asyncio.sleep(.1)
        digest = relay_pool.hashlib.sha256(b"frame").hexdigest()
        data = relay_pool.json.dumps({"ok": True, "backend": relay_pool.BACKEND, "outcome": {
            "content_hash": digest, "decision": {"action": "allow", "modelEvidenceComplete": True}}}).encode()
        self.reply = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(data) + data
        out = await asyncio.wait_for(self.pool.inspect_frame(b"frame", "image/jpeg", 9), 2)
        self.assertEqual(out["decision"]["action"], "allow")
        self.assertIn("X-Pureline-Wave: 9", self.seen[-1])
        self.assertEqual((len(self.pool.inflight), len(self.pool.cache)), (3, 0))
        for task in images:
            task.cancel()
        await asyncio.gather(*images, return_exceptions=True)

    def answer_with(self, content, engine, action="blur"):
        digest = relay_pool.hashlib.sha256(content).hexdigest()
        data = relay_pool.json.dumps({"ok": True, "backend": relay_pool.BACKEND, "engine": engine, "outcome": {
            "content_hash": digest, "cache_hit": False,
            "decision": {"action": action, "modelEvidenceComplete": True}}}).encode()
        self.reply = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(data) + data

    async def test_stored_answers_skip_the_gpu_until_the_engine_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v.sqlite3"
            self.pool.store = VerdictStore(path)
            self.answer_with(b"image", "engine-1")
            await self.pool.inspect(b"image", "image/png")
            self.assertEqual(self.pool.engine, "engine-1")
            self.pool.cache.clear()  # What a restart does to the memory.
            out = await self.pool.inspect(b"image", "image/png")
            self.assertEqual((len(self.seen), out["decision"]["action"], out["cache_hit"]), (1, "blur", True))
            self.assertEqual((self.pool.available.qsize(), self.pool.metrics["active"]), (3, 0))
            # Another image shows that the engine was replaced; the first is then judged again.
            self.answer_with(b"other", "engine-2")
            await self.pool.inspect(b"other", "image/png")
            self.pool.cache.clear()
            self.answer_with(b"image", "engine-2")
            await self.pool.inspect(b"image", "image/png")
            self.assertEqual(len(self.seen), 3)
            # A picture written into a page uses the store; a video frame never does.
            for remember, calls in ((True, 4), (True, 4), (False, 5), (False, 6)):
                self.answer_with(b"embedded", "engine-2")
                await self.pool.inspect_frame(b"embedded", "image/jpeg", 1, remember=remember)
                self.assertEqual(len(self.seen), calls)
            self.pool.close_now()

    async def test_broken_store_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "file").write_text("")
            self.pool.store = VerdictStore(Path(tmp) / "file/v.sqlite3")
            self.answer_with(b"image", "engine-1")
            out = await self.pool.inspect(b"image", "image/png")
            self.assertEqual((out["decision"]["action"], len(self.seen)), ("blur", 1))
            self.pool.close_now()

    async def test_uncached_frame_invalidates_picture_before_next_hit(self):
        self.pool.engine = "one"
        self.answer_with(b"picture", "one", "allow")
        self.assertEqual((await self.pool.inspect(b"picture", "image/png"))["decision"]["action"], "allow")
        self.assertTrue(self.pool.cache)
        generation = self.pool.cache_generation
        self.answer_with(b"frame", "two")
        await self.pool.inspect_frame(b"frame", "image/jpeg", 1)
        self.assertIsNot(generation, self.pool.cache_generation)
        self.assertFalse(self.pool.cache)
        self.answer_with(b"picture", "two")
        self.assertEqual((await self.pool.inspect(b"picture", "image/png"))["decision"]["action"], "blur")
        self.assertEqual(len(self.seen), 3)
        self.pool.expected_app = "release"
        self.answer_with(b"frame", "two")
        with self.assertRaises(relay_pool.InspectionRejected):
            await self.pool.inspect_frame(b"frame", "image/jpeg", 2)
        self.assertFalse(self.pool.cache)
        self.pool.expected_engine = "two"
        with self.assertRaises(relay_pool.InspectionRejected):
            self.pool.observe("release", "other", self.pool.cache_generation)

    async def test_engine_change_separates_memory_and_pending_answers(self):
        self.pool.engine = "one"
        self.answer_with(b"picture", "one")
        await self.pool.inspect(b"picture", "image/png")
        self.answer_with(b"other", "two")
        await self.pool.inspect(b"other", "image/png")
        self.answer_with(b"picture", "two")
        await self.pool.inspect(b"picture", "image/png")
        self.assertEqual(len(self.seen), 3)
        self.assertTrue((await self.pool.inspect(b"picture", "image/png"))["cache_hit"])

        started, finish = asyncio.Event(), asyncio.Event()
        async def exchange(slot, content, mime):
            slot.engine = self.pool.engine
            if slot.engine == "two":
                started.set()
                await finish.wait()
            return {"decision": {"action": "allow" if slot.engine == "two" else "blur",
                                 "modelEvidenceComplete": True}}

        self.pool._exchange_after_restart = exchange
        slow = asyncio.create_task(self.pool.inspect(b"pending", "image/png"))
        await started.wait()
        self.pool.engine = "three"
        fresh = asyncio.create_task(self.pool.inspect(b"pending", "image/png"))
        await asyncio.sleep(0)
        finish.set()
        with self.assertRaises(relay_pool.InspectionRejected):
            await slow
        self.assertEqual((await fresh)["decision"]["action"], "blur")
        self.assertEqual(self.pool.engine, "three")

    async def test_unknown_engine_and_incomplete_evidence_are_not_memory_hits(self):
        for engine, complete in ((None, True), ("known", "false")):
            with self.subTest(engine=engine):
                self.pool.engine = engine

                async def exchange(slot, content, mime):
                    slot.engine = engine
                    return {"decision": {"action": "blur", "modelEvidenceComplete": complete}}

                self.pool._exchange_after_restart = exchange
                result = await self.pool.inspect(b"picture", "image/png")
                self.assertFalse(result.get("cache_hit"))
                self.assertFalse(self.pool.cache)

    async def test_discard_disk_hit_if_engine_changes_during_lookup(self):
        self.pool.engine = "old"

        async def get(engine, content, mime):
            self.assertEqual(engine, "old")
            self.pool.engine = "new"
            return {"decision": {"action": "allow", "modelEvidenceComplete": True}}

        self.pool.store = types.SimpleNamespace(get=get)
        self.assertIsNone(await self.pool.stored(b"picture", "image/png"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
