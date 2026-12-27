"""Relay queue: newest screen first, parallel calls, abandoned images skipped."""
import threading, unittest
from unittest import mock
from test_cold_start import fake_verify, relay


class ScrollOrder(unittest.TestCase):
    def setUp(self):
        for target, value in (("verify", fake_verify), ("emit", lambda *a, **k: None)):
            patch = mock.patch.object(relay, target, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.gate = threading.Event()
        self.batches = []
        self.sent = threading.Condition()
        self.threads = []
        self.addCleanup(self.release)

    def release(self):
        self.gate.set()
        for thread in self.threads:
            thread.join(3)

    def remote(self, items):
        with self.sent:
            self.batches.append([b.decode() for b, _, _ in items])
            self.sent.notify_all()
        self.gate.wait(10)
        return {"backend": relay.BACKEND, "rows": [{"model_ms": 1} for _ in items]}

    def send(self, b, name, wave, **kw):
        def call():
            try: b.submit(name.encode(), "image/png", wave, **kw)
            except Exception: pass
        t = threading.Thread(target=call)
        self.threads.append(t)
        t.start()
        # Arrange distinct occupied slots or an ordered backlog even on a busy host.
        if name == "busy" or name.isdigit():
            with self.sent:
                self.assertTrue(self.sent.wait_for(lambda: any(name in batch for batch in self.batches), 3))
        else:
            with b.changed:
                self.assertTrue(b.changed.wait_for(lambda: any(j.body == name.encode() for j in b.waiting), 3))
        return t

    def test_newest_wave_first_and_oldest_not_starved(self):
        b = relay.Batcher(self.remote, parallel=1)
        threads = [self.send(b, "busy", 1)]
        threads += [self.send(b, f"old{i}", 2) for i in range(4)] + [self.send(b, f"new{i}", 3) for i in range(6)]
        self.gate.set()
        [t.join(3) for t in threads]
        order = [n for batch in self.batches[1:] for n in batch]
        self.assertEqual(sorted(order[:4]), ["new0", "new1", "new2", "old0"])
        self.assertEqual(len(order), 10)

    def test_large_images_do_not_spend_the_oldest_turn_on_a_deferred_pick(self):
        b = relay.Batcher(self.remote, parallel=0, window=0)
        body = bytes(relay.TARGET_INLINE_BYTES // 2 + 1)
        for wave in [1] + [2] * 9:
            b.waiting.append(relay.Job(body, "image/png", relay.time.time() + 30,
                                       relay.time.monotonic(), relay.Future(), wave=wave))
        order = [b.take()[0].wave for _ in range(10)]
        self.assertEqual(order[:4], [2, 2, 2, 1])
        self.assertFalse(b.waiting)

    def test_calls_run_in_parallel_and_watchdog_sees_the_oldest(self):
        b = relay.Batcher(self.remote, parallel=3)
        finished = threading.Barrier(4, timeout=5)
        dispatch = b.dispatch

        def tracked(slot, jobs):
            dispatch(slot, jobs)
            finished.wait()

        b.dispatch = tracked
        threads = [self.send(b, str(i), 1) for i in range(3)]
        self.assertEqual(len(self.batches), 3)
        self.assertEqual(b.last_start, min(b.running.values()))
        self.gate.set()
        [t.join(3) for t in threads]
        finished.wait()
        self.assertEqual(b.last_start, 0.0)

    def test_abandoned_image_never_reaches_the_gpu(self):
        b = relay.Batcher(self.remote, parallel=1)
        threads = [self.send(b, "busy", 1), self.send(b, "gone", 2, abandoned=lambda: True), self.send(b, "kept", 1)]
        threads[1].join(3)
        self.assertFalse(threads[1].is_alive())
        self.gate.set()
        [t.join(3) for t in threads]
        self.assertEqual([n for x in self.batches for n in x], ["busy", "kept"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
