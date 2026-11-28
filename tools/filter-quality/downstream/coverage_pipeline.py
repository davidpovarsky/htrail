"""Preserve detected faces and distinguish allow coverage from block proof."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
import math
import time

from PIL import Image, ImageOps
from local_image_filter.domain.models import FilterAction
from local_image_filter.geometry import expanded_box
from local_image_filter.image.rewrite import create_failure_placeholder

COVERAGE_REVISION = "face-preserving-input-and-decision-proof-v2"
_FACE_LABELS = {"FACE_MALE", "FACE_FEMALE"}


def _pixel_bounds(box, width, height):
    return (math.floor(box.x * width), math.floor(box.y * height),
            math.ceil((box.x + box.width) * width),
            math.ceil((box.y + box.height) * height))


def _contains(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1] and
            outer[2] >= inner[2] and outer[3] >= inner[3])


def _center_square(rect):
    x0, y0, x1, y1 = rect
    side = min(x1 - x0, y1 - y0)
    return ((x0 + x1 - side) / 2, (y0 + y1 - side) / 2,
            (x0 + x1 + side) / 2, (y0 + y1 + side) / 2)


@dataclass
class _GeometryFrame:
    faces: list = field(default_factory=list)
    crops: dict = field(default_factory=dict)
    padded_crops: int = 0
    early_nude_calls: int = 0
    early_nude_ms: float = 0.0


class FrameGeometry:
    """Only bounded coordinates/counters, scoped to one raster frame."""
    def __init__(self):
        self._frame = ContextVar("pureline-frame-geometry", default=None)

    @contextmanager
    def inspection(self):
        frame = _GeometryFrame()
        token = self._frame.set(frame)
        try:
            yield frame
        finally:
            frame.faces.clear()
            frame.crops.clear()
            self._frame.reset(token)

    def record_faces(self, faces, image_size):
        frame = self._frame.get()
        if frame is None:
            return
        if len(faces) > 100:  # Matches the fixed YuNet top-K bound.
            raise ValueError("face-geometry-output-capacity")
        frame.faces = [_pixel_bounds(face, *image_size) for face in faces]

    def record_people(self, people, image_size, horizontal, vertical, maximum):
        frame = self._frame.get()
        if frame is None:
            return
        width, height = image_size
        frame.crops.clear()
        for person in people[:maximum]:
            box = expanded_box(person.bounding_box, horizontal, vertical)
            frame.crops[person.person_id] = (
                round(box.x * width), round(box.y * height),
                round((box.x + box.width) * width),
                round((box.y + box.height) * height),
            )

    def loses_face(self, person_id):
        frame = self._frame.get()
        if frame is None or person_id not in frame.crops:
            return False
        crop = frame.crops[person_id]
        visible = _center_square(crop)
        return any(_contains(crop, face) and not _contains(visible, face)
                   for face in frame.faces)


class AspectPreservingClassifier:
    def __init__(self, inner, *, geometry=None, nudenet=None):
        self.inner = inner
        self.geometry = geometry
        self.nudenet = nudenet

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def classify(self, image, person_id, crop_id):
        frame = self.geometry._frame.get() if self.geometry else None
        preserve = False
        if image.width != image.height:
            preserve = bool(self.geometry and self.geometry.loses_face(person_id))
            if not preserve and self.nudenet is not None:
                # This same crop already receives NudeNet later in the pinned
                # pipeline. Make its face geometry available before CLIP. The
                # byte-bounded request tensor memo reuses the later execution
                # when retained; no unbounded per-crop result store is added.
                started = time.perf_counter()
                detections = self.nudenet.detect(
                    image, source="personCrop", id_prefix="geometry",
                    person_id=person_id, crop_id=crop_id,
                )
                if frame is not None:
                    frame.early_nude_calls += 1
                    frame.early_nude_ms += (time.perf_counter() - started) * 1000
                crop = (0, 0, image.width, image.height)
                visible = _center_square(crop)
                preserve = any(
                    detection.raw_label in _FACE_LABELS and
                    _contains(crop, _pixel_bounds(detection.bounding_box, image.width, image.height)) and
                    not _contains(visible, _pixel_bounds(detection.bounding_box, image.width, image.height))
                    for detection in detections
                )
            if preserve:
                image = ImageOps.pad(
                    image.convert("RGB"),
                    (self.inner.input_size, self.inner.input_size),
                    method=Image.Resampling.BICUBIC,
                    color=(0, 0, 0), centering=(0.5, 0.5),
                )
                if frame is not None:
                    frame.padded_crops += 1
        return self.inner.classify(image, person_id, crop_id)


def _finite_score(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1


def _valid_classification(person):
    if not isinstance(person, dict):
        return False
    crop = person.get("crop")
    classification = person.get("mobileCLIP2")
    if not isinstance(crop, dict) or not isinstance(classification, dict):
        return False
    if classification.get("personId") != person.get("personId"):
        return False
    if not crop.get("cropId") or classification.get("cropId") != crop["cropId"]:
        return False
    scores = classification.get("scores", {})
    if not isinstance(scores, dict) or not all(_finite_score(scores.get(label)) for label in
                                               ("woman", "man", "uncertain", "notPerson")):
        return False
    embedding = classification.get("embedding")
    return isinstance(embedding, dict) and embedding.get("finite") is True


def coverage_failures(response, maximum_person_crops):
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
    completed = sum(_valid_classification(person) for person in people)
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


def blocking_evidence_sufficient(outcome, policy):
    """Validate an actual positive policy proof; uncertainty/failure alone is not one."""
    if policy is None or outcome.decision.action != FilterAction.BLUR:
        return False
    response = outcome.response
    summary = response.get("summary", {})
    statuses = summary.get("moduleStatuses", {}) if isinstance(summary, dict) else {}
    if not isinstance(statuses, dict) or statuses.get("imageDecode") != "success":
        return False
    try:
        checked = policy.evaluate(response)
        ids = set(checked.evidence_ids) & set(outcome.decision.evidence_ids)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    if checked.action != FilterAction.BLUR or not ids:
        return False
    people = response.get("people", [])
    if not isinstance(people, list):
        return False
    for person in people:
        if (isinstance(person, dict) and person.get("personId") in ids and
                _valid_classification(person) and
                statuses.get("mobileCLIP2") in {"success", "partialSuccess"}):
            return True
    nudity = response.get("nudity", {})
    if not isinstance(nudity, dict):
        return False
    raw = {d.get("detectionId"): d for d in nudity.get("allRawDetections", [])
           if isinstance(d, dict)}
    for merged in nudity.get("mergedDetections", []):
        if not isinstance(merged, dict) or merged.get("mergedDetectionId") not in ids:
            continue
        confidence = merged.get("confidence")
        if not _finite_score(confidence):
            continue
        for raw_id in merged.get("sourceDetectionIds", []):
            detection = raw.get(raw_id, {})
            stage = {"fullImage": "nudeNetFullImage", "personCrop": "nudeNetPersonCrops"}.get(detection.get("source"))
            if (stage and statuses.get(stage) in {"success", "partialSuccess"} and
                    detection.get("rawLabel") == merged.get("rawLabel") and
                    _finite_score(detection.get("confidence")) and
                    detection["confidence"] == confidence):
                return True
    return False


class CoverageCheckedPipeline:
    def __init__(self, inner, *, maximum_person_crops, geometry=None):
        self.inner = inner
        self.maximum_person_crops = maximum_person_crops
        self.geometry = geometry or FrameGeometry()

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def _checked(self, outcome, content, frame, require_replacement):
        if not isinstance(outcome.response, dict):
            outcome.response = {}
        failures = coverage_failures(outcome.response, self.maximum_person_crops)
        block_proof = blocking_evidence_sufficient(outcome, getattr(self.inner, "policy", None))
        if require_replacement and block_proof and (
            not outcome.replacement_bytes or outcome.replacement_bytes == content or
            not str(outcome.replacement_mime_type).startswith("image/")
        ):
            block_proof = False
            failures.append("missing-protected-output")
        if outcome.decision.action == FilterAction.BLUR and not block_proof:
            failures.append("invalid-positive-block-proof")
        if not failures and not outcome.decision.model_evidence_complete:
            failures.append("upstream-evidence-incomplete")
        coverage = {
            "revision": COVERAGE_REVISION,
            "complete": not failures,
            "allowEvidenceComplete": not failures,
            "blockEvidenceSufficient": block_proof,
            "maximumPersonCrops": self.maximum_person_crops,
            "failureCategories": failures,
            "conditionalPaddedCrops": frame.padded_crops,
            "earlyCropNudeNetCalls": frame.early_nude_calls,
            "earlyCropNudeNetMs": round(frame.early_nude_ms, 3),
            "decisionEvidenceMeaning": "Sufficient evidence for the chosen action; complete allow coverage or validated positive block proof",
        }
        if not isinstance(outcome.response.get("pipeline"), dict):
            outcome.response["pipeline"] = {}
        outcome.response["pipeline"]["inputCoverage"] = coverage
        if block_proof:
            # Like an animation stopped after a positive blocked frame: a
            # proven policy block protects the whole image without asserting
            # that every other person/frame was inspected.
            outcome.decision = replace(outcome.decision, model_evidence_complete=True)
            if not failures:
                return outcome
        elif not failures:
            return outcome
        else:
            outcome.decision = replace(
                outcome.decision, action=FilterAction.REPLACE,
                reasons=("Image inspection has incomplete required evidence",),
                evidence_ids=(), model_evidence_complete=False,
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
            "status": "partialSuccess" if block_proof else "failed", "durationMs": 0,
            "failureCategories": failures, "blockEvidenceSufficient": block_proof,
        }
        if not block_proof:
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
        summary["moduleStatuses"].update(
            evidenceCoverage="partialSuccess" if block_proof else "failed", imageRewrite="success"
        )
        if not isinstance(outcome.response.get("warnings"), list):
            outcome.response["warnings"] = []
        outcome.response["warnings"].append({
            "code": "partial-image-coverage-positive-block" if block_proof else "incomplete-required-image-evidence",
            "categories": failures,
        })
        return outcome

    def analyze(self, content, mime_type, source_url=None):
        with self.geometry.inspection() as frame:
            return self._checked(self.inner.analyze(content, mime_type, source_url), content, frame, False)

    def filter_bytes(self, content, mime_type, source_url=None):
        with self.geometry.inspection() as frame:
            return self._checked(self.inner.filter_bytes(content, mime_type, source_url), content, frame, True)
