"""Complete person inputs and fail-closed model-evidence coverage.

Model scores, prompts and policy thresholds are not changed here. The image
encoder still receives one 256-square input per selected person, but padding
preserves the whole crop instead of discarding its head/feet at center crop.
"""
from __future__ import annotations

from dataclasses import replace
import math

from PIL import Image, ImageOps
from local_image_filter.domain.models import FilterAction
from local_image_filter.image.rewrite import create_failure_placeholder

COVERAGE_REVISION = "complete-person-and-uncovered-faces-v1"


class AspectPreservingClassifier:
    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def classify(self, image, person_id, crop_id):
        # Square inputs retain the exact original preprocessing. For a
        # rectangle, resize/pad directly to the encoder size, with no oversized
        # intermediate square and no extra model call.
        if image.width != image.height:
            image = ImageOps.pad(
                image.convert("RGB"),
                (self.inner.input_size, self.inner.input_size),
                method=Image.Resampling.BICUBIC,
                color=(0, 0, 0),
                centering=(0.5, 0.5),
            )
        return self.inner.classify(image, person_id, crop_id)


def coverage_failures(response, maximum_person_crops):
    """Check known required evidence, including responses loaded from cache."""
    failures = []
    people = response.get("people")
    summary = response.get("summary", {})
    if not isinstance(people, list) or not isinstance(summary, dict):
        return ["invalid-evidence-structure"]
    statuses = summary.get("moduleStatuses", {})
    if not isinstance(statuses, dict):
        return ["invalid-stage-statuses"]
    if len(people) > maximum_person_crops:
        failures.append("person-inspection-capacity")
    if summary.get("personCount") != len(people):
        failures.append("person-count-mismatch")
    identifiers = [p.get("personId") if isinstance(p, dict) else None for p in people]
    if any(not isinstance(value, str) or not value for value in identifiers):
        failures.append("invalid-person-identity")
    elif len(set(identifiers)) != len(identifiers):
        failures.append("duplicate-person-identity")
    completed = 0
    for person in people:
        if not isinstance(person, dict):
            continue
        crop = person.get("crop")
        classification = person.get("mobileCLIP2")
        if not isinstance(crop, dict) or not isinstance(classification, dict):
            continue
        if classification.get("personId") != person.get("personId"):
            continue
        if not crop.get("cropId") or classification.get("cropId") != crop["cropId"]:
            continue
        scores = classification.get("scores", {})
        if not isinstance(scores, dict):
            continue
        values = [scores.get(label) for label in ("woman", "man", "uncertain", "notPerson")]
        if not all(isinstance(value, (float, int)) and math.isfinite(value) and
                   0 <= value <= 1 for value in values):
            continue
        embedding = classification.get("embedding")
        if not isinstance(embedding, dict) or embedding.get("finite") is not True:
            continue
        completed += 1
    if completed != len(people):
        failures.append("unclassified-detected-person")
    if summary.get("mobileCLIPClassificationCount") != completed:
        failures.append("classification-count-mismatch")
    required = ("imageDecode", "nudeNetFullImage", "personDetection",
                "personCrops", "coordinateMapping", "detectionMerge")
    if any(statuses.get(stage) != "success" for stage in required):
        failures.append("required-stage-incomplete")
    for stage in ("mobileCLIP2", "nudeNetPersonCrops"):
        permitted = {"success"} if people else {"success", "skipped"}
        if statuses.get(stage) not in permitted:
            failures.append(stage + "-incomplete")
    return failures


class CoverageCheckedPipeline:
    def __init__(self, inner, *, maximum_person_crops):
        self.inner = inner
        self.maximum_person_crops = maximum_person_crops

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def _checked(self, outcome, content):
        if not isinstance(outcome.response, dict):
            outcome.response = {}
        failures = coverage_failures(outcome.response, self.maximum_person_crops)
        coverage = {
            "revision": COVERAGE_REVISION,
            "complete": not failures,
            "maximumPersonCrops": self.maximum_person_crops,
            "failureCategories": failures,
        }
        if not isinstance(outcome.response.get("pipeline"), dict):
            outcome.response["pipeline"] = {}
        outcome.response["pipeline"]["inputCoverage"] = coverage
        if not failures:
            return outcome
        # Check every delivery, including a cached analysis. Never allow an
        # upstream "complete" bit to hide known unclassified people or failed
        # crop stages. No model evidence is invented for this replacement.
        outcome.decision = replace(
            outcome.decision,
            action=FilterAction.REPLACE,
            reasons=("Image inspection has incomplete required evidence",),
            evidence_ids=(),
            model_evidence_complete=False,
        )
        outcome.replacement_bytes, outcome.replacement_mime_type = create_failure_placeholder(
            content, text="Image unavailable"
        )
        pipeline = outcome.response["pipeline"]
        pipeline["status"] = "partialSuccess"
        pipeline["partialFailure"] = True
        if not isinstance(pipeline.get("modules"), dict):
            pipeline["modules"] = {}
        modules = pipeline["modules"]
        modules["evidenceCoverage"] = {
            "status": "failed", "durationMs": 0,
            "failureCategories": failures,
        }
        modules["imageRewrite"] = {
            "status": "success", "durationMs": 0,
            "outputMimeType": outcome.replacement_mime_type,
            "outputBytes": len(outcome.replacement_bytes),
        }
        if not isinstance(outcome.response.get("summary"), dict):
            outcome.response["summary"] = {}
        summary = outcome.response["summary"]
        if not isinstance(summary.get("moduleStatuses"), dict):
            summary["moduleStatuses"] = {}
        statuses = summary["moduleStatuses"]
        statuses.update(evidenceCoverage="failed", imageRewrite="success")
        if not isinstance(outcome.response.get("warnings"), list):
            outcome.response["warnings"] = []
        outcome.response["warnings"].append({
            "code": "incomplete-required-image-evidence",
            "categories": failures,
        })
        return outcome

    def analyze(self, content, mime_type, source_url=None):
        return self._checked(self.inner.analyze(content, mime_type, source_url), content)

    def filter_bytes(self, content, mime_type, source_url=None):
        return self._checked(self.inner.filter_bytes(content, mime_type, source_url), content)
