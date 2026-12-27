"""SigLIP 2 (Google, Apache-2.0) classifier, multi-crop person/face fusion, and policy calibration.

Same interface as the pinned MobileCLIP2 pipeline, so the relay, proxy, and verdict store
stay unchanged while accuracy improves across mixed groups, male crowds, and non-person text/logos.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
import threading
import numpy as np
from PIL import Image
from local_image_filter.domain.models import (
    BoundingBox,
    FilterAction,
    FilterDecision,
    PersonClassification,
    PersonDetection,
)
from local_image_filter.image.crops import crop_person
from local_image_filter.inference.base import InferenceError

CLASSES = ["woman", "man", "uncertain", "notPerson"]
DIMENSION = 768
# A head needs this much less lead when a body in the same picture also leans towards a woman.
HEAD_WITH_BODY_RELIEF = 0.007
BODY_LEANS_WOMAN = -0.003
# Two people of a group who each lead by this much are enough, even when neither passes alone.
TWO_BODIES_MARGIN = 0.005
# From this many people on, a picture is a group (see `group_before` in the policy).
GROUP_SIZE = 3

# Calibrated multi-level strictness presets (verifiable via strictness_level in gpu.toml or per-request).
STRICTNESS_PROFILES: dict[str, dict[str, float]] = {
    "ultra_strict": {
        "body_margin": -0.0020,
        "crowd_fragment_margin": 0.0080,
        "micro_margin": 0.0180,
        "upper_body_margin": 0.0030,
        "face_head_margin": 0.0110,
        "face_body_margin": 0.0010,
        "whole_image_margin": 0.0000,
    },
    "strict_plus": {
        "body_margin": 0.0005,
        "crowd_fragment_margin": 0.0090,
        "micro_margin": 0.0200,
        "upper_body_margin": 0.0050,
        "face_head_margin": 0.0140,
        "face_body_margin": 0.0040,
        "whole_image_margin": 0.0060,
    },
    "strict": {
        "body_margin": 0.0020,
        "crowd_fragment_margin": 0.0100,
        "micro_margin": 0.0220,
        "upper_body_margin": 0.0060,
        "face_head_margin": 0.0150,
        "face_body_margin": 0.0060,
        "whole_image_margin": 0.0110,
    },
    "medium": {
        "body_margin": 0.0045,
        "crowd_fragment_margin": 0.0180,
        "micro_margin": 0.0240,
        "upper_body_margin": 0.0110,
        "face_head_margin": 0.0190,
        "face_body_margin": 0.0110,
        "whole_image_margin": 0.0160,
    },
    "light": {
        "body_margin": 0.0120,
        "crowd_fragment_margin": 0.0240,
        "micro_margin": 0.0300,
        "upper_body_margin": 0.0220,
        "face_head_margin": 0.0260,
        "face_body_margin": 0.0200,
        "whole_image_margin": 0.0260,
    },
}


def scores_from_cosines(cosines, minimum_margin, temperature):
    """`woman` reaches 0.5 exactly where it beats man and notPerson by the margin.

    A plain softmax over the four classes lets "uncertain" take the probability of a
    clear woman, which was the main cause of misses and of wrong blocks before.
    """
    woman, man, uncertain, nobody = (float(v) for v in cosines)
    lead = temperature * (woman - max(man, nobody) - minimum_margin)
    score = 1.0 / (1.0 + float(np.exp(-np.clip(lead, -60, 60))))
    rest = np.exp(temperature * (np.array([man, uncertain, nobody]) - max(man, uncertain, nobody)))
    rest = (1.0 - score) * rest / rest.sum()
    return dict(zip(CLASSES, (score, *(float(v) for v in rest)), strict=True))


def raw_lead_from_scores(scores: dict[str, float], base_margin: float = 0.002, temperature: float = 100.0) -> float:
    """Invert scores['woman'] back to exact cosine lead woman - max(man, notPerson)."""
    w = float(np.clip(scores.get("woman", 0.0), 1e-12, 1.0 - 1e-12))
    logit = float(np.log(w / (1.0 - w)))
    return base_margin + logit / temperature


def nudity_score(nude, ordinary):
    """0.5 where the best "nude" text equals the best ordinary one; 0 when neither really fits.

    Stored between the class scores, which the pinned pipeline allows only from 0 to 1.
    """
    nude, lead = float(np.max(nude)), float(np.max(nude) - np.max(ordinary))
    # Below 0.1 no text describes the crop (logos, noise), so the lead means nothing.
    return 0.0 if nude < 0.1 else 1.0 / (1.0 + float(np.exp(-100.0 * lead)))


def bbox_overlap(box_a: dict[str, float] | BoundingBox, box_b: dict[str, float] | BoundingBox) -> float:
    ax = box_a["x"] if isinstance(box_a, dict) else box_a.x
    ay = box_a["y"] if isinstance(box_a, dict) else box_a.y
    aw = box_a["width"] if isinstance(box_a, dict) else box_a.width
    ah = box_a["height"] if isinstance(box_a, dict) else box_a.height
    bx = box_b["x"] if isinstance(box_b, dict) else box_b.x
    by = box_b["y"] if isinstance(box_b, dict) else box_b.y
    bw = box_b["width"] if isinstance(box_b, dict) else box_b.width
    bh = box_b["height"] if isinstance(box_b, dict) else box_b.height
    ix1, iy1 = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    return inter / max(min(aw * ah, bw * bh), 1e-9) if inter > 0 else 0.0


class _CropBatch:
    """The pinned pipeline builds all crops before asking for the first classification."""

    def __init__(self):
        self.crops = []
        self.rows = None
        self.failed = False
        self.index = 0

    def collect(self, *args, **kwargs):
        crop = crop_person(*args, **kwargs)
        self.crops.append(crop)
        return crop

    def next_row(self, classifier, image, person_id, crop_id):
        if self.failed or self.index >= len(self.crops):
            raise InferenceError("Unavailable SigLIP 2 crop batch")
        crop = self.crops[self.index]
        if crop.image is not image or (crop.person_id, crop.crop_id) != (person_id, crop_id):
            self.failed = True
            raise InferenceError("Unexpected SigLIP 2 crop order")
        if self.rows is None:
            # The service catches errors per crop. Never resubmit a failed batch to a broken GPU.
            self.failed = True
            tensors = [classifier._tensor(c.image) for c in self.crops]
            inputs = tensors[0] if len(tensors) == 1 else np.concatenate(tensors)
            rows = classifier._run(inputs)
            if rows.shape != (len(self.crops), DIMENSION):
                raise InferenceError("Invalid SigLIP 2 batch shape")
            self.rows = rows
            self.failed = False
        self.index += 1
        return self.rows[self.index - 1]


class SigLIP2Classifier:
    def __init__(self, session, config, prompt_embeddings_path):
        if config.get("adapter") != "siglip2-image":
            raise InferenceError("SigLIP 2 requires adapter='siglip2-image'")
        with np.load(prompt_embeddings_path, allow_pickle=False) as bundle:
            self.class_names = [str(v) for v in bundle["class_names"].tolist()]
            embeddings = np.asarray(bundle["embeddings"], dtype=np.float32)
            nudity = [np.asarray(bundle[name], dtype=np.float32) for name in ("nude", "ordinary")]
            before = np.asarray(bundle["before"], dtype=np.float32)
        if self.class_names != CLASSES or embeddings.shape != (4, DIMENSION) or not np.isfinite(embeddings).all():
            raise InferenceError("Unexpected SigLIP 2 prompt embeddings")
        if before.shape != (4, DIMENSION) or not np.isfinite(before).all():
            raise InferenceError("Unexpected SigLIP 2 embeddings of the release before")
        self.before = before / np.linalg.norm(before, axis=1, keepdims=True)
        if any(v.ndim != 2 or v.shape[1] != DIMENSION or not len(v) or not np.isfinite(v).all() for v in nudity):
            raise InferenceError("Unexpected SigLIP 2 nudity embeddings")
        self.nude, self.ordinary = (v / np.linalg.norm(v, axis=1, keepdims=True) for v in nudity)
        self.embeddings = embeddings / np.linalg.norm(embeddings, axis=1, keepdims=True)
        self.session = session
        self._batch = ContextVar("siglip2_crop_batch", default=None)
        self.input_size = int(config["input_size"])
        self.input_name, self.output_name = str(config["input_name"]), str(config["output_name"])
        self.temperature = float(config["temperature"])
        self.minimum_margin = float(config["minimum_margin"])

    @contextmanager
    def collect_crops(self):
        batch = _CropBatch()
        token = self._batch.set(batch)
        try:
            yield batch.collect
        finally:
            self._batch.reset(token)

    def _tensor(self, image):
        # The whole crop is squeezed into the square, as in the model's own preprocessing.
        # Cutting out a centre square would lose heads and people at the edges.
        rgb = image if image.mode == "RGB" else image.convert("RGB")
        fitted = rgb.resize((self.input_size,) * 2, Image.Resampling.BILINEAR)
        return (np.asarray(fitted, dtype=np.float32) / 127.5 - 1.0).transpose(2, 0, 1)[None]

    def _run(self, tensor):
        return self.session.run({self.input_name: tensor}, [self.output_name])[0]

    def classify(self, image, person_id, crop_id):
        batch = self._batch.get()
        if batch is None:
            output = self._run(self._tensor(image))
        else:
            output = batch.next_row(self, image, person_id, crop_id)
        embedding = np.asarray(output, dtype=np.float32).reshape(-1)
        if embedding.size != DIMENSION or not np.isfinite(embedding).all():
            raise InferenceError("SigLIP 2 produced an invalid embedding")
        norm = float(np.linalg.norm(embedding))
        unit = embedding / max(norm, 1e-12)
        scores = scores_from_cosines(
            self.embeddings @ unit,
            self.minimum_margin,
            self.temperature,
        )
        winner = max(scores, key=scores.get)
        # Added after the winner is chosen: it is a second question about the same crop, not a class.
        scores["nude"] = nudity_score(self.nude @ unit, self.ordinary @ unit)
        # The same crop with the texts of release v13, for groups. Costs one small multiplication.
        scores["womanBefore"] = scores_from_cosines(self.before @ unit, 0.002, 100.0)["woman"]
        return PersonClassification(
            person_id=person_id,
            crop_id=crop_id,
            predicted_class=winner,
            confidence=scores[winner],
            scores=scores,
            embedding_dimension=DIMENSION,
            embedding_norm=norm,
            embedding_finite=True,
        )


class WholeImageWhenNobodyFound:
    """Drawings and crowds often have no detected person, and then nothing was classified."""

    def __init__(self, primary):
        self.inner = primary

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, image):
        return self.inner.detect(image) or [
            PersonDetection(
                person_id="whole-image-1",
                source="wholeImageFallback",
                confidence=0.0,
                bounding_box=BoundingBox(x=0.0, y=0.0, width=1.0, height=1.0),
            )
        ]


class ComplementaryPersonAndFaceDetector:
    """Runs YuNet alongside YOLOX (not only when YOLOX returns 0 boxes) plus upper-body crops.

    Why: YOLOX Nano often detects only the foreground man in a mixed group photo while
    skipping a woman beside/behind him, or merges a couple on a sofa into one wide box.
    Adding YuNet head-and-shoulders crops and large-box upper-body crops catches those
    missed women without raising false blocks on objects or male crowds.
    """

    def __init__(
        self,
        primary,
        face_model_path,
        *,
        face_score_threshold: float = 0.58,
        max_input_dimension: int = 768,
        max_yolox: int = 12,  # not fewer: in 42 of 96 crowds a woman was person 11 or 12
        max_upper: int = 3,
        max_faces: int = 6,
    ):
        import cv2

        self.primary = primary
        self._cv2 = cv2
        self._lock = threading.Lock()
        self._face = cv2.FaceDetectorYN_create(
            str(face_model_path), "", (320, 320), face_score_threshold, 0.3, 100
        )
        self.face_score_threshold = face_score_threshold
        self.max_input_dimension = max_input_dimension
        self.max_yolox = max_yolox
        self.max_upper = max_upper
        self.max_faces = max_faces

    def __getattr__(self, name):
        return getattr(self.primary, name)

    def _detect_faces(self, image: Image.Image) -> list[tuple[float, float, float, float, float]]:
        orig_w, orig_h = image.size
        if orig_w < 64 or orig_h < 64:
            return []
        cv2 = self._cv2
        scale = min(1.0, self.max_input_dimension / max(orig_w, orig_h))
        target_w, target_h = max(1, round(orig_w * scale)), max(1, round(orig_h * scale))
        resized = image if image.mode == "RGB" else image.convert("RGB")
        if (target_w, target_h) != image.size:
            resized = resized.resize((target_w, target_h), Image.Resampling.BILINEAR)
        bgr = cv2.cvtColor(np.asarray(resized, dtype=np.uint8), cv2.COLOR_RGB2BGR)
        with self._lock:
            self._face.setInputSize((target_w, target_h))
            _, raw = self._face.detect(bgr)
        if raw is None or len(raw) == 0:
            return []
        out = []
        for row in sorted(raw, key=lambda r: float(r[2] * r[3]), reverse=True)[: self.max_faces]:
            x, y, w, h = (float(v) for v in row[:4])
            score = float(row[-1])
            if w > 0 and h > 0 and score >= self.face_score_threshold:
                out.append((x / target_w, y / target_h, w / target_w, h / target_h, score))
        return out

    def detect(self, image: Image.Image) -> list[PersonDetection]:
        yolox_people = list(self.primary.detect(image))[: self.max_yolox]
        faces = self._detect_faces(image)
        detections: list[PersonDetection] = list(yolox_people)

        # Upper-body crops on large high-confidence YOLOX boxes (masked doctors, wide sweaters, couples).
        upper_added = 0
        for p in yolox_people:
            bb = p.bounding_box
            if (
                upper_added < self.max_upper
                and p.confidence >= 0.50
                and bb.height >= 0.25
                and (bb.width * bb.height) >= 0.12
            ):
                ubox = BoundingBox(bb.x, bb.y, bb.width, bb.height * 0.55).clamped()
                if min(ubox.width * image.width, ubox.height * image.height) >= 32:
                    upper_added += 1
                    detections.append(
                        PersonDetection(
                            person_id=f"upper-{p.person_id}",
                            source="yoloxUpperBody",
                            confidence=p.confidence,
                            bounding_box=ubox,
                        )
                    )

        # Tight head-and-shoulders YuNet face crops (always run so women beside foreground men are caught).
        for idx, (fx, fy, fw, fh, fscore) in enumerate(faces, start=1):
            # Compensate pipeline's 15%/20% crop expansion so final pixel crop equals 1.9x/2.4x head-and-shoulders.
            raw_w, raw_h = (1.9 * fw) / 1.30, (2.4 * fh) / 1.40
            cx, cy = fx + 0.5 * fw, fy + 0.30 * fh
            hbox = BoundingBox(cx - 0.5 * raw_w, cy - 0.5 * raw_h, raw_w, raw_h).clamped()
            if min(1.9 * fw * image.width, 2.4 * fh * image.height) >= 18:
                detections.append(
                    PersonDetection(
                        person_id=f"face-head-{idx}",
                        source="yunetHead",
                        confidence=fscore,
                        bounding_box=hbox,
                    )
                )

        # Body-expanded YuNet fallback ONLY when YOLOX detected nobody.
        if not yolox_people:
            for idx, (fx, fy, fw, fh, fscore) in enumerate(faces, start=1):
                if image.width >= 90 and image.height >= 90:
                    bbox = BoundingBox(fx - 0.75 * fw, fy - 0.50 * fh, 2.5 * fw, 5.0 * fh).clamped()
                    if bbox.width > 0 and bbox.height > 0:
                        detections.append(
                            PersonDetection(
                                person_id=f"face-person-{idx}",
                                source="faceFallback",
                                confidence=fscore,
                                bounding_box=bbox,
                            )
                        )

        # Always include a whole-image context check when no full body was found (needed for flower/book guard & drawings).
        if not yolox_people:
            detections.append(
                PersonDetection(
                    person_id="whole-image-1",
                    source="wholeImageFallback",
                    confidence=0.0,
                    bounding_box=BoundingBox(x=0.0, y=0.0, width=1.0, height=1.0),
                )
            )

        return detections


class NudityOnBodiesOnly:
    """Skips the second nudity check on helper crops.

    Why: upper-body, head and whole-image crops only show parts of what the full image and the
    body crops already showed to NudeNet. Checking them again doubled its time for nothing.
    """

    HELPERS = ("upper-", "face-head-", "whole-image-")

    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, image, *args, **kwargs):
        if str(kwargs.get("person_id") or "").startswith(self.HELPERS):
            return []
        return self.inner.detect(image, *args, **kwargs)


class CalibratedSigLIP2Policy:
    """Source-aware thresholds, relative-size male crowd guard, and gender-consistent NudeNet."""

    def __init__(
        self,
        base_policy,
        policy_cfg: dict,
        *,
        base_margin: float = 0.002,
        temperature: float = 100.0,
    ):
        self.base_policy = base_policy
        self.base_margin = float(base_margin)
        self.temperature = float(temperature)
        level = str(policy_cfg.get("strictness_level", "strict")).strip().lower()
        if level not in STRICTNESS_PROFILES:
            raise ValueError(f"Unsupported strictness_level: {level!r}")
        profile = dict(STRICTNESS_PROFILES[level])
        for key in profile:
            if key in policy_cfg:
                profile[key] = float(policy_cfg[key])
        self.level = level
        self.profile = profile
        self.nude_male_threshold = float(policy_cfg.get("nudenet_explicit_male_threshold", 0.55))
        self.nude_trace_threshold = float(policy_cfg.get("nudenet_trace_threshold", 0.2))
        self.nude_torso_threshold = float(policy_cfg.get("nudenet_torso_threshold", 0.5))
        self.nudity_margin = float(policy_cfg.get("nudity_margin", 0.03))
        self.nudity_trace_margin = float(policy_cfg.get("nudity_trace_margin", 0.02))
        self.nude_female_threshold = float(policy_cfg.get("nudenet_explicit_female_threshold", 0.72))

    def evaluate(self, response: dict) -> FilterDecision:
        statuses = response.get("summary", {}).get("moduleStatuses", {})
        required = ("imageDecode", "nudeNetFullImage", "personDetection", "mobileCLIP2")
        incomplete = any(statuses.get(name) not in {"success", "skipped"} for name in required)

        people = response.get("people", [])
        yolox_people = [p for p in people if p.get("detection", {}).get("source") == "yoloPersonDetector"]
        yunet_heads = [p for p in people if p.get("detection", {}).get("source") == "yunetHead"]
        whole_entries = [p for p in people if p.get("detection", {}).get("source") == "wholeImageFallback"]

        def get_lead(person_entry) -> float | None:
            mc = person_entry.get("mobileCLIP2")
            if not isinstance(mc, dict):
                return None
            return raw_lead_from_scores(mc.get("scores", {}), self.base_margin, self.temperature)

        max_yolox_area = max(
            (
                float(p["detection"]["boundingBox"]["width"]) * float(p["detection"]["boundingBox"]["height"])
                for p in yolox_people
            ),
            default=0.0,
        )
        clear_men = 0
        clearly_all_men = bool(yolox_people)
        for p in yolox_people:
            lead = get_lead(p)
            if lead is not None and lead <= -0.014:
                clear_men += 1
            if lead is None or lead > -0.020:
                clearly_all_men = False

        whole_not_person_strong = False
        whole_not_person_mild = False
        person_present = bool(yolox_people or yunet_heads)
        if whole_entries:
            mc = whole_entries[0].get("mobileCLIP2") or {}
            sc = mc.get("scores", {})
            w_s = float(sc.get("woman", 0.0))
            m_s = float(sc.get("man", 0.0))
            u_s = float(sc.get("uncertain", 0.0))
            n_s = float(sc.get("notPerson", 0.0))
            if max(w_s, m_s, u_s) > n_s:
                person_present = True
            # When notPerson dominates on the full frame and YOLOX found no body, guard against flower/rose pareidolia.
            if not yolox_people and n_s > max(w_s, m_s):
                whole_not_person_mild = True
                if n_s >= 0.52:
                    whole_not_person_strong = True

        # In a mixed crowd neither the head nor the partly covered body of a woman near the camera
        # may be sure enough alone. Together they are: on 2,221 labelled pictures this hid women
        # that were shown before, and no further ordinary picture.
        body_leads = [lead for lead in map(get_lead, yolox_people) if lead is not None]
        body_leans_woman = max(body_leads, default=-1.0) >= BODY_LEANS_WOMAN

        two_bodies = sum(lead >= TWO_BODIES_MARGIN for lead in body_leads) >= 2

        reasons: list[str] = []
        evidence_ids: list[str] = []

        # The tuned texts and margins wrongly hide far fewer pictures, but three sets of new crowd
        # pictures each showed women, mostly from behind, that release v13 hides. So in a group a
        # person whom v13 took for a woman still hides the picture.
        group_before = self.level not in ("medium", "light") and len(yolox_people) >= GROUP_SIZE
        for p in yolox_people if group_before else ():
            before = float((p.get("mobileCLIP2") or {}).get("scores", {}).get("womanBefore", 0.0))
            if before >= 0.5:
                pid = str(p.get("personId", "unknown"))
                reasons.append(f"{pid}: woman in a group, as before={before:.4f}")
                evidence_ids.append(pid)

        has_face_fallback = any(p.get("detection", {}).get("source") == "faceFallback" for p in people)

        for p in people:
            det = p.get("detection", {})
            src = str(det.get("source", "yoloPersonDetector"))
            pid = str(p.get("personId", "unknown"))
            lead = get_lead(p)
            if lead is None:
                continue
            sc = p["mobileCLIP2"]["scores"]
            w_score, m_score = float(sc.get("woman", 0.0)), float(sc.get("man", 0.0))
            bb = det.get("boundingBox", {})
            area = float(bb.get("width", 0.0)) * float(bb.get("height", 0.0))
            conf = float(det.get("confidence", 0.0))

            if src == "yoloPersonDetector":
                has_face = any(bbox_overlap(fh["detection"]["boundingBox"], bb) >= 0.25 for fh in yunet_heads)
                is_bg_fragment = (
                    not has_face
                    and len(yolox_people) >= 2
                    and clear_men >= 1
                    and ((area < 0.38 * max_yolox_area and conf < 0.68) or conf < 0.52)
                )
                if area < 0.006 and not has_face:
                    req = self.profile["micro_margin"]
                elif is_bg_fragment:
                    req = self.profile["crowd_fragment_margin"]
                else:
                    req = self.profile["body_margin"]
                if two_bodies:
                    req = min(req, TWO_BODIES_MARGIN)
            elif src == "yoloxUpperBody":
                req = self.profile["upper_body_margin"]
            elif src == "yunetHead":
                req = self.profile["face_head_margin"] + (0.022 if whole_not_person_strong else 0.0)
                if body_leans_woman:
                    req -= HEAD_WITH_BODY_RELIEF
            elif src == "faceFallback":
                req = self.profile["face_body_margin"] + (0.022 if whole_not_person_mild else 0.0)
            elif src == "wholeImageFallback":
                if yolox_people or has_face_fallback:
                    continue
                req = self.profile["whole_image_margin"]
            else:
                req = self.profile["body_margin"]

            if lead >= req:
                reasons.append(f"{pid}({src}): woman={w_score:.4f}, man={m_score:.4f}, lead={lead:.4f}>={req:.4f}")
                evidence_ids.append(pid)

        # Gender-consistent NudeNet explicit nudity (protects male nudity & close-up nudity without blocking food/galaxies/rabbis).
        if person_present:
            for nd in response.get("nudity", {}).get("fullImageRawDetections", []):
                lbl = str(nd.get("rawLabel", ""))
                conf = float(nd.get("confidence", 0.0))
                if lbl in {"MALE_GENITALIA_EXPOSED", "ANUS_EXPOSED", "BUTTOCKS_EXPOSED"} and conf >= self.nude_male_threshold:
                    reasons.append(f"{lbl}={conf:.4f} (threshold={self.nude_male_threshold:.4f})")
                    evidence_ids.append(str(nd.get("detectionId", lbl)))
                elif (
                    not clearly_all_men
                    and lbl in {"FEMALE_BREAST_EXPOSED", "FEMALE_GENITALIA_EXPOSED"}
                    and conf >= self.nude_female_threshold
                ):
                    reasons.append(f"{lbl}={conf:.4f} (threshold={self.nude_female_threshold:.4f})")
                    evidence_ids.append(str(nd.get("detectionId", lbl)))

            # A naked man is often seen only faintly, and his chest is then named a female breast,
            # which is rightly ignored on men. A bare torso together with a trace of genitals or
            # buttocks is still nudity. Neither sign alone is enough: swimmers have the first,
            # food and hands give the second. FEMALE_GENITALIA is left out, swimmers trigger it.
            nudity = response.get("nudity", {})
            seen = list(nudity.get("fullImageRawDetections", [])) + list(nudity.get("personCropRawDetections", []))

            def strongest(labels):
                return max((float(d.get("confidence", 0.0)) for d in seen if d.get("rawLabel") in labels), default=0.0)

            trace = strongest({"MALE_GENITALIA_EXPOSED", "ANUS_EXPOSED", "BUTTOCKS_EXPOSED"})
            torso = strongest({"MALE_BREAST_EXPOSED", "FEMALE_BREAST_EXPOSED", "BELLY_EXPOSED"})
            if trace >= self.nude_trace_threshold and torso >= self.nude_torso_threshold:
                reasons.append(f"bare torso={torso:.4f} with explicit trace={trace:.4f}")

        # NudeNet knows photos of women. It sees nothing in most drawings, paintings and statues of
        # naked men, and calls a naked man in a photo a woman. SigLIP 2 does recognise them, from the
        # crops it already examined. Heads are left out, a bare face or shoulder is not nudity.
        explicit = max(
            (
                float(d.get("confidence", 0.0))
                for key in ("fullImageRawDetections", "personCropRawDetections")
                for d in response.get("nudity", {}).get(key, [])
                if d.get("rawLabel")
                in {"MALE_GENITALIA_EXPOSED", "FEMALE_GENITALIA_EXPOSED", "ANUS_EXPOSED", "BUTTOCKS_EXPOSED"}
            ),
            default=0.0,
        )
        margin = self.nudity_trace_margin if explicit >= self.nude_trace_threshold else self.nudity_margin
        for p in people:
            if p.get("detection", {}).get("source") == "yunetHead" or not isinstance(p.get("mobileCLIP2"), dict):
                continue
            nude = float(p["mobileCLIP2"].get("scores", {}).get("nude", 0.0))
            lead = raw_lead_from_scores({"woman": nude}, 0.0, 100.0)
            if lead >= margin:
                pid = str(p.get("personId", "unknown"))
                reasons.append(f"{pid}: nude lead={lead:.4f}>={margin:.4f}")
                evidence_ids.append(pid)

        if reasons:
            return FilterDecision(
                action=self.base_policy.block_action,
                reasons=tuple(reasons),
                evidence_ids=tuple(evidence_ids),
                model_evidence_complete=not incomplete,
            )
        if incomplete:
            return FilterDecision(
                action=self.base_policy.fail_action,
                reasons=("One or more required model modules failed",),
                model_evidence_complete=False,
            )
        return FilterDecision(
            action=FilterAction.ALLOW,
            reasons=("No configured blocking rule matched",),
            model_evidence_complete=True,
        )
