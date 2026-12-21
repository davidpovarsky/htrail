"""Bounded YuNet recovery for faces outside inspected person crops.

The legacy default remains a fallback only when no primary person is detected.
The verified runtime opts into uncovered-face inspection: another detected
person must not suppress recovery elsewhere in a group image. Model confidence
and expansion geometry remain unchanged.
"""
from __future__ import annotations

import math
import threading
from pathlib import Path

import numpy as np
from PIL import Image
from local_image_filter.domain.models import BoundingBox, PersonDetection
from local_image_filter.geometry import expanded_box


class PersonCoverageLimitError(RuntimeError):
    """Known detected people cannot all fit within the inspection budget."""


def _crop_contains_face(person, face, image_size, horizontal, vertical):
    # Match crop_person's actual rounded pixel rectangle, rather than merely
    # checking centers or overlap. Every visible face pixel must be included.
    width, height = image_size
    box = expanded_box(person.bounding_box, horizontal, vertical)
    crop = (round(box.x * width), round(box.y * height),
            round((box.x + box.width) * width),
            round((box.y + box.height) * height))
    bounds = (math.floor(face.x * width), math.floor(face.y * height),
              math.ceil((face.x + face.width) * width),
              math.ceil((face.y + face.height) * height))
    return (crop[0] <= bounds[0] and crop[1] <= bounds[1] and
            crop[2] >= bounds[2] and crop[3] >= bounds[3])


class FaceFallbackPersonDetector:
    def __init__(
        self,
        primary,
        model_path: str | Path,
        *,
        score_threshold: float = 0.65,
        max_input_dimension: int = 768,
        max_faces: int = 12,
        inspect_uncovered_faces: bool = False,
        whole_image_fallback: bool = False,
        maximum_person_crops: int = 12,
        horizontal_crop_padding: float = 0.15,
        vertical_crop_padding: float = 0.20,
        geometry=None,
    ) -> None:
        import cv2
        self.primary = primary
        self._cv2 = cv2
        self._lock = threading.Lock()
        self._face = cv2.FaceDetectorYN_create(
            str(model_path), "", (320, 320), score_threshold, 0.3, 100
        )
        self.max_input_dimension = max_input_dimension
        self.max_faces = max_faces
        self.inspect_uncovered_faces = inspect_uncovered_faces
        self.whole_image_fallback = whole_image_fallback
        self.maximum_person_crops = maximum_person_crops
        self.horizontal_crop_padding = horizontal_crop_padding
        self.vertical_crop_padding = vertical_crop_padding
        self.geometry = geometry
        self._total_face_fallbacks = 0

    def _finish(self, image, detected):
        if not detected and self.whole_image_fallback:
            # Existing native/PolicyEngine source semantics. This creates one
            # bounded inspection unit, never claims a detected human.
            detected = [PersonDetection(
                person_id="whole-image-fallback-1", source="wholeImageFallback",
                confidence=0.0, bounding_box=BoundingBox(0, 0, 1, 1),
            )]
        if self.geometry is not None:
            self.geometry.record_people(detected, image.size, self.horizontal_crop_padding,
                                        self.vertical_crop_padding, self.maximum_person_crops)
        return detected

    def detect(self, image: Image.Image) -> list[PersonDetection]:
        detected = self.primary.detect(image)
        if self.geometry is not None:
            self.geometry.record_people(detected, image.size, self.horizontal_crop_padding, self.vertical_crop_padding, self.maximum_person_crops)
        if self.inspect_uncovered_faces and len(detected) > self.maximum_person_crops:
            # Preserve the overflow witness. The bounded first crops may prove
            # a block; an incomplete allow is rejected at the output guard.
            return detected
        if detected and not self.inspect_uncovered_faces:
            return detected

        cv2 = self._cv2
        orig_w, orig_h = image.size
        if orig_w < 90 or orig_h < 90:
            return self._finish(image, detected)
        scale = min(1.0, self.max_input_dimension / max(orig_w, orig_h))
        target_w, target_h = max(1, round(orig_w * scale)), max(1, round(orig_h * scale))
        resized = image.convert("RGB")
        if (target_w, target_h) != image.size:
            resized = resized.resize((target_w, target_h), Image.Resampling.BILINEAR)
        rgb = np.asarray(resized, dtype=np.uint8)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        with self._lock:
            self._face.setInputSize((target_w, target_h))
            _, raw = self._face.detect(bgr)
        if raw is None or len(raw) == 0:
            return self._finish(image, detected)
        if len(raw) > 100:
            raise PersonCoverageLimitError("face-detector-output-capacity")
        if self.geometry is not None:
            self.geometry.record_faces([BoundingBox(float(row[0])/target_w, float(row[1])/target_h, float(row[2])/target_w, float(row[3])/target_h).clamped() for row in raw if row[2] > 0 and row[3] > 0], image.size)
        results: list[PersonDetection] = []
        candidates = sorted(raw, key=lambda row: row[2] * row[3], reverse=True)
        if not self.inspect_uncovered_faces:
            candidates = candidates[:self.max_faces]
        for item in candidates:
            x, y, w, h = (float(v) for v in item[:4])
            score = float(item[-1])
            if w <= 0 or h <= 0:
                continue
            face = BoundingBox(x / target_w, y / target_h, w / target_w, h / target_h).clamped()
            if self.inspect_uncovered_faces and any(
                _crop_contains_face(person, face, image.size,
                                    self.horizontal_crop_padding,
                                    self.vertical_crop_padding)
                for person in detected[:self.maximum_person_crops]
            ):
                continue
            # Same face-to-person expansion as the established fallback.
            box = BoundingBox(
                x=(x - 0.75 * w) / target_w,
                y=(y - 0.5 * h) / target_h,
                width=(2.5 * w) / target_w,
                height=(5.0 * h) / target_h,
            ).clamped()
            if box.width <= 0 or box.height <= 0:
                continue
            results.append(
                PersonDetection(
                    person_id=f"face-person-{len(results) + 1}",
                    source="faceFallback",
                    confidence=score,
                    bounding_box=box,
                )
            )
            if self.inspect_uncovered_faces and (len(detected) + len(results) > self.maximum_person_crops or len(results) > self.max_faces):
                break  # One extra known person is enough to reject an allow.
        self._total_face_fallbacks += len(results)
        return self._finish(image, detected + results)
