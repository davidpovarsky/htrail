#!/usr/bin/env python3
"""Observe the unchanged private worker protocol at real native boundaries."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import time


PACKAGE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PACKAGE), str(PACKAGE / "no_spin_candidate")]


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    args = parser.parse_args()
    assert sha(args.plan) == args.plan_sha256
    plan = json.loads(args.plan.read_text())
    output = Path(plan["output"])
    # Refuse all recovery/restart model initialization across this whole stage.
    with (output / "worker-start.json").open("x") as stream:
        json.dump({"pid": os.getpid(), "at": time.time(), "plan_sha256": args.plan_sha256}, stream)
    for path, expected in plan["files"].items():
        assert sha(path) == expected, path
    from runtime_contract import prepare_runtime
    prepare_runtime()
    import numpy as np
    import onnxruntime as ort
    from onnxruntime.capi import onnxruntime_inference_collection as collection
    from local_image_filter.inference.onnx_session import OnnxSession
    from downstream.cancellation import _current
    from downstream import runtime_factory, pipeline_worker
    from ort_attempt_audit import ORTAttemptAudit, _ObservedNative, ORT_SOURCE_SHA256
    assert ort.__version__ == "1.27.0" and sha(collection.__file__) == ORT_SOURCE_SHA256
    metadata = json.loads(Path(plan["parity_manifest"]).read_text())
    with np.load(plan["original_embeddings"], allow_pickle=False) as saved:
        originals = saved["original"].copy()
    assert originals.shape == (46, 512) and originals.dtype == np.float32
    frames, cases, parity, vendor_constructors = [], [], [], []
    current_frames = {}

    def context():
        token = _current.get()
        request = token.identity[1] if token else None
        return {"request_id": request, "frame": current_frames.get(request)}

    def observe_result(row, feeds, result):
        if row["request_id"] != 2 or row["model"] != "official_mobileclip2_s2_image_encoder.onnx":
            return
        index = row["frame"]
        assert type(index) is int and 0 <= index < 38 and len(parity) == index
        assert list(feeds) == ["image"]
        tensor_sha = hashlib.sha256(feeds["image"].tobytes()).hexdigest()
        assert tensor_sha == metadata["rows"][index]["tensor_sha256"]
        assert len(result) == 1 and result[0].shape == (1, 512) and result[0].dtype == np.float32
        equal = result[0][0].tobytes() == originals[index].tobytes()
        parity.append({"frame": index, "tensor_sha256": tensor_sha, "bitwise_equal": equal})
        assert equal, "original-embedding-changed"

    audit = ORTAttemptAudit(ort, collection, context=context, observe_result=observe_result)

    def snapshot():
        value = {"schema": 1, "pid": os.getpid(), "generation": os.environ.get("PURELINE_WORKER_GENERATION"),
                 "vendor_constructors": vendor_constructors, "native_constructors": audit.native_attempts,
                 "native_initializations": audit.initializations, "native_forwards": audit.forwards,
                 "forward_counts": dict(Counter(row["model"] for row in audit.forwards)),
                 "frames": frames, "requests": cases, "pangea_parity": parity, "at": time.time()}
        temporary = output / "worker-audit.tmp"
        temporary.write_text(json.dumps(value, indent=2) + "\n")
        temporary.replace(output / "worker-audit.json")

    def event(value):
        with (output / "native-events.jsonl").open("a") as stream:
            stream.write(json.dumps(value) + "\n")

    class Native(_ObservedNative):
        def run(self, output_names, feeds, run_options):
            token = _current.get()
            assert (run_options is not None) == (token is not None)
            if run_options is not None:
                assert run_options.terminate is False
            info = context()
            index = len(audit.forwards)
            event({"event": "forward-start", "index": index, "model": self.model, **info,
                   "cancellable_options": run_options is not None})
            if info["request_id"] == 1 and self.model == "official_mobileclip2_s2_image_encoder.onnx":
                marker = output / "cancel-boundary.json"
                if not marker.exists():
                    marker.write_text(json.dumps({"pid": os.getpid(), "request_id": 1,
                                                   "model": self.model, "monotonic": time.monotonic()}) + "\n")
            try:
                return super().run(output_names, feeds, run_options)
            except BaseException as error:
                if index < len(audit.forwards):
                    audit.forwards[index].update(native_exception_type=type(error).__name__,
                        run_options_terminated_on_error=(bool(run_options.terminate) if run_options is not None else False))
                raise
            finally:
                event({"event": "forward-terminal", "index": index,
                       "row": audit.forwards[index] if index < len(audit.forwards) else None})

    original_native = collection.C.InferenceSession

    def native_factory(options, source, is_path, read_config):
        assert options.intra_op_num_threads == 2 and options.inter_op_num_threads == 1
        assert options.get_session_config_entry("session.intra_op.allow_spinning") == "0"
        assert options.get_session_config_entry("session.inter_op.allow_spinning") == "0"
        try:
            observed = audit.native_factory(options, source, is_path, read_config)
            return Native(observed.inner, audit, observed.model)
        finally:
            snapshot()

    collection.C.InferenceSession = native_factory
    original_vendor_init = OnnxSession.__init__

    def vendor_init(self, model_path, *args, **kwargs):
        if len(vendor_constructors) >= 3:
            raise RuntimeError("vendor-constructor-budget")
        row = {"model": Path(model_path).name, "completed": False}
        vendor_constructors.append(row)
        try:
            original_vendor_init(self, model_path, *args, **kwargs)
            assert self.session._enable_fallback is False and self.providers == ["CPUExecutionProvider"]
            row.update(completed=True, fallback_disabled=True,
                       options=ORTAttemptAudit.option_snapshot(self.session.get_session_options()))
        finally:
            snapshot()

    OnnxSession.__init__ = vendor_init
    original_build = runtime_factory.build_verified_runtime

    def build(settings):
        assert settings.section("runtime")["cpu_thread_spinning"] is False
        assert settings.section("runtime")["process_workers"] == 1
        runtime = original_build(settings)
        assert len(audit.native_attempts) == len(audit.initializations) == len(audit.forwards) == 3
        current = runtime.pipeline
        while type(current).__name__ != "AnimationInspectingPipeline":
            current = current.inner
        assert current.maximum_seconds == 18
        inner = current.inner

        class Frames:
            def __getattr__(self, name):
                return getattr(inner, name)
            def filter_bytes(self, content, mime_type, source_url=None):
                request = _current.get().identity[1]
                index = sum(row["request_id"] == request for row in frames)
                current_frames[request] = index
                row = {"request_id": request, "index": index, "completed": False,
                       "sha256": hashlib.sha256(content).hexdigest()}
                frames.append(row)
                if request == 2:
                    assert row["sha256"] == metadata["rows"][index]["image_sha256"]
                try:
                    outcome = inner.filter_bytes(content, mime_type, source_url)
                    row.update(completed=True, action=outcome.decision.action.value,
                               model_evidence_complete=outcome.decision.model_evidence_complete)
                    return outcome
                finally:
                    snapshot()

        current.inner = Frames()
        pipeline = runtime.pipeline

        class Requests:
            def __getattr__(self, name):
                return getattr(pipeline, name)
            def filter_bytes(self, content, mime_type, source_url=None):
                request = _current.get().identity[1]
                assert request == len(cases) + 1 and 1 <= request <= 3
                expected = plan["inputs"]["pangea" if request < 3 else "late-blocked"]["sha256"]
                assert hashlib.sha256(content).hexdigest() == expected
                row = {"request_id": request, "input_sha256": expected, "completed": False}
                cases.append(row)
                began = time.perf_counter()
                try:
                    outcome = pipeline.filter_bytes(content, mime_type, source_url)
                    row.update(completed=True, action=outcome.decision.action.value,
                               model_evidence_complete=outcome.decision.model_evidence_complete,
                               animation=outcome.response.get("pipeline", {}).get("animationInspection", {}),
                               replacement_sha256=(hashlib.sha256(outcome.replacement_bytes).hexdigest()
                                   if outcome.replacement_bytes is not None else None))
                    if request == 2:
                        assert len(parity) == 38 and all(item["bitwise_equal"] for item in parity)
                    return outcome
                except BaseException as error:
                    row["error_type"] = type(error).__name__
                    raise
                finally:
                    row["inspection_seconds"] = time.perf_counter() - began
                    snapshot()

        runtime.pipeline = Requests()
        snapshot()
        return runtime

    runtime_factory.build_verified_runtime = build
    try:
        sys.argv = [pipeline_worker.__file__, plan["config"]]
        pipeline_worker.main()
    finally:
        collection.C.InferenceSession = original_native
        OnnxSession.__init__ = original_vendor_init
        runtime_factory.build_verified_runtime = original_build
        snapshot()


if __name__ == "__main__":
    main()
