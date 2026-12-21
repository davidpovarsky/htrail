#!/usr/bin/env python3
"""Opt-in diagnostic child: one real MobileCLIP session, no filter verdicts.

The production cancellation adapter, service, framing and control pipe are
unchanged. Only this diagnostic pipeline consumes a fixed public input.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
protocol_out = sys.stdout.buffer
sys.stdout = sys.stderr


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    assert os.environ.get("PURELINE_ACTUAL_MODEL_QUALIFICATION") == "cancellation-ack-v1"
    plan = json.loads(Path(sys.argv[1]).read_text())
    root = Path(sys.argv[2]).resolve()
    events = root / "events.jsonl"
    assert not events.exists(), "one model load only; recovery must not reload the diagnostic"
    root.mkdir(parents=True, exist_ok=True)
    written = 0
    def event(kind, **values):
        nonlocal written
        written += 1
        assert written <= 32, "diagnostic event cap"
        data = (json.dumps({"kind": kind, "monotonic_ns": time.monotonic_ns(),
            "pid": os.getpid(), **values}, allow_nan=False, separators=(",", ":")) + "\n").encode()
        assert len(data) < 2048
        with events.open("ab") as stream:
            stream.write(data)
    event("worker-spawn", generation=os.environ["PURELINE_WORKER_GENERATION"])
    assert sha(plan["config"]["path"]) == plan["config"]["sha256"]
    assert sha(plan["fixture"]["path"]) == plan["fixture"]["sha256"]

    from runtime_contract import prepare_runtime
    prepare_runtime()
    import numpy as np
    from PIL import Image, ImageOps
    from local_image_filter.config import load_settings
    from local_image_filter.inference.model_metadata import RuntimeManifest
    from local_image_filter.inference.onnx_session import OnnxSession
    from local_image_filter.inference.mobileclip import MobileCLIPClassifier
    from downstream.cancellation import CancellableORTSession, CancellationCheckedPipeline
    from downstream.worker_service import serve_worker

    settings = load_settings(plan["config"]["path"])
    config = settings.section("runtime")
    assert config["provider_priority"] == ["CPUExecutionProvider"]
    assert config["intra_op_threads"] == 1 and config["inter_op_threads"] == 1
    assert settings.section("proxy")["request_timeout_seconds"] == 18
    manifest = RuntimeManifest.load(settings.path("models.manifest.path"))
    metadata = manifest.model("mobileCLIP2")
    assert metadata["source"] == "apple/MobileCLIP2-S2"
    assert settings.path("models.mobileclip.path") == (manifest.root / metadata["runtimeFile"]).resolve()
    assert {str(Path(asset["path"]).resolve()) for asset in plan["model_assets"]} == {
        str(settings.path("models.mobileclip.path")), str(settings.path("models.manifest.path")),
        str(settings.path("models.mobileclip.prompt_embeddings_path")),
    }, "the actual model, manifest and original prompt bank must be pinned"
    model_hashes = {}
    for asset in plan["model_assets"]:
        actual = sha(asset["path"])
        assert actual == asset["sha256"]
        model_hashes[asset["path"]] = actual
    event("model-load-attempt", model_assets=model_hashes)
    session = OnnxSession(settings.path("models.mobileclip.path"), ["CPUExecutionProvider"], 1, 1, metadata)
    calls = 0
    options = []
    phase = "warmup"

    class RawProbe:
        def __init__(self, inner):
            self.inner = inner
        def __getattr__(self, name):
            return getattr(self.inner, name)
        def run(self, names, feeds, *args, **kwargs):
            nonlocal calls
            calls += 1
            assert calls <= 4, "four real forwards maximum, including warmup"
            run_options = kwargs.get("run_options")
            if phase != "warmup":
                assert run_options is not None and not run_options.terminate
                assert all(run_options is not prior for prior in options)
                options.append(run_options)
            tensors = {key: hashlib.sha256(np.ascontiguousarray(value).tobytes()).hexdigest()
                       for key, value in feeds.items()}
            event("run-start", call=calls, phase=phase, input_sha256=tensors)
            try:
                result = self.inner.run(names, feeds, *args, **kwargs)
            except Exception as error:
                event("run-error", call=calls, phase=phase, category=type(error).__name__,
                      terminate=bool(run_options is not None and run_options.terminate))
                raise
            assert all(np.isfinite(np.asarray(value)).all() for value in result)
            event("run-return", call=calls, phase=phase,
                  terminate=bool(run_options is not None and run_options.terminate),
                  output_sha256=[hashlib.sha256(np.ascontiguousarray(value).tobytes()).hexdigest() for value in result])
            return result

    session.session = CancellableORTSession(RawProbe(session.session), session._ort.RunOptions)
    classifier = MobileCLIPClassifier(session, settings.section("models")["mobileclip"],
                                     settings.path("models.mobileclip.prompt_embeddings_path"))
    session.warm_up({session.inputs[0].name: (1, 3, classifier.input_size, classifier.input_size)})
    with Image.open(plan["fixture"]["path"]) as image:
        assert getattr(image, "n_frames", 1) == 1
        assert 0 < image.width * image.height <= 16_000_000
        image = ImageOps.exif_transpose(image).convert("RGB")
        tensor = classifier._tensor(image)
    input_hash = hashlib.sha256(np.ascontiguousarray(tensor).tobytes()).hexdigest()
    event("prepared", input_sha256=input_hash, ort_version=session._ort.__version__,
          providers=session.providers, runtime_manifest=manifest.fingerprint)
    sequence = iter(["baseline", "cancel", "after"])

    class Pipeline:
        def filter_bytes(self, content, mime, source_url):
            nonlocal phase
            phase = content.decode("ascii")
            assert phase == next(sequence) and mime == "application/x-pureline-diagnostic"
            output = session.run({classifier.input_name: tensor}, [classifier.output_name])[0]
            array = np.asarray(output, dtype=np.float32).reshape(-1)
            assert array.size == 512 and np.isfinite(array).all()
            response = {"phase": phase, "embedding": array.tolist(), "calls": calls,
                        "options": len(options), "input_sha256": input_hash}
            # Explicitly incomplete diagnostic result: never a filtering verdict
            # and never eligible for the production parent verdict cache.
            return SimpleNamespace(content_hash=plan["fixture"]["sha256"], response=response,
                decision=SimpleNamespace(to_dict=lambda: {"action": "replace", "reasons": ["diagnostic-only-no-policy"],
                    "modelEvidenceComplete": False}), cache_hit=False, replacement_bytes=None, replacement_mime_type=None)

    runtime = SimpleNamespace(pipeline=CancellationCheckedPipeline(Pipeline()),
                              selected_providers={"mobileCLIP2": session.providers})
    serve_worker(runtime, sys.stdin.buffer, protocol_out)


if __name__ == "__main__":
    main()
