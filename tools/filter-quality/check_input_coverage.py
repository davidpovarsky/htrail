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
from local_image_filter.domain.models import BoundingBox, PersonDetection, FilterAction, FilterDecision, FilterOutcome
from local_image_filter.runtime.container import build_runtime
from downstream.coverage_pipeline import AspectPreservingClassifier, CoverageCheckedPipeline, coverage_failures, COVERAGE_REVISION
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


def fake_face_detector(primary_people, raw, enabled=True, maximum=12):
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
    detector.horizontal_crop_padding = 0.15
    detector.vertical_crop_padding = 0.20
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
        assert AspectPreservingClassifier(recorder).classify(image, "p", "c") == "unchanged-classifier-result"
        assert len(recorder.calls) == 1
        padded = np.asarray(recorder.calls[0][0])
        old = np.asarray(ImageOps.fit(image, (256, 256)))
        for color in [(255, 0, 0), (0, 0, 255)]:
            assert np.any(np.all(padded == color, axis=-1))
            assert not np.any(np.all(old == color, axis=-1))
        assert recorder.calls[0][0].size == (256, 256)
        assert recorder.calls[0][1:] == ("p", "c")

    check("tall-person-head-and-feet-retained-one-classifier-call", lambda: crop_case((60, 240)))
    check("wide-crop-side-figures-retained-one-classifier-call", lambda: crop_case((240, 60)))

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
        try:
            detector.detect(Image.new("RGB", (400, 400)))
            assert False
        except PersonCoverageLimitError:
            pass
        assert not calls
    check("primary-person-overflow-fails-before-extra-face-inference", primary_limit)

    def face_limit():
        raw = [[10 + (i % 6) * 60, 10 + (i // 6) * 60, 20, 20, 0.9] for i in range(13)]
        detector, calls = fake_face_detector([], raw)
        try:
            detector.detect(Image.new("RGB", (400, 400)))
            assert False
        except PersonCoverageLimitError:
            pass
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
        for value in (float("nan"), float("inf"), -0.1, 1.1, None):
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
        for response in ({}, {"people": [], "summary": None}, {"people": [], "summary": {"moduleStatuses": None}}):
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
