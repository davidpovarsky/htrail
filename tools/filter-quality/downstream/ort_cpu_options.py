"""Opt-in CPU scheduling for the private worker's startup only.

The pinned Vendor constructor remains unchanged. A scoped factory adds the
qualified ORT options while that one worker builds its three sessions, then
restores the original factory before request processing begins.
"""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import threading


_startup_owner = threading.Lock()
_ORT_SOURCE_SHA256 = "81646088212abab325ec003a2f04b0a6820f4ba0ec936194de69b6b13648627a"


@contextmanager
def configured_cpu_sessions(settings):
    allow_spinning = settings.section("runtime").get("cpu_thread_spinning", True)
    if type(allow_spinning) is not bool:
        raise ValueError("cpu_thread_spinning must be a boolean")
    if not _startup_owner.acquire(blocking=False):
        raise RuntimeError("overlapping private worker runtime startup")
    original = ort = None
    try:
        if not allow_spinning:
            import onnxruntime as ort
            from onnxruntime.capi import onnxruntime_inference_collection as collection
            if (ort.__version__ != "1.27.0"
                    or hashlib.sha256(Path(collection.__file__).read_bytes()).hexdigest() != _ORT_SOURCE_SHA256):
                raise RuntimeError("unqualified CPU session option contract")
            original = ort.InferenceSession

            def configured(path, sess_options=None, providers=None, provider_options=None, **kwargs):
                if providers != ["CPUExecutionProvider"] or provider_options is not None or kwargs:
                    raise RuntimeError("qualified no-spin worker requires CPU-only sessions")
                if sess_options is None:
                    raise RuntimeError("missing explicit worker session options")
                sess_options.add_session_config_entry("session.intra_op.allow_spinning", "0")
                sess_options.add_session_config_entry("session.inter_op.allow_spinning", "0")
                session = original(path, sess_options=sess_options, providers=providers,
                                   enable_fallback=False, read_config_from_model=False)
                if session._enable_fallback is not False or session.get_providers() != ["CPUExecutionProvider"]:
                    raise RuntimeError("unexpected CPU session fallback or provider")
                return session

            ort.InferenceSession = configured
        yield
    finally:
        if original is not None:
            ort.InferenceSession = original
        _startup_owner.release()
