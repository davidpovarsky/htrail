"""Run: PYTHONPATH=<classifier src> python -B test_siglip2.py"""
import sys
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent / "downstream"))
from siglip2_model import (
    STRICTNESS_PROFILES,
    CalibratedSigLIP2Policy,
    ComplementaryPersonAndFaceDetector,
    NudityOnBodiesOnly,
    SigLIP2Classifier,
    WholeImageWhenNobodyFound,
    nudity_score,
    raw_lead_from_scores,
    scores_from_cosines,
)
from local_image_filter.domain.models import BoundingBox, FilterAction, PersonDetection


class Session:
    def __init__(self, value):
        self.value = value

    def run(self, feeds, names):
        self.fed = feeds["pixel_values"]
        return [self.value]


def classifier(value):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "p.npz"
        np.savez(
            path,
            class_names=np.array(["woman", "man", "uncertain", "notPerson"]),
            embeddings=np.eye(4, 768, dtype="float32"),
            before=np.eye(4, 768, dtype="float32"),
            nude=np.eye(768, dtype="float32")[4:6],
            ordinary=np.eye(768, dtype="float32")[6:9],
        )
        return SigLIP2Classifier(
            Session(value),
            dict(
                adapter="siglip2-image",
                input_size=224,
                input_name="pixel_values",
                output_name="embedding",
                temperature=100,
                minimum_margin=0.002,
            ),
            path,
        )


def person_entry(pid, source, lead, bbox=(0.1, 0.1, 0.4, 0.8), conf=0.85, not_person_win=False):
    cosines = (0.10 + lead, 0.10, 0.05, 0.02) if not not_person_win else (0.04, 0.04, 0.02, 0.12)
    scores = scores_from_cosines(cosines, 0.002, 100.0)
    return {
        "personId": pid,
        "detection": {
            "personId": pid,
            "source": source,
            "confidence": conf,
            "boundingBox": {"x": bbox[0], "y": bbox[1], "width": bbox[2], "height": bbox[3]},
        },
        "mobileCLIP2": {"scores": scores},
    }


OK = dict.fromkeys(("imageDecode", "nudeNetFullImage", "personDetection", "mobileCLIP2"), "success")


def make_policy(level="strict"):
    base = types.SimpleNamespace(block_action=FilterAction.BLUR, fail_action=FilterAction.REPLACE)
    return CalibratedSigLIP2Policy(base, {"strictness_level": level})


