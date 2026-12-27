"""Offline tests. Put the pinned classifier src on PYTHONPATH, then run python -B test_batch.py."""
from contextlib import nullcontext
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from test_siglip2 import BoundingBox, ComplementaryPersonAndFaceDetector, classifier
from local_image_filter.inference.base import InferenceError


class CropBatchTests(unittest.TestCase):
    def setUp(self):
        self.model = classifier(None)
        self.inputs = []

        def run(feeds, names):
            self.assertEqual(names, ["embedding"])
            pixels = feeds["pixel_values"]
            self.inputs.append(pixels)
            rows = np.zeros((len(pixels), 768), dtype=np.float32)
            rows[:, :3] = pixels[:, :, 0, 0]
            rows[:, 3:9] = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
            return [rows]

        self.model.session.run = run

    @staticmethod
    def crops(collect, count):
        return [collect(Image.new("RGB", (81, 79), (n * 12, n, 255 - n)),
                        f"person-{n}", BoundingBox(0, 0, 1, 1), 0.15, 0.2)
                for n in range(count)]

    def classify(self, crop):
        return self.model.classify(crop.image, crop.person_id, crop.crop_id).to_dict()

    def test_one_run_per_picture_with_every_score_in_the_original_order(self):
        for count in (0, 1, 3, 22):
            self.inputs.clear()
            with self.model.collect_crops() as collect:
                crops = self.crops(collect, count)
                got = list(map(self.classify, crops))
            self.assertEqual(len(self.inputs), int(count > 0))
            expected = list(map(self.classify, crops))
            self.assertEqual(got, expected)
            if count:
                self.assertEqual(len(self.inputs), count + 1)
                np.testing.assert_array_equal(self.inputs[0], np.concatenate(self.inputs[1:]))
                self.assertIn("womanBefore", got[0]["scores"])
                self.assertIn("nude", got[0]["scores"])

    def test_interleaved_pictures_and_aborted_scope_do_not_share_results(self):
        with self.model.collect_crops() as collect:
            a, b = self.crops(collect, 2)
            self.classify(a)
            with self.assertRaises(ValueError), self.model.collect_crops() as other:
                self.classify(self.crops(other, 1)[0])
                raise ValueError("aborted")
            second = self.classify(b)
        self.assertEqual(second, self.classify(b))
        self.assertEqual([len(x) for x in self.inputs], [2, 1, 1])

    def test_bad_batch_never_retried_and_wrong_order_never_misassigned(self):
        for value in (np.zeros((1, 768)), np.zeros((2, 767)), np.full((2, 768), np.nan)):
            self.model.session.run = Mock(return_value=[value])
            with self.model.collect_crops() as collect:
                for crop in self.crops(collect, 2):
                    with self.assertRaises(InferenceError):
                        self.classify(crop)
            self.model.session.run.assert_called_once()
        with self.model.collect_crops() as collect:
            a, b = self.crops(collect, 2)
            for crop in (b, a):
                with self.assertRaises(InferenceError):
                    self.classify(crop)

    def test_rgb_copy_elided_without_changing_pixels_for_other_modes(self):
        detector = object.__new__(ComplementaryPersonAndFaceDetector)
        detector._lock = threading.Lock()
        detector._face = Mock()
        detector._face.detect.return_value = (None, None)
        detector._cv2 = types.SimpleNamespace(cvtColor=lambda pixels, mode: pixels, COLOR_RGB2BGR=1)
        detector.max_input_dimension = 768
        for mode in ("RGB", "RGBA", "L"):
            image = Image.fromarray(np.arange(80 * 120 * 3, dtype=np.uint8).reshape(80, 120, 3)).convert(mode)
            rgb = image.convert("RGB")
            expected = np.asarray(rgb.resize((224, 224), Image.Resampling.BILINEAR), dtype=np.float32)
            with patch.object(image, "convert", wraps=image.convert) as convert:
                tensor = self.model._tensor(image)
                detector._detect_faces(image)
            self.assertEqual(convert.call_count, 0 if mode == "RGB" else 2)
            np.testing.assert_array_equal(tensor, (expected / 127.5 - 1.0).transpose(2, 0, 1)[None])
            np.testing.assert_array_equal(detector._face.detect.call_args.args[0], np.asarray(rgb))


