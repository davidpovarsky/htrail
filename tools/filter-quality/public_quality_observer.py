"""Test-only observers for an explicitly frozen public corpus; no extra forwards.

This module is not imported by the product. Delegates retain their input objects,
return objects, exceptions, and call count. Only small public-input hashes and
coordinate/score metadata are retained. No model output feeds another decision.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import time


def tensor_record(value):
    import numpy as np
    array = np.asarray(value)
    if array.dtype.hasobject or array.nbytes > 8 * 1024 * 1024:
        raise ValueError("public-observer-unexpected-tensor")
    contiguous = np.ascontiguousarray(array)
    return {"shape": list(array.shape), "dtype": str(array.dtype),
            "bytes": int(array.nbytes),
            "sha256_c_order": hashlib.sha256(memoryview(contiguous).cast("B")).hexdigest()}


def image_record(image):
    # A hash of the actual raster, not another model preprocessing invocation.
    return {"size": list(image.size), "mode": image.mode,
            "pixel_sha256": hashlib.sha256(image.tobytes()).hexdigest()}


def serialize_detection(value):
    return value.to_dict()


class PublicObserver:
    def __init__(self, model_paths, row_limits):
        self.roles = {str(Path(path).resolve()): role for role, path in model_paths.items()}
        self.limits = dict(row_limits)
        self.case_id = None
        self.context = None
        self.sessions = []
        self.session_attempts = 0
        self.forwards = []
        self.events = []
        self.counts = Counter()
        self.case_counts = Counter()
        self.yunet_calls = 0
        self._case_yunet_calls = 0
        self.failures = []
        self.total_event_bytes = 0

    @contextmanager
    def observation(self, stage):
        # Only our inspection code goes inside this guard. Real delegates run
        # outside it, so a genuine model error is not mislabeled as observer error.
        try:
            yield
        except BaseException as error:
            self.failures.append({"case_id": self.case_id, "stage": stage,
                                  "error_type": type(error).__name__})
            raise

    def begin_case(self, case_id):
        if self.case_id is not None:
            raise RuntimeError("public-observer-overlapping-cases")
        self.case_id = case_id
        self.case_counts.clear()
        self._case_yunet_calls = 0
        self.forwards = []
        self.events = []

    def end_case(self):
        result = {"case_id": self.case_id, "forwards": self.forwards,
                  "events": self.events, "ort_forward_counts": dict(self.case_counts),
                  "yunet_forward_count": self._case_yunet_calls,
                  "observation_failures": [f for f in self.failures if f["case_id"] == self.case_id]}
        self.case_id = None
        self.context = None
        self.forwards = []
        self.events = []
        return result

    def event(self, kind, **details):
        if len(self.events) >= 256:
            raise RuntimeError("public-observer-event-capacity")
        record = {"kind": kind, **details}
        size = len(json.dumps(record, allow_nan=False, separators=(",", ":")).encode())
        if size > 1024 * 1024 or self.total_event_bytes + size > 32 * 1024 * 1024:
            raise RuntimeError("public-observer-retained-byte-capacity")
        self.total_event_bytes += size
        self.events.append(record)

    @contextmanager
    def scope(self, **context):
        previous = self.context
        self.context = context
        try:
            yield
        finally:
            self.context = previous

    def run(self, session, original_run, feeds, output_names=None):
        with self.observation("ort-input"):
            role = self.roles[str(Path(session.path).resolve())]
            phase = self.case_id if self.case_id is not None else "warmup"
            limit = self.limits[role] if self.case_id is not None else 1
            count = self.case_counts if self.case_id is not None else self.counts
            key = role if self.case_id is not None else "warmup:" + role
            if count[key] >= limit:
                raise RuntimeError("public-observer-forward-budget")
            # Hash the already-prepared real feed; never call _tensor a second time.
            record = {"case_id": phase, "role": role, "context": self.context,
                      "inputs": {name: tensor_record(value) for name, value in feeds.items()},
                      "output_names": output_names}
            count[key] += 1
            self.counts["total:" + role] += 1
            self.forwards.append(record)
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            result = original_run(session, feeds, output_names)
            record["returned"] = True
            return result
        except BaseException as error:
            record["error_type"] = type(error).__name__
            raise
        finally:
            record["wall_ms"] = (time.perf_counter() - wall) * 1000
            record["cpu_ms"] = (time.process_time() - cpu) * 1000

    @contextmanager
    def observe_sessions(self, session_class):
        original_init, original_run = session_class.__init__, session_class.run
        observer = self

        def initialize(session, model_path, *args, **kwargs):
            with observer.observation("session-budget"):
                path = str(Path(model_path).resolve())
                if path not in observer.roles or observer.session_attempts >= 3:
                    raise RuntimeError("public-observer-session-budget")
                observer.session_attempts += 1
            original_init(session, model_path, *args, **kwargs)
            with observer.observation("session-options"):
                options = session.session.get_session_options()
                observed = {"role": observer.roles[path], "path": path,
                            "providers": list(session.session.get_providers()),
                            "intra_threads": options.intra_op_num_threads,
                            "inter_threads": options.inter_op_num_threads,
                            "execution_mode": str(options.execution_mode),
                            "optimization": str(options.graph_optimization_level)}
                if (observed["providers"] != ["CPUExecutionProvider"] or
                        observed["intra_threads"] != 1 or observed["inter_threads"] != 1 or
                        observed["execution_mode"] != "ExecutionMode.ORT_SEQUENTIAL" or
                        observed["optimization"] != "GraphOptimizationLevel.ORT_ENABLE_ALL"):
                    raise RuntimeError("public-observer-compute-contract")
                observer.sessions.append(observed)

        def run(session, feeds, output_names=None):
            return observer.run(session, original_run, feeds, output_names)

        session_class.__init__, session_class.run = initialize, run
        try:
            yield
        finally:
            session_class.__init__, session_class.run = original_init, original_run


class DetectorObserver:
    def __init__(self, inner, observer, kind, geometry=None):
        self.inner, self.observer, self.kind, self.geometry = inner, observer, kind, geometry

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, image):
        result = self.inner.detect(image)
        with self.observer.observation(self.kind):
            if len(result) > 1000:
                raise RuntimeError("public-observer-detection-capacity")
            details = {"input": image_record(image),
                       "detections": [serialize_detection(value) for value in result]}
            if self.geometry is not None:
                frame = self.geometry._frame.get()
                if frame is not None:
                    details["selected_pixel_rectangles_xyxy"] = dict(frame.crops)
                    details["selected_sources"] = dict(frame.crop_sources)
                    details["known_face_pixels_xyxy"] = list(frame.faces)
                    details["selected_count"] = len(frame.crops)
                    details["omitted_count"] = max(0, len(result) - len(frame.crops))
            self.observer.event(self.kind, **details)
        return result


class YuNetObserver:
    def __init__(self, inner, observer):
        self.inner, self.observer = inner, observer

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, image):
        import numpy as np
        with self.observer.observation("yunet-input"):
            if self.observer._case_yunet_calls >= 1:
                raise RuntimeError("public-observer-yunet-budget")
            self.observer._case_yunet_calls += 1
            self.observer.yunet_calls += 1
            input_record = tensor_record(image)
        result = self.inner.detect(image)
        with self.observer.observation("yunet-output"):
            raw = result[1]
            if raw is not None and (np.asarray(raw).size > 1500 or len(raw) > 100):
                raise RuntimeError("public-observer-yunet-output-capacity")
            self.observer.event("yunet", input_bgr=input_record,
                                raw_rows=None if raw is None else np.asarray(raw).tolist(),
                                coordinates="input-pixel-x-y-width-height; original YuNet output")
        return result


class ClassifierObserver:
    def __init__(self, inner, observer, geometry, prepared):
        self.inner, self.observer = inner, observer
        self.geometry, self.prepared = geometry, prepared

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def classify(self, image, person_id, crop_id):
        with self.observer.observation("classifier-input"):
            frame = self.geometry._frame.get()
            source = frame.crop_sources.get(person_id) if frame else None
            details = {"person_id": person_id, "crop_id": crop_id, "source": source,
                       "input": image_record(image)}
            if frame is not None:
                details["selected_pixel_rect_xyxy"] = frame.crops.get(person_id)
                details["known_faces_in_crop_xyxy"] = list(self.geometry.faces_in_crop(person_id))
        with self.observer.scope(person_id=person_id, crop_id=crop_id,
                                 source=source, prepared=self.prepared):
            result = self.inner.classify(image, person_id, crop_id)
        with self.observer.observation("classifier-output"):
            details["classification"] = result.to_dict()
            if frame is not None:
                details["cumulative_geometry"] = {
                    name: getattr(frame, name) for name in
                    ("whole_image_padded_crops", "padded_crops", "shifted_crops", "early_nude_calls")}
            self.observer.event("prepared-classification" if self.prepared else "source-crop-classification",
                                **details)
        return result


class NudeNetObserver:
    def __init__(self, inner, observer):
        self.inner, self.observer = inner, observer

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, image, *args, **kwargs):
        context = {key: kwargs.get(key) for key in ("source", "id_prefix", "person_id", "crop_id")}
        with self.observer.scope(stage="nudenet", **context):
            result = self.inner.detect(image, *args, **kwargs)
        with self.observer.observation("nudenet-output"):
            if len(result) > 1000:
                raise RuntimeError("public-observer-nudenet-output-capacity")
            self.observer.event("nudenet-detections", context=context,
                                detections=[serialize_detection(value) for value in result])
        return result


def install_pipeline_observers(runtime, observer):
    # Resolve only the actual nested product wrappers; no substitute pipeline.
    leaf = runtime.pipeline
    seen = set()
    while "inner" in vars(leaf):
        if id(leaf) in seen:
            raise RuntimeError("public-observer-wrapper-cycle")
        seen.add(id(leaf))
        leaf = vars(leaf)["inner"]
    if type(leaf).__name__ != "ImageSafetyPipeline":
        raise RuntimeError("public-observer-unexpected-pipeline")
    checked_detector = leaf.person_detector
    fallback = checked_detector.inner
    aspect = leaf.mobileclip
    if (type(checked_detector).__name__ != "CancellationCheckedDetector" or
            type(fallback).__name__ != "FaceFallbackPersonDetector" or
            type(aspect).__name__ != "AspectPreservingClassifier" or
            fallback.geometry is not aspect.geometry or aspect.nudenet is not leaf.nudenet):
        raise RuntimeError("public-observer-unexpected-product-hooks")
    fallback.primary = DetectorObserver(fallback.primary, observer, "primary-yolox")
    fallback._face = YuNetObserver(fallback._face, observer)
    leaf.person_detector = DetectorObserver(checked_detector, observer, "augmented-persons", aspect.geometry)
    nude = NudeNetObserver(leaf.nudenet, observer)
    leaf.nudenet = aspect.nudenet = nude
    aspect.inner = ClassifierObserver(aspect.inner, observer, aspect.geometry, True)
    leaf.mobileclip = ClassifierObserver(aspect, observer, aspect.geometry, False)
    return leaf
