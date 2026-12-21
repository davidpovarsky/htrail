"""Separate an unconfirmed whole-scene probe from actual person evidence.

All actual-person/face and NudeNet decisions delegate to the pinned policy.
The scene probe retains the existing whole-image positive-woman conditions.
Its uncertainty alone is not evidence of an independently detected person.
"""
from __future__ import annotations

from dataclasses import replace
import math

from local_image_filter.domain.models import FilterAction, FilterDecision

SCENE_SOURCE = "wholeImageFallback"


def _finite_score(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1


def _count(value, expected):
    return isinstance(value, int) and not isinstance(value, bool) and value == expected


def _full_box(value):
    return isinstance(value, dict) and all(
        isinstance(value.get(key), (int, float)) and not isinstance(value.get(key), bool)
        and math.isfinite(value[key]) and value[key] == expected
        for key, expected in (("x", 0), ("y", 0), ("width", 1), ("height", 1))
    )


def _valid_classification(scene):
    classification = scene.get("mobileCLIP2")
    crop = scene.get("crop")
    if not isinstance(classification, dict) or not isinstance(crop, dict):
        return False
    scene_id = scene.get("sceneId")
    crop_id = crop.get("cropId")
    if not isinstance(scene_id, str) or not scene_id or not isinstance(crop_id, str) or not crop_id:
        return False
    if classification.get("sceneId") != scene_id or classification.get("cropId") != crop_id:
        return False
    scores = classification.get("scores")
    embedding = classification.get("embedding")
    return (isinstance(scores, dict)
            and all(_finite_score(scores.get(key)) for key in ("woman", "man", "uncertain", "notPerson"))
            and isinstance(embedding, dict) and embedding.get("finite") is True)


def scene_input_failures(response):
    scene = response.get("sceneEvidence")
    if not isinstance(scene, dict):
        return ["invalid-scene-evidence"]
    failures = []
    if (not _count(scene.get("schema"), 1) or scene.get("source") != SCENE_SOURCE
            or scene.get("independentlyDetectedPerson") is not False
            or scene.get("probeCount") != 1
            or isinstance(scene.get("probeCount"), bool)
            or scene.get("sourceConfidence") != 0
            or isinstance(scene.get("sourceConfidence"), bool)
            or not _full_box(scene.get("sourceBoundingBox"))
            or scene.get("migrationFailures") != []):
        failures.append("invalid-scene-provenance")
    crop = scene.get("crop")
    if not isinstance(crop, dict) or not _full_box(crop.get("expandedBoundingBox")):
        failures.append("incomplete-scene-input-coverage")
    if not _valid_classification(scene):
        failures.append("invalid-scene-model-evidence")
    people = response.get("people")
    summary = response.get("summary")
    if (people != [] or not isinstance(summary, dict)
            or not _count(summary.get("personCount"), 0)
            or summary.get("hasPersonDetections") is not False
            or not _count(summary.get("sceneProbeCount"), 1)
            or not _count(summary.get("sceneClassificationCount"), 1)):
        failures.append("scene-person-ledger-mismatch")
    return failures


def scene_coverage_failures(response, *, require_scene_for_empty=False):
    people = response.get("people")
    scene = response.get("sceneEvidence")
    failures = []
    if require_scene_for_empty and isinstance(people, list):
        if any(isinstance(person, dict) and isinstance(person.get("detection"), dict)
               and person["detection"].get("source") == SCENE_SOURCE for person in people):
            failures.append("virtual-scene-not-separated-from-people")
    if scene is None:
        if require_scene_for_empty and people == []:
            failures.append("required-scene-probe-missing")
        return failures
    failures.extend(scene_input_failures(response))
    summary = response.get("summary")
    statuses = summary.get("moduleStatuses") if isinstance(summary, dict) else None
    if not isinstance(statuses, dict) or statuses.get("mobileCLIP2") != "success":
        failures.append("scene-classifier-incomplete")
    if not isinstance(statuses, dict) or statuses.get("nudeNetPersonCrops") != "success":
        failures.append("scene-crop-nudenet-incomplete")
    return failures


def scene_positive_proof(response, policy):
    """A valid full-scene positive is sufficient to protect the entire image."""
    if scene_input_failures(response):
        return None
    statuses = response["summary"].get("moduleStatuses", {})
    if not isinstance(statuses, dict) or statuses.get("imageDecode") != "success" or statuses.get("mobileCLIP2") != "success":
        return None
    scene = response["sceneEvidence"]
    scores = scene["mobileCLIP2"]["scores"]
    woman, man = scores["woman"], scores["man"]
    threshold = float(policy.get("whole_image_fallback_woman_min_score", 0.58))
    margin = float(policy.get("woman_min_margin_over_man", 0.10))
    very_high = float(policy.get("block_woman_without_margin_if_score_at_least", 0.70))
    if woman >= very_high or (woman >= threshold and woman - man >= margin):
        return (scene["sceneId"],
                f"{scene['sceneId']}: scene woman={woman:.4f}, man={man:.4f}, margin={woman-man:.4f}")
    return None


def separate_scene_evidence(response):
    """Migrate only the internal virtual crop before cache/output publication.

    The pinned pipeline has a person-crop interface. That bounded processing
    unit is not published as a detected human; raw classifier scores are kept
    verbatim under the separate scene ledger. Repeated policy checks are
    idempotent and do not rescore or rewrite evidence.
    """
    people = response.get("people")
    if not isinstance(people, list):
        return
    virtual = [person for person in people
               if isinstance(person, dict) and isinstance(person.get("detection"), dict)
               and person["detection"].get("source") == SCENE_SOURCE]
    if not virtual:
        return
    remaining = [person for person in people if person not in virtual]
    first = virtual[0]
    detection = first["detection"]
    original = first.get("mobileCLIP2")
    classification = None
    if isinstance(original, dict):
        classification = {key: original.get(key) for key in
                          ("cropId", "predictedClass", "confidence", "scores", "embedding")}
        classification["sceneId"] = original.get("personId")
    migration_failures = []
    original_summary = response.get("summary")
    if (not isinstance(original_summary, dict)
            or not _count(original_summary.get("personCount"), len(people))
            or not _count(original_summary.get("mobileCLIPClassificationCount"),
                          sum(isinstance(person, dict) and isinstance(person.get("mobileCLIP2"), dict)
                              for person in people))
            or original_summary.get("hasPersonDetections") is not bool(people)):
        migration_failures.append("original-inspection-ledger-mismatch")
    if "sceneEvidence" in response:
        migration_failures.append("duplicate-scene-evidence")
    if len(virtual) != 1:
        migration_failures.append("multiple-virtual-probes")
    if remaining:
        migration_failures.append("scene-probe-with-actual-people")
    if detection.get("personId") != first.get("personId"):
        migration_failures.append("virtual-source-identity-mismatch")
    scene = {
        "schema": 1, "source": SCENE_SOURCE, "sceneId": first.get("personId"),
        "independentlyDetectedPerson": False, "probeCount": len(virtual),
        "sourceConfidence": detection.get("confidence"),
        "sourceBoundingBox": detection.get("boundingBox"), "crop": first.get("crop"),
        "mobileCLIP2": classification, "migrationFailures": migration_failures,
        "uncertaintyMeaning": "Scene ambiguity alone is not independently detected-person evidence",
    }
    response["sceneEvidence"] = scene
    response["people"] = remaining
    summary = response.get("summary")
    if not isinstance(summary, dict):
        summary = response["summary"] = {}
        migration_failures.append("missing-source-summary")
    summary.update(
        personCount=len(remaining),
        mobileCLIPClassificationCount=sum(isinstance(person, dict) and isinstance(person.get("mobileCLIP2"), dict)
                                         for person in remaining),
        hasPersonDetections=bool(remaining), sceneProbeCount=len(virtual),
        sceneClassificationCount=int(_valid_classification(scene)),
        highestSceneWomanScore=(classification.get("scores", {}).get("woman")
                                if isinstance(classification, dict) and isinstance(classification.get("scores"), dict)
                                else None),
    )
    # Preserve labels, confidences, boxes and source-stage identifiers. Only
    # distinguish the virtual crop association from an actual person ID.
    virtual_ids = {person.get("personId") for person in virtual if isinstance(person.get("personId"), str)}
    nudity = response.get("nudity")
    if isinstance(nudity, dict):
        for key in ("fullImageRawDetections", "personCropRawDetections", "allRawDetections"):
            values = nudity.get(key)
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, dict) and value.get("personId") in virtual_ids:
                        value["sceneId"] = value["personId"]
                        value["personId"] = None
                        value["sourceScope"] = "scene"
        merged = nudity.get("mergedDetections")
        if isinstance(merged, list):
            for value in merged:
                ids = value.get("personIds") if isinstance(value, dict) else None
                if isinstance(ids, list):
                    scenes = [key for key in ids if key in virtual_ids]
                    if scenes:
                        value["sceneIds"] = scenes
                        value["personIds"] = [key for key in ids if key not in virtual_ids]
            nudity["unassignedDetections"] = [value for value in merged
                if isinstance(value, dict) and not value.get("personIds")]
            summary["unassignedNudityDetectionCount"] = len(nudity["unassignedDetections"])


class SceneEvidencePolicy:
    """Explicit scope correction; never changes configured thresholds."""
    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def evaluate(self, response):
        separate_scene_evidence(response)
        base = self.inner.evaluate(response)
        if response.get("sceneEvidence") is None:
            return base
        failures = scene_coverage_failures(response)
        positive = scene_positive_proof(response, self.inner.policy)
        if positive:
            scene_id, reason = positive
            previous_positive = base.action == self.inner.block_action
            return FilterDecision(
                self.inner.block_action,
                (base.reasons if previous_positive else ()) + (reason,),
                (base.evidence_ids if previous_positive else ()) + (scene_id,),
                model_evidence_complete=base.model_evidence_complete and not failures,
            )
        if failures:
            if base.action == self.inner.block_action:
                return replace(base, model_evidence_complete=False)
            return FilterDecision(
                self.inner.fail_action, ("Required scene inspection evidence is incomplete",),
                model_evidence_complete=False,
            )
        return base
