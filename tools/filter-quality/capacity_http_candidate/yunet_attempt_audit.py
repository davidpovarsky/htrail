"""Observe bounded OpenCV YuNet create/detect API attempts; no model imports."""
import hashlib
from pathlib import Path
import time


class YuNetAttemptAudit:
    def __init__(self, cv2, model_path, *, maximum_detects, context, changed):
        if maximum_detects not in (2, 38):
            raise ValueError("unexpected-yunet-frame-budget")
        self.cv2 = cv2
        self.model_path = str(Path(model_path))
        self.maximum_detects = maximum_detects
        self.context, self.changed = context, changed
        self.original_factory = cv2.FaceDetectorYN_create
        self.constructors, self.detects = [], []
        self.seen_frames = set()
        self.installed = False

    def install(self):
        if self.installed:
            raise RuntimeError("duplicate-yunet-observer")
        self.cv2.FaceDetectorYN_create = self.factory
        self.installed = True

    def restore(self):
        if self.installed:
            self.cv2.FaceDetectorYN_create = self.original_factory
            self.installed = False

    def factory(self, *args, **kwargs):
        if self.constructors:
            raise RuntimeError("yunet-constructor-attempt-budget")
        if kwargs or args != (self.model_path, "", (320, 320), 0.65, 0.3, 100):
            raise RuntimeError("unqualified-yunet-constructor-arguments")
        row = {"model": Path(self.model_path).name, "completed": False}
        self.constructors.append(row)
        self.changed()
        try:
            inner = self.original_factory(*args, **kwargs)
            row["completed"] = True
            return _ObservedYuNet(inner, self)
        except BaseException as error:
            row["error_type"] = type(error).__name__
            raise
        finally:
            self.changed()


class _ObservedYuNet:
    def __init__(self, inner, audit):
        self.inner, self.audit = inner, audit

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, bgr):
        audit = self.audit
        info = audit.context()
        identity = (info["request_id"], info["frame"])
        if (identity[0] != 1 or type(identity[1]) is not int or
                not 0 <= identity[1] < audit.maximum_detects or identity in audit.seen_frames or
                len(audit.detects) >= audit.maximum_detects):
            raise RuntimeError("yunet-detect-attempt-budget-or-association")
        if (str(bgr.dtype) != "uint8" or len(bgr.shape) != 3 or bgr.shape[2] != 3 or
                not 0 < bgr.shape[0] <= 768 or not 0 < bgr.shape[1] <= 768):
            raise RuntimeError("unexpected-yunet-input")
        audit.seen_frames.add(identity)
        row = {**info, "completed": False, "input_shape": list(bgr.shape), "input_dtype": str(bgr.dtype),
               "input_sha256": hashlib.sha256(bgr.tobytes()).hexdigest(), "started_monotonic": time.monotonic()}
        audit.detects.append(row)
        audit.changed()
        began = time.perf_counter()
        try:
            result = self.inner.detect(bgr)
            row["completed"] = True
            return result
        except BaseException as error:
            row["error_type"] = type(error).__name__
            raise
        finally:
            row.update(wall_ms=(time.perf_counter() - began) * 1000, finished_monotonic=time.monotonic())
            audit.changed()
