"""Offline checks. Only in-memory fake calls are used."""
import contextlib
import copy
import hashlib
import io
import json
import sys
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import compare_test_copies as comparison


PROVIDERS = {key: ["CUDAExecutionProvider"] for key in ("personDetector", "mobileCLIP2", "nudeNet")}


def row():
    person = {"personId": "p", "detection": {"confidence": .9},
              "mobileCLIP2": {"confidence": .5, "scores": {"womanBefore": .5, "nude": .1}}}
    response = {"requestId": "random", "success": True, "errors": [],
                "runtime": {"selectedProviders": PROVIDERS, "manifestFingerprint": "c" * 64},
                "pipeline": {"partialFailure": False, "modules": {"imageDecode": {"durationMs": 1}}},
                "people": [person], "nudity": {"allRawDetections": []}}
    return {"ok": True, "backend": comparison.BACKEND, "model_ms": 12.5, "engine": "one", "outcome": {
        "cache_hit": False, "content_hash": hashlib.sha256(b"pic").hexdigest(),
        "response": response, "replacement": None, "replacement_mime_type": None,
        "decision": {"action": "allow", "modelEvidenceComplete": True}}}


class Comparison(unittest.TestCase):
    def test_requires_distinct_test_apps(self):
        first = "pureline-speed-test-before"
        comparison.check_names(first, "pureline-speed-test-after")
        for other in (first, "pureline-siglip2-private-t4-updates-20261226", ""):
            with self.assertRaises(ValueError):
                comparison.check_names(first, other)

    def test_identical_excludes_only_telemetry(self):
        a, b = row(), row()
        response = b["outcome"]["response"]
        response["requestId"] = "different"
        response["pipeline"]["modules"]["imageDecode"]["durationMs"] += 2
        self.assertFalse(comparison.compare_rows([a], [b])[1])
        response["people"][0]["mobileCLIP2"]["scores"]["womanBefore"] = .75
        b["outcome"]["decision"]["action"] = "blur"
        b["outcome"]["replacement"] = "changed"
        result, failed = comparison.compare_rows([a], [b])
        self.assertTrue(failed)
        self.assertEqual(result["max_score_delta"], .25)
        for key in ("evidence", "action", "decision", "replacement"):
            self.assertEqual(result[key], 1)
        del response["people"][0]["mobileCLIP2"]["scores"]["nude"]
        self.assertEqual(comparison.compare_rows([a], [b])[0]["score_keys"], 1)

    def test_evidence_preserves_model_identity(self):
        a, b = row(), row()
        b["outcome"]["response"]["runtime"]["manifestFingerprint"] = "d" * 64
        self.assertTrue(comparison.compare_rows([a], [b])[1])
        b = row()
        b["outcome"]["response"]["success"] = 1
        self.assertTrue(comparison.compare_rows([a], [b])[1])

    def test_default_cost_and_invalid_rates(self):
        argv = ["compare", "unused", "--old", "pureline-speed-test-a", "--new", "pureline-speed-test-b"]
        output = io.StringIO()
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
            self.assertEqual(comparison.main(), 0)
        self.assertEqual(json.loads(output.getvalue())["estimated_usd_excluding_transfer_and_build"], .592)
        with patch.object(sys, "argv", argv + ["--usd-hour", "nan"]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                comparison.main()

    def test_run_requires_an_explicit_selection(self):
        argv = ["compare", "unused", "--old", "pureline-speed-test-a", "--new", "pureline-speed-test-b", "--run"]
        with patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                comparison.main()

    def test_missing_result_is_never_a_match(self):
        error = {"ok": False, "error": "ImageDecodeError"}
        result, failed = comparison.compare_rows([error], [error])
        self.assertTrue(failed)
        self.assertEqual(result["errors"], [{"index": 1, "old": "ImageDecodeError", "new": "ImageDecodeError"}])
        with self.assertRaises(ValueError):
            comparison.compare_rows([error], [dict(error, error="message text")])
        self.assertTrue(comparison.compare_rows([row()], [error])[1])
        with self.assertRaises(ValueError):
            comparison.compare_rows([row()], [])

    def test_archive_requires_exact_content_and_uses_declared_mime(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "images_1600.tar"
            manifest = []
            with tarfile.open(path, "w") as archive:
                for i in range(1600):
                    member = tarfile.TarInfo(f"{i}.bin")
                    member.size = 3
                    archive.addfile(member, io.BytesIO(b"pic"))
                    manifest.append({"arcname": member.name, "mime": "image/jpeg",
                                     "orig_sha256": hashlib.sha256(b"pic").hexdigest()})
            index = path.with_name("manifest_1600.json")
            index.write_text(json.dumps(manifest))
            with patch.object(comparison, "EXAM_BYTES", path.stat().st_size), \
                    patch.object(comparison, "ARCHIVE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest()), \
                    patch.object(comparison, "MANIFEST_SHA256", hashlib.sha256(index.read_bytes()).hexdigest()):
                self.assertEqual(len(list(comparison.pictures(path, [3]))), 1)
                self.assertEqual(list(comparison.pictures(path)), [(b"pic", "image/jpeg")] * 1600)
                manifest[0]["mime"] = "image/png"
                index.write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    list(comparison.pictures(path))
                manifest[0]["orig_sha256"] = "wrong"
                index.write_text(json.dumps(manifest))
                with patch.object(comparison, "MANIFEST_SHA256", hashlib.sha256(index.read_bytes()).hexdigest()):
                    with self.assertRaises(ValueError):
                        list(comparison.pictures(path))


class Transport(unittest.IsolatedAsyncioTestCase):
    async def test_complete_uncached_cuda_results_only(self):
        def remote(result):
            return SimpleNamespace(remote=SimpleNamespace(aio=AsyncMock(return_value=result)))

        ready = {"ready": True, "engine": "one", "backend": comparison.BACKEND,
                 "providers": PROVIDERS}
        result = {"backend": comparison.BACKEND, "rows": [row()]}
        gpu = SimpleNamespace(ready=remote(ready), inspect_batch=remote(result))
        images = [(b"pic", "image/jpeg")] * 3
        rows, times = await comparison.measure(gpu, images, 2)
        self.assertEqual(len(rows), 3)
        self.assertEqual(times["median_p95_ms"]["engine"], [12.5, 12.5])
        gpu.ready = remote(dict(ready, providers={"mobileCLIP2": PROVIDERS["mobileCLIP2"]}))
        with self.assertRaises(RuntimeError):
            await comparison.measure(gpu, images, 1)
        gpu.ready = remote(ready)
        for key, value in (("backend", "other"), ("model_ms", float("nan"))):
            bad = copy.deepcopy(result)
            bad["rows"][0][key] = value
            gpu.inspect_batch = remote(bad)
            with self.assertRaises(RuntimeError):
                await comparison.measure(gpu, images, 1)
        for key, value in (("cache_hit", True), ("content_hash", "different")):
            bad = copy.deepcopy(result)
            bad["rows"][0]["outcome"][key] = value
            gpu.inspect_batch = remote(bad)
            with self.assertRaises(RuntimeError):
                await comparison.measure(gpu, images, 1)

    async def test_end_to_end_pinned_deployments_and_original_positions(self):
        calls = []

        def lookup(app, cls, *, environment_name):
            self.assertEqual((cls, environment_name), ("PurelineGPU", "speed-test"))
            engine = app[-1] * 64

            async def inspect(items):
                calls.append(app[-1])
                self.assertEqual(len(items), 1)
                data = row()
                data["engine"] = engine
                if app.endswith("b"):
                    data["outcome"]["replacement"] = "unexpected"
                return {"backend": comparison.BACKEND, "rows": [data]}

            ready = {"backend": comparison.BACKEND, "ready": True, "engine": engine, "providers": PROVIDERS}
            gpu = SimpleNamespace(ready=Mock(), inspect_batch=Mock())
            gpu.ready.remote.aio = AsyncMock(return_value=ready)
            gpu.inspect_batch.remote.aio = inspect
            factory = Mock()
            factory.with_options.return_value.return_value = gpu
            return factory

        args = SimpleNamespace(old="pureline-speed-test-a", new="pureline-speed-test-b",
                               old_engine="a" * 64, new_engine="b" * 64, environment="speed-test",
                               rounds=2, parallel=1, archive=None, limit=1, indices=[23])
        modal = SimpleNamespace(Cls=SimpleNamespace(from_name=lookup))
        output = io.StringIO()
        with patch.dict(sys.modules, modal=modal), contextlib.redirect_stdout(output), \
                patch.object(comparison, "pictures", return_value=[(b"pic", "image/jpeg")]):
            self.assertEqual(await comparison.run(args), 1)
            self.assertEqual(calls, ["a", "b", "b", "a"])
            self.assertEqual(json.loads(output.getvalue().splitlines()[0])["differences"]["review_indices"], [23])
            calls.clear()
            args.old_engine = "d" * 64
            with self.assertRaises(RuntimeError):
                await comparison.run(args)
            self.assertEqual(calls, [])
            args.environment = "production"
            with self.assertRaises(ValueError):
                await comparison.run(args)


if __name__ == "__main__":
    unittest.main()