class ExportTests(unittest.TestCase):
    def setUp(self):
        # The exporter normally runs on Modal. Exercise only its local artifact routing with a fake.
        spec = importlib.util.spec_from_file_location("prepare_model", Path(__file__).with_name("prepare_model.py"))
        self.module = importlib.util.module_from_spec(spec)
        fake = Mock()
        fake.App.return_value.run.return_value = nullcontext()
        with patch.dict(sys.modules, modal=fake):
            spec.loader.exec_module(self.module)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = self.module.HERE = Path(temp.name)
        original_read = Path.read_text
        def read(path, *args, **kwargs):
            if path.name == "runtime-manifest-fully-official.json":
                return '{"models": []}'
            return original_read(path, *args, **kwargs)
        self.enterContext(patch.object(Path, "read_text", read))
        self.base = self.root / "build"
        self.base.mkdir()
        self.vision = self.base / "siglip2_vision.onnx"
        self.vision.write_bytes(b"original graph")
        (self.root / "prompts.json").write_text(json.dumps({"classes": ["a"]}))
        self.prompts = self.base / "siglip2_prompts.npz"
        self.prompts.write_bytes(b"unchanged")
        self.manifest = self.base / "runtime-manifest-siglip2.json"
        self.manifest.write_text(json.dumps({"models": [
            {"role": "personDetector"},
            {"role": "mobileCLIP2", "source": self.module.MODEL, "revision": "pinned",
             "runtimeFile": self.vision.name, "runtimeSHA256": hashlib.sha256(self.vision.read_bytes()).hexdigest(),
             "classNames": ["a"], "artifacts": [{"file": self.prompts.name,
                                                  "sha256": hashlib.sha256(b"unchanged").hexdigest()}]},
        ]}))

    def test_experimental_builds_keep_default_unchanged(self):
        self.module.export.remote.return_value = (0.0, b"test vision")
        original = self.manifest.read_bytes()
        for args, folder, batch, half in [
            (["--batch-crops"], "build-batch", True, False),
            (["--fp16"], "build-fp16", False, True),
            (["--batch-crops", "--fp16"], "build-batch-fp16", True, True),
        ]:
            with patch("builtins.print"):
                self.module.main(args)
            self.module.export.remote.assert_called_with(None, "pinned", batch, half)
            build = self.root / folder
            for file in build.iterdir():
                self.assertEqual(file.stat().st_mode & 0o777, 0o644, file.name)
            models = json.loads((build / self.manifest.name).read_text())["models"]
            self.assertEqual(models[0], {"role": "personDetector"})
            clip = models[1]
            self.assertEqual((clip["batchCrops"], clip["fp16"]), (batch, half))
            for name in ("inputs", "outputs"):
                self.assertEqual(clip[name][0]["shape"][0], "batch" if batch else 1)
                self.assertEqual(clip[name][0]["type"], "tensor(float)")
            self.assertEqual((build / self.prompts.name).read_bytes(), b"unchanged")
            self.assertEqual(self.manifest.read_bytes(), original)

    def test_experiment_cannot_write_through_a_build_alias(self):
        self.module.export.remote.return_value = (0.0, b"experimental graph")
        (self.root / "build-fp16").symlink_to(self.base, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.module.main(["--fp16"])
        self.module.export.remote.assert_not_called()
        self.assertEqual(self.vision.read_bytes(), b"original graph")

    def test_old_temporary_link_cannot_truncate_default_graph(self):
        self.module.export.remote.return_value = (0.0, b"experimental graph")
        folder = self.root / "build-fp16"
        folder.mkdir()
        (folder / "siglip2_vision.onnx.new").hardlink_to(self.vision)
        with patch("builtins.print"):
            self.module.main(["--fp16"])
        self.assertEqual(self.vision.read_bytes(), b"original graph")
        self.assertEqual((folder / self.vision.name).read_bytes(), b"experimental graph")

    def test_prompt_refresh_cannot_relabel_a_swapped_or_experimental_graph(self):
        self.module.export.remote.return_value = ("wrong", 0.0, b"new prompts", b"discarded")
        self.vision.write_bytes(b"other graph")
        with self.assertRaises(ValueError):
            self.module.main(["--prompts-only"])
        self.vision.write_bytes(b"original graph")
        manifest = json.loads(self.manifest.read_text())
        manifest["models"][1]["fp16"] = True
        self.manifest.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            self.module.main(["--prompts-only"])
        self.module.export.remote.assert_not_called()

    def test_prompt_refresh_uses_the_retained_graph_revision(self):
        self.module.export.remote.return_value = ("pinned", 0.0, b"new prompts", b"discarded")
        with patch("builtins.print"):
            self.module.main(["--prompts-only"])
        self.module.export.remote.assert_called_once_with({"classes": ["a"]}, "pinned")
        self.assertEqual(self.vision.read_bytes(), b"original graph")
        self.assertEqual(self.prompts.read_bytes(), b"new prompts")
        self.assertEqual(json.loads(self.manifest.read_text())["models"][1]["revision"], "pinned")

    def test_modified_prompt_artifact_rejected_before_export(self):
        self.prompts.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.module.main(["--fp16"])
        self.module.export.remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