class Tests(unittest.TestCase):
    def test_margin_decides_and_inverts_cleanly(self):
        for cosines, blocked in [
            ((0.12, 0.10, 0.05, 0.02), True),
            ((0.10, 0.12, 0.05, 0.02), False),
            ((0.10, 0.05, 0.05, 0.12), False),
            ((0.12, 0.10, 0.30, 0.02), True),  # "uncertain" must not hide a clear woman
            ((0.1015, 0.10, 0.05, 0.02), False),
            ((0.1025, 0.10, 0.05, 0.02), True),
        ]:
            scores = scores_from_cosines(cosines, 0.002, 100.0)
            self.assertIs(scores["woman"] >= 0.5, blocked, cosines)
            self.assertAlmostEqual(sum(scores.values()), 1)
            expected_lead = cosines[0] - max(cosines[1], cosines[3])
            self.assertAlmostEqual(raw_lead_from_scores(scores, 0.002, 100.0), expected_lead, places=6)

    def test_edges_of_a_wide_image_reach_the_model(self):
        image = Image.new("RGB", (900, 200))
        image.paste((255, 255, 255), (0, 0, 60, 200))
        c = classifier(np.eye(1, 768, dtype="float32"))
        self.assertGreater(c.classify(image, "p", "c").scores["woman"], 0.99)
        self.assertEqual(c.session.fed.shape, (1, 3, 224, 224))
        self.assertGreater(c.session.fed[0, 0, 100, 2], 0.9)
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

    def test_male_crowd_guard_blocks_real_woman_but_ignores_tiny_blurry_fragment(self):
        policy = make_policy("strict")
        statuses = {k: "success" for k in ("imageDecode", "nudeNetFullImage", "personDetection", "mobileCLIP2")}
        fg_man = person_entry("person-1", "yoloPersonDetector", -0.040, bbox=(0.05, 0.05, 0.55, 0.90), conf=0.90)
        bg_fragment = person_entry("person-2", "yoloPersonDetector", +0.005, bbox=(0.75, 0.20, 0.12, 0.30), conf=0.38)
        resp_crowd = {"people": [fg_man, bg_fragment], "nudity": {"fullImageRawDetections": []}, "summary": {"moduleStatuses": statuses}}
        self.assertEqual(policy.evaluate(resp_crowd).action, FilterAction.ALLOW)

        # If YuNet sees a female face on that person, or if it's a clear foreground woman, it MUST block!
        female_head = person_entry("face-head-1", "yunetHead", +0.025, bbox=(0.76, 0.21, 0.08, 0.12), conf=0.88)
        resp_mixed = {"people": [fg_man, bg_fragment, female_head], "nudity": {"fullImageRawDetections": []}, "summary": {"moduleStatuses": statuses}}
        self.assertEqual(policy.evaluate(resp_mixed).action, FilterAction.BLUR)

    def test_woman_in_a_mixed_crowd_is_hidden_when_head_and_body_agree(self):
        """Both were too unsure alone, so a woman in the second row of an audience was shown."""
        man = person_entry("person-1", "yoloPersonDetector", -0.030, bbox=(0.4, 0.2, 0.5, 0.8), conf=0.9)
        body = person_entry("person-2", "yoloPersonDetector", -0.002, bbox=(0.1, 0.3, 0.1, 0.2), conf=0.6)
        head = person_entry("face-head-1", "yunetHead", +0.0094, bbox=(0.1, 0.3, 0.06, 0.08))
        policy = make_policy()

        def decide(*people):
            return policy.evaluate({"summary": {"moduleStatuses": OK}, "people": list(people)}).action

        self.assertEqual(decide(man, body, head), FilterAction.BLUR)
        self.assertEqual(decide(man, head), FilterAction.ALLOW)  # a head alone, among men
        self.assertEqual(decide(man, body), FilterAction.ALLOW)

    def test_two_women_in_an_audience_are_hidden_together(self):
        man = person_entry("person-1", "yoloPersonDetector", -0.030, bbox=(0.3, 0.2, 0.5, 0.8), conf=0.9)
        women = [person_entry(f"person-{n}", "yoloPersonDetector", +0.007, bbox=(0.1 * n, 0.6, 0.1, 0.2), conf=0.6) for n in (2, 3)]
        policy = make_policy()

        def decide(*people):
            return policy.evaluate({"summary": {"moduleStatuses": OK}, "people": list(people)}).action

        self.assertEqual(decide(man, *women), FilterAction.BLUR)
        self.assertEqual(decide(man, women[0]), FilterAction.ALLOW)

    def test_group_is_judged_at_least_as_strictly_as_the_release_before(self):
        def decide(before, count, level="strict"):
            people = [person_entry(f"person-{n}", "yoloPersonDetector", -0.030, bbox=(0.2 * n, 0.2, 0.2, 0.7)) for n in range(count)]
            people[-1]["mobileCLIP2"]["scores"]["womanBefore"] = before
            return make_policy(level).evaluate({"summary": {"moduleStatuses": OK}, "people": people}).action

        self.assertEqual(decide(0.51, 3), FilterAction.BLUR)
        self.assertEqual(decide(0.49, 3), FilterAction.ALLOW)
        self.assertEqual(decide(0.51, 2), FilterAction.ALLOW)
        self.assertEqual(decide(0.51, 3, "ultra_strict"), FilterAction.BLUR)
        self.assertEqual(decide(0.51, 3, "medium"), FilterAction.ALLOW)

    def test_as_many_people_are_examined_as_the_engine_before(self):
        """With 10 the clearest woman of an audience was never looked at: she was person 12."""
        import inspect
        self.assertGreaterEqual(inspect.signature(ComplementaryPersonAndFaceDetector.__init__).parameters["max_yolox"].default, 12)

    def test_nudenet_ignores_objects_and_shirtless_man_false_breast_but_catches_male_nudity(self):
        policy = make_policy("strict")
        statuses = {k: "success" for k in ("imageDecode", "nudeNetFullImage", "personDetection", "mobileCLIP2")}

        # 1. Pure object (salad / galaxy / joystick) with low-conf NudeNet false alarm -> ALLOW
        obj_whole = person_entry("whole-image-1", "wholeImageFallback", -0.05, not_person_win=True)
        resp_obj = {
            "people": [obj_whole],
            "nudity": {"fullImageRawDetections": [{"rawLabel": "MALE_GENITALIA_EXPOSED", "confidence": 0.44}]},
            "summary": {"moduleStatuses": statuses},
        }
        self.assertEqual(policy.evaluate(resp_obj).action, FilterAction.ALLOW)

        # 2. Clearly-male swimmer with false FEMALE_BREAST_EXPOSED -> ALLOW
        swimmer = person_entry("person-1", "yoloPersonDetector", -0.050, bbox=(0.2, 0.02, 0.5, 0.94), conf=0.92)
        resp_swimmer = {
            "people": [swimmer],
            "nudity": {"fullImageRawDetections": [{"rawLabel": "FEMALE_BREAST_EXPOSED", "confidence": 0.83}]},
            "summary": {"moduleStatuses": statuses},
        }
        self.assertEqual(policy.evaluate(resp_swimmer).action, FilterAction.ALLOW)

        # 3. Genuine male nudity (high-confidence MALE_GENITALIA_EXPOSED on a man) -> BLUR
        resp_male_nude = {
            "people": [swimmer],
            "nudity": {"fullImageRawDetections": [{"rawLabel": "MALE_GENITALIA_EXPOSED", "confidence": 0.78}]},
            "summary": {"moduleStatuses": statuses},
        }
        self.assertEqual(policy.evaluate(resp_male_nude).action, FilterAction.BLUR)

    def test_faint_male_nudity_needs_a_bare_torso_and_an_explicit_trace(self):
        statuses = {k: "success" for k in ("imageDecode", "nudeNetFullImage", "personDetection", "mobileCLIP2")}
        man = person_entry("person-1", "yoloPersonDetector", -0.050, bbox=(0.2, 0.02, 0.5, 0.94), conf=0.92)
        torso, trace = ("FEMALE_BREAST_EXPOSED", 0.76), ("MALE_GENITALIA_EXPOSED", 0.26)
        for full, crop, action in [
            ([torso], [trace], FilterAction.BLUR),
            ([torso], [], FilterAction.ALLOW),  # a swimmer
            ([trace], [], FilterAction.ALLOW),  # food, hands
            ([torso, ("FEMALE_GENITALIA_EXPOSED", 0.55)], [], FilterAction.ALLOW),  # a swimmer, seen in tests
            ([("BUTTOCKS_EXPOSED", 0.59)], [], FilterAction.BLUR),
        ]:
            rows = lambda items: [{"rawLabel": label, "confidence": value} for label, value in items]
            response = {
                "people": [man],
                "nudity": {"fullImageRawDetections": rows(full), "personCropRawDetections": rows(crop)},
                "summary": {"moduleStatuses": statuses},
            }
            self.assertEqual(make_policy().evaluate(response).action, action, (full, crop))

    def test_nudity_check_skips_helper_crops_but_never_the_full_image_or_a_body(self):
        inner = types.SimpleNamespace(detect=lambda image, **k: ["seen"], detector="session owner")
        wrapped = NudityOnBodiesOnly(inner)
        self.assertEqual(wrapped.detect(None, source="fullImage"), ["seen"])
        for person, expected in [("person-1", ["seen"]), ("face-person-1", ["seen"]), ("upper-person-1", []),
                                 ("face-head-1", []), ("whole-image-1", [])]:
            self.assertEqual(wrapped.detect(None, person_id=person), expected, person)
        self.assertEqual(wrapped.detector, "session owner")

    def test_nudity_is_a_second_question_that_never_changes_the_class(self):
        value = np.zeros((1, 768), dtype="float32")
        value[0, 1], value[0, 5], value[0, 7] = 0.3, 0.2, 0.1
        found = classifier(value).classify(Image.new("RGB", (50, 50)), "p", "c")
        self.assertEqual(found.predicted_class, "man")
        self.assertGreater(found.scores["nude"], 0.99)
        self.assertEqual(nudity_score([0.09], [0.0]), 0.0)

    def test_nude_man_in_a_painting_is_hidden_without_nudenet(self):
        def decide(lead, source="yoloPersonDetector", raw=()):
            man = person_entry("p", source, -0.05)
            man["mobileCLIP2"]["scores"]["nude"] = nudity_score([0.15], [0.15 - lead])
            return make_policy().evaluate({
                "summary": {"moduleStatuses": {n: "success" for n in ("imageDecode", "nudeNetFullImage", "personDetection", "mobileCLIP2")}},
                "people": [man], "nudity": {"fullImageRawDetections": list(raw), "personCropRawDetections": []}}).action
        faint = [{"rawLabel": "FEMALE_GENITALIA_EXPOSED", "confidence": 0.25}]
        self.assertEqual(decide(0.031), FilterAction.BLUR)
        self.assertEqual(decide(0.031, "wholeImageFallback"), FilterAction.BLUR)
        self.assertEqual(decide(0.029), FilterAction.ALLOW)
        self.assertEqual(decide(0.021, raw=faint), FilterAction.BLUR)
        self.assertEqual(decide(0.019, raw=faint), FilterAction.ALLOW)
        self.assertEqual(decide(0.06, "yunetHead"), FilterAction.ALLOW)

    def test_strictness_levels_are_monotone(self):
        statuses = {k: "success" for k in ("imageDecode", "nudeNetFullImage", "personDetection", "mobileCLIP2")}
        borderline = person_entry("person-1", "yoloPersonDetector", +0.003, bbox=(0.2, 0.1, 0.5, 0.8), conf=0.88)
        resp = {"people": [borderline], "nudity": {"fullImageRawDetections": []}, "summary": {"moduleStatuses": statuses}}
        self.assertEqual(make_policy("ultra_strict").evaluate(resp).action, FilterAction.BLUR)
        self.assertEqual(make_policy("strict").evaluate(resp).action, FilterAction.BLUR)
        self.assertEqual(make_policy("medium").evaluate(resp).action, FilterAction.ALLOW)
        self.assertEqual(make_policy("light").evaluate(resp).action, FilterAction.ALLOW)
        self.assertEqual(set(STRICTNESS_PROFILES), {"ultra_strict", "strict_plus", "strict", "medium", "light"})


if __name__ == "__main__":
    unittest.main()
