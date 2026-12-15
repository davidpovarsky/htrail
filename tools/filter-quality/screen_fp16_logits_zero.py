#!/usr/bin/env python3
"""One fixed zero-only numerical screen; not quality or speed qualification."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import time


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def available():
    return next(int(line.split()[1]) * 1024 for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:"))


def cgroup(plan):
    relative = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
                    if line.startswith("0::"))
    path = Path("/sys/fs/cgroup") / relative.lstrip("/")
    if not str(path).endswith("/" + plan["unit"]) or os.getuid() != 1002:
        raise RuntimeError("unexpected-owned-cgroup-or-user")
    result = {"path": str(path), "affinity": sorted(os.sched_getaffinity(0))}
    for name in ("cpu.max", "memory.high", "memory.max", "pids.max", "memory.events",
                 "memory.peak", "memory.current", "cpu.stat"):
        result[name] = (path / name).read_text().strip()
    if result["cpu.max"] != "100000 100000":
        raise RuntimeError("unexpected-cpu-quota")
    for name, expected in (("memory.high", 805306368), ("memory.max", 1073741824), ("pids.max", 64)):
        if result[name] != str(expected):
            raise RuntimeError("unexpected-resource-limit")
    if Path("/proc/self/oom_score_adj").read_text().strip() != "700":
        raise RuntimeError("unexpected-oom-score")
    options = subprocess.check_output(["systemctl", "show", plan["unit"],
        "--property=OOMPolicy,RuntimeMaxUSec"], text=True, timeout=10)
    if "OOMPolicy=stop" not in options or "RuntimeMaxUSec=1min 30s" not in options:
        raise RuntimeError("unexpected-runtime-or-oom-policy")
    result["systemd_bounds"] = options
    result["host_mem_available_bytes"] = available()
    return result


def production():
    values = subprocess.check_output(["systemctl", "show", "pureline-poc.service",
        "--property=MainPID,NRestarts,ActiveState,SubState"], text=True, timeout=10)
    return dict(line.split("=", 1) for line in values.splitlines() if "=" in line)


def verify(plan):
    if (plan["schema"] != 1 or plan["maximum_sessions"] != 1 or plan["maximum_forwards"] != 1
            or plan["maximum_image_calls"] != 0 or plan["warmups"] != 0
            or plan["input_shape"] != [1, 3, 256, 256] or plan["input_dtype"] != "float32"
            or plan["input_kind"] != "all-zero" or plan["minimum_cosine"] != 0.9999
            or plan["minimum_host_mem_available_bytes"] != 2147483648
            or plan["candidate_sha256"] != "51511518ea12ae94edc589d42b9ffad23478b3f79655939858ac46c193a76ab5"
            or plan["reference_raw_sha256"] != "b42fb38cd21305b8ff016d9b29aef9732a89968035220c1ed247235209dfb3d9"
            or plan["input_sha256"] != "599c1bb5ffd4b87229a81958f33f1060821cd01cd7aa7ccafa0d862f4522f3f6"
            or type(plan["prepared_for_review_only"]) is not bool):
        raise RuntimeError("fixed-zero-only-contract-changed")
    for path, expected in plan["pinned_files"].items():
        if sha(path) != expected:
            raise RuntimeError("pinned-source-or-artifact-changed")
    if sha(plan["candidate_path"]) != plan["candidate_sha256"]:
        raise RuntimeError("candidate-graph-changed")
    if sha(plan["reference_path"]) != plan["reference_file_sha256"]:
        raise RuntimeError("saved-fp32-reference-changed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    verify(plan)
    if args.verify_only:
        print(json.dumps({"verified": True, "plan_sha256": sha(args.plan),
                          "model_sessions": 0, "forwards": 0, "image_calls": 0}))
        return 0
    if plan["prepared_for_review_only"]:
        raise RuntimeError("review-only-plan")
    if any(os.environ.get(key) for key in ("PYTHONPATH", "PURELINE_RUNTIME_ROOT", "PURELINE_CLASSIFIER_SOURCE")):
        raise RuntimeError("unexpected-runtime-environment-override")
    before = cgroup(plan)
    if available() < plan["minimum_host_mem_available_bytes"]:
        raise RuntimeError("host-memory-floor")
    poc = production()
    if poc != {"MainPID": "2286638", "NRestarts": "2", "ActiveState": "active", "SubState": "running"}:
        raise RuntimeError("production-identity-changed")
    target = Path(plan["output_root"])
    target.mkdir(exist_ok=False)
    journal = (target / "events.jsonl").open("x")
    def event(value):
        journal.write(json.dumps({"utc": utc(), **value}, allow_nan=False) + "\n")
        journal.flush()
        os.fsync(journal.fileno())
    result = {"schema": 1, "started_utc": utc(), "plan_sha256": sha(args.plan),
              "candidate_sha256": plan["candidate_sha256"], "reference_file_sha256": plan["reference_file_sha256"],
              "model_session_attempts": 0, "model_sessions": 0, "forward_attempts": 0,
              "forward_returns": 0, "warmups": 0, "image_calls": 0, "fifth80_access": False,
              "prompt_or_policy_calls": 0, "numerical_screen_passed": False,
              "product_qualification": False, "resources_before": before, "production_before": poc}
    event({"stage": "begin", "resources": before})
    try:
        from runtime_contract import prepare_runtime
        prepare_runtime()
        import numpy as np
        import onnxruntime as ort
        from local_image_filter.inference.onnx_session import OnnxSession
        if ort.__version__ != "1.27.0":
            raise RuntimeError("runtime-version-changed")
        reference = np.load(plan["reference_path"], allow_pickle=False)
        if reference.dtype != np.float32 or reference.shape != (1, 512) or not np.isfinite(reference).all():
            raise RuntimeError("invalid-saved-reference")
        if hashlib.sha256(memoryview(reference).cast("B")).hexdigest() != plan["reference_raw_sha256"]:
            raise RuntimeError("reference-raw-tensor-changed")
        tensor = np.zeros(plan["input_shape"], dtype=np.float32)
        if hashlib.sha256(memoryview(tensor).cast("B")).hexdigest() != plan["input_sha256"]:
            raise RuntimeError("zero-input-changed")
        result["model_session_attempts"] = 1
        event({"stage": "session-attempt", "count": 1})
        started = time.perf_counter()
        session = OnnxSession(Path(plan["candidate_path"]), ["CPUExecutionProvider"], 1, 1,
                              plan["model_metadata"])
        result["model_sessions"] = 1
        result["session_load_wall_ms"] = (time.perf_counter() - started) * 1000
        options = session.session.get_session_options()
        observed = {"providers": session.session.get_providers(),
            "intra": options.intra_op_num_threads, "inter": options.inter_op_num_threads,
            "execution": str(options.execution_mode), "optimization": str(options.graph_optimization_level),
            "arena": options.enable_cpu_mem_arena, "pattern": options.enable_mem_pattern}
        if observed != {"providers": ["CPUExecutionProvider"], "intra": 1, "inter": 1,
                        "execution": "ExecutionMode.ORT_SEQUENTIAL",
                        "optimization": "GraphOptimizationLevel.ORT_ENABLE_ALL",
                        "arena": True, "pattern": True}:
            raise RuntimeError("session-options-changed")
        result["session_options"] = observed
        if available() < plan["minimum_host_mem_available_bytes"]:
            raise RuntimeError("host-memory-floor-before-only-forward")
        result["forward_attempts"] = 1
        event({"stage": "only-zero-forward-attempt", "count": 1})
        wall, cpu = time.perf_counter(), time.process_time()
        output = session.run({"image": tensor}, ["embedding"])[0]
        result["forward_returns"] = 1
        result["forward_wall_ms"] = (time.perf_counter() - wall) * 1000
        result["forward_cpu_ms"] = (time.process_time() - cpu) * 1000
        if output.dtype != np.float32 or output.shape != (1, 512):
            raise RuntimeError("unexpected-embedding-type-shape")
        with (target / "candidate-zero.embedding.npy").open("xb") as stream:
            np.save(stream, output, allow_pickle=False)
        finite = np.isfinite(output)
        result["output"] = {"shape": list(output.shape), "dtype": str(output.dtype),
            "finite_elements": int(finite.sum()), "nan_elements": int(np.isnan(output).sum()),
            "positive_infinity_elements": int(np.isposinf(output).sum()),
            "negative_infinity_elements": int(np.isneginf(output).sum()),
            "raw_sha256": hashlib.sha256(memoryview(output).cast("B")).hexdigest(),
            "npy_sha256": sha(target / "candidate-zero.embedding.npy")}
        comparison = {"all_finite": bool(finite.all()), "positive_norm": False,
                      "cosine": None, "maximum_absolute_delta": None, "rms_delta": None}
        if finite.all():
            first, second = output.astype(np.float64).ravel(), reference.astype(np.float64).ravel()
            norm = float(np.linalg.norm(first))
            ref_norm = float(np.linalg.norm(second))
            comparison.update(norm_l2_float64=norm, positive_norm=norm > 0,
                maximum_absolute_delta=float(np.max(np.abs(first-second))),
                rms_delta=float(np.sqrt(np.mean((first-second)**2))))
            if norm > 0 and ref_norm > 0:
                comparison["cosine"] = float(first @ second / (norm * ref_norm))
        result["comparison"] = comparison
        result["numerical_screen_passed"] = bool(
            comparison["all_finite"] and comparison["positive_norm"] and
            comparison["cosine"] is not None and comparison["cosine"] >= plan["minimum_cosine"])
        event({"stage": "zero-result", "output": result["output"], "comparison": comparison})
    except BaseException as error:
        result["error_type"] = type(error).__name__
        result["error_detail"] = str(error)[:400]
        event({"stage": "error", "type": type(error).__name__})
    finally:
        result["finished_utc"] = utc()
        result["resources_after"] = cgroup(plan)
        result["production_after"] = production()
        result["production_identity_unchanged"] = result["production_after"] == result["production_before"]
        result["ru_maxrss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        try:
            verify(plan)
            result["pinned_files_unchanged"] = True
        except BaseException as error:
            result["pinned_files_unchanged"] = False
            result["numerical_screen_passed"] = False
            result["verification_error"] = type(error).__name__
        if not result["production_identity_unchanged"]:
            result["numerical_screen_passed"] = False
        with (target / "receipt.json").open("x") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write("\n")
        event({"stage": "end", "passed": result["numerical_screen_passed"],
               "sessions": result["model_sessions"], "forwards": result["forward_attempts"]})
        journal.close()
    print(json.dumps({key: result.get(key) for key in (
        "numerical_screen_passed", "model_session_attempts", "forward_attempts", "forward_returns",
        "forward_wall_ms", "forward_cpu_ms", "output", "comparison", "error_type",
        "production_identity_unchanged")}, allow_nan=False), flush=True)
    return 0 if result["numerical_screen_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
