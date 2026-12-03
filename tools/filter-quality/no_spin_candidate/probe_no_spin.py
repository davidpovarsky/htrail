#!/usr/bin/env python3
"""One original-model, no-spin animation/delivery probe; no deployment."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

from ort_attempt_audit import ORTAttemptAudit


HERE = Path(__file__).resolve().parents[1]


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def resources():
    relative = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
                    if line.startswith("0::"))
    root = Path("/sys/fs/cgroup") / relative.lstrip("/")
    names = ["cpu.max", "cpu.stat", "memory.max", "memory.peak", "memory.current", "memory.events"]
    return {name: (root / name).read_text().strip() for name in names}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert sha(args.plan) == args.plan_sha256
    plan = json.loads(args.plan.read_text())
    assert plan["candidate_attempts"] == 1 and plan["deadline_seconds"] == 18
    assert plan["maximum_sessions"] == 3 and plan["maximum_forwards"] == 256
    assert plan["harness_sha256"] == sha(__file__)
    for path, expected in plan["files"].items():
        assert sha(path) == expected, path
    assert os.environ.get("OPENBLAS_NUM_THREADS") == os.environ.get("OMP_NUM_THREADS") == "1"
    args.output.mkdir(exist_ok=False)
    before = resources()
    assert before["cpu.max"] == "200000 100000" and before["memory.max"] == "1073741824"
    sys.path.insert(0, str(HERE))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    import numpy as np
    import onnxruntime as ort
    from onnxruntime.capi import onnxruntime_inference_collection as collection
    from local_image_filter.config import load_settings
    from local_image_filter.proxy.filters import ResponseEligibility
    from downstream.cancellation import CancellationController
    from downstream.pureline_http_addon import LocalImageFilterAddon, INVALIDATED_HEADERS
    from downstream.worker_protocol import encode_outcome, decode_outcome
    from mitmproxy import http
    from PIL import Image

    metadata = json.loads(Path(plan["parity_manifest"]).read_text())
    with np.load(plan["original_embeddings"], allow_pickle=False) as saved:
        original_embeddings = saved["original"].copy()
    assert original_embeddings.shape == (46, 512) and original_embeddings.dtype == np.float32
    settings = load_settings(plan["config"])
    original_settings = copy.deepcopy(settings.data)
    assert settings.data["runtime"]["intra_op_threads"] == 1
    assert settings.data["runtime"]["mock_models"] is False
    assert settings.data["cache"]["enabled"] is False
    assert settings.data["proxy"]["request_timeout_seconds"] == 18
    settings.data["runtime"]["intra_op_threads"] = 2
    expected = copy.deepcopy(original_settings)
    expected["runtime"]["intra_op_threads"] = 2
    assert settings.data == expected

    phase, current_frame = "startup", None
    frames, cases, parity = [], [], []
    report = {"schema": 1, "kind": "original-fp32-intra2-no-spin", "passed": False,
              "plan_sha256": args.plan_sha256, "started_at": time.time(),
              "resources_before": before, "new_independent_samples": 0,
              "production_activation": False, "managed_pool_or_network_test": False,
              "comparison_scope": plan["comparison_scope"], "cases": cases}

    def context():
        return {"phase": phase, "frame": current_frame}

    def observe_result(row, feeds, result):
        if phase != "pangea" or row["model"] != "official_mobileclip2_s2_image_encoder.onnx":
            return
        assert type(current_frame) is int and 0 <= current_frame < 38
        assert len(parity) == current_frame and list(feeds) == ["image"]
        tensor_hash = hashlib.sha256(feeds["image"].tobytes()).hexdigest()
        assert tensor_hash == metadata["rows"][current_frame]["tensor_sha256"]
        assert len(result) == 1 and result[0].shape == (1, 512) and result[0].dtype == np.float32
        equal = result[0][0].tobytes() == original_embeddings[current_frame].tobytes()
        delta = float(np.max(np.abs(result[0][0] - original_embeddings[current_frame])))
        parity.append({"frame": current_frame, "tensor_sha256": tensor_hash,
                       "bitwise_equal": bool(equal), "maximum_delta": delta})
        assert equal, "original-embedding-changed"

    audit = ORTAttemptAudit(ort, collection, context=context, observe_result=observe_result)
    events = (args.output / "frames.jsonl").open("x")
    try:
        audit.install()
        from downstream.runtime_factory import build_verified_runtime
        started = time.perf_counter()
        runtime = build_verified_runtime(settings)
        import cv2
        report.update(startup_seconds=time.perf_counter() - started,
                      opencv_threads_unchanged=cv2.getNumThreads(),
                      warmups=len(audit.forwards),
                      count_scope="Actual C.InferenceSession attempts, native initializations and run entries. OpenCV YuNet calls remain unchanged and outside the ORT counters.")
        assert len(audit.outer_attempts) == len(audit.native_attempts) == len(audit.initializations) == 3
        assert len(audit.forwards) == 3 and all(row["completed"] for row in audit.forwards)
        current = runtime.pipeline
        while type(current).__name__ != "AnimationInspectingPipeline":
            current = current.inner
        assert current.maximum_seconds == 18
        inner = current.inner

        class FrameObserver:
            def __getattr__(self, name):
                return getattr(inner, name)

            def filter_bytes(self, content, mime_type, source_url=None):
                nonlocal current_frame
                index = sum(row["phase"] == phase for row in frames)
                current_frame = index
                row = {"phase": phase, "index": index, "complete": False,
                       "frame_sha256": hashlib.sha256(content).hexdigest()}
                frames.append(row)
                if phase == "pangea":
                    assert row["frame_sha256"] == metadata["rows"][index]["image_sha256"]
                began, cpu = time.perf_counter(), time.process_time()
                try:
                    outcome = inner.filter_bytes(content, mime_type, source_url)
                    row.update(complete=True, action=outcome.decision.action.value,
                               model_evidence_complete=outcome.decision.model_evidence_complete)
                    return outcome
                finally:
                    row.update(wall_ms=(time.perf_counter()-began)*1000,
                               cpu_ms=(time.process_time()-cpu)*1000)
                    events.write(json.dumps(row) + "\n")
                    events.flush()

        current.inner = FrameObserver()
        controller = CancellationController("cab85" + "0" * 27)

        class ProbeAddon(LocalImageFilterAddon):
            async def inspect(self, content, mime_type, flow):
                with controller.inspection(controller.generation, len(cases)):
                    began, cpu = time.perf_counter(), time.process_time()
                    try:
                        outcome = runtime.pipeline.filter_bytes(content, mime_type, None)
                    finally:
                        cases[-1].update(inspection_seconds=time.perf_counter()-began,
                                         process_cpu_seconds=time.process_time()-cpu)
                cases[-1].update(action=outcome.decision.action.value,
                                 model_evidence_complete=outcome.decision.model_evidence_complete,
                                 animation=outcome.response.get("pipeline", {}).get("animationInspection", {}),
                                 original_animation_preserved=outcome.replacement_bytes is None)
                encoded = encode_outcome(outcome)
                decoded = decode_outcome(json.loads(json.dumps(encoded, allow_nan=False)))
                assert decoded.content_hash == hashlib.sha256(content).hexdigest()
                assert decoded.decision == outcome.decision and decoded.replacement_bytes == outcome.replacement_bytes
                cases[-1]["worker_protocol_roundtrip"] = True
                return decoded

        addon = ProbeAddon()
        addon.runtime, addon.eligibility = runtime, ResponseEligibility(settings.section("proxy"))
        addon.semaphore = asyncio.Semaphore(1)
        for specification in plan["cases"]:
            phase, current_frame = specification["id"], None
            content = Path(specification["path"]).read_bytes()
            assert hashlib.sha256(content).hexdigest() == specification["sha256"]
            row = {"id": phase, "input_sha256": specification["sha256"], "passed": False}
            cases.append(row)
            response = http.Response.make(200, content, {"content-type": "image/gif",
                "etag": "frozen-fixture", "last-modified": "Tue, 01 Dec 2026 00:00:00 GMT",
                "accept-ranges": "bytes", "content-md5": "frozen-test-marker"})
            flow = SimpleNamespace(response=response, request=SimpleNamespace(pretty_host="fixtures.invalid", headers={}))
            began = time.perf_counter()
            try:
                asyncio.run(addon.response(flow, inspected_content=content))
                row["delivery_seconds"] = time.perf_counter() - began
                row["delivered_sha256"] = hashlib.sha256(response.raw_content).hexdigest()
                row["delivered_bytes"] = len(response.raw_content)
                row["delivered_mime"] = response.headers.get("content-type")
                row["filter_header"] = response.headers.get("x-local-image-filter")
                row["delivery_headers"] = dict(response.headers)
                rows = [frame for frame in frames if frame["phase"] == phase]
                animation = row.get("animation", {})
                assert row["worker_protocol_roundtrip"] and row["model_evidence_complete"]
                assert row["action"] == row["filter_header"] == specification["expected_action"]
                assert row["inspection_seconds"] < 18 and row["delivery_seconds"] < 18
                assert len(rows) == specification["frames"] and all(frame["complete"] for frame in rows)
                assert animation["framesInspected"] == animation["uniqueFramesInspected"] == specification["frames"]
                if phase == "pangea":
                    assert animation["complete"] is True and row["original_animation_preserved"] is True
                    assert response.raw_content == content and row["delivered_mime"] == "image/gif"
                    assert all(frame["action"] == "allow" for frame in rows) and len(parity) == 38
                else:
                    assert animation["complete"] is False and row["original_animation_preserved"] is False
                    assert [frame["action"] for frame in rows] == ["allow", "blur"]
                    assert response.raw_content != content and response.raw_content.startswith(b"\x89PNG\r\n\x1a\n")
                    assert row["delivered_mime"] == "image/png" and response.headers["cache-control"] == "no-store"
                    assert not any(name in response.headers for name in INVALIDATED_HEADERS)
                    with Image.open(io.BytesIO(response.raw_content)) as image:
                        image.load()
                        assert image.format == "PNG" and image.n_frames == 1 and image.size == (128, 128)
                assert sha(specification["path"]) == specification["sha256"]
                row["passed"] = True
            except Exception as error:
                row.update(error_type=type(error).__name__, delivery_seconds=time.perf_counter()-began)
        report["passed"] = len(cases) == 2 and all(row["passed"] for row in cases)
    except Exception as error:
        report["error_type"] = type(error).__name__
    finally:
        events.close()
        audit.restore()
        report.update(outer_session_attempts=audit.outer_attempts, native_session_attempts=audit.native_attempts,
                      native_initializations=audit.initializations, native_forwards=audit.forwards,
                      forward_counts=dict(Counter(row["model"] for row in audit.forwards)),
                      pangea_embedding_parity=parity, frames=frames, resources_after=resources(),
                      finished_at=time.time(), no_automatic_retry=True)
        (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed": report["passed"], "cases": cases,
                      "native_session_attempts": len(audit.native_attempts),
                      "native_forwards": len(audit.forwards), "bitwise_embeddings": len(parity)}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
