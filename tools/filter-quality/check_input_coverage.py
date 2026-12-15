#!/usr/bin/env python3
"""Synthetic geometry/completion controls; no real-model inference."""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_contract import prepare_runtime
prepare_runtime()
from local_image_filter.config import load_settings
from local_image_filter.domain.models import BoundingBox, PersonDetection, PersonClassification, FilterAction, FilterDecision, FilterOutcome
from local_image_filter.runtime.container import build_runtime
from downstream.coverage_pipeline import AspectPreservingClassifier, CoverageCheckedPipeline, coverage_failures, FrameGeometry, blocking_evidence_sufficient, COVERAGE_REVISION, _face_preserving_input
from downstream.face_fallback import FaceFallbackPersonDetector, PersonCoverageLimitError, _crop_contains_face


def person(index, box=None):
    return PersonDetection("person-" + str(index), "yoloPersonDetector", 0.9,
                           box or BoundingBox(0.1, 0.05, 0.2, 0.8))


def complete_response(count=1):
    people = []
    for index in range(count):
        key = "person-" + str(index)
        people.append({
            "personId": key,
            "crop": {"cropId": key + "-crop"},
            "mobileCLIP2": {
                "personId": key, "cropId": key + "-crop",
                "scores": {"woman": 0.01, "man": 0.98, "uncertain": 0.01, "notPerson": 0.0},
                "embedding": {"finite": True},
            },
        })
    statuses = {name: "success" for name in (
        "imageDecode", "nudeNetFullImage", "personDetection", "personCrops",
        "coordinateMapping", "detectionMerge", "mobileCLIP2", "nudeNetPersonCrops",
    )}
    if not count:
        statuses.update(mobileCLIP2="skipped", nudeNetPersonCrops="skipped")
    return {
        "people": people,
        "summary": {"personCount": count, "mobileCLIPClassificationCount": count, "moduleStatuses": statuses},
        "pipeline": {"modules": {}},
    }


