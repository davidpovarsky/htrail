#!/usr/bin/env python3
"""Observe the retained rejected repair once; no further numerical edits."""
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

SOURCE_SHA = "51511518ea12ae94edc589d42b9ffad23478b3f79655939858ac46c193a76ab5"
INVENTORY_SHA = "bd586fbc456809962fa2bc3eebab9e049db0620f80d4b35ccaf963195284d3d4"
INPUT_SHA = "599c1bb5ffd4b87229a81958f33f1060821cd01cd7aa7ccafa0d862f4522f3f6"
EMBEDDING_SHA = "34f4b3efd43fd77d16449c5a4fbf63efdf2ed14022e3f5619f8f3ced7a50e104"
STAGE2 = "/visual/trunk/stages.2/blocks/blocks.23/Add_output_0"
STAGE2_SHA = "a6f683c29d177eb6cf49299c940fc8eb84214fc940edd2a91b1ce3c5dbdb2fc3"
STAGE3 = "/visual/trunk/stages.3/blocks/blocks.3/Add_1_output_0"


def free_disk(path):
    state = os.statvfs(path)
    return state.f_bavail * state.f_frsize


def verify(plan):
    expected = {
        "schema": 1, "maximum_sessions": 1, "maximum_forwards": 1, "maximum_image_calls": 0,
        "warmups": 0, "input_kind": "all-zero", "input_dtype": "float32",
        "input_shape": [1, 3, 256, 256], "input_sha256": INPUT_SHA,
        "source_graph_sha256": SOURCE_SHA, "inventory_sha256": INVENTORY_SHA,
        "expected_output_count": 65, "expected_tensor_bytes": 12460040,
        "maximum_tensor_bytes": 12582912, "maximum_optimized_graph_bytes": 104857600,
        "minimum_host_mem_available_bytes": 2147483648, "minimum_free_disk_bytes": 268435456,
        "cpu_quota_percent": 100, "memory_high": 805306368, "memory_max": 1073741824,
        "tasks_max": 64, "oom_score_adj": 700, "oom_policy": "stop", "runtime_max_seconds": 90,
        "expected_repaired_embedding_raw_sha256": EMBEDDING_SHA,
        "required_unchanged_prefix_stage2_raw_sha256": STAGE2_SHA,
        "stage3_endpoint_previously_observed_on_repair": False,
        "fifth80_access": False, "numerical_candidate_edits": False,
        "save_optimized_graph_from_same_single_session": True,
    }
    if any(plan.get(key) != value for key, value in expected.items()):
        raise RuntimeError("fixed-repaired-trace-contract-changed")
    if type(plan.get("prepared_for_review_only")) is not bool:
        raise RuntimeError("review-flag-not-boolean")
    for path, digest in plan["pinned_files"].items():
        if sha(path) != digest:
            raise RuntimeError("pinned-source-or-evidence-changed")
    preparation = json.loads(Path(plan["preparation_receipt_path"]).read_text())
    inventory = json.loads(Path(plan["inventory_path"]).read_text())
    historical = json.loads(Path(plan["repaired_zero_receipt_path"]).read_text())
    if (preparation["source_sha256"] != SOURCE_SHA or preparation["inventory_sha256"] != INVENTORY_SHA
            or preparation["model_sessions"] != 0 or preparation["model_forwards"] != 0
            or preparation["graph_arithmetic_changes"] != 0 or preparation["precision_changes"]
            or not preparation["onnx_checker_passed"]):
        raise RuntimeError("annotation-only-preparation-proof-failed")
    for key in ("only_graph_output_annotations_changed",
                "all_other_graph_fields_nodes_attributes_initializers_opsets_byte_identical",
                "original_embedding_declaration_byte_identical",
                "all_existing_value_info_byte_identical"):
        if preparation["proof"][key] is not True:
            raise RuntimeError("source-identity-proof-failed")
    if (historical["candidate_sha256"] != SOURCE_SHA or historical["model_sessions"] != 1
            or historical["forward_attempts"] != 1 or historical["forward_returns"] != 1
            or historical["output"]["raw_sha256"] != EMBEDDING_SHA
            or historical["output"]["nan_elements"] != 512):
        raise RuntimeError("historical-repaired-embedding-evidence-changed")
    prefix_history = json.loads(Path(plan["prefix_v2_trace_receipt_path"]).read_text())
    prefix_row = next(row for row in prefix_history["outputs"] if row["name"] == STAGE2)
    if (not prefix_history["complete"] or prefix_history["model_sessions"] != 1
            or prefix_history["forward_returns"] != 1 or prefix_row["raw_tensor_sha256"] != STAGE2_SHA):
        raise RuntimeError("separate-prefix-control-evidence-changed")
    if (sha(plan["instrumented_graph_path"]) != plan["instrumented_graph_sha256"]
            or preparation["instrumented_graph_sha256"] != plan["instrumented_graph_sha256"]):
        raise RuntimeError("instrumented-graph-changed")
    rows = preparation["outputs"]
    if rows != inventory["proposed_selected_outputs"]:
        raise RuntimeError("checkpoint-inventory-changed")
    names = [row["name"] for row in rows]
    if (len(rows) != len(set(names)) or len(rows) != 65
            or names[0] != STAGE2 or names[-1] != "embedding" or STAGE3 not in names
            or any(row["dtype"] not in {1, 10} for row in rows)
            or any(row["bytes"] != math.prod(row["shape"]) * {1: 4, 10: 2}[row["dtype"]]
                   for row in rows) or sum(row["bytes"] for row in rows) != 12460040
            or sum(row["bytes"] for row in rows) > 12582912):
        raise RuntimeError("fixed-typed-output-contract-changed")
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    rows = verify(plan)
    if args.verify_only:
        print(json.dumps({"verified": True, "plan_sha256": sha(args.plan),
            "sessions": 0, "forwards": 0, "image_calls": 0,
            "outputs": 65, "retained_tensor_bytes": 12460040}))
        return 0
    if plan["prepared_for_review_only"]:
        raise RuntimeError("review-only-plan")
    if any(os.environ.get(key) for key in ("PYTHONPATH", "PURELINE_RUNTIME_ROOT", "PURELINE_CLASSIFIER_SOURCE")):
        raise RuntimeError("unexpected-runtime-environment-override")
    before = cgroup(plan)
    target = Path(plan["output_root"])
    if available() < plan["minimum_host_mem_available_bytes"]:
        raise RuntimeError("host-memory-floor")
    if free_disk(target.parent) < plan["minimum_free_disk_bytes"]:
        raise RuntimeError("free-disk-floor")
    poc = production()
    if poc != {"MainPID": "2286638", "NRestarts": "2", "ActiveState": "active", "SubState": "running"}:
        raise RuntimeError("production-identity-changed")
    target.mkdir(exist_ok=False)
    output_directory = target / "outputs"
    output_directory.mkdir()
    effective_path = target / "effective-optimized.onnx"
    journal = (target / "events.jsonl").open("x")

    def event(value):
        journal.write(json.dumps({"utc": utc(), **value}, allow_nan=False) + "\n")
        journal.flush()
        os.fsync(journal.fileno())

    result = {"schema": 1, "started_utc": utc(), "plan_sha256": sha(args.plan),
        "source_graph_sha256": SOURCE_SHA,
        "instrumented_graph_sha256": plan["instrumented_graph_sha256"],
        "model_session_attempts": 0, "model_sessions": 0, "forward_attempts": 0,
        "forward_returns": 0, "warmups": 0, "image_calls": 0, "fifth80_access": False,
        "prompt_or_policy_calls": 0, "numerical_candidate_edits": False,
        "diagnostic_complete": False, "product_qualification": False,
        "resources_before": before, "production_before": poc, "checkpoints": []}
    event({"stage": "begin", "resources": before})
    try:
        from runtime_contract import prepare_runtime
        prepare_runtime()
        import numpy as np
        import onnxruntime as ort
        if ort.__version__ != "1.27.0" or np.__version__ != "2.3.5":
            raise RuntimeError("runtime-version-changed")
        tensor = np.zeros([1, 3, 256, 256], dtype=np.float32)
        if hashlib.sha256(tensor.tobytes(order="C")).hexdigest() != INPUT_SHA:
            raise RuntimeError("zero-input-changed")
        # Match the accepted OnnxSession options. This diagnostic-local
        # instance adds only optimized-model serialization in the same session.
        options = ort.SessionOptions()
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.enable_mem_pattern = True
        options.enable_cpu_mem_arena = True
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.optimized_model_filepath = str(effective_path)
        result["model_session_attempts"] = 1
        event({"stage": "only-session-attempt", "count": 1})
        started = time.perf_counter()
        session = ort.InferenceSession(plan["instrumented_graph_path"], sess_options=options,
                                       providers=["CPUExecutionProvider"])
        result["model_sessions"] = 1
        result["session_load_wall_ms"] = (time.perf_counter() - started) * 1000
        actual = session.get_session_options()
        observed = {"providers": session.get_providers(), "intra": actual.intra_op_num_threads,
            "inter": actual.inter_op_num_threads, "execution": str(actual.execution_mode),
            "optimization": str(actual.graph_optimization_level),
            "arena": actual.enable_cpu_mem_arena, "pattern": actual.enable_mem_pattern,
            "optimized_model_filepath": actual.optimized_model_filepath}
        if observed != {"providers": ["CPUExecutionProvider"], "intra": 1, "inter": 1,
                "execution": "ExecutionMode.ORT_SEQUENTIAL",
                "optimization": "GraphOptimizationLevel.ORT_ENABLE_ALL",
                "arena": True, "pattern": True, "optimized_model_filepath": str(effective_path)}:
            raise RuntimeError("session-options-changed")
        result["session_options"] = observed
        inputs = [{"name": value.name, "shape": list(value.shape), "type": value.type}
                  for value in session.get_inputs()]
        if inputs != [{"name": "image", "shape": [1, 3, 256, 256], "type": "tensor(float)"}]:
            raise RuntimeError("session-input-contract-changed")
        declared_outputs = [{"name": row["name"], "shape": row["shape"],
            "type": {1: "tensor(float)", 10: "tensor(float16)"}[row["dtype"]]} for row in rows]
        actual_outputs = [{"name": value.name, "shape": list(value.shape), "type": value.type}
                          for value in session.get_outputs()]
        if actual_outputs != declared_outputs:
            raise RuntimeError("session-output-contract-changed")
        if not effective_path.is_file() or not 0 < effective_path.stat().st_size <= plan["maximum_optimized_graph_bytes"]:
            raise RuntimeError("effective-graph-not-retained-within-disk-bound")
        result["effective_graph"] = {"path": str(effective_path), "sha256": sha(effective_path),
            "bytes": effective_path.stat().st_size, "from_this_same_session": True}
        if available() < plan["minimum_host_mem_available_bytes"]:
            raise RuntimeError("host-memory-floor-before-only-forward")
        if free_disk(target) < plan["minimum_free_disk_bytes"]:
            raise RuntimeError("free-disk-floor-before-only-forward")
        result["forward_attempts"] = 1
        event({"stage": "only-zero-forward-attempt", "count": 1})
        wall, cpu = time.perf_counter(), time.process_time()
        values = session.run([row["name"] for row in rows], {"image": tensor})
        result["forward_returns"] = 1
        result["forward_wall_ms"] = (time.perf_counter() - wall) * 1000
        result["forward_cpu_ms"] = (time.process_time() - cpu) * 1000
        if len(values) != 65 or sum(value.nbytes for value in values) != 12460040:
            raise RuntimeError("retained-output-count-or-byte-budget-changed")
        for index, (row, value) in enumerate(zip(rows, values, strict=True)):
            if (value.dtype != {1: np.dtype("float32"), 10: np.dtype("float16")}[row["dtype"]]
                    or list(value.shape) != row["shape"] or value.nbytes != row["bytes"]):
                raise RuntimeError("returned-tensor-type-or-shape-changed")
            path = output_directory / f"{index:03d}.npy"
            with path.open("xb") as stream:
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
                "npy_path": str(path), "npy_sha256": sha(path)}
            result["checkpoints"].append(statistics)
        by_name = {row["name"]: row for row in result["checkpoints"]}
        result["required_identity_checks"] = {
            "retained_repaired_embedding_matches": by_name["embedding"]["raw_sha256"] == EMBEDDING_SHA,
            "unchanged_prefix_stage2_matches_separate_v2_control": by_name[STAGE2]["raw_sha256"] == STAGE2_SHA}
        result["stage3_endpoint"] = {"previously_observed_on_repair": False,
            "imposed_v2_reference_hash": False, "observed_raw_sha256": by_name[STAGE3]["raw_sha256"],
            "finite_elements": by_name[STAGE3]["finite_elements"],
            "nan_elements": by_name[STAGE3]["nan_elements"]}
        first = next((row for row in result["checkpoints"]
                      if row["finite_elements"] != row["elements"]), None)
        result["first_observed_nonfinite_checkpoint"] = first
        result["first_nonfinite_inputs"] = ({"observed": {name: by_name[name]
            for name in first["inputs"] if name in by_name},
            "not_selected": [name for name in first["inputs"] if name not in by_name]}
            if first else None)
        result["scope"] = ("Only selected checkpoints in this instrumented repaired-graph execution. "
            "Gaps between checkpoints remain; no first-operator claim for unobserved inputs. "
            "Effective optimized graph retained from this session. Matching final NaN bytes "
            "do not prove identical internal behavior to the prior uninstrumented execution.")
        result["retained_tensor_bytes"] = sum(value.nbytes for value in values)
        result["retained_npy_file_bytes"] = sum(path.stat().st_size for path in output_directory.iterdir())
        result["effective_graph_unchanged_after_forward"] = (
            sha(effective_path) == result["effective_graph"]["sha256"])
        result["diagnostic_complete"] = (all(result["required_identity_checks"].values())
                                        and result["effective_graph_unchanged_after_forward"])
        event({"stage": "trace-result", "identity": result["required_identity_checks"],
            "first_nonfinite": first["name"] if first else None,
            "retained_tensor_bytes": result["retained_tensor_bytes"]})
    except BaseException as error:
        result["error_type"] = type(error).__name__
        result["error_detail"] = str(error)[:1000]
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
    first = result.get("first_observed_nonfinite_checkpoint")
    print(json.dumps({"diagnostic_complete": result["diagnostic_complete"],
        "session_attempts": result["model_session_attempts"], "sessions": result["model_sessions"],
        "forward_attempts": result["forward_attempts"], "forward_returns": result["forward_returns"],
        "required_identity_checks": result.get("required_identity_checks"),
        "first_observed_nonfinite_checkpoint": first["name"] if first else None,
        "error_type": result.get("error_type"), "error_detail": result.get("error_detail")}, allow_nan=False))
    return 0 if result["diagnostic_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
