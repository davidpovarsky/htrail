"""Private child. Importing this file never imports a model or Modal."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import time
from types import SimpleNamespace

from common import ROOT, digest_file, encode, json_write

STATUS = {"phase": "source-preflight", "session_attempts": 0, "forward_attempts": 0}

RUNTIME = Path(os.environ.get("PURELINE_BENCHMARK_RUNTIME", str(ROOT / "runtime")))


def create_no_retry_session(factory, path, *, sess_options, providers, **kwargs):
    if kwargs.pop("enable_fallback", False) is not False:
        raise RuntimeError("automatic-ep-recovery-override")
    # Disable constructor recovery before native construction; there is no retry.
    session = factory(path, sess_options=sess_options, providers=providers,
                      enable_fallback=False, **kwargs)
    session.disable_fallback()
    # Exact 1.27 Python source uses this flag for constructor/run recovery.
    if getattr(session, "_enable_fallback", None) is not False:
        raise RuntimeError("automatic-ep-recovery-not-disabled")
    return session


def setup_paths():
    sys.path.insert(0, str(RUNTIME))


def synthetic(mode):
    setup_paths()
    from downstream.worker_service import serve_worker
    from downstream.cancellation import checkpoint
    class Decision:
        def to_dict(self):
            return {"action": "allow", "reasons": ["synthetic"],
                    "evidenceIds": [], "modelEvidenceComplete": True}
    class Pipeline:
        def filter_bytes(self, content, mime_type, source_url=None):
            if mode in {"cooperative", "ignore-cancel"}:
                while True:
                    if mode == "cooperative":
                        checkpoint()
                    time.sleep(0.005)
            if mode == "failure":
                raise RuntimeError("synthetic-private-error-not-returned")
            return SimpleNamespace(content_hash=hashlib.sha256(content).hexdigest(),
                                   response={"synthetic": True}, decision=Decision(), cache_hit=False,
                                   replacement_bytes=None, replacement_mime_type=None)
    output = sys.stdout.buffer
    output.write(encode({"type": "benchmark-startup", "ok": True,
                         "mode": "synthetic", "sessions": 0, "forwards": 0}))
    output.flush()
    if mode == "wrong-handshake":
        output.write(encode({"ready": True, "protocol": 2, "generation": "0"*32, "cancel_ack": True}))
        output.flush()
        return
    serve_worker(SimpleNamespace(pipeline=Pipeline(), selected_providers={"synthetic": []}),
                 sys.stdin.buffer, output)


def real_main():
    protocol_output = sys.stdout.buffer
    sys.stdout = sys.stderr
    if os.environ.get("PURELINE_BENCHMARK_AUTHORIZED") != "1":
        raise RuntimeError("worker-execution-not-authorized")
    from common import load_frozen
    plan, corpus, lock = load_frozen()
    bundle = json.loads((ROOT / "upload-manifest.json").read_text())
    for item in bundle["files"]:
        target = Path(item["remote"])
        if not target.is_file() or digest_file(target) != item["sha256"]:
            raise RuntimeError("container-file-identity")
    if platform.machine() != "x86_64" or sys.version_info[:2] != (3, 12):
        raise RuntimeError("container-python-abi")
    resource.setrlimit(resource.RLIMIT_FSIZE, (16*1024*1024, 16*1024*1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    hardware = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"],
        timeout=5, text=True).strip().splitlines()
    if len(hardware) != 1:
        raise RuntimeError("gpu-count")
    name, driver, memory = [part.strip() for part in hardware[0].split(",")]
    if "T4" not in name or int(driver.split(".")[0]) < 580:
        raise RuntimeError("gpu-driver-contract")
    setup_paths()
    from runtime_contract import prepare_runtime
    prepare_runtime()
    STATUS["phase"] = "dependency-preflight"
    import ctypes
    import numpy as np
    import onnxruntime as ort
    import cv2
    from PIL import __version__ as pillow_version
    import importlib.metadata
    dependencies = json.loads((ROOT / "dependencies.lock.json").read_text())
    installed_versions = {item["name"]: importlib.metadata.version(item["name"])
                          for item in dependencies["packages"]}
    if any(installed_versions[item["name"]] != item["version"] for item in dependencies["packages"]):
        raise RuntimeError("dependency-lock-version")
    cairo_version = subprocess.check_output(
        ["dpkg-query", "-W", "-f", "${Version}", "libcairo2"], timeout=5, text=True).strip()
    if cairo_version != dependencies["system_package"]["version"]:
        raise RuntimeError("cairo-system-package-version")
    if (ort.__version__ != "1.27.0" or np.__version__ != "2.3.5"
            or pillow_version != "12.3.0" or cv2.__version__ != "5.0.0"):
        raise RuntimeError("runtime-package-version")
    if "CUDAExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("cuda-provider-unavailable")
    cudnn = ctypes.CDLL("libcudnn.so.9")
    cudnn.cudnnGetVersion.restype = ctypes.c_size_t
    cudnn_version = int(cudnn.cudnnGetVersion())
    if cudnn_version // 10000 != 9:
        raise RuntimeError("cudnn-major")
    ctypes.CDLL("libcairo.so.2")
    from local_image_filter.config import load_settings
    from local_image_filter.inference.onnx_session import OnnxSession
    from downstream.runtime_factory import build_verified_runtime
    from downstream.worker_service import serve_worker
    from downstream.pipeline_worker import bounded_rejection

    rows = corpus["rows"] + [corpus["pangea"]]
    by_sha = {row["sha256"]: row for row in rows}
    model_paths = {str(Path("/srv/pureline-poc/models") / name): role for name, role in [
        ("person_detector_official_decoded.onnx", "person"),
        ("official_mobileclip2_s2_image_encoder.onnx", "mobileclip"),
        ("nudenet320n.onnx", "nudenet")]}
    state = {"current": None, "calls": Counter(), "row_calls": Counter(),
             "times": {}, "sessions": [], "yunet": 0, "row_yunet": 0}
    profiles = Path("/tmp/pureline-benchmark-profiles")
    profiles.mkdir(exist_ok=False)
    original_session_factory = ort.InferenceSession
    original_run = OnnxSession.run
    reference = np.load(ROOT / "fp32-zero-reference.npy", allow_pickle=False)
    if hashlib.sha256((ROOT / "fp32-zero-reference.npy").read_bytes()).hexdigest() != plan["zero_reference_sha256"]:
        raise RuntimeError("zero-reference-identity")

    def session_factory(path, sess_options=None, providers=None, **kwargs):
        role = model_paths.get(str(Path(path).resolve()))
        if role is None or STATUS["session_attempts"] >= 3:
            raise RuntimeError("session-budget")
        if (sess_options.intra_op_num_threads != 1 or sess_options.inter_op_num_threads != 1
                or sess_options.execution_mode != ort.ExecutionMode.ORT_SEQUENTIAL
                or sess_options.graph_optimization_level != ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                or providers != ["CUDAExecutionProvider", "CPUExecutionProvider"]):
            raise RuntimeError("session-options-contract")
        # Observation only: same graph/outputs/optimization; stop after the existing zero warmup.
        sess_options.enable_profiling = True
        sess_options.profile_file_prefix = str(profiles / role)
        STATUS["session_attempts"] += 1
        session = create_no_retry_session(original_session_factory, path,
                                          sess_options=sess_options, providers=providers, **kwargs)
        if session.get_providers() != ["CUDAExecutionProvider", "CPUExecutionProvider"]:
            raise RuntimeError("effective-provider-contract")
        state["sessions"].append({"role": role, "session": session})
        return session

    def observed_run(session, feeds, output_names=None):
        role = model_paths[str(session.path.resolve())]
        current = state["current"]
        frames = 38 if current and current["id"] == "pangea-original-38" else 1
        maximum = {"person": 1, "mobileclip": 12, "nudenet": 25}[role] * frames if current else 1
        key = role if current else "warmup:" + role
        counts = state["row_calls"] if current else state["calls"]
        if counts[key] >= maximum:
            raise RuntimeError("forward-budget")
        counts[key] += 1
        state["calls"]["total:" + role] += 1
        began = time.perf_counter()
        STATUS["forward_attempts"] += 1
        result = original_run(session, feeds, output_names)
        elapsed = (time.perf_counter() - began) * 1000
        state["times"].setdefault(role, []).append(elapsed)
        if not all(np.isfinite(np.asarray(value)).all() for value in result):
            raise RuntimeError("nonfinite-output")
        if current is None and role == "mobileclip":
            vector = np.asarray(result[0], dtype=np.float64).ravel()
            baseline = np.asarray(reference, dtype=np.float64).ravel()
            if vector.size != 512 or not np.linalg.norm(vector) > 0:
                raise RuntimeError("zero-vector-contract")
            cosine = float(np.dot(vector, baseline) / (np.linalg.norm(vector)*np.linalg.norm(baseline)))
            state["zero_screen"] = {"cosine": cosine,
                "max_abs": float(np.max(np.abs(vector-baseline))),
                "rms": float(np.sqrt(np.mean((vector-baseline)**2))),
                "raw_sha256": hashlib.sha256(np.asarray(result[0]).tobytes(order="C")).hexdigest(),
                "reference_sha256": plan["zero_reference_sha256"], "finite": True}
            if cosine < 0.9999:
                raise RuntimeError("zero-cosine-gate")
        return result

    ort.InferenceSession = session_factory
    OnnxSession.run = observed_run
    settings = load_settings(ROOT / "gpu-config.toml")
    began = time.monotonic()
    STATUS["phase"] = "model-startup"
    runtime = build_verified_runtime(settings)
    if len(state["sessions"]) != 3 or {key: state["calls"][key] for key in
            ["warmup:person", "warmup:mobileclip", "warmup:nudenet"]} != {
            "warmup:person": 1, "warmup:mobileclip": 1, "warmup:nudenet": 1}:
        raise RuntimeError("startup-call-accounting")
    profile_records = []
    total_profile_bytes = 0
    for item in state["sessions"]:
        path = Path(item["session"].end_profiling())
        if path.stat().st_size + total_profile_bytes > 16*1024*1024:
            raise RuntimeError("profile-output-budget")
        raw = path.read_bytes()
        total_profile_bytes += len(raw)
        if total_profile_bytes > 16*1024*1024:
            raise RuntimeError("profile-output-budget")
        events = json.loads(raw)
        counts = Counter((event.get("args", {}).get("provider"), event.get("args", {}).get("op_name"))
                         for event in events if event.get("cat") == "Node" and event.get("args", {}).get("provider"))
        weighted_cuda = sum(count for (provider, op), count in counts.items()
                            if provider == "CUDAExecutionProvider" and any(
                                key in (op or "") for key in ("Conv", "MatMul", "Gemm")))
        if weighted_cuda < 1:
            raise RuntimeError("gpu-main-compute-not-observed")
        profile_records.append({"role": item["role"], "raw_sha256": hashlib.sha256(raw).hexdigest(),
            "raw_bytes": len(raw), "gzip_base64": base64.b64encode(gzip.compress(raw, mtime=0)).decode(),
            "node_counts": [{"provider": provider, "op": op, "count": count}
                            for (provider, op), count in sorted(counts.items())]})
    startup = {"type": "benchmark-startup", "ok": True, "mode": "real-fp32",
               "initialization_ms": (time.monotonic()-began)*1000,
               "sessions": 3, "zero_warmups": 3, "zero_screen": state["zero_screen"],
               "automatic_ep_recovery_enabled": False,
               "fallback_disabled_before_warmups": True,
               "gpu": {"name": name, "driver": driver, "memory_mib": int(memory)},
               "cudnn_version": cudnn_version, "python": sys.version,
               "ort": ort.__version__, "numpy": np.__version__, "pillow": pillow_version,
               "installed_versions": installed_versions, "libcairo2": cairo_version,
               "expected_base_image": dependencies["base_image"]["reference"],
               "profiles": profile_records, "profiling_stopped_before_image_requests": True}
    leaf = runtime.pipeline
    while "inner" in vars(leaf):
        leaf = vars(leaf)["inner"]
    fallback = leaf.person_detector.inner
    face = fallback._face
    class CountedFace:
        def __getattr__(self, name):
            return getattr(face, name)
        def detect(self, *args, **kwargs):
            frames = 38 if state["current"]["id"] == "pangea-original-38" else 1
            if state["row_yunet"] >= frames:
                raise RuntimeError("yunet-budget")
            state["row_yunet"] += 1
            state["yunet"] += 1
            return face.detect(*args, **kwargs)
    fallback._face = CountedFace()
    inner = runtime.pipeline
    class ObservedPipeline:
        def filter_bytes(self, body, mime, source_url=None):
            row = by_sha.get(hashlib.sha256(body).hexdigest())
            if row is None or row["mime"] != mime or state["current"] is not None:
                raise RuntimeError("worker-input-identity")
            state["current"] = row
            state["row_calls"].clear()
            state["row_yunet"] = 0
            state["times"] = {}
            start = time.monotonic()
            try:
                outcome = inner.filter_bytes(body, mime, source_url)
                outcome.response["benchmark_diagnostic"] = {
                    "case_id": row["id"], "calls": dict(state["row_calls"]),
                    "total_calls": dict(state["calls"]), "yunet_calls": state["row_yunet"],
                    "model_call_ms": state["times"],
                    "pipeline_ms": (time.monotonic()-start)*1000}
                return outcome
            finally:
                json_write("/tmp/pureline-benchmark-observer.json", {"case_id": row["id"],
                    "calls": dict(state["row_calls"]), "total_calls": dict(state["calls"]),
                    "yunet_calls": state["row_yunet"], "total_yunet_calls": state["yunet"],
                    "model_call_ms": state["times"], "status": dict(STATUS)})
                state["current"] = None
    runtime.pipeline = ObservedPipeline()
    STATUS["phase"] = "image-phase"
    output = protocol_output
    output.write(encode(startup))
    output.flush()
    serve_worker(runtime, sys.stdin.buffer, output, rejection_classifier=bounded_rejection)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", choices=["success", "cooperative", "ignore-cancel", "failure", "wrong-handshake"])
    parser.add_argument("--execute-worker", action="store_true")
    args = parser.parse_args()
    if args.fake:
        synthetic(args.fake)
    elif args.execute_worker:
        protocol_output = sys.stdout.buffer
        try:
            real_main()
        except BaseException as error:
            protocol_output.write(encode({"type": "benchmark-startup", "ok": False,
                "status": dict(STATUS), "error_type": type(error).__name__}))
            protocol_output.flush()
            raise SystemExit(1)
    else:
        parser.error("No worker mode authorized")
