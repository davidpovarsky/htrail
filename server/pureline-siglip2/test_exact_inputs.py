"""Run with the pinned classifier src on PYTHONPATH."""
import io
import json
import os
import runpy
import sys
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from local_image_filter.config import load_settings
from local_image_filter.domain.models import BoundingBox, FilterAction, FilterDecision, PersonDetection
from local_image_filter.inference.nudenet import NudeNetDetector
from local_image_filter.inference.nudenet_decoder import NudeNetYoloV8Decoder
from local_image_filter.inference.yolox_decoder import YoloXDecoder
from local_image_filter.pipeline import service
from downstream import exact_inputs
from model_build import select_build
from test_siglip2 import classifier

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pureline-image-speed/downstream"))
import strong_blur


class Speed(unittest.TestCase):
    def test_pinned_detector_inputs_are_bit_exact(self):
        rng = np.random.default_rng(7)
        for w, h in [(1, 1), (416, 416), (320, 321), (17, 3), (1013, 1536), (431, 197)]:
            image = Image.fromarray(rng.integers(0, 256, (h, w, 3), np.uint8))
            for source in image, image.convert("RGBA"), image.convert("L"):
                for cls, make, size in [(YoloXDecoder, exact_inputs._yolox_tensor, 416),
                                        (NudeNetYoloV8Decoder, exact_inputs._nudenet_tensor, 320)]:
                    wanted, scale = cls._tensor(SimpleNamespace(input_size=size), source)
                    got, actual = make(source, size)
                    self.assertTrue(got.flags.c_contiguous)
                    self.assertEqual((got.shape, got.dtype, actual), (wanted.shape, wanted.dtype, scale))
                    self.assertEqual(got.tobytes(), wanted.tobytes())

    def pipeline(self, action, batch=False):
        settings = load_settings(HERE / "gpu.toml").data
        info = [SimpleNamespace(name="image", type="tensor(float)")]
        # One real decoded box per call, with the pinned adapter assigning evidence IDs.
        output = np.zeros((1, 22, 1), dtype=np.float32)
        output[0, :5, 0] = [50, 60, 30, 20, .9]
        session = SimpleNamespace(inputs=info, outputs=info, run=Mock(return_value=[output]))
        net = NudeNetDetector.__new__(NudeNetDetector)
        net.labels = ["label"] * 18
        net.detector = NudeNetYoloV8Decoder(session, input_size=320, class_count=18,
                                            confidence_threshold=.2, iou_threshold=.45)
        people = [PersonDetection("person-1", "yoloPersonDetector", .95, BoundingBox(0, 0, 1, 1)),
                  PersonDetection("part", "yoloPersonDetector", .8, BoundingBox(0, 0, .35, .5))]
        clip = classifier(np.eye(1, 768, dtype=np.float32))
        clip.session.run = Mock(side_effect=lambda feeds, names: [np.eye(len(feeds["pixel_values"]), 768)])
        pipe = service.ImageSafetyPipeline(
            settings=settings, nudenet=net, mobileclip=clip,
            person_detector=SimpleNamespace(detect=lambda image: people, primary=SimpleNamespace(detector=Mock())),
            policy=SimpleNamespace(evaluate=lambda response: FilterDecision(action, ("fixed",))),
            cache=Mock(get=Mock(return_value=None)), diagnostics=Mock(), runtime_info={})
        exact_inputs.install(pipe)
        return strong_blur.StrongBlurPipeline(pipe, analyze_with_image=partial(exact_inputs.analyze_with_image, batch=batch))

    @staticmethod
    def source():
        buf = io.BytesIO()
        Image.new("RGB", (256, 128), "teal").save(buf, format="PNG")
        return buf.getvalue()

    def test_decode_once_and_keep_distinct_crop_evidence(self):
        for action in (FilterAction.BLUR, FilterAction.REPLACE, FilterAction.ALLOW):
            fast = self.pipeline(action)
            source = self.source()
            with patch.object(strong_blur, "decode_image", side_effect=AssertionError("second decode")), \
                 patch.object(exact_inputs, "decode_image", wraps=service.decode_image) as decode:
                result = fast.filter_bytes(source, "image/png")
                self.assertEqual(decode.call_count, 1)
            self.assertEqual(fast.nudenet.detector.session.run.call_count, 2)
            self.assertEqual(result.response["errors"], [])
            nude = result.response["nudity"]
            self.assertEqual([d["detectionId"] for d in nude["allRawDetections"]],
                             ["nudity-full-1", "nudity-person-1-1", "nudity-part-1"])
            self.assertEqual(nude["personCropRawDetections"][0]["cropId"], "person-1-crop")
            self.assertEqual(result.replacement_bytes is None, action == FilterAction.ALLOW)
            fast.inner.cache.get.return_value = result
            with patch.object(strong_blur, "decode_image", wraps=service.decode_image) as decode:
                again = fast.filter_bytes(source, "image/png")
            self.assertEqual(decode.call_count, int(action != FilterAction.ALLOW))
            self.assertEqual(result.replacement_bytes, again.replacement_bytes)
            self.assertIsNone(exact_inputs._frame.get())

    def test_blur_encodes_the_filtered_pixels_at_original_quality(self):
        # Repeating the same implementation on a cache hit would miss a clear-image leak.
        pixels = np.random.default_rng(11).integers(0, 256, (121, 259, 3), dtype=np.uint8)
        source = Image.fromarray(pixels)
        data, expected = io.BytesIO(), io.BytesIO()
        source.save(data, format="PNG")
        blurred, _ = strong_blur.blur(source, 32.0)
        blurred.save(expected, format="JPEG", quality=80)
        result = self.pipeline(FilterAction.BLUR).filter_bytes(data.getvalue(), "image/png")
        self.assertEqual(result.replacement_mime_type, "image/jpeg")
        self.assertEqual(result.replacement_bytes, expected.getvalue())

    def test_batch_is_per_request_and_keeps_order(self):
        pipe = self.pipeline(FilterAction.ALLOW, batch=True)
        for _ in range(2):
            result = pipe.filter_bytes(self.source(), "image/png")
            self.assertFalse(result.response["errors"])
            self.assertEqual([p["mobileCLIP2"]["predictedClass"] for p in result.response["people"]],
                             ["woman", "man"])
        self.assertEqual(pipe.mobileclip.session.run.call_count, 2)
        self.assertEqual(pipe.nudenet.detector.session.run.call_count, 4)

    def test_failed_full_inference_is_never_reused(self):
        pipe = self.pipeline(FilterAction.REPLACE)
        run = pipe.nudenet.detector.session.run
        run.side_effect = [RuntimeError("failed"), run.return_value, run.return_value]
        result = pipe.filter_bytes(self.source(), "image/png")
        self.assertEqual(run.call_count, 3)
        self.assertEqual(result.response["summary"]["moduleStatuses"]["nudeNetFullImage"], "failed")
        self.assertEqual(len(result.response["nudity"]["personCropRawDetections"]), 2)
        with self.assertRaises(ValueError):
            pipe.filter_bytes(b"", "image/png")
        self.assertIsNone(exact_inputs._frame.get())

    def test_packaged_hooks_and_model_are_part_of_verdict_identity(self):
        # Simulate image assembly without importing the SDK or accessing a runtime tree.
        modal = Mock()
        image = modal.Image.from_registry.return_value
        for method in ("entrypoint", "apt_install", "pip_install_from_requirements",
                       "add_local_file", "env"):
            getattr(image, method).return_value = image
        manifest = json.dumps({"models": [{"role": "mobileCLIP2"}],
                               "classifier_files": {}, "external_files": {}})

        def assemble(changed):
            def contents(path):
                return b"changed" if path.name == changed else b"original"
            with patch.dict(sys.modules, modal=modal), patch.dict(os.environ, {
                "PURELINE_BATCH_CROPS": "0", "PURELINE_FP16": "0"
            }), patch.object(Path, "read_text", return_value=manifest), patch.object(Path, "read_bytes", contents):
                return runpy.run_path(str(HERE / "pureline_gpu.py"))["ENGINE"]

        initial = assemble(None)
        uploaded = {Path(call.args[0]).name for call in image.add_local_file.call_args_list}
        for name in ("exact_inputs.py", "strong_blur.py", "runtime_factory.py", "siglip2_model.py",
                     "runtime-manifest-siglip2.json", "siglip2_prompts.npz", "siglip2_vision.onnx"):
            self.assertIn(name, uploaded)
            self.assertNotEqual(assemble(name), initial)

    def test_experiment_cannot_use_stale_prompts_or_revision(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("build", "build-fp16"):
                (root / name).mkdir()
            original = {"role": "mobileCLIP2", "revision": "current", "artifacts": [{"sha256": "new"}]}
            (root / "build/runtime-manifest-siglip2.json").write_text(json.dumps({"models": [original]}))
            for update in ({"revision": "old"}, {"artifacts": [{"sha256": "old"}]}):
                vision = {**original, "fp16": True, **update}
                (root / "build-fp16/runtime-manifest-siglip2.json").write_text(json.dumps({"models": [vision]}))
                with self.assertRaises(ValueError):
                    select_build(root, "pureline-speed-test-new", {"PURELINE_FP16": "1"})

    def test_export_selection_is_explicit(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for batch in (False, True):
                for half in (False, True):
                    name = "build" + ("-batch" if batch else "") + ("-fp16" if half else "")
                    (root / name).mkdir()
                    vision = {"role": "mobileCLIP2"}
                    if batch or half:
                        vision.update(batchCrops=batch, fp16=half)
                    path = root / name / "runtime-manifest-siglip2.json"
                    path.write_text(json.dumps({"models": [vision]}))
                    env = {"PURELINE_BATCH_CROPS": str(int(batch)), "PURELINE_FP16": str(int(half))}
                    self.assertEqual(select_build(root, "pureline-speed-test-new", env), root / name)
                    if batch or half:
                        with self.assertRaises(ValueError):
                            select_build(root, "production", env)
            self.assertEqual(select_build(root, "production", {}), root / "build")
            (root / "build/runtime-manifest-siglip2.json").write_bytes(path.read_bytes())
            with self.assertRaises(ValueError):
                select_build(root, "production", {})


if __name__ == "__main__":
    unittest.main()
