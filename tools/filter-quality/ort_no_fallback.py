"""Evaluation-only ORT fallback guard; no model or session-option changes."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
from pathlib import Path

ORT_VERSION = "1.27.0"
ORT_SOURCE_SHA256 = "81646088212abab325ec003a2f04b0a6820f4ba0ec936194de69b6b13648627a"


@contextmanager
def without_ort_fallback():
    # Check the implementation whose constructor/run fallback branches were
    # qualified with raising native stubs, before constructing any real session.
    import onnxruntime as ort
    from onnxruntime.capi import onnxruntime_inference_collection as collection

    if (ort.__version__ != ORT_VERSION or
            hashlib.sha256(Path(collection.__file__).read_bytes()).hexdigest() != ORT_SOURCE_SHA256):
        raise RuntimeError("unqualified-ort-fallback-implementation")
    original = ort.InferenceSession
    audit = {"ort_version": ORT_VERSION, "ort_python_sha256": ORT_SOURCE_SHA256,
             "enable_fallback_before_construction": False,
             "session_options_modified": False, "attempts": []}

    def construct(*args, **kwargs):
        if kwargs.get("enable_fallback", False) is not False:
            raise RuntimeError("evaluation-forbids-ort-fallback")
        # Every caller argument and the existing SessionOptions object passes
        # through unchanged. Only ORT's internal retry switch is disabled.
        forwarded = dict(kwargs, enable_fallback=False)
        row = {"completed": False, "enable_fallback_before_construction": False}
        audit["attempts"].append(row)
        try:
            session = original(*args, **forwarded)
            if session._enable_fallback is not False:
                raise RuntimeError("ort-fallback-remained-enabled")
            row["completed"] = True
            return session
        except BaseException as error:
            row["error_type"] = type(error).__name__
            raise

    ort.InferenceSession = construct
    try:
        yield audit
    finally:
        ort.InferenceSession = original
