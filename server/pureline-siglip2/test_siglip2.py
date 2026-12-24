"""Run: PYTHONPATH=<classifier src> python -B test_siglip2.py"""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent / "downstream"))
from siglip2_model import SigLIP2Classifier, WholeImageWhenNobodyFound, scores_from_cosines


class Session:
    def __init__(self, value):
        self.value = value

    def run(self, feeds, names):
        self.fed = feeds["pixel_values"]
        return [self.value]


def classifier(value):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "p.npz"
        np.savez(path, class_names=np.array(["woman", "man", "uncertain", "notPerson"]),
                 embeddings=np.eye(4, 768, dtype="float32"))
        return SigLIP2Classifier(Session(value), dict(
            adapter="siglip2-image", input_size=224, input_name="pixel_values", output_name="embedding",
            temperature=100, minimum_margin=.002), path)


class Tests(unittest.TestCase):
    def test_margin_decides(self):
        for cosines, blocked in [
                ((.12, .10, .05, .02), True), ((.10, .12, .05, .02), False), ((.10, .05, .05, .12), False),
                ((.12, .10, .30, .02), True),  # "uncertain" must not hide a clear woman
                ((.1015, .10, .05, .02), False), ((.1025, .10, .05, .02), True)]:
            scores = scores_from_cosines(cosines, 0.002, 100.0)
            self.assertIs(scores["woman"] >= 0.5, blocked, cosines)
            self.assertAlmostEqual(sum(scores.values()), 1)

    def test_edges_of_a_wide_image_reach_the_model(self):
        image = Image.new("RGB", (900, 200))
        image.paste((255, 255, 255), (0, 0, 60, 200))
        c = classifier(np.eye(1, 768, dtype="float32"))
        self.assertGreater(c.classify(image, "p", "c").scores["woman"], .99)
        self.assertEqual(c.session.fed.shape, (1, 3, 224, 224))
        self.assertGreater(c.session.fed[0, 0, 100, 2], .9)
        self.assertEqual(c.session.fed[0, 0, 100, 200], -1)

    def test_invalid_output_is_an_error(self):
        with self.assertRaisesRegex(Exception, "invalid embedding"):
            classifier(np.full((1, 768), np.nan)).classify(Image.new("RGB", (9, 9)), "p", "c")

    def test_whole_image_only_when_nobody_is_found(self):
        class Detector:
            primary = "yolox"
            found = []

            def detect(self, image):
                return self.found
        d = Detector()
        wrapped = WholeImageWhenNobodyFound(d)
        self.assertEqual([p.source for p in wrapped.detect(None)], ["wholeImageFallback"])
        self.assertEqual(wrapped.primary, "yolox")
        d.found = ["person"]
        self.assertEqual(wrapped.detect(None), ["person"])


if __name__ == "__main__":
    unittest.main()
