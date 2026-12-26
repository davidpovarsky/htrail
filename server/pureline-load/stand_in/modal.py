"""Stands in for the `modal` package, so the real relay runs without a GPU or an account.

Four calls at a time, two pictures in each, 0.24 s a call: the speed measured on the T4.
"""
import base64
import hashlib
import os
import time
from types import SimpleNamespace

BACKEND = "modal-t4-v6-opt"
SECONDS = float(os.environ.get("STAND_IN_SECONDS", "0.24"))


def hidden(body):
    return hashlib.sha256(body).digest()[0] < 66  # 26%, as in the live log


def ready():
    return {"backend": BACKEND, "ready": True, "engine": "load-test", "providers": {"all": ["CUDAExecutionProvider"]}}


def inspect_batch(items):
    time.sleep(SECONDS)
    rows = []
    for body, _, _ in items:
        blur = hidden(body)
        rows.append({"ok": True, "backend": BACKEND, "engine": "load-test", "model_ms": 90, "outcome": {
            "content_hash": hashlib.sha256(body).hexdigest(), "response": {}, "cache_hit": False,
            "decision": {"action": "blur" if blur else "allow", "reasons": [], "evidenceIds": [], "modelEvidenceComplete": True},
            "replacement": base64.b64encode(body + b"b").decode() if blur else None,
            "replacement_mime_type": "image/jpeg" if blur else None}})
    return {"backend": BACKEND, "rows": rows}


class Cls:
    @staticmethod
    def from_name(*_):
        engine = SimpleNamespace(ready=SimpleNamespace(remote=ready), inspect_batch=SimpleNamespace(remote=inspect_batch))
        return SimpleNamespace(with_options=lambda **_: lambda: engine)
