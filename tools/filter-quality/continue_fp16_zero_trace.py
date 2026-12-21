#!/usr/bin/env python3
"""One remaining zero trace; no original/candidate replay or precision repair."""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from audit_ort_optimized_metadata import kernel_row, schema_row
from diagnose_fp16_zero import (
    bootstrap_graph_tooling, bounded_outputs, floating_descriptor, graph_core_sha,
    load_session, output_summary, require, sha, utc, verify, write_json,
)
from run_v5_continuation import attest_cgroup

DOMAIN = "com.ms.internal.nhwc"
OPERATOR = "GlobalAveragePool"
NODE_NAME = "/visual/trunk/head/global_pool/pool/GlobalAveragePool_token_474"
COMPATIBLE_SCHEMA_VERSION = 1
EXPECTED_OUTPUTS = 15
EXPECTED_BYTES = 2876424


def compatible_registry_guard(schemas, kernels):
    """Prove the unique relevant registered schema, never an omitted original version."""
    require(len(schemas) == 1, "nonunique-relevant-schema")
    row = schemas[0]
    require(row["domain"] == DOMAIN and row["name"] == OPERATOR and
            type(row["since_version"]) is int and row["since_version"] == 1 and
            row.get("deprecated") is False, "incompatible-registered-schema")
    require(all(type(row[k]) is int and row[k] == 1 for k in ("min_input", "max_input", "min_output", "max_output")),
            "schema-arity-changed")
    cpu = [row for row in kernels if row.get("provider") == "CPUExecutionProvider"]
    require(len(cpu) == 1, "nonunique-cpu-kernel")
    row = cpu[0]
    version_range = row["version_range"]
    require(row["domain"] == DOMAIN and row["op_name"] == OPERATOR and
            len(version_range) == 2 and all(type(x) is int for x in version_range) and
            version_range[0] <= 1 <= version_range[1] and
            row["type_constraints"] == {"T": ["tensor(float16)"]}, "incompatible-cpu-kernel")
    return 1


def metadata_core_sha(model):
    """Ignore only outputs and imports, which are validated separately byte-for-byte."""
    imports = [item.SerializeToString(deterministic=True) for item in model.opset_import]
    model.ClearField("opset_import")
    try:
        return graph_core_sha(model)
    finally:
        for data in imports:
            model.opset_import.add().ParseFromString(data)


def guard_metadata_delta(before, after, compatible_import_bytes, original_output_bytes):
    require(before["core"] == after["core"], "computation-or-metadata-mutated")
    require(after["imports"] == before["imports"] + [compatible_import_bytes], "other-import-mutated")
    require(after["original_outputs"] == original_output_bytes, "original-output-mutated")


def verify_inputs(plan):
    require(type(plan["schema"]) is int and plan["schema"] == 1, "schema")
    require(type(plan["maximum_model_sessions"]) is type(plan["maximum_forwards"]) is int and
            plan["maximum_model_sessions"] == plan["maximum_forwards"] == 1, "one-remaining-budget")
    require(plan["maximum_selected_outputs"] == EXPECTED_OUTPUTS and
            plan["maximum_selected_output_bytes"] == EXPECTED_BYTES, "fixed-trace-output-budget")
    require(sha(__file__) == plan["trace_script_sha256"], "trace-source-changed")
    for item in plan["file_proofs"]:
        path = Path(item["path"])
        require(path.stat().st_size == item["bytes"] and sha(path) == item["sha256"], "file-proof:" + str(path))
    previous = json.loads(Path(plan["previous_runner_path"]).read_text())
    require(previous["model_session_attempts"] == previous["forward_attempts"] == 2 and
            previous["complete"] is False and previous["error"] == "incomplete-phase:instrumented",
            "previous-budget-or-scope-changed")
    failed = json.loads(Path(plan["previous_instrumented_path"]).read_text())
    require(failed["model_session_attempts"] == failed["forward_attempts"] == 0, "third-forward-already-attempted")
    candidate = json.loads(Path(plan["previous_candidate_path"]).read_text())
    require(candidate["complete"] is True and candidate["model_session_attempts"] == candidate["forward_attempts"] == 1,
            "previous-candidate-not-complete")
    require(candidate["outputs"][0]["nan_count"] == 512 and candidate["outputs"][0]["finite_count"] == 0 and
            candidate["outputs"][0]["raw_tensor_sha256"] == plan["saved_candidate_raw_tensor_sha256"],
            "previous-candidate-result-changed")
    original = json.loads(Path(plan["previous_fp32_path"]).read_text())
    require(original["complete"] is True and original["finite_positive_norm"] is True,
            "saved-original-reference-invalid")
    reference = json.loads(Path(plan["reference_plan_path"]).read_text())
    verify(reference)
    return reference


