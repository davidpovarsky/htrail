#!/usr/bin/env python3
"""Fixed, test-only A/B/A qualification; never builds or changes a product runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PHASES = ("fp32_before", "mixed_fp16", "fp32_after")
CLASSES = ("woman", "man", "uncertain", "notPerson")
IDS = tuple("challenge-" + x for x in ("02", "06", "13", "14", "15", "16", "30", "34", "35", "39"))


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for part in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def json_write(path, value):
    with Path(path).open("x") as target:
        json.dump(value, target, indent=2, allow_nan=False)
        target.write("\n")


def tensor_sha(value):
    # Array shape/dtype are recorded separately and required to match exactly.
    return hashlib.sha256(value.tobytes(order="C")).hexdigest()


def verify_files(plan):
    require(tuple(plan["ids"]) == IDS, "fixed-qualification-membership-changed")
    require(tuple(plan["phases"]) == PHASES, "fixed-phase-order-changed")
    require(plan["rounds"] == 2 and plan["warmups_per_phase"] == 1, "fixed-call-budget-changed")
    require(Path(plan["source_worktree"]).resolve() / "tools/filter-quality" == HERE,
            "wrong-source-worktree")
    observed = []
    for item in plan["file_proofs"]:
        path = Path(item["path"])
        require(path.is_file() and path.stat().st_size == item["bytes"], "file-length-mismatch:" + str(path))
        actual = sha(path)
        require(actual == item["sha256"], "file-hash-mismatch:" + str(path))
        observed.append({"path": str(path), "sha256": actual, "bytes": path.stat().st_size})
    require(sha(__file__) == plan["harness_sha256"], "harness-source-changed")
    require([item["id"] for item in plan["images"]] == list(IDS), "image-order-mismatch")
    frozen = {item["id"]: item for item in json.loads(Path(plan["image_manifest"]).read_text())["rows"]}
    for item in plan["images"]:
        require(all(item[key] == frozen[item["id"]][key] for key in ("id", "path", "sha256", "bytes", "width", "height")),
                "qualification-row-differs-from-frozen-source-manifest")
        path = Path(plan["image_root"]) / item["path"]
        require(path.resolve().is_relative_to(Path(plan["image_root"]).resolve()), "image-path-outside-frozen-root")
        require(path.stat().st_size == item["bytes"] and sha(path) == item["sha256"], "image-source-changed:" + item["id"])
    return observed


def memory_events(cgroup):
    path = Path(cgroup["cgroup_path"]) / "memory.events"
    return {key: int(value) for key, value in (line.split() for line in path.read_text().splitlines())}


def check_context(plan):
    from run_v5_continuation import attest_cgroup
    require(os.getuid() == plan["cgroup"]["uid"] == 1002, "wrong-execution-uid")
    require(os.getgid() == 1002, "wrong-execution-gid")
    require(not os.environ.get("PURELINE_RUNTIME_ROOT") and not os.environ.get("PURELINE_CLASSIFIER_SOURCE"),
            "runtime-path-environment-override-not-permitted")
    return attest_cgroup(plan)


class ReplaySession:
    """Runs the pinned scoring method on one saved output, with zero ORT forwards."""
    def __init__(self, metadata):
        self.inputs = [SimpleNamespace(**x) for x in metadata["inputs"]]
        self.outputs = [SimpleNamespace(**x) for x in metadata["outputs"]]
        self.output = None
        self.input_sha = None
        self.calls = 0

    def run(self, feeds, output_names=None):
        require(list(feeds) == [self.inputs[0].name], "replay-input-name-mismatch")
        require(output_names == [self.outputs[0].name], "replay-output-name-mismatch")
        require(self.output is not None and tensor_sha(feeds[self.inputs[0].name]) == self.input_sha,
                "scoring-replay-does-not-use-exact-measured-input")
        self.calls += 1
        return [self.output.copy()]


def run_phase(plan, phase, output_dir):
    import resource
    observed = check_context(plan)
    events_before = memory_events(observed)
    verified = verify_files(plan)
    from runtime_contract import prepare_runtime
    prepare_runtime()
    import numpy as np
    import onnxruntime as ort
    import PIL
    from local_image_filter.config import load_settings
    from local_image_filter.image.decode import decode_image
    from local_image_filter.inference.mobileclip import MobileCLIPClassifier
    from local_image_filter.inference.onnx_session import OnnxSession

    settings = load_settings(plan["settings_path"])
    fingerprint = hashlib.sha256(json.dumps(settings.data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(fingerprint == plan["settings_fingerprint"], "effective-settings-changed")
    require(settings.section("runtime")["provider_priority"] == ["CPUExecutionProvider"], "provider-changed")
    require(settings.section("runtime")["intra_op_threads"] == settings.section("runtime")["inter_op_threads"] == 1,
            "thread-count-changed")
    metadata = next(x for x in json.loads(Path(plan["runtime_manifest"]).read_text())["models"] if x["role"] == "mobileCLIP2")
    replay = ReplaySession(metadata)
    config = settings.section("models")["mobileclip"]
    scorers = {name: MobileCLIPClassifier(replay, config, Path(value["path"])) for name, value in plan["banks"].items()}
    require(all(tuple(scorer.class_names) == CLASSES for scorer in scorers.values()), "class-order-changed")
    require(all(scorer.temperature == 100.0 for scorer in scorers.values()), "temperature-changed")
    record = {"schema": 1, "phase": phase, "started_utc": utc(), "plan_sha256": plan["observed_plan_sha256"],
              "harness_sha256": sha(__file__), "verified_files": verified, "effective_settings_sha256": fingerprint,
              "observed_cgroup": observed, "memory_events_before": events_before, "rows": [], "inputs": [],
              "warmup_attempted": 0, "warmup_completed": 0, "measured_attempted": 0, "measured_completed": 0,
              "scoring_replay_calls": 0, "model_sessions": 0, "complete": False,
              "numpy_version": np.__version__, "onnxruntime_version": ort.__version__, "pillow_version": PIL.__version__,
              "accuracy_claim": False, "fresh34_run": False, "production_activation": False}
    embeddings = []
    images = []
    started_wall, started_cpu = time.perf_counter(), time.process_time()
    try:
        processing = settings.section("processing")
        for item in plan["images"]:
            content = (Path(plan["image_root"]) / item["path"]).read_bytes()
            decoded = decode_image(content, int(processing["maximum_dimension"]),
                                   int(processing["maximum_total_pixels"]), str(processing["animated_image_mode"]))
            tensor = scorers["original"]._tensor(decoded.image)
            require(tensor.shape == (1, 3, 256, 256) and tensor.dtype == np.float32 and np.isfinite(tensor).all(),
                    "invalid-prepared-input")
            proof = {"id": item["id"], "source_sha256": item["sha256"], "source_bytes": item["bytes"],
                     "decoded_size": [decoded.processing_width, decoded.processing_height],
                     "source_format": decoded.source_format, "animated": decoded.animated,
                     "tensor_dtype": str(tensor.dtype), "tensor_shape": list(tensor.shape),
                     "tensor_sha256": tensor_sha(tensor)}
            record["inputs"].append(proof)
            images.append((item["id"], decoded.image, tensor, proof))
        model_key = "candidate" if phase == "mixed_fp16" else "original"
        model = plan["models"][model_key]
        init_wall, init_cpu = time.perf_counter(), time.process_time()
        record["model_session_attempted"] = 1
        session = OnnxSession(Path(model["path"]), ["CPUExecutionProvider"], 1, 1, metadata)
        record["model_sessions"] = 1
        options = session.session.get_session_options()
        require(session.session.get_providers() == ["CPUExecutionProvider"], "unexpected-active-provider")
        require(options.intra_op_num_threads == options.inter_op_num_threads == 1, "unexpected-session-threads")
        require(options.graph_optimization_level == ort.GraphOptimizationLevel.ORT_ENABLE_ALL, "wrong-optimization")
        require(options.execution_mode == ort.ExecutionMode.ORT_SEQUENTIAL, "wrong-execution-mode")
        record.update(model=model, session=session.describe(),
                      session_initialization_wall_ms=(time.perf_counter() - init_wall) * 1000,
                      session_initialization_cpu_ms=(time.process_time() - init_cpu) * 1000,
                      session_options={"intra_op_threads": 1, "inter_op_threads": 1,
                                       "optimization": "ORT_ENABLE_ALL", "execution": "ORT_SEQUENTIAL"})
        def forward(tensor):
            wall, cpu = time.perf_counter_ns(), time.process_time_ns()
            outputs = session.run({config["input_name"]: tensor}, [config["output_name"]])
            cpu_ns, wall_ns = time.process_time_ns() - cpu, time.perf_counter_ns() - wall
            require(len(outputs) == 1, "unexpected-output-count")
            output = np.asarray(outputs[0])
            require(output.shape == (1, 512) and output.dtype == np.float32, "wrong-output-shape-or-dtype")
            require(np.isfinite(output).all() and float(np.linalg.norm(output.astype(np.float64))) > 0,
                    "nonfinite-or-zero-output")
            return output, wall_ns / 1e6, cpu_ns / 1e6
        record["warmup_attempted"] += 1
        warmup, warm_wall, warm_cpu = forward(np.zeros((1, 3, 256, 256), dtype=np.float32))
        record["warmup_completed"] += 1
        record["warmup"] = {"wall_ms": warm_wall, "cpu_ms": warm_cpu, "output_sha256": tensor_sha(warmup)}
        with (output_dir / (phase + ".calls.jsonl")).open("x") as journal:
            for round_index in (1, 2):
                for image_id, image, tensor, proof in images:
                    record["measured_attempted"] += 1
                    output, wall_ms, cpu_ms = forward(tensor)
                    record["measured_completed"] += 1
                    embeddings.append(output[0].copy())
                    row = {"id": image_id, "round": round_index, "wall_ms": wall_ms, "cpu_ms": cpu_ms,
                           "input_sha256": proof["tensor_sha256"], "embedding_sha256": tensor_sha(output), "banks": {}}
                    record["rows"].append(row)
                    replay.output, replay.input_sha = output, proof["tensor_sha256"]
                    for name, scorer in scorers.items():
                        result = scorer.classify(image, image_id, image_id + "-full-input")
                        row["banks"][name] = {"winner": result.predicted_class, "scores": result.scores,
                                               "embedding_norm": result.embedding_norm, "confidence": result.confidence}
                    journal.write(json.dumps(row, allow_nan=False) + "\n")
                    journal.flush()
                    os.fsync(journal.fileno())
        require(replay.calls == 40, "scoring-call-budget-mismatch")
        verify_files(plan)
        record["complete"] = True
    except Exception as error:
        record["error_type"] = type(error).__name__
        record["error"] = str(error)
    finally:
        record["scoring_replay_calls"] = replay.calls
        values = np.stack(embeddings) if embeddings else np.empty((0, 512), dtype=np.float32)
        npz_path = output_dir / (phase + ".embeddings.npz")
        require(not npz_path.exists(), "refuse-overwriting-embeddings")
        np.savez(npz_path, embeddings=values, ids=np.asarray([r["id"] for r in record["rows"]]),
                 rounds=np.asarray([r["round"] for r in record["rows"]], dtype=np.int64))
        record.update(finished_utc=utc(), phase_wall_seconds=time.perf_counter() - started_wall,
                      phase_cpu_seconds=time.process_time() - started_cpu,
                      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      embeddings_file=str(npz_path), embeddings_sha256=sha(npz_path),
                      memory_events_after=memory_events(observed))
        json_write(output_dir / (phase + ".json"), record)
    return 0 if record["complete"] else 1


def compare_vectors(reference, candidate, reference_row, candidate_row):
    import numpy as np
    a, b = np.asarray(reference, dtype=np.float64), np.asarray(candidate, dtype=np.float64)
    require(a.shape == b.shape == (512,) and np.isfinite(a).all() and np.isfinite(b).all(), "invalid-vector-comparison")
    denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
    require(denominator > 0, "zero-vector-comparison")
    require(reference_row["id"] == candidate_row["id"] and
            reference_row["input_sha256"] == candidate_row["input_sha256"], "comparison-input-identity-mismatch")
    differences = {}
    for bank in ("original", "experimental"):
        left, right = reference_row["banks"][bank], candidate_row["banks"][bank]
        for values in (left, right):
            require(set(values["scores"]) == set(CLASSES), "incomplete-score-vector")
            require(all(math.isfinite(x) and 0 <= x <= 1 for x in values["scores"].values()), "invalid-probability")
            require(abs(sum(values["scores"].values()) - 1.0) <= 1e-5, "unnormalized-probabilities")
            require(values["winner"] == max(CLASSES, key=lambda x: values["scores"][x]), "invalid-winner")
        differences[bank] = {"class_abs_differences": {key: abs(left["scores"][key] - right["scores"][key]) for key in CLASSES},
                             "same_winner": left["winner"] == right["winner"]}
    return {"cosine": float(np.dot(a, b) / denominator),
            "raw_embedding_max_abs": float(np.max(np.abs(a - b))),
            "raw_embedding_bitwise_equal": bool(np.array_equal(reference, candidate)), "banks": differences}


def meets_comparison(value, cosine_min, probability_max_abs):
    return value["cosine"] >= cosine_min and all(
        bank["same_winner"] and max(bank["class_abs_differences"].values()) <= probability_max_abs
        for bank in value["banks"].values())


def timing_gate(medians, stability_ratio_max=1.15, minimum_speedup=1.5):
    require(all(math.isfinite(x) and x > 0 for x in medians.values()), "invalid-timing-median")
    before, candidate, after = (medians[key] for key in PHASES)
    ratio = max(before, after) / min(before, after)
    speedup = min(before, after) / candidate
    return {"baseline_median_ratio": ratio, "baseline_timing_stable": ratio <= stability_ratio_max,
            "conservative_speedup": speedup, "candidate_speed_gate": speedup >= minimum_speedup,
            "timing_qualified": ratio <= stability_ratio_max and speedup >= minimum_speedup}


def assess(plan, output_dir):
    import numpy as np
    phases, arrays = {}, {}
    order = [(round_index, image_id) for round_index in (1, 2) for image_id in IDS]
    for phase in PHASES:
        value = json.loads((output_dir / (phase + ".json")).read_text())
        require(value["complete"] is True and value["plan_sha256"] == plan["observed_plan_sha256"], "incomplete-or-wrong-phase")
        require([(row["round"], row["id"]) for row in value["rows"]] == order, "phase-row-order-changed")
        require(value["measured_attempted"] == value["measured_completed"] == 20 and
                value["warmup_attempted"] == value["warmup_completed"] == value["model_sessions"] == 1 and
                value["scoring_replay_calls"] == 40, "phase-call-count-mismatch")
        array_path = output_dir / (phase + ".embeddings.npz")
        require(sha(array_path) == value["embeddings_sha256"], "saved-embedding-hash-changed")
        with np.load(array_path, allow_pickle=False) as bundle:
            require(list(bundle["ids"]) == [x[1] for x in order] and list(bundle["rounds"]) == [x[0] for x in order],
                    "saved-embedding-identity-mismatch")
            arrays[phase] = bundle["embeddings"].copy()
        require(arrays[phase].shape == (20, 512) and arrays[phase].dtype == np.float32, "saved-embedding-shape-mismatch")
        for index, row in enumerate(value["rows"]):
            require(tensor_sha(arrays[phase][index:index+1]) == row["embedding_sha256"], "row-embedding-mismatch")
        phases[phase] = value
    require(all(phases[x]["inputs"] == phases[PHASES[0]]["inputs"] for x in PHASES), "phase-inputs-changed")
    candidate_checks, baseline_checks = [], []
    for index, (round_index, image_id) in enumerate(order):
        for reference_phase in ("fp32_before", "fp32_after"):
            value = compare_vectors(arrays[reference_phase][index], arrays["mixed_fp16"][index],
                                    phases[reference_phase]["rows"][index], phases["mixed_fp16"]["rows"][index])
            value.update(id=image_id, round=round_index, reference_phase=reference_phase)
            value["passed"] = meets_comparison(value, plan["gates"]["candidate_cosine_min"], plan["gates"]["candidate_probability_abs_max"])
            candidate_checks.append(value)
    for index, image_id in enumerate(IDS):
        for phase, other_index in (("fp32_before", index + 10), ("fp32_after", index), ("fp32_after", index + 10)):
            value = compare_vectors(arrays["fp32_before"][index], arrays[phase][other_index],
                                    phases["fp32_before"]["rows"][index], phases[phase]["rows"][other_index])
            value.update(id=image_id, comparison_phase=phase, comparison_round=1 + other_index // 10)
            value["passed"] = meets_comparison(value, plan["gates"]["baseline_cosine_min"], plan["gates"]["baseline_probability_abs_max"])
            baseline_checks.append(value)
    medians = {phase: statistics.median(row["wall_ms"] for row in value["rows"]) for phase, value in phases.items()}
    timing = timing_gate(medians, plan["gates"]["baseline_median_ratio_max"], plan["gates"]["candidate_speedup_min"])
    result = {"schema": 1, "scope": "fixed-ten-input numeric and single-forward speed qualification only",
              "created_utc": utc(), "candidate_checks": candidate_checks, "baseline_checks": baseline_checks,
              "candidate_numerically_qualified": all(x["passed"] for x in candidate_checks),
              "baseline_numerically_stable": all(x["passed"] for x in baseline_checks),
              "median_forward_wall_ms": medians,
              "median_forward_cpu_ms": {phase: statistics.median(x["cpu_ms"] for x in value["rows"]) for phase, value in phases.items()},
              "timing": timing, "production_activation": False, "fresh34_run": False,
              "new_independent_accuracy_samples": 0, "image_accuracy_qualified": False}
    result["qualified_for_full_pipeline_study"] = (result["candidate_numerically_qualified"] and
                                                    result["baseline_numerically_stable"] and timing["timing_qualified"])
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--approved-cpu-slot")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    plan["observed_plan_sha256"] = sha(args.plan)
    if args.preflight_only:
        print(json.dumps({"verified_files": verify_files(plan), "image_sources": len(plan["images"]),
                          "model_sessions": 0, "model_calls": 0, "preflight_only": True}))
        return 0
    if args.phase:
        require(os.environ.get("PURELINE_FP16_CHILD_PLAN") == plan["observed_plan_sha256"], "phase-must-use-bounded-supervisor")
        return run_phase(plan, args.phase, Path(plan["output_dir"]))
    require(bool(args.approved_cpu_slot), "explicit-root-cpu-slot-label-required")
    observed = check_context(plan)
    output_dir = Path(plan["output_dir"])
    output_dir.mkdir(exist_ok=False)
    record = {"schema": 1, "started_utc": utc(), "plan_sha256": plan["observed_plan_sha256"],
              "cpu_slot": args.approved_cpu_slot, "observed_cgroup": observed,
              "memory_events_before": memory_events(observed), "phases": [], "completed": False,
              "production_activation": False, "fresh34_run": False}
    deadline = time.monotonic() + plan["outer_timeout_seconds"]
    child = None
    def stop_child():
        nonlocal child
        if child is not None and child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                return
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait(timeout=2)
    def interrupted(signum, frame):
        stop_child()
        raise RuntimeError("supervisor-signal-" + str(signum))
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", PURELINE_FP16_CHILD_PLAN=plan["observed_plan_sha256"])
    try:
        verify_files(plan)
        for phase in PHASES:
            remaining = deadline - time.monotonic()
            require(remaining > 0, "overall-deadline")
            started = time.monotonic()
            with (output_dir / (phase + ".log")).open("x") as log:
                child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--plan", str(args.plan.resolve()), "--phase", phase],
                                         cwd=plan["source_worktree"], env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                code = child.wait(timeout=min(plan["phase_timeout_seconds"], remaining))
            item = {"phase": phase, "exit_code": code, "wall_seconds": time.monotonic() - started,
                    "memory_events": memory_events(observed)}
            record["phases"].append(item)
            json_write(output_dir / (phase + ".supervisor.json"), item)
            require(code == 0, "incomplete-phase:" + phase)
            require(all(item["memory_events"][key] == record["memory_events_before"][key] for key in ("max", "oom", "oom_kill")),
                    "resource-failure-stop")
            child = None
        verify_files(plan)
        result = assess(plan, output_dir)
        result["plan_sha256"] = plan["observed_plan_sha256"]
        json_write(output_dir / "qualification.json", result)
        record["completed"] = True
        record["qualified_for_full_pipeline_study"] = result["qualified_for_full_pipeline_study"]
    except Exception as error:
        record["error_type"], record["error"] = type(error).__name__, str(error)
    finally:
        stop_child()
        record["finished_utc"] = utc()
        record["memory_events_after"] = memory_events(observed)
        json_write(output_dir / "runner-receipt.json", record)
    return 0 if record.get("qualified_for_full_pipeline_study") else 1


if __name__ == "__main__":
    raise SystemExit(main())
