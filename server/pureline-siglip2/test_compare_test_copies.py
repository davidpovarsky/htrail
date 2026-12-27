"""Offline checks. Only in-memory fake calls are used."""
import copy
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import compare_test_copies as comparison


def row():
    person = {"personId": "p", "detection": {"confidence": .9},
              "mobileCLIP2": {"scores": {"womanBefore": .5, "nude": .1}}}
    response = {"requestId": "random", "pipeline": {"partialFailure": False,
                "modules": {"imageDecode": {"durationMs": 1}}},
                "people": [person], "nudity": {"allRawDetections": []}}
    return {"ok": True, "model_ms": 12.5, "engine": "one", "outcome": {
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

    def test_identical_excludes_only_telemetry_and_fingerprint(self):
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

    def test_missing_result_is_never_a_match(self):
        error = {"ok": False, "error": "ImageDecodeError"}
        self.assertTrue(comparison.compare_rows([error], [error])[1])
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
            with patch.object(comparison, "EXAM_BYTES", path.stat().st_size):
                self.assertEqual(list(comparison.pictures(path)), [(b"pic", "image/jpeg")] * 1600)
                manifest[0]["orig_sha256"] = "wrong"
                index.write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    list(comparison.pictures(path))


class Transport(unittest.IsolatedAsyncioTestCase):
    async def test_complete_uncached_cuda_results_only(self):
        def remote(result):
            return SimpleNamespace(remote=SimpleNamespace(aio=AsyncMock(return_value=result)))

        ready = {"ready": True, "engine": "one", "backend": comparison.BACKEND,
                 "providers": {"vision": ["CUDAExecutionProvider"]}}
        result = {"backend": comparison.BACKEND, "rows": [row()]}
        gpu = SimpleNamespace(ready=remote(ready), inspect_batch=remote(result))
        images = [(b"pic", "image/jpeg")] * 3
        rows, times = await comparison.measure(gpu, images, 2)
        self.assertEqual(len(rows), 3)
        self.assertEqual(times["median_p95_ms"]["engine"], [12.5, 12.5])
        for key, value in (("cache_hit", True), ("content_hash", "different")):
            bad = copy.deepcopy(result)
            bad["rows"][0]["outcome"][key] = value
            gpu.inspect_batch = remote(bad)
            with self.assertRaises(RuntimeError):
                await comparison.measure(gpu, images, 1)


if __name__ == "__main__":
    unittest.main()
