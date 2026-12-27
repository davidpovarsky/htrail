"""A sleeping GPU must delay images, not fail them or restart the relay."""
import sys, threading, time, types, unittest
from pathlib import Path
from unittest import mock

modal = types.ModuleType("modal")
modal.Cls = mock.MagicMock()
sys.modules.setdefault("modal", modal)
with mock.patch.object(Path, "read_text", return_value="t" * 40):
    import modal_relay as relay
from relay_recovery import watchdog_status

IMAGE = b"synthetic"


def fake_verify(row, body, mime):
    return {"decision": {"action": "allow"}}


class RelayPrivacy(unittest.TestCase):
    def test_rejected_picture_does_not_log_remote_text(self):
        marker = "synthetic.invalid/private-path"
        row = {"ok": False, "error": marker}
        batch = types.SimpleNamespace(running={}, remote=lambda items: {"backend": relay.BACKEND, "rows": [row]})
        job = relay.Job(IMAGE, "image/png", time.time() + 5, time.monotonic(), relay.Future())
        with mock.patch.object(relay, "emit") as emit:
            relay.Batcher.dispatch(batch, 0, [job])
        with self.assertRaises(ValueError):
            job.future.result(timeout=0)
        self.assertNotIn(marker, str(emit.call_args_list))
        emit.assert_called_once_with("image_error", reason="ValueError", remote_reason="remote",
                                     rpc_ms=mock.ANY, batch_size=1)


class ColdStart(unittest.TestCase):
    def setUp(self):
        self.calls = []
        for target, value in (("verify", fake_verify), ("emit", lambda *a, **k: None),
                              ("WARM_IDLE_SECONDS", .2), ("DEADLINE_SECONDS", .3)):
            patch = mock.patch.object(relay, target, value)
            patch.start()
            self.addCleanup(patch.stop)

    def remote(self, items):
        self.calls.append(("inspect", len(items), [d - time.time() for _, _, d in items]))
        return {"backend": relay.BACKEND, "rows": [{"model_ms": 1} for _ in items]}

    def batcher(self, ready):
        return relay.Batcher(self.remote, ready=ready)

    def test_identity_on_readiness_and_each_answer(self):
        with mock.patch.object(relay, "ENGINE", "first"):
            handler = mock.Mock(path="/engine")
            relay.Handler.do_GET(handler)
            handler.send_obj.assert_called_once_with(200, {"app": relay.NAME, "engine": "first"})
            def remote(items):
                return {"backend": relay.BACKEND, "rows": [{"model_ms": 1, "engine": "second"}]}
            result = relay.Batcher(remote).submit(IMAGE, "image/png")
            self.assertEqual((result["app"], result["engine"]), (relay.NAME, "second"))

    def test_cold_images_wait_and_all_succeed(self):
        def ready():
            self.calls.append("ready")
            time.sleep(.6)  # twice the inspection deadline
        b = self.batcher(ready)
        time.sleep(.25)
        results = []
        threads = [threading.Thread(target=lambda: results.append(b.submit(IMAGE, "image/png")["ok"])) for _ in range(4)]
        [t.start() for t in threads]
        time.sleep(.3)
        self.assertTrue(b.warming and b.healthy())
        [t.join(3) for t in threads]
        self.assertEqual(results, [True] * 4)
        self.assertEqual(self.calls.count("ready"), 1)
        remote_limits = [d for c in self.calls if c != "ready" for d in c[2]]
        self.assertTrue(all(0 < d <= .3 for d in remote_limits))

    def test_warm_gpu_is_not_probed_again(self):
        b = self.batcher(lambda: self.calls.append("ready"))
        b.submit(IMAGE, "image/png")
        self.assertNotIn("ready", self.calls)

    def test_prewarm_once_only_when_idle(self):
        gate = threading.Event()
        def ready():
            self.calls.append("ready")
            gate.wait(2)
        b = self.batcher(ready)
        self.assertFalse(b.prewarm())
        time.sleep(.25)
        self.assertTrue(b.prewarm())
        self.assertFalse(b.prewarm())
        gate.set()
        self.assertTrue(b.submit(IMAGE, "image/png")["ok"])
        self.assertEqual(self.calls.count("ready"), 1)

    def test_failed_start_fails_closed_then_recovers(self):
        outcomes = [RuntimeError("down"), None]
        def ready():
            value = outcomes.pop(0)
            if value:
                raise value
        b = self.batcher(ready)
        time.sleep(.25)
        with self.assertRaises(ValueError):
            b.submit(IMAGE, "image/png")
        self.assertEqual(self.calls, [])
        self.assertTrue(b.submit(IMAGE, "image/png")["ok"])

    def test_limits_fit_inside_browser_timeout(self):
        self.assertLess(relay.WARM_IDLE_SECONDS, 45)
        self.assertLess(relay.JOB_SECONDS, 54)

    def test_watchdog_allows_warm_up_but_not_a_stuck_inspection(self):
        live = types.SimpleNamespace(is_alive=lambda: True)
        b = types.SimpleNamespace(thread=live, last_start=10, warming=True)
        self.assertIsNone(watchdog_status(b, 1, clock=lambda: 70))
        self.assertEqual(watchdog_status(b, 1, clock=lambda: 138), "warm_stalled")
        b.warming = False
        self.assertEqual(watchdog_status(b, 1, clock=lambda: 70), "rpc_stalled")


if __name__ == "__main__":
    unittest.main(verbosity=2)