def fake_face_detector(primary_people, raw, enabled=True, maximum=12, whole=False):
    detector = FaceFallbackPersonDetector.__new__(FaceFallbackPersonDetector)
    detector.primary = SimpleNamespace(detect=lambda image: primary_people)
    calls = []
    detector._cv2 = SimpleNamespace(COLOR_RGB2BGR=1, cvtColor=lambda array, code: array)
    detector._face = SimpleNamespace(
        setInputSize=lambda size: calls.append(size),
        detect=lambda image: (None, np.asarray(raw, dtype=np.float32) if raw else None),
    )
    detector._lock = threading.Lock()
    detector.max_input_dimension = 768
    detector.max_faces = 12
    detector.maximum_person_crops = maximum
    detector.inspect_uncovered_faces = enabled
    detector.whole_image_fallback = whole
    detector.horizontal_crop_padding = 0.15
    detector.vertical_crop_padding = 0.20
    detector.geometry = None
    detector._total_face_fallbacks = 0
    return detector, calls


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert not args.output.exists()
    cases = []

    def check(name, function):
        function()
        cases.append({"id": name, "passed": True})

    def crop_case(size):
        class Recorder:
            input_size = 256
            def __init__(self):
                self.calls = []
            def classify(self, image, person_id, crop_id):
                self.calls.append((image.copy(), person_id, crop_id))
                return "unchanged-classifier-result"
        image = Image.new("RGB", size, "green")
        if size[1] > size[0]:
            image.paste((255, 0, 0), (0, 0, size[0], 25))
            image.paste((0, 0, 255), (0, size[1] - 25, size[0], size[1]))
        else:
            image.paste((255, 0, 0), (0, 0, 25, size[1]))
            image.paste((0, 0, 255), (size[0] - 25, 0, size[0], size[1]))
        recorder = Recorder()
        face = BoundingBox(0, 0, 1, .1) if size[1] > size[0] else BoundingBox(0, 0, .1, 1)
        other = BoundingBox(0, .9, 1, .1) if size[1] > size[0] else BoundingBox(.9, 0, .1, 1)
        nude = SimpleNamespace(detect=lambda *args, **kwargs: [
            SimpleNamespace(raw_label="FACE_FEMALE", bounding_box=face),
            SimpleNamespace(raw_label="FACE_MALE", bounding_box=other),
        ])
        assert AspectPreservingClassifier(recorder, nudenet=nude).classify(image, "p", "c") == "unchanged-classifier-result"
        assert len(recorder.calls) == 1
        padded = np.asarray(recorder.calls[0][0])
        old = np.asarray(ImageOps.fit(image, (256, 256)))
        for color in [(255, 0, 0), (0, 0, 255)]:
            assert np.any(np.all(padded == color, axis=-1))
            assert not np.any(np.all(old == color, axis=-1))
        assert recorder.calls[0][0].size == (256, 256)
        assert recorder.calls[0][1:] == ("p", "c")

    check("distant-tall-crop-faces-require-padding-one-classifier-call", lambda: crop_case((60, 240)))
    check("distant-wide-crop-faces-require-padding-one-classifier-call", lambda: crop_case((240, 60)))


    def square():
        image = Image.new("RGB", (128, 128), "purple")
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
        assert AspectPreservingClassifier(inner).classify(image, "p", "c") is image
    check("square-input-original-preprocessing-preserved", square)

    def uncovered():
        primary = [person(1, BoundingBox(0.05, 0.1, 0.25, 0.8))]
        # Input width/height is 400, no resize, score threshold already applied.
        detector, calls = fake_face_detector(primary, [[280, 60, 40, 40, 0.9]])
        results = detector.detect(Image.new("RGB", (400, 400)))
        assert len(results) == 2 and results[0] is primary[0]
        assert results[1].source == "faceFallback" and len(calls) == 1
        assert results[1].bounding_box.x == 0.625
        assert results[1].bounding_box.height == 0.5
    check("uncovered-face-recovered-when-another-person-exists", uncovered)

    def covered():
        primary = [person(1, BoundingBox(0.05, 0.1, 0.25, 0.8))]
        detector, calls = fake_face_detector(primary, [[40, 60, 30, 30, 0.9]])
        assert detector.detect(Image.new("RGB", (400, 400))) == primary
        assert len(calls) == 1
    check("fully-covered-face-does-not-add-duplicate-inference", covered)

    def partial():
        p = person(1, BoundingBox(0.2, 0.2, 0.3, 0.5))
        assert not _crop_contains_face(p, BoundingBox(0.1, 0.2, 0.1, 0.1), (400, 400), 0, 0)
        assert _crop_contains_face(p, BoundingBox(0.2, 0.2, 0.1, 0.1), (400, 400), 0, 0)
    check("face-center-or-partial-overlap-is-not-complete-coverage", partial)

    def primary_limit():
        detector, calls = fake_face_detector([person(i) for i in range(13)], [])
        assert len(detector.detect(Image.new("RGB", (400, 400)))) == 13
        assert not calls
    check("primary-person-overflow-preserved-for-bounded-positive-or-failclosed-allow", primary_limit)

    def face_limit():
        raw = [[10 + (i % 6) * 60, 10 + (i // 6) * 60, 20, 20, 0.9] for i in range(13)]
        detector, calls = fake_face_detector([], raw)
        assert len(detector.detect(Image.new("RGB", (400, 400)))) == 13
        assert len(calls) == 1
    check("known-uncovered-face-overflow-never-silently-truncates", face_limit)

    def legacy():
        primary = [person(1)]
        detector, calls = fake_face_detector(primary, [[280, 60, 40, 40, 0.9]], enabled=False)
        assert detector.detect(Image.new("RGB", (400, 400))) == primary
        assert not calls
    check("legacy-detector-callers-retain-explicit-default-behavior", legacy)

    def no_faces():
        primary = [person(1)]
        detector, calls = fake_face_detector(primary, [])
        assert detector.detect(Image.new("RGB", (400, 400))) == primary
        assert len(calls) == 1
    check("empty-face-pass-retains-primary-detections", no_faces)

    check("complete-people-and-zero-person-evidence-accepted",
          lambda: (assert_empty(coverage_failures(complete_response(2), 12)),
                   assert_empty(coverage_failures(complete_response(0), 12))))

    def missing_classification():
        response = complete_response(13)
        response["people"][12]["mobileCLIP2"] = None
        response["summary"]["mobileCLIPClassificationCount"] = 12
        issues = coverage_failures(response, 12)
        assert "person-inspection-capacity" in issues and "unclassified-detected-person" in issues
    check("unclassified-thirteenth-person-invalidates-completion", missing_classification)

    def stage_failure():
        response = complete_response()
        response["summary"]["moduleStatuses"]["nudeNetPersonCrops"] = "partialSuccess"
        assert "nudeNetPersonCrops-incomplete" in coverage_failures(response, 12)
    check("failed-crop-nudenet-is-required-evidence", stage_failure)

    def identities():
        for mutation in ("cropId", "personId"):
            response = complete_response()
            response["people"][0]["mobileCLIP2"][mutation] = "wrong"
            assert "unclassified-detected-person" in coverage_failures(response, 12)
        response = complete_response(2)
        response["people"][1]["personId"] = response["people"][0]["personId"]
        assert "duplicate-person-identity" in coverage_failures(response, 12)
    check("identity-and-crop-correspondence-required", identities)

    def invalid_scores():
        for value in (float("nan"), float("inf"), -0.1, 1.1, None, True):
            response = complete_response()
            response["people"][0]["mobileCLIP2"]["scores"]["woman"] = value
            assert "unclassified-detected-person" in coverage_failures(response, 12)
    check("nonfinite-or-invalid-model-scores-never-complete", invalid_scores)

    body_file = io.BytesIO()
    Image.new("RGB", (48, 64), "white").save(body_file, format="PNG")
    body = body_file.getvalue()

    def cached_guard():
        response = complete_response(13)
        response["people"][-1]["mobileCLIP2"] = None
        response["summary"]["mobileCLIPClassificationCount"] = 12
        original = FilterOutcome(hashlib.sha256(body).hexdigest(), response,
                                 FilterDecision(FilterAction.ALLOW, ("old-complete-bit",)), cache_hit=True)
        wrapper = CoverageCheckedPipeline(SimpleNamespace(filter_bytes=lambda *args: original),
                                          maximum_person_crops=12)
        outcome = wrapper.filter_bytes(body, "image/png")
        assert outcome.decision.action == FilterAction.REPLACE
        assert not outcome.decision.model_evidence_complete
        assert outcome.replacement_bytes != body
        with Image.open(io.BytesIO(outcome.replacement_bytes)) as image:
            image.verify()
        assert outcome.response["pipeline"]["inputCoverage"]["complete"] is False
    check("cached-unsafe-allow-becomes-valid-fail-closed-placeholder", cached_guard)

    def bad_structure():
        for response in ({}, {"people": None, "summary": None}, {"people": [], "summary": None}, {"people": [], "summary": {"moduleStatuses": None}}):
            outcome = FilterOutcome("stub", response, FilterDecision(FilterAction.ALLOW, ()))
            wrapper = CoverageCheckedPipeline(SimpleNamespace(filter_bytes=lambda *args: outcome),
                                              maximum_person_crops=12)
            assert wrapper.filter_bytes(body, "image/png").decision.action == FilterAction.REPLACE
    check("malformed-evidence-also-gets-valid-replacement", bad_structure)

    def real_pipeline_defect(crop_failure=False):
        settings = load_settings(HERE / "candidate.toml")
        settings.data["runtime"]["mock_models"] = True
        runtime = build_runtime(settings)
        pipeline = runtime.pipeline
        pipeline.person_detector = SimpleNamespace(detect=lambda image: [person(i) for i in range(1 if crop_failure else 13)])
        if crop_failure:
            def detect(image, *, source, **kwargs):
                if source == "personCrop":
                    raise ValueError("synthetic-crop-inference-failure")
                return []
            pipeline.nudenet = SimpleNamespace(detect=detect)
        first = pipeline.filter_bytes(body, "image/png")
        assert first.decision.action == FilterAction.ALLOW and first.decision.model_evidence_complete
        guarded = CoverageCheckedPipeline(pipeline, maximum_person_crops=12).filter_bytes(body, "image/png")
        assert guarded.decision.action == FilterAction.REPLACE
        assert not guarded.decision.model_evidence_complete
    check("reproduce-upstream-crop-cap-complete-bit-bug-and-guard", lambda: real_pipeline_defect())
    check("reproduce-upstream-crop-stage-complete-bit-bug-and-guard", lambda: real_pipeline_defect(True))


    def faceless_crop():
        image = Image.new("RGB", (23, 74), "gray")
        calls = []
        nude = SimpleNamespace(detect=lambda *args, **kwargs: calls.append(kwargs) or [])
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
        assert AspectPreservingClassifier(inner, nudenet=nude).classify(image, "p", "c") is image
        assert len(calls) == 1
    check("unscoped-faceless-caller-retains-original-center-preprocessing", faceless_crop)

    def centered_face():
        image = Image.new("RGB", (60, 240), "gray")
        nude = SimpleNamespace(detect=lambda *args, **kwargs: [
            SimpleNamespace(raw_label="FACE_MALE", bounding_box=BoundingBox(.2, .45, .6, .1))
        ])
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
        assert AspectPreservingClassifier(inner, nudenet=nude).classify(image, "p", "c") is image
    check("face-already-visible-in-center-square-retains-original-preprocessing", centered_face)

    def frame_geometry():
        geometry = FrameGeometry()
        image = Image.new("RGB", (60, 240), "gray")
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
        def unexpected(*args, **kwargs):
            raise AssertionError("Known clipped face needs no early NudeNet call")
        with geometry.inspection() as frame:
            geometry.record_people([PersonDetection("p", "yoloPersonDetector", .9, BoundingBox(0, 0, .2, .8))],
                                   (300, 300), 0, 0, 12)
            geometry.record_faces([BoundingBox(.03, .01, .08, .08)], (300, 300))
            padded = AspectPreservingClassifier(inner, geometry=geometry,
                                                nudenet=SimpleNamespace(detect=unexpected)).classify(image, "p", "c")
            assert padded.size == (256, 256) and frame.shifted_crops == 1 and frame.padded_crops == 0
            assert frame.early_nude_calls == 0
        assert not frame.faces and not frame.crops and not frame.crop_sources and geometry._frame.get() is None
    check("clipped-yunet-face-preserved-without-extra-nudenet-and-scope-cleared", frame_geometry)

    def exceptional_scope():
        geometry = FrameGeometry()
        try:
            with geometry.inspection() as frame:
                geometry.record_faces([BoundingBox(.1, .1, .1, .1)], (100, 100))
                raise ValueError("cancelled-or-failed-frame")
        except ValueError:
            pass
        assert not frame.faces and not frame.crops and not frame.crop_sources and geometry._frame.get() is None
    check("frame-geometry-cleared-on-exception", exceptional_scope)

    def bounded_positive(positive_index=0, crop_failure=False):
        settings = load_settings(HERE / "candidate.toml")
        settings.data["runtime"]["mock_models"] = True
        runtime = build_runtime(settings)
        pipeline = runtime.pipeline
        pipeline.person_detector = SimpleNamespace(detect=lambda image: [person(i) for i in range(13)])
        original = pipeline.mobileclip
        calls = []
        def classify(image, person_id, crop_id):
            calls.append(person_id)
            if person_id == "person-" + str(positive_index):
                return PersonClassification(person_id, crop_id, "woman", .9,
                    {"woman": .9, "man": .01, "uncertain": .09, "notPerson": 0}, 512, 1.0, True)
            return original.classify(image, person_id, crop_id)
        pipeline.mobileclip = SimpleNamespace(classify=classify)
        if crop_failure:
            def detect(image, *, source, **kwargs):
                if source == "personCrop":
                    raise ValueError("synthetic-crop-failure")
                return []
            pipeline.nudenet = SimpleNamespace(detect=detect)
        guarded = CoverageCheckedPipeline(pipeline, maximum_person_crops=12).filter_bytes(body, "image/png")
        assert len(calls) == 12
        coverage = guarded.response["pipeline"]["inputCoverage"]
        assert not coverage["complete"] and not coverage["allowEvidenceComplete"]
        if positive_index < 12:
            assert guarded.decision.action == FilterAction.BLUR and guarded.decision.model_evidence_complete
            assert coverage["blockEvidenceSufficient"] is True
            assert guarded.replacement_bytes and guarded.replacement_bytes != body
        else:
            assert guarded.decision.action == FilterAction.REPLACE and not guarded.decision.model_evidence_complete
            assert coverage["blockEvidenceSufficient"] is False
    check("bounded-positive-block-retained-with-honest-partial-coverage", lambda: bounded_positive())
    check("uninspected-thirteenth-only-positive-cannot-produce-allow", lambda: bounded_positive(12))
    check("valid-positive-person-proof-survives-unrelated-crop-model-failure", lambda: bounded_positive(0, True))

    def recorded_proofs():
        from local_image_filter.policy.engine import PolicyEngine
        settings = load_settings(HERE / "candidate.toml")
        policy = PolicyEngine(settings.section("policy"), "replace")
        evaluated = 0
        for name in ("independent-challenge-20261128.json", "coverage-postfix-challenge-20261128.json"):
            receipt = json.loads((HERE / "evidence" / name).read_text())
            for row in receipt["rows"]:
                response = row["semantic"]
                decision = policy.evaluate(response)
                if decision.action == FilterAction.BLUR:
                    outcome = FilterOutcome("public-fixture", response, decision)
                    assert blocking_evidence_sufficient(outcome, policy), row["id"]
                    evaluated += 1
        assert evaluated > 20
    check("actual-recorded-public-model-proofs-validate-without-new-inference", recorded_proofs)

    def shifted_single_face():
        image = Image.new("RGB", (60, 240), "green")
        image.paste("red", (0, 0, 60, 25))
        seen = []
        inner = SimpleNamespace(input_size=256,
                                classify=lambda actual, p, c: seen.append(actual) or "result")
        nude = SimpleNamespace(detect=lambda *a, **k: [
            SimpleNamespace(raw_label="FACE_MALE", bounding_box=BoundingBox(.1, .01, .8, .08))
        ])
        assert AspectPreservingClassifier(inner, nudenet=nude).classify(image, "p", "c") == "result"
        assert len(seen) == 1 and seen[0].size == (256, 256)
        pixels = np.asarray(seen[0])
        # A translated 60-pixel square preserves head scale; whole-body padding
        # would shrink the 25-pixel marker to roughly27 pixels.
        assert np.sum(np.all(pixels[:, 128] == (255, 0, 0), axis=1)) > 70
    check("single-clipped-face-retained-at-square-scale-one-clip-call", shifted_single_face)

    def all_faces_shifted():
        image = Image.new("RGB", (60, 240), "green")
        image.paste("red", (5, 2, 55, 12))
        image.paste("blue", (5, 45, 55, 57))
        shifted, mode = _face_preserving_input(image, [(5, 2, 55, 12), (5, 45, 55, 57)], 256)
        assert mode == "shifted"
        pixels = np.asarray(shifted)
        for color in [(255, 0, 0), (0, 0, 255)]:
            assert np.any(np.all(pixels == color, axis=-1))
    check("minimum-shift-retains-every-contained-face-not-only-first", all_faces_shifted)

    def geometry_bound():
        image = Image.new("RGB", (120, 240))
        try:
            _face_preserving_input(image, [(i, 0, i + 1, 1) for i in range(101)], 256)
        except ValueError as error:
            assert str(error) == "face-geometry-output-capacity"
        else:
            raise AssertionError("Geometry budget must not silently drop known faces")
    check("geometry-overflow-fails-instead-of-dropping-known-face", geometry_bound)

    def whole_fallback():
        detector, calls = fake_face_detector([], [], whole=True)
        result = detector.detect(Image.new("RGB", (400, 400)))
        assert len(result) == 1 and result[0].source == "wholeImageFallback"
        assert result[0].confidence == 0 and result[0].bounding_box == BoundingBox(0, 0, 1, 1)
        assert len(calls) == 1
        tiny, tiny_calls = fake_face_detector([], [], whole=True)
        assert tiny.detect(Image.new("RGB", (64, 32)))[0].source == "wholeImageFallback"
        assert not tiny_calls
    check("empty-detectors-create-one-bounded-whole-image-unit-including-small-image", whole_fallback)

    def no_extra_whole():
        for primary, raw in [([person(1)], []), ([], [[100, 60, 30, 30, .9]])]:
            detector, _ = fake_face_detector(primary, raw, whole=True)
            result = detector.detect(Image.new("RGB", (400, 400)))
            assert result and all(p.source != "wholeImageFallback" for p in result)
        legacy, _ = fake_face_detector([], [], whole=False)
        assert legacy.detect(Image.new("RGB", (400, 400))) == []
    check("whole-fallback-only-when-both-detectors-empty-and-legacy-default-preserved", no_extra_whole)

    def exact_whole_policy():
        from local_image_filter.policy.engine import PolicyEngine
        settings = load_settings(HERE / "candidate.toml")
        engine = PolicyEngine(settings.section("policy"), "replace")
        response = complete_response(1)
        response["people"][0]["detection"] = {"source": "wholeImageFallback"}
        scores = response["people"][0]["mobileCLIP2"]["scores"]
        scores.update(woman=.4, man=.01, uncertain=.1, notPerson=.49)
        assert engine.evaluate(response).action == FilterAction.ALLOW
        scores.update(woman=.6, man=.1, uncertain=.2, notPerson=.1)
        assert engine.evaluate(response).action == FilterAction.BLUR
        scores.update(woman=.01, man=.01, uncertain=.95, notPerson=.03)
        assert engine.evaluate(response).action == FilterAction.BLUR
        scores.update(woman=.001, man=.001, uncertain=.008, notPerson=.99)
        assert engine.evaluate(response).action == FilterAction.ALLOW
        response["nudity"] = {"mergedDetections": [{"rawLabel": "MALE_GENITALIA_EXPOSED",
            "confidence": .322314, "mergedDetectionId": "existing-positive"}]}
        assert engine.evaluate(response).action == FilterAction.BLUR
    check("whole-source-keeps-existing-woman-margin-uncertainty-and-nudity-rules", exact_whole_policy)

    def whole_failed_model():
        settings = load_settings(HERE / "candidate.toml")
        settings.data["runtime"]["mock_models"] = True
        runtime = build_runtime(settings)
        detector, _ = fake_face_detector([], [], whole=True)
        runtime.pipeline.person_detector = detector
        def failed(*args, **kwargs):
            raise ValueError("synthetic-whole-image-classifier-failure")
        runtime.pipeline.mobileclip = SimpleNamespace(classify=failed)
        guarded = CoverageCheckedPipeline(runtime.pipeline, maximum_person_crops=12).filter_bytes(body, "image/png")
        assert guarded.decision.action == FilterAction.REPLACE
        assert not guarded.decision.model_evidence_complete
        assert guarded.replacement_bytes and guarded.replacement_bytes != body
        assert guarded.response["pipeline"]["inputCoverage"]["wholeImageFallbackCount"] == 1
    check("whole-image-model-failure-cannot-produce-allow", whole_failed_model)


    def whole_aspect_context(size):
        geometry = FrameGeometry()
        image = Image.new("RGB", size, "green")
        width, height = size
        markers = [(0, 0, 16, 16), (width - 16, 0, width, 16),
                   (0, height - 16, 16, height),
                   (width - 16, height - 16, width, height)]
        colors = [(255, 0, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255)]
        for box, color in zip(markers, colors):
            image.paste(color, box)
        calls = []
        inner = SimpleNamespace(input_size=256,
                                classify=lambda actual, p, c: calls.append(actual) or actual)
        def unexpected(*args, **kwargs):
            raise AssertionError("Whole-source padding needs no preflight NudeNet inference")
        with geometry.inspection() as frame:
            geometry.record_people([PersonDetection("arbitrary-source-key", "wholeImageFallback", 0,
                                                    BoundingBox(0, 0, 1, 1))], size, .15, .20, 12)
            result = AspectPreservingClassifier(inner, geometry=geometry,
                        nudenet=SimpleNamespace(detect=unexpected)).classify(image, "arbitrary-source-key", "c")
            assert len(calls) == 1 and result.size == (256, 256)
            pixels = np.asarray(result)
            for color in colors:
                assert np.any(np.all(pixels == color, axis=-1))
            assert frame.whole_image_padded_crops == 1
            assert frame.padded_crops == 0 and frame.shifted_crops == 0 and frame.early_nude_calls == 0
        assert not frame.crop_sources and geometry._frame.get() is None
    check("whole-fallback-wide-raster-retains-all-four-corners-one-call", lambda: whole_aspect_context((240, 60)))
    check("whole-fallback-tall-raster-retains-all-four-corners-one-call", lambda: whole_aspect_context((60, 240)))

    def whole_square_unchanged():
        geometry = FrameGeometry()
        image = Image.new("RGB", (100, 100))
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
        with geometry.inspection() as frame:
            geometry.record_people([PersonDetection("p", "wholeImageFallback", 0, BoundingBox(0, 0, 1, 1))], image.size, 0, 0, 12)
            assert AspectPreservingClassifier(inner, geometry=geometry).classify(image, "p", "c") is image
            assert frame.whole_image_padded_crops == 0
    check("square-whole-fallback-retains-original-preprocessing", whole_square_unchanged)

    def source_not_id():
        geometry = FrameGeometry()
        image = Image.new("RGB", (23, 74), "gray")
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
        with geometry.inspection() as frame:
            geometry.record_people([PersonDetection("whole-image-fallback-1", "yoloPersonDetector", .8,
                                                    BoundingBox(0, 0, 1, 1))], image.size, 0, 0, 12)
            result = AspectPreservingClassifier(inner, geometry=geometry,
                         nudenet=SimpleNamespace(detect=lambda *a, **k: [])).classify(image, "whole-image-fallback-1", "c")
            assert result.size == (256, 256) and frame.whole_image_padded_crops == 0
            assert frame.faceless_body_padded_crops == 1
            assert frame.early_nude_calls == 1
    check("body-source-pads-as-body-despite-scene-like-identifier", source_not_id)

    def whole_metadata():
        settings = load_settings(HERE / "candidate.toml")
        settings.data["runtime"]["mock_models"] = True
        runtime = build_runtime(settings)
        geometry = FrameGeometry()
        detector, _ = fake_face_detector([], [], whole=True)
        detector.geometry = geometry
        runtime.pipeline.person_detector = detector
        original = runtime.pipeline.mobileclip
        runtime.pipeline.mobileclip = AspectPreservingClassifier(
            SimpleNamespace(input_size=256, classify=original.classify),
            geometry=geometry, nudenet=runtime.pipeline.nudenet)
        wrapper = CoverageCheckedPipeline(runtime.pipeline, maximum_person_crops=12, geometry=geometry)
        result = wrapper.filter_bytes(body, "image/png")
        proof = result.response["pipeline"]["inputCoverage"]
        assert proof["wholeImageFallbackCount"] == 1 and proof["wholeImageAspectPaddedCrops"] == 1
        assert proof["complete"] and result.decision.model_evidence_complete
    check("whole-source-padding-counter-propagates-through-complete-proof", whole_metadata)

    def body_without_face(size):
        geometry = FrameGeometry()
        image = Image.new("RGB", size, "green")
        width, height = size
        markers = [(0, 0, 12, 12), (width - 12, 0, width, 12),
                   (0, height - 12, 12, height),
                   (width - 12, height - 12, width, height)]
        colors = [(255, 0, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255)]
        for box, color in zip(markers, colors):
            image.paste(color, box)
        calls, nude_calls = [], []
        sentinel = object()
        inner = SimpleNamespace(input_size=256,
            classify=lambda actual, p, c: calls.append((actual.copy(), p, c)) or sentinel)
        nude = SimpleNamespace(detect=lambda actual, **kwargs: nude_calls.append((actual, kwargs)) or [])
        with geometry.inspection() as frame:
            geometry.record_people([PersonDetection("body", "yoloPersonDetector", .3,
                                                    BoundingBox(0, 0, 1, 1))], size, 0, 0, 12)
            result = AspectPreservingClassifier(inner, geometry=geometry, nudenet=nude).classify(image, "body", "crop")
            assert result is sentinel and len(calls) == 1 and len(nude_calls) == 1
            assert calls[0][1:] == ("body", "crop") and nude_calls[0][0] is image
            assert nude_calls[0][1] == {"source": "personCrop", "id_prefix": "geometry", "person_id": "body", "crop_id": "crop"}
            padded = calls[0][0]
            expected = ImageOps.pad(image.convert("RGB"), (256, 256), method=Image.Resampling.BICUBIC,
                                    color=(0, 0, 0), centering=(.5, .5))
            assert padded.tobytes() == expected.tobytes() and padded.size == (256, 256)
            pixels = np.asarray(padded)
            for color in colors:
                assert np.any(np.all(pixels == color, axis=-1))
            assert frame.faceless_body_padded_crops == 1
            assert frame.padded_crops == frame.shifted_crops == frame.whole_image_padded_crops == 0
            assert frame.early_nude_calls == 1
        assert not frame.crop_sources and geometry._frame.get() is None
    check("faceless-tall-body-retains-four-corners-and-existing-one-call-per-model", lambda: body_without_face((48, 192)))
    check("faceless-wide-body-retains-four-corners-and-existing-one-call-per-model", lambda: body_without_face((192, 48)))

    def known_body_face(source):
        geometry = FrameGeometry()
        image = Image.new("RGB", (60, 240), "gray")
        calls = []
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: calls.append(actual) or actual)
        centered = BoundingBox(.2, .45, .6, .1)
        nude_results = [SimpleNamespace(raw_label="FACE_MALE", bounding_box=centered)] if source == "nudenet" else []
        with geometry.inspection() as frame:
            geometry.record_people([PersonDetection("body", "yoloPersonDetector", .9, BoundingBox(0, 0, 1, 1))], image.size, 0, 0, 12)
            if source == "yunet":
                geometry.record_faces([centered], image.size)
            nude = SimpleNamespace(detect=lambda *a, **k: nude_results)
            result = AspectPreservingClassifier(inner, geometry=geometry, nudenet=nude).classify(image, "body", "crop")
            assert result is image and len(calls) == 1
            assert frame.faceless_body_padded_crops == 0 and frame.shifted_crops == 0
            assert frame.early_nude_calls == 1
    check("known-centered-yunet-face-keeps-exact-body-preprocessing", lambda: known_body_face("yunet"))
    check("existing-nudenet-face-witness-keeps-exact-body-preprocessing", lambda: known_body_face("nudenet"))

    def not_body_source():
        for source in ("faceFallback", "unknownDetector"):
            geometry = FrameGeometry()
            image = Image.new("RGB", (48, 192), "gray")
            inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
            with geometry.inspection() as frame:
                geometry.record_people([PersonDetection("body-like-name", source, .9, BoundingBox(0, 0, 1, 1))], image.size, 0, 0, 12)
                result = AspectPreservingClassifier(inner, geometry=geometry,
                    nudenet=SimpleNamespace(detect=lambda *a, **k: [])).classify(image, "body-like-name", "crop")
                assert result is image and frame.faceless_body_padded_crops == 0
    check("no-face-body-rule-never-inferred-from-id-or-other-source", not_body_source)

    def square_body():
        geometry = FrameGeometry()
        image = Image.new("RGB", (96, 96), "gray")
        inner = SimpleNamespace(input_size=256, classify=lambda actual, p, c: actual)
        def unexpected(*args, **kwargs):
            raise AssertionError("No new early call for square body")
        with geometry.inspection() as frame:
            geometry.record_people([PersonDetection("body", "yoloPersonDetector", .9, BoundingBox(0, 0, 1, 1))], image.size, 0, 0, 12)
            result = AspectPreservingClassifier(inner, geometry=geometry,
                        nudenet=SimpleNamespace(detect=unexpected)).classify(image, "body", "crop")
            assert result is image and frame.faceless_body_padded_crops == 0 and frame.early_nude_calls == 0
    check("square-detected-body-retains-identical-input-and-no-extra-call", square_body)

    def unusable_face_not_a_witness():
        image = Image.new("RGB", (48, 192), "green")
        result, mode = _face_preserving_input(image, [(0, 0, 0, 0), (-1, 2, 10, 20)], 256,
                                               preserve_faceless_body=True)
        assert result.size == (256, 256) and mode == "faceless-body-padded"
        result, mode = _face_preserving_input(image, [(2, 90, 12, 102)], 256,
                                               preserve_faceless_body=True)
        assert result is image and mode == "unchanged"
    check("invalid-or-uncontained-face-does-not-stand-in-for-usable-geometry", unusable_face_not_a_witness)

    def body_preflight_failure(cancelled=False):
        import asyncio
        geometry = FrameGeometry()
        image = Image.new("RGB", (48, 192), "gray")
        calls = []
        inner = SimpleNamespace(input_size=256, classify=lambda *a: calls.append(a))
        exception = asyncio.CancelledError if cancelled else ValueError
        def fail(*args, **kwargs):
            raise exception("synthetic-existing-geometry-stage-failure")
        try:
            with geometry.inspection() as frame:
                geometry.record_people([PersonDetection("body", "yoloPersonDetector", .9, BoundingBox(0, 0, 1, 1))], image.size, 0, 0, 12)
                AspectPreservingClassifier(inner, geometry=geometry,
                    nudenet=SimpleNamespace(detect=fail)).classify(image, "body", "crop")
        except exception:
            pass
        else:
            raise AssertionError("Existing required-stage error must propagate")
        assert not calls and frame.faceless_body_padded_crops == 0
        assert not frame.crop_sources and not frame.crops and geometry._frame.get() is None
    check("failed-existing-face-witness-pass-never-reaches-body-classification", lambda: body_preflight_failure())
    check("cancelled-existing-face-witness-pass-clears-frame-and-never-classifies", lambda: body_preflight_failure(True))

    def body_metadata():
        geometry = FrameGeometry()
        response = complete_response()
        outcome = FilterOutcome("synthetic", response, FilterDecision(FilterAction.ALLOW, ()))
        wrapper = CoverageCheckedPipeline(SimpleNamespace(policy=None), maximum_person_crops=12, geometry=geometry)
        with geometry.inspection() as frame:
            frame.faceless_body_padded_crops = 2
            result = wrapper._checked(outcome, body, frame, False)
            proof = result.response["pipeline"]["inputCoverage"]
            assert proof["facelessBodyAspectPaddedCrops"] == 2
            assert proof["wholeImageAspectPaddedCrops"] == 0 and proof["conditionalPaddedCrops"] == 0
            assert proof["complete"] and result.decision.model_evidence_complete
    check("body-padding-counter-is-additive-and-keeps-evidence-meaning", body_metadata)


    report = {
        "schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
        "passed": True, "cases": len(cases), "actual_model_inference": False,
        "independent_accuracy_samples": 0, "coverage_revision": COVERAGE_REVISION,
        "rows": cases,
        "source_sha256": {name: hashlib.sha256((HERE / "downstream" / name).read_bytes()).hexdigest()
                          for name in ("coverage_pipeline.py", "face_fallback.py", "runtime_factory.py")},
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed": True, "cases": len(cases)}))


def assert_empty(value):
    assert not value, value


if __name__ == "__main__":
    main()
