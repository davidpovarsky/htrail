#!/usr/bin/env python3
"""One zero forward exposing all fixed stage3 boundaries of preserved failed v2.

This is a diagnostic, not a numerical candidate, quality or speed qualification.
The original embedding and both prior endpoint bytes must match for causal use.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import resource
import time

from screen_fp16_logits_zero import available, cgroup, production, sha, utc

EXPECTED_GRAPH = "146bc73c80725dbaae9efc7a8c3556e8e98c38a9d8c3835a2fef9f9edf6a60c7"
INPUT_SHA = "599c1bb5ffd4b87229a81958f33f1060821cd01cd7aa7ccafa0d862f4522f3f6"
START = "/visual/trunk/stages.2/blocks/blocks.23/Add_output_0"
LAST = "/visual/trunk/stages.3/blocks/blocks.3/Add_1_output_0"
ANCHORS = {
    "embedding": "34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104",
    START: "a6f683c29d177eb6cf49299c940fc8eb84214fc940edd2a91b1ce3c5dbdb2fc3",
    LAST: "40a20bef8d5e7ae44df1c18f49e57d764d680a9fe43fb70bfb9f5653e47c37fd",
}


def free_disk(path):
    filesystem = os.statvfs(path)
    return filesystem.f_bavail * filesystem.f_frsize


def verify(plan):
    fixed = {
        "schema": 1, "maximum_sessions": 1, "maximum_forwards": 1,
        "maximum_image_calls": 0, "warmups": 0, "input_shape": [1, 3, 256, 256],
        "input_dtype": "float32", "input_kind": "all-zero", "input_sha256": INPUT_SHA,
        "minimum_host_mem_available_bytes": 2147483648,
        "minimum_free_disk_bytes": 67108864, "maximum_retained_tensor_bytes": 12582912,
        "expected_retained_tensor_bytes": 10010688, "expected_output_count": 76,
        "trace_graph_sha256": EXPECTED_GRAPH, "anchor_raw_sha256": ANCHORS,
        "cpu_quota_percent": 100, "memory_high": 805306368, "memory_max": 1073741824,
        "tasks_max": 64, "oom_score_adj": 700, "oom_policy": "stop",
        "runtime_max_seconds": 90, "fifth80_access": False, "numerical_candidate_edits": False,
    }
    if any(plan.get(key) != expected for key, expected in fixed.items()):
        raise RuntimeError("fixed-one-zero-diagnostic-contract-changed")
    if type(plan.get("prepared_for_review_only")) is not bool:
        raise RuntimeError("review-flag-not-boolean")
    for path, expected in plan["pinned_files"].items():
        if sha(path) != expected:
            raise RuntimeError("pinned-source-or-evidence-changed")
    if sha(plan["trace_graph_path"]) != EXPECTED_GRAPH:
        raise RuntimeError("trace-graph-changed")
    preparation = json.loads(Path(plan["preparation_receipt_path"]).read_text())
    topology = json.loads(Path(plan["topology_path"]).read_text())
    selected = preparation["selected"]
    historical = json.loads(Path(plan["historical_trace_receipt_path"]).read_text())
    historical_outputs = {row["name"]: row for row in historical["outputs"]}
    if (not historical["complete"] or historical["model_sessions"] != 1
            or historical["forward_attempts"] != 1 or historical["forward_returns"] != 1
            or any(historical_outputs[name]["raw_tensor_sha256"] != expected
                   for name, expected in ANCHORS.items())):
        raise RuntimeError("historical-anchor-evidence-changed")
    if (preparation["trace_graph_sha256"] != EXPECTED_GRAPH
            or preparation["source_sha256"] != "eb6e21c9cb1e1c333f8d162b5d6127dea3254a1eacaf81aced3179a3dbb6c905"
            or preparation["model_sessions"] != 0 or preparation["model_forwards"] != 0
            or preparation["derived_descriptor_count"] != 14
            or not preparation["checker_passed"]):
        raise RuntimeError("preparation-contract-changed")
    for name in ("all_nodes_initializers_attributes_inputs_opsets_functions_other_metadata_identical",
                 "existing_value_info_byte_identical", "original_embedding_declaration_byte_identical",
                 "only14_proved_value_info_added", "output_annotations_only_changed"):
        if preparation["proof"][name] is not True:
            raise RuntimeError("source-identity-proof-failed")
    names = [row["name"] for row in selected]
    if (len(selected) != 76 or len(set(names)) != 76
            or names[0] != START or names[-2:] != [LAST, "embedding"]
            or any(row["dtype"] not in {1, 10} for row in selected)
            or any(row["bytes"] != math.prod(row["shape"]) * {1: 4, 10: 2}[row["dtype"]]
                   for row in selected)
            or sum(row["bytes"] for row in selected) != 10010688
            or sum(row["bytes"] for row in selected) > 12582912
            or [row["index"] for row in selected] != sorted(row["index"] for row in selected)):
        raise RuntimeError("typed-output-budget-changed")
    if (topology["trace_graph_sha256"] != EXPECTED_GRAPH
            or topology["preparation_receipt_sha256"] != sha(plan["preparation_receipt_path"])
            or [row["name"] for row in topology["outputs"]] != names
            or topology["model_sessions"] != 0 or topology["model_forwards"] != 0):
        raise RuntimeError("static-topology-contract-changed")
    return preparation, topology


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    preparation, topology = verify(plan)
    if args.verify_only:
        print(json.dumps({"verified": True, "plan_sha256": sha(args.plan),
            "model_sessions": 0, "forwards": 0, "image_calls": 0,
            "outputs": 76, "retained_tensor_bytes": 10010688}))
        return 0
    if plan["prepared_for_review_only"]:
        raise RuntimeError("review-only-plan")
    if any(os.environ.get(key) for key in ("PYTHONPATH", "PURELINE_RUNTIME_ROOT", "PURELINE_CLASSIFIER_SOURCE")):
        raise RuntimeError("unexpected-runtime-environment-override")
    before = cgroup(plan)
    if available() < plan["minimum_host_mem_available_bytes"]:
        raise RuntimeError("host-memory-floor")
    target = Path(plan["output_root"])
    if free_disk(target.parent) < plan["minimum_free_disk_bytes"]:
        raise RuntimeError("free-disk-floor")
    poc = production()
    if poc != {"MainPID": "2286638", "NRestarts": "2", "ActiveState": "active", "SubState": "running"}:
        raise RuntimeError("production-identity-changed")
    target.mkdir(exist_ok=False)
    output_directory = target / "outputs"
    output_directory.mkdir()
    journal = (target / "events.jsonl").open("x")

    def event(value):
        journal.write(json.dumps({"utc": utc(), **value}, allow_nan=False) + "\n")
        journal.flush()
        os.fsync(journal.fileno())

    result = {"schema": 1, "started_utc": utc(), "plan_sha256": sha(args.plan),
        "trace_graph_sha256": EXPECTED_GRAPH, "model_session_attempts": 0, "model_sessions": 0,
        "forward_attempts": 0, "forward_returns": 0, "warmups": 0, "image_calls": 0,
        "fifth80_access": False, "prompt_or_policy_calls": 0, "diagnostic_complete": False,
        "product_qualification": False, "numerical_candidate_edits": False,
        "resources_before": before, "production_before": poc, "boundaries": []}
    event({"stage": "begin", "resources": before})
    try:
        from runtime_contract import prepare_runtime
        prepare_runtime()
        import numpy as np
        import onnxruntime as ort
        from local_image_filter.inference.onnx_session import OnnxSession
        if ort.__version__ != "1.27.0":
            raise RuntimeError("runtime-version-changed")
        selected = preparation["selected"]
        names = [row["name"] for row in selected]
        metadata = {"inputs": [{"name": "image", "shape": [1, 3, 256, 256], "type": "tensor(float)"}],
            "outputs": [{"name": row["name"], "shape": row["shape"],
                "type": {1: "tensor(float)", 10: "tensor(float16)"}[row["dtype"]]} for row in selected]}
        tensor = np.zeros(plan["input_shape"], dtype=np.float32)
        if hashlib.sha256(tensor.tobytes(order="C")).hexdigest() != INPUT_SHA:
            raise RuntimeError("zero-input-changed")
        result["model_session_attempts"] = 1
        event({"stage": "session-attempt", "count": 1})
        started = time.perf_counter()
        session = OnnxSession(Path(plan["trace_graph_path"]), ["CPUExecutionProvider"], 1, 1, metadata)
        result["model_sessions"] = 1
        result["session_load_wall_ms"] = (time.perf_counter() - started) * 1000
        options = session.session.get_session_options()
        observed = {"providers": session.session.get_providers(),
            "intra": options.intra_op_num_threads, "inter": options.inter_op_num_threads,
            "execution": str(options.execution_mode), "optimization": str(options.graph_optimization_level),
            "arena": options.enable_cpu_mem_arena, "pattern": options.enable_mem_pattern}
        if observed != {"providers": ["CPUExecutionProvider"], "intra": 1, "inter": 1,
                "execution": "ExecutionMode.ORT_SEQUENTIAL",
                "optimization": "GraphOptimizationLevel.ORT_ENABLE_ALL", "arena": True, "pattern": True}:
            raise RuntimeError("session-options-changed")
        if [{"name": item.name, "shape": list(item.shape), "type": item.type}
                for item in session.outputs] != metadata["outputs"]:
            raise RuntimeError("session-output-type-shape-changed")
        result["session_options"] = observed
        if available() < plan["minimum_host_mem_available_bytes"]:
            raise RuntimeError("host-memory-floor-before-only-forward")
        if free_disk(target) < plan["minimum_free_disk_bytes"]:
            raise RuntimeError("free-disk-floor-before-only-forward")
        result["forward_attempts"] = 1
        event({"stage": "only-zero-forward-attempt", "count": 1})
        wall, cpu = time.perf_counter(), time.process_time()
        values = session.run({"image": tensor}, names)
        result["forward_returns"] = 1
        result["forward_wall_ms"] = (time.perf_counter() - wall) * 1000
        result["forward_cpu_ms"] = (time.process_time() - cpu) * 1000
        if len(values) != 76:
            raise RuntimeError("unexpected-output-count")
        if sum(value.nbytes for value in values) != 10010688:
            raise RuntimeError("retained-tensor-budget-changed")
        for index, (row, value) in enumerate(zip(selected, values, strict=True)):
            expected_dtype = {1: np.dtype("float32"), 10: np.dtype("float16")}[row["dtype"]]
            if value.dtype != expected_dtype or list(value.shape) != row["shape"] or value.nbytes != row["bytes"]:
                raise RuntimeError("unexpected-output-dtype-shape-bytes")
            output_path = output_directory / f"{index:03d}.npy"
            with output_path.open("xb") as stream:
                np.save(stream, value, allow_pickle=False)
            finite = np.isfinite(value)
            finite_values = value[finite]
            statistics = {**row, "dtype_name": str(value.dtype), "elements": int(value.size),
                "finite_elements": int(finite.sum()), "nan_elements": int(np.isnan(value).sum()),
                "positive_infinity_elements": int(np.isposinf(value).sum()),
                "negative_infinity_elements": int(np.isneginf(value).sum()),
                "minimum_finite": float(finite_values.min()) if finite_values.size else None,
                "maximum_finite": float(finite_values.max()) if finite_values.size else None,
                "raw_sha256": hashlib.sha256(value.tobytes(order="C")).hexdigest(),
                "npy_path": str(output_path), "npy_sha256": sha(output_path)}
            result["boundaries"].append(statistics)
        by_name = {row["name"]: row for row in result["boundaries"]}
        result["anchor_checks"] = {name: {"expected_raw_sha256": expected,
            "observed_raw_sha256": by_name[name]["raw_sha256"],
            "matches": by_name[name]["raw_sha256"] == expected} for name, expected in ANCHORS.items()}
        result["all_three_anchors_match"] = all(row["matches"] for row in result["anchor_checks"].values())
        first = next((row for row in result["boundaries"][:74]
                      if row["finite_elements"] != row["elements"]), None)
        if first is not None:
            static = next(row for row in topology["outputs"] if row["name"] == first["name"])
            parents, missing = {}, []
            for name in static["inputs"]:
                if not name:
                    continue
                parent = by_name.get(name) or topology["initializers"].get(name)
                if parent is None:
                    missing.append(name)
                else:
                    parents[name] = {key: parent[key] for key in (
                        "elements", "finite_elements", "nan_elements", "positive_infinity_elements",
                        "negative_infinity_elements", "minimum_finite", "maximum_finite", "raw_sha256")}
            result["first_observed_nonfinite"] = {"boundary": first,
                "producer": static, "observed_inputs": parents, "unobserved_inputs": missing,
                "all_inputs_observed_finite": bool(parents) and not missing and all(
                    row["finite_elements"] == row["elements"] for row in parents.values())}
        else:
            result["first_observed_nonfinite"] = None
        result["scope"] = ("Stage2 endpoint through stage3 block0, in this single instrumented execution. "
            "No first-failure claim for unobserved blocks1-3. Matching anchors are necessary, "
            "not proof that observing intermediate outputs leaves every optimized kernel unchanged.")
        result["retained_tensor_bytes"] = sum(value.nbytes for value in values)
        result["retained_npy_file_bytes"] = sum(path.stat().st_size for path in output_directory.iterdir())
        result["diagnostic_complete"] = result["all_three_anchors_match"]
        event({"stage": "trace-result", "all_three_anchors_match": result["all_three_anchors_match"],
            "first_observed_nonfinite_name": first["name"] if first else None,
            "retained_tensor_bytes": result["retained_tensor_bytes"]})
    except BaseException as error:
        result["error_type"] = type(error).__name__
        result["error_detail"] = str(error)[:800]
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
            result["diagnostic_complete"] = False
            result["verification_error"] = type(error).__name__
        if not result["production_identity_unchanged"]:
            result["diagnostic_complete"] = False
        with (target / "receipt.json").open("x") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write("\n")
        event({"stage": "end", "diagnostic_complete": result["diagnostic_complete"],
               "sessions": result["model_sessions"], "forwards": result["forward_attempts"]})
        journal.close()
    first = result.get("first_observed_nonfinite")
    print(json.dumps({"diagnostic_complete": result["diagnostic_complete"],
        "session_attempts": result["model_session_attempts"], "sessions": result["model_sessions"],
        "forward_attempts": result["forward_attempts"], "forward_returns": result["forward_returns"],
        "all_three_anchors_match": result.get("all_three_anchors_match"),
        "first_observed_nonfinite": first["boundary"]["name"] if first else None,
        "error_type": result.get("error_type"), "error_detail": result.get("error_detail")}, allow_nan=False))
    return 0 if result["diagnostic_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
