#!/usr/bin/env python3
"""No-model proof that ambiguous wrapped pipeline errors remain worker-fatal."""
from datetime import datetime, timezone
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import patch

from runtime_contract import prepare_runtime
prepare_runtime()
from PIL import Image
from downstream.animation_pipeline import AnimationInspectingPipeline, AnimationInspectionError
from downstream.pipeline_worker import bounded_rejection
from downstream.worker_service import serve_worker
from downstream.worker_protocol import encode_message, read_message

PACKAGE = Path(__file__).resolve().parent
buffer = io.BytesIO()
Image.new("RGB", (4, 4), (10, 20, 30)).save(buffer, format="PNG")
CONTENT = buffer.getvalue()


class Inner:
    def __init__(self, error):
        self.error = error
        self.calls = 0
    def filter_bytes(self, content, mime_type, source_url=None):
        self.calls += 1
        if self.calls == 1:
            raise self.error
        return SimpleNamespace(content_hash=hashlib.sha256(content).hexdigest(), response={},
            decision=SimpleNamespace(to_dict=lambda: {"action": "replace", "reasons": ["synthetic-only"],
                "modelEvidenceComplete": False}), cache_hit=False, replacement_bytes=None, replacement_mime_type=None)


def exchange(error):
    # Same production service and framing, with a real control pipe/thread.
    # The inner pipeline only raises a deterministic error; no model is loaded.
    inner = Inner(error)
    runtime = SimpleNamespace(pipeline=AnimationInspectingPipeline(inner), selected_providers={"fixture": ["none"]})
    generation = "a" * 32
    requests = io.BytesIO(b"".join(encode_message({"type": "inspect", "generation": generation, "id": i,
        "body": base64.b64encode(CONTENT).decode(), "mime": "image/png"}) for i in [1, 2]))
    output = io.BytesIO()
    read_fd, write_fd = os.pipe()
    before = set(threading.enumerate())
    try:
        with patch.dict(os.environ, {"PURELINE_WORKER_GENERATION": generation, "PURELINE_CANCEL_FD": str(read_fd)}):
            serve_worker(runtime, requests, output, rejection_classifier=bounded_rejection)
    finally:
        os.close(write_fd)
        created = [thread for thread in threading.enumerate() if thread not in before
                   and thread.name == "pureline-worker-cancel-control"]
        for thread in created:
            thread.join(timeout=1)
            assert not thread.is_alive(), "private control reader leaked"
    output.seek(0)
    messages = []
    while (message := read_message(output)) is not None:
        messages.append(message)
    assert messages[0]["ready"] is True and messages[0]["generation"] == generation
    return messages[1:], inner.calls


def main():
    rows = []
    for category in [ValueError, IndexError, OSError]:
        try:
            AnimationInspectingPipeline(Inner(category("synthetic-inner-failure"))).filter_bytes(CONTENT, "image/png")
            raise AssertionError("inner failure disappeared")
        except AnimationInspectionError as error:
            assert error.args == ("animation-decode-failed",) and type(error.__cause__) is category
            assert bounded_rejection(error) is None
        messages, calls = exchange(category("synthetic-inner-failure"))
        assert len(messages) == 1 and messages[0]["type"] == "failure" and messages[0]["ok"] is False
        assert messages[0]["error"] == "pipeline-failure" and calls == 1
        rows.append({"id": category.__name__ + "-from-inner-filter-remains-fatal", "terminal": "failure",
                     "next_request_executed": False})
    for code in ["animation-byte-limit", "animation-frame-limit", "animation-decoded-pixel-limit"]:
        messages, calls = exchange(AnimationInspectionError(code))
        assert len(messages) == 2 and messages[0]["type"] == "rejected" and messages[0]["ok"] is False
        assert messages[0]["category"] == "animation-bounds"
        assert messages[1]["type"] == "result" and messages[1]["id"] == 2 and calls == 2
        rows.append({"id": code + "-remains-reusable", "terminal": "rejected", "next_request_executed": True})
    report = {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(), "passed": True,
        "actual_models": False, "actual_processes": False, "actual_worker_service_and_control_pipe": True,
        "cases": len(rows), "rows": rows, "source_sha256": {name: hashlib.sha256((PACKAGE/name).read_bytes()).hexdigest()
            for name in ["downstream/pipeline_worker.py", "downstream/animation_pipeline.py", "downstream/worker_service.py",
                         "downstream/cancellation.py", "check_cancellation_rejections.py"]}}
    output = Path(os.environ.get("PURELINE_EVIDENCE_DIR", PACKAGE / "evidence"))
    output.mkdir(parents=True, exist_ok=True)
    target = output / "cancellation-rejection-controls.json"
    assert not target.exists(), "preserve previous evidence"
    target.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