def prepare_graph(plan, out, reference):
    import onnx
    from onnxruntime.capi import _pybind_state as state
    import onnxruntime.capi.onnxruntime_pybind11_state as native
    require(sha(native.__file__) == plan["ort_native_sha256"], "registered-runtime-binary-changed")
    schemas = [schema_row(row) for row in state.get_all_operator_schema()
               if row.domain == DOMAIN and row.name == OPERATOR]
    kernels = [kernel_row(row) for row in state.get_all_opkernel_def()
               if row.domain == DOMAIN and row.op_name == OPERATOR]
    version = compatible_registry_guard(schemas, kernels)
    frozen = json.loads(Path(plan["frozen_boundaries_path"]).read_text())["selected"]
    require(frozen == reference["static_shape_proof"]["selected_outputs"] and len(frozen) == EXPECTED_OUTPUTS and
            bounded_outputs(frozen) == EXPECTED_BYTES, "frozen-selection-changed")
    source = Path(plan["optimized_graph_path"])
    model = onnx.load(str(source), load_external_data=False)
    require(not model.functions and not any(t.data_location == onnx.TensorProto.EXTERNAL
            for t in model.graph.initializer), "unsupported-graph-storage")
    require(not any(a.type in (5, 10) for node in model.graph.node for a in node.attribute), "nested-graph-scope")
    imports = {item.domain: item.version for item in model.opset_import}
    require(len(imports) == len(model.opset_import) and DOMAIN not in imports, "missing-import-scope-changed")
    missing = [node for node in model.graph.node if node.domain not in imports]
    require(len(missing) == 1 and missing[0].domain == DOMAIN and missing[0].op_type == OPERATOR and
            missing[0].name == NODE_NAME, "missing-domain-node-scope-changed")
    require(len(model.graph.output) == 1 and model.graph.output[0].name == "embedding", "original-output-contract")
    original_outputs = [item.SerializeToString(deterministic=True) for item in model.graph.output]
    before = {"core": metadata_core_sha(model),
              "imports": [item.SerializeToString(deterministic=True) for item in model.opset_import]}
    descriptors = {v.name: d for v in [*model.graph.input, *model.graph.value_info, *model.graph.output]
                   if (d := floating_descriptor(v)) is not None}
    producers = {name: (index, node) for index, node in enumerate(model.graph.node) for name in node.output}
    for row in frozen:
        require(row["name"] in producers and descriptors.get(row["name"]) ==
                {k: row[k] for k in ("name", "dtype", "shape", "bytes")}, "optimized-boundary-changed")
    compatible_import = onnx.helper.make_opsetid(DOMAIN, version)
    model.opset_import.append(compatible_import)
    for row in frozen:
        if row["name"] != "embedding":
            model.graph.output.append(onnx.helper.make_tensor_value_info(row["name"], row["dtype"], row["shape"]))
    after = {"core": metadata_core_sha(model),
             "imports": [item.SerializeToString(deterministic=True) for item in model.opset_import],
             "original_outputs": [model.graph.output[0].SerializeToString(deterministic=True)]}
    guard_metadata_delta(before, after, compatible_import.SerializeToString(deterministic=True), original_outputs)
    require({x.name for x in model.graph.output} == {row["name"] for row in frozen} and
            len(model.graph.output) == EXPECTED_OUTPUTS, "trace-output-membership")
    onnx.checker.check_model(model, full_check=False)
    target = out / "candidate.compatible-schema.trace.onnx"
    require(not target.exists(), "trace-model-already-exists")
    onnx.save(model, str(target))
    proof = {"source_optimized_sha256": sha(source), "instrumented_sha256": sha(target),
             "normalized_core_sha256_excluding_only_imports_and_outputs": before["core"],
             "all_nodes_attributes_initializers_inputs_value_info_other_metadata_byte_identical": True,
             "all_existing_imports_byte_identical_and_same_order": True,
             "original_output_declaration_byte_identical": True,
             "added_compatible_import": {"domain": DOMAIN, "version": version},
             "import_meaning": "Compatible uniquely registered schema for the only used operator; omitted original version remains unknown.",
             "registered_schemas": schemas, "registered_kernels": kernels,
             "selected": frozen, "selected_output_bytes": EXPECTED_BYTES,
             "selected_output_count": EXPECTED_OUTPUTS,
             "optimized_topological_indices": {row["name"]: producers[row["name"]][0] for row in frozen},
             "model_sessions": 0, "model_forwards": 0, "checker_passed": True}
    write_json(out / "instrumentation-proof.json", proof)
    del model, descriptors, producers
    gc.collect()
    return proof


def journal(out, item):
    with (out / "trace-progress.jsonl").open("a") as handle:
        handle.write(json.dumps(dict(utc=utc(), **item)) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def run_stage(plan, stage, out):
    import resource
    observed = attest_cgroup(plan)
    cg = Path(observed["cgroup_path"])
    record = {"stage": stage, "started_utc": utc(), "complete": False,
              "model_session_attempts": 0, "model_sessions": 0, "forward_attempts": 0, "forward_returns": 0,
              "memory_events_before": (cg / "memory.events").read_text(), "observed_cgroup": observed}
    started = time.monotonic()
    try:
        reference = verify_inputs(plan)
        from runtime_contract import prepare_runtime
        prepare_runtime()
        record["tooling"] = bootstrap_graph_tooling(reference)
        if stage == "prepare":
            record["proof"] = prepare_graph(plan, out, reference)
        else:
            import numpy as np
            proof = json.loads((out / "instrumentation-proof.json").read_text())
            target = out / "candidate.compatible-schema.trace.onnx"
            require(sha(target) == proof["instrumented_sha256"] and proof["checker_passed"] is True,
                    "prepared-trace-model-changed")
            require(proof["selected"] == reference["static_shape_proof"]["selected_outputs"] and
                    len(proof["selected"]) == EXPECTED_OUTPUTS and bounded_outputs(proof["selected"]) == EXPECTED_BYTES,
                    "prepared-trace-selection-changed")
            require(proof["added_compatible_import"] == {"domain": DOMAIN, "version": 1} and
                    proof["all_existing_imports_byte_identical_and_same_order"] is True and
                    proof["all_nodes_attributes_initializers_inputs_value_info_other_metadata_byte_identical"] is True and
                    proof["original_output_declaration_byte_identical"] is True, "prepared-metadata-scope-changed")
            record["model_session_attempts"] = 1
            journal(out, {"event": "before_session", "model_session_attempts": 1, "forward_attempts": 0})
            # As in the original instrumented phase, the expanded output contract
            # is checked below rather than using the one-output production metadata.
            session = load_session(target, None)
            record["model_sessions"] = 1
            options = session.session.get_session_options()
            record["session_options"] = {"intra_op_threads": options.intra_op_num_threads,
                                         "inter_op_threads": options.inter_op_num_threads,
                                         "optimization": str(options.graph_optimization_level),
                                         "execution": str(options.execution_mode),
                                         "providers": session.session.get_providers(),
                                         "enable_mem_pattern": options.enable_mem_pattern,
                                         "enable_cpu_mem_arena": options.enable_cpu_mem_arena}
            require(len(session.inputs) == 1 and session.inputs[0].name == "image" and
                    session.inputs[0].shape == [1, 3, 256, 256] and session.inputs[0].type == "tensor(float)",
                    "trace-input-contract-changed")
            expected = {row["name"]: row for row in proof["selected"]}
            require(len(session.outputs) == EXPECTED_OUTPUTS and {row.name for row in session.outputs} == set(expected),
                    "trace-runtime-output-membership")
            for value in session.outputs:
                row = expected[value.name]
                require(value.shape == row["shape"] and value.type == ("tensor(float)" if row["dtype"] == 1 else "tensor(float16)"),
                        "trace-runtime-output-metadata")
            tensor = np.zeros((1, 3, 256, 256), dtype=np.float32)
            require(hashlib.sha256(tensor.tobytes()).hexdigest() == reference["input"]["sha256"], "zero-input-changed")
            names = list(expected)
            record["forward_attempts"] = 1
            journal(out, {"event": "before_forward", "model_session_attempts": 1, "forward_attempts": 1})
            wall, cpu = time.perf_counter(), time.process_time()
            values = session.run({"image": tensor}, names)  # The only forward in this continuation.
            record["forward_wall_ms"] = (time.perf_counter() - wall) * 1000
            record["forward_cpu_ms"] = (time.process_time() - cpu) * 1000
            record["forward_returns"] = 1
            journal(out, {"event": "forward_returned", "model_session_attempts": 1, "forward_attempts": 1})
            require(len(values) == EXPECTED_OUTPUTS, "trace-actual-output-count")
            summaries = []
            for index, (name, value) in enumerate(zip(names, values, strict=True)):
                array = np.asarray(value); row = expected[name]
                require(list(array.shape) == row["shape"] and array.nbytes == row["bytes"] and
                        array.dtype == (np.float32 if row["dtype"] == 1 else np.float16), "actual-trace-output-contract")
                path = out / ("trace-output-%02d.npy" % index)
                require(not path.exists(), "raw-trace-output-already-exists")
                np.save(path, array, allow_pickle=False)
                summaries.append(dict(output_summary(array), name=name, file=path.name, file_sha256=sha(path)))
            record["outputs"] = summaries
            final = next(row for row in summaries if row["name"] == "embedding")
            record["final_raw_bytes_match_saved_candidate"] = final["raw_tensor_sha256"] == plan["saved_candidate_raw_tensor_sha256"]
            require(record["final_raw_bytes_match_saved_candidate"], "changed-final-bytes-no-causal-attribution")
            rank = {row["name"]: row["topological_index"] for row in proof["selected"]}
            ordered = sorted(summaries, key=lambda row: rank[row["name"]])
            record["first_observed_nonfinite_boundary"] = next((row["name"] for row in ordered if not row["all_finite"]), None)
            record["candidate_numerically_valid"] = final["finite_positive_norm"]
            record["causal_scope"] = "Frozen selected boundaries only, in original architecture order; not the first failing operator among all graph nodes."
        record["complete"] = True
    except Exception as error:
        record["error_type"], record["error"] = type(error).__name__, str(error)
    finally:
        record.update(finished_utc=utc(), wall_seconds=time.monotonic() - started,
                      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      cgroup_memory_peak_bytes=int((cg / "memory.peak").read_text()),
                      memory_events_after=(cg / "memory.events").read_text())
        write_json(out / (stage + ".json"), record)
    return 0 if record["complete"] else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--stage", choices=("prepare", "trace"))
    parser.add_argument("--approved-cpu-slot")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    require(plan["prepared_for_review_only"] is False and os.getuid() == os.getgid() == 1002,
            "explicit-opt-in-runtime-owner-required")
    require(not os.environ.get("PURELINE_RUNTIME_ROOT") and not os.environ.get("PURELINE_CLASSIFIER_SOURCE"),
            "runtime-override")
    if args.stage:
        require(os.environ.get("PURELINE_REMAINING_TRACE_PLAN") == sha(args.plan), "bounded-supervisor-required")
        return run_stage(plan, args.stage, Path(plan["output_dir"]))
    require(bool(args.approved_cpu_slot), "explicit-root-cpu-slot-required")
    observed = attest_cgroup(plan)
    verify_inputs(plan)
    out = Path(plan["output_dir"]); out.mkdir(exist_ok=False)
    record = {"schema": 1, "started_utc": utc(), "plan_sha256": sha(args.plan),
              "cpu_slot": args.approved_cpu_slot, "observed_cgroup": observed,
              "stages": [], "model_session_attempts": 0, "forward_attempts": 0,
              "previous_zero_forwards": 2, "image_calls": 0, "precision_change": False,
              "production_activation": False, "complete": False}
    child = None
    deadline = time.monotonic() + 55
    def stop_child():
        if child is not None and child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGTERM); child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL); child.wait(timeout=2)
            except ProcessLookupError:
                pass
    def stop(signum, frame):
        stop_child(); raise RuntimeError("supervisor-signal-" + str(signum))
    signal.signal(signal.SIGTERM, stop); signal.signal(signal.SIGINT, stop)
    env = os.environ.copy(); env.pop("PYTHONPATH", None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", PURELINE_REMAINING_TRACE_PLAN=sha(args.plan))
    try:
        for stage in ("prepare", "trace"):
            remaining = deadline - time.monotonic(); require(remaining > 0, "overall-deadline")
            with (out / (stage + ".log")).open("x") as log:
                child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--plan", str(args.plan.resolve()),
                                          "--stage", stage], cwd=plan["source_worktree"], env=env,
                                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                code = child.wait(timeout=min(25, remaining))
            receipt = out / (stage + ".json")
            require(receipt.is_file(), "missing-stage-receipt:" + stage)
            item = json.loads(receipt.read_text())
            record["stages"].append({"stage": stage, "exit_code": code, "complete": item["complete"], "receipt_sha256": sha(receipt)})
            record["model_session_attempts"] += item["model_session_attempts"]
            record["forward_attempts"] += item["forward_attempts"]
            require(record["model_session_attempts"] <= 1 and record["forward_attempts"] <= 1, "remaining-budget-exceeded")
            require(code == 0 and item["complete"], "incomplete-stage:" + stage)
            before = dict(line.split() for line in item["memory_events_before"].splitlines())
            after = dict(line.split() for line in item["memory_events_after"].splitlines())
            require(all(before[key] == after[key] for key in ("max", "oom", "oom_kill")), "resource-failure-stop")
            child = None
        record["complete"] = True
    except Exception as error:
        record["error_type"], record["error"] = type(error).__name__, str(error)
    finally:
        stop_child()
        ledger = out / "trace-progress.jsonl"
        if ledger.exists():
            rows = [json.loads(line) for line in ledger.read_text().splitlines()]
            record["model_session_attempts"] = max([record["model_session_attempts"], *[row["model_session_attempts"] for row in rows]])
            record["forward_attempts"] = max([record["forward_attempts"], *[row["forward_attempts"] for row in rows]])
        record.update(finished_utc=utc(), memory_events_after=(Path(observed["cgroup_path"]) / "memory.events").read_text())
        write_json(out / "runner-receipt.json", record)
    return 0 if record["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
