#!/usr/bin/env python3
"""Isolated, maximum-three-forward zero-input diagnosis; never a product runtime."""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
MODEL_HASHES = {
    "fp32": "f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f",
    "candidate": "5ed93c72b5ea5a5dfb5dac52de68bb8a680b047a5223ad0ea4eefbde2b777a69",
}
PHASES = ("static", "fp32", "candidate", "instrumented")
MAX_OUTPUT_BYTES = 16 * 1024 * 1024
MAX_OUTPUTS = 16
TOOLING_ROOT = Path("/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/deps")


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def write_json(path, value):
    with Path(path).open("x") as handle:
        json.dump(value, handle, indent=2, allow_nan=False)
        handle.write("\n")


def dependency_inventory(root):
    """Pin importable files and distribution metadata; never traverse test models."""
    result = []
    for base, directories, names in os.walk(root):
        relative = Path(base).relative_to(root)
        if relative.parts == ("onnx", "backend", "test"):
            directories[:] = [name for name in directories if name != "data"]
        for name in sorted(names):
            path = Path(base) / name
            if not (path.suffix in {".py", ".pyi", ".pyc", ".so", ".pyd", ".dll", ".dylib"}
                    or relative.parts and relative.parts[0] == "onnx-1.17.0.dist-info"):
                continue
            require(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()), "dependency-symlink")
            result.append({"path": str(path.relative_to(root)), "bytes": path.stat().st_size, "sha256": sha(path)})
    return sorted(result, key=lambda row: row["path"])


def bootstrap_graph_tooling(plan):
    """Expose the converter's existing ONNX package only in this diagnostic process."""
    import importlib.metadata
    import numpy as np
    import onnxruntime as ort
    def identity(module):
        path = Path(module.__file__).resolve()
        require(not path.is_relative_to(TOOLING_ROOT.resolve()), "runtime-module-shadowed")
        return {"path": str(path), "sha256": sha(path), "version": module.__version__}
    before = {"numpy": identity(np), "onnxruntime": identity(ort)}
    require(ort.__version__ == "1.27.0", "onnxruntime-version-changed")
    proof = plan["dependency_manifest"]
    path = Path(proof["path"])
    require(path.stat().st_size == proof["bytes"] and sha(path) == proof["sha256"], "dependency-manifest-changed")
    inventory = json.loads(path.read_text())
    require(inventory["root"] == str(TOOLING_ROOT), "tooling-directory-changed")
    expected_top = ["bin", "onnx", "onnx-1.17.0.dist-info"]
    require(inventory["top_level_entries"] == expected_top and
            sorted(p.name for p in TOOLING_ROOT.iterdir()) == expected_top, "unexpected-shadowing-tooling-entry")
    require(dependency_inventory(TOOLING_ROOT) == inventory["files"], "tooling-source-inventory-changed")
    if str(TOOLING_ROOT) not in sys.path:
        sys.path.insert(0, str(TOOLING_ROOT))
    import onnx
    require(Path(onnx.__file__).resolve() == TOOLING_ROOT / "onnx/__init__.py", "unexpected-onnx-source")
    distribution = importlib.metadata.distribution("onnx")
    metadata = Path(distribution.locate_file("onnx-1.17.0.dist-info/METADATA")).resolve()
    require(metadata == TOOLING_ROOT / "onnx-1.17.0.dist-info/METADATA", "unexpected-onnx-distribution")
    require(onnx.__version__ == distribution.version == "1.17.0", "onnx-version-changed")
    require(sys.modules["numpy"] is np and sys.modules["onnxruntime"] is ort, "runtime-module-object-replaced")
    after = {"numpy": identity(np), "onnxruntime": identity(ort)}
    require(before == after, "numpy-or-ort-shadowed-by-tooling")
    return {"dependency_manifest_sha256": proof["sha256"], "importable_files_verified": len(inventory["files"]),
            "onnx_path": str(Path(onnx.__file__).resolve()), "onnx_source_sha256": sha(onnx.__file__),
            "onnx_version": onnx.__version__, "distribution_metadata_path": str(metadata),
            "distribution_metadata_sha256": sha(metadata), "runtime_modules_before": before,
            "runtime_modules_after": after, "runtime_modules_unchanged": True,
            "package_install_or_active_environment_mutation": False}


def verify(plan):
    require(type(plan.get("schema")) is int and plan["schema"] == 1, "schema")
    require(type(plan["maximum_model_sessions"]) is type(plan["maximum_forwards"]) is int and
            plan["maximum_model_sessions"] == plan["maximum_forwards"] == 3, "fixed-budget")
    require(plan["maximum_selected_output_bytes"] == MAX_OUTPUT_BYTES, "fixed-output-byte-cap")
    require(plan["maximum_selected_outputs"] == MAX_OUTPUTS, "fixed-output-count-cap")
    require(set(plan["models"]) == set(MODEL_HASHES), "fixed-model-membership")
    require(Path(plan["source_worktree"]).resolve() / "tools/filter-quality" == HERE, "source-root")
    require(sha(__file__) == plan["script_sha256"], "source-changed")
    for role, item in plan["models"].items():
        require(item["sha256"] == MODEL_HASHES[role], "unapproved-model")
    for item in [*plan["file_proofs"], *plan["models"].values()]:
        path = Path(item["path"])
        require(path.stat().st_size == item["bytes"] and sha(path) == item["sha256"], "file-proof:" + str(path))


def output_summary(value):
    import numpy as np
    array = np.asarray(value)
    require(array.dtype in (np.float16, np.float32, np.float64), "non-floating-observation")
    finite = np.isfinite(array)
    values = array[finite].astype(np.float64)
    all_finite = bool(finite.all())
    norm = float(np.linalg.norm(values)) if all_finite else None
    return {
        "dtype": str(array.dtype), "shape": list(array.shape), "bytes": array.nbytes,
        "elements": array.size, "finite_count": int(finite.sum()),
        "nan_count": int(np.isnan(array).sum()),
        "positive_infinity_count": int(np.isposinf(array).sum()),
        "negative_infinity_count": int(np.isneginf(array).sum()),
        "finite_zero_count": int(np.logical_and(finite, array == 0).sum()),
        "all_finite": all_finite, "norm_l2_float64": norm,
        "finite_min": float(values.min()) if values.size else None,
        "finite_max": float(values.max()) if values.size else None,
        "zero_norm": bool(all_finite and norm == 0),
        "finite_positive_norm": bool(all_finite and norm is not None and norm > 0),
        "raw_tensor_sha256": hashlib.sha256(array.tobytes(order="C")).hexdigest(),
    }


def floating_descriptor(value_info):
    tensor = value_info.type.tensor_type
    if tensor.elem_type not in (1, 10) or not tensor.HasField("shape"):
        return None
    shape = []
    for dim in tensor.shape.dim:
        if not dim.HasField("dim_value") or dim.dim_value <= 0:
            return None
        shape.append(int(dim.dim_value))
    if not shape:
        shape = []  # A scalar is one element.
    count = math.prod(shape)
    return {"name": value_info.name, "dtype": int(tensor.elem_type), "shape": shape,
            "bytes": count * (4 if tensor.elem_type == 1 else 2)}


def bounded_outputs(rows):
    require(0 < len(rows) <= MAX_OUTPUTS, "selected-output-count")
    names = set()
    total = 0
    for row in rows:
        require(row["name"] not in names, "duplicate-selected-output")
        names.add(row["name"])
        require(type(row["dtype"]) is int and row["dtype"] in (1, 10), "selected-output-type")
        require(all(type(x) is int and x > 0 for x in row["shape"]), "selected-output-shape")
        size = math.prod(row["shape"]) * (4 if row["dtype"] == 1 else 2)
        require(type(row["bytes"]) is int and size == row["bytes"], "selected-output-size")
        total += size
    require(total <= MAX_OUTPUT_BYTES, "selected-output-byte-cap")
    return total


def architecture_scope(name):
    if "/visual/trunk/stem/" in name:
        return "stem"
    match = re.search(r"/visual/trunk/stages\.([0-3])/", name)
    if match:
        return "stage-" + match.group(1)
    if "/visual/trunk/final_conv/" in name:
        return "final-convolution"
    return None


def choose_boundaries(nodes, descriptors, final_name):
    """Freeze stage endpoints from architecture/topology before any zero forward."""
    last_by_scope = {}
    by_output = {}
    for index, node in enumerate(nodes):
        for name in node["outputs"]:
            require(name not in by_output, "duplicate-producer")
            by_output[name] = (index, node)
        if node["op_type"] in ("Constant", "Cast"):
            continue
        scope = architecture_scope(node["name"])
        for name in node["outputs"]:
            if name not in descriptors:
                continue
            row = dict(descriptors[name], producer=node["name"], op_type=node["op_type"],
                       topological_index=index, selection_reason=scope or "terminal-normalization")
            if row["bytes"] > MAX_OUTPUT_BYTES:
                continue
            if scope:
                last_by_scope[scope] = row
    require(final_name in descriptors and final_name in by_output, "missing-final-descriptor")
    # Preserve the entire terminal normalization chain, including narrowing Casts.
    # This is a topology rule fixed before inference, independent of output values.
    pending, seen, terminal = [final_name], set(), []
    allowed = {"Cast", "Div", "ReduceL2", "Clip", "Expand", "Gemm"}
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        if name not in by_output:
            continue  # Initializers and graph inputs are covered by static auditing.
        index, node = by_output[name]
        if node["op_type"] not in allowed:
            continue  # Integer Shape/Constant helpers are not numeric stage outputs.
        require(name in descriptors, "unknown-terminal-shape-or-type:" + name)
        terminal.append(dict(descriptors[name], producer=node["name"], op_type=node["op_type"],
                             topological_index=index, selection_reason="final-normalization-dependency"))
        if node["op_type"] != "Gemm":
            pending.extend(node["inputs"])
    require(any(row["op_type"] == "Gemm" for row in terminal), "terminal-gemm-not-reached")
    require(any(row["op_type"] == "ReduceL2" for row in terminal), "terminal-l2-not-reached")
    bounded_outputs(terminal)
    unique = {item["name"]: item for item in terminal}
    # Terminal dependencies take priority. Earlier architecture endpoints fill the
    # remaining fixed count/byte budget; omitted stages are recorded separately.
    for row in sorted(last_by_scope.values(), key=lambda x: x["topological_index"]):
        proposed = list(unique.values()) + ([] if row["name"] in unique else [row])
        if len(proposed) <= MAX_OUTPUTS and sum(x["bytes"] for x in proposed) <= MAX_OUTPUT_BYTES:
            unique[row["name"]] = row
    ordered = sorted(unique.values(), key=lambda x: (x["topological_index"], x["name"]))
    bounded_outputs(ordered)
    return ordered


def graph_core_sha(model):
    """Hash every model byte except the graph output declarations; restore exactly."""
    saved = [value.SerializeToString(deterministic=True) for value in model.graph.output]
    try:
        model.graph.ClearField("output")
        return hashlib.sha256(model.SerializeToString(deterministic=True)).hexdigest()
    finally:
        for value in saved:
            model.graph.output.add().ParseFromString(value)


def computation_sha_without_intermediate_info(model):
    """Static inference may enrich value_info, but no other model byte may change."""
    saved = [value.SerializeToString(deterministic=True) for value in model.graph.value_info]
    try:
        model.graph.ClearField("value_info")
        return hashlib.sha256(model.SerializeToString(deterministic=True)).hexdigest()
    finally:
        for value in saved:
            model.graph.value_info.add().ParseFromString(value)


def exact_broadcast_shape(left, right):
    require(all(type(x) is int and x > 0 for x in [*left, *right]), "unknown-or-nonpositive-broadcast-dimension")
    width = max(len(left), len(right))
    a, b = [1] * (width - len(left)) + left, [1] * (width - len(right)) + right
    result = []
    for x, y in zip(a, b, strict=True):
        require(x == y or x == 1 or y == 1, "incompatible-expand-broadcast")
        result.append(max(x, y))
    return result


def prove_expand_boundary_shapes(model, onnx):
    """Read-only metadata proof for exact Expand(data, Shape(known_tensor))."""
    before_core = computation_sha_without_intermediate_info(model)
    enriched = onnx.shape_inference.infer_shapes(model, check_type=True, strict_mode=True, data_prop=True)
    require(computation_sha_without_intermediate_info(enriched) == before_core,
            "shape-inference-changed-computation-or-input-output-contract")
    raw_info = {v.name: v for v in [*model.graph.input, *model.graph.value_info, *model.graph.output]}
    raw = {name: d for name, v in raw_info.items() if (d := floating_descriptor(v)) is not None}
    inferred = {v.name: d for v in [*enriched.graph.input, *enriched.graph.value_info, *enriched.graph.output]
                if (d := floating_descriptor(v)) is not None}
    writers = {name: node for node in model.graph.node for name in node.output}
    additions, proofs = {}, []
    opset = next(x.version for x in model.opset_import if x.domain in ("", "ai.onnx"))
    schema = onnx.defs.get_schema("Expand", opset, "")
    require(schema.inputs[0].type_str == schema.outputs[0].type_str == "T" and
            schema.inputs[1].type_str == "tensor(int64)", "unexpected-expand-schema")
    for node in model.graph.node:
        if node.op_type != "Expand":
            continue
        require(node.domain in ("", "ai.onnx") and len(node.input) == 2 and len(node.output) == 1 and
                not node.attribute, "unsupported-expand-contract")
        shape_node = writers.get(node.input[1])
        require(shape_node is not None and shape_node.op_type == "Shape" and
                shape_node.domain in ("", "ai.onnx") and len(shape_node.input) == 1 and
                len(shape_node.output) == 1 and not shape_node.attribute, "expand-target-is-not-exact-full-Shape")
        require(node.input[0] in raw and shape_node.input[0] in raw, "expand-input-dimensions-not-statically-known")
        data, target_source = raw[node.input[0]], raw[shape_node.input[0]]
        shape = exact_broadcast_shape(data["shape"], target_source["shape"])
        name = node.output[0]
        descriptor = {"name": name, "dtype": data["dtype"], "shape": shape,
                      "bytes": math.prod(shape) * (4 if data["dtype"] == 1 else 2)}
        declared_type = int(raw_info[name].type.tensor_type.elem_type) if name in raw_info else 0
        require(declared_type in (0, descriptor["dtype"]), "expand-output-type-contradicts-input-T")
        if name in inferred:
            require(inferred[name] == descriptor, "onnx-inference-and-exact-expand-proof-disagree")
        if name in raw:
            require(raw[name] == descriptor, "existing-expand-descriptor-conflict")
        else:
            additions[name] = descriptor
        proofs.append({"expand_node": node.name, "expand_output": name,
                       "shape_node": shape_node.name, "shape_source_tensor": shape_node.input[0],
                       "shape_source_descriptor": target_source, "expand_data_descriptor": data,
                       "raw_output_descriptor": raw.get(name), "onnx_inferred_descriptor": inferred.get(name),
                       "proved_descriptor": descriptor, "expand_schema_since_version": schema.since_version,
                       "type_proof": "Expand preserves its input type parameter T",
                       "dimension_proof": "Exact multidirectional broadcast with full Shape of statically known input",
                       "metadata_only": True})
    require(bool(proofs), "expected-final-expand-not-found")
    proof = {"schema": 1, "check_type": True, "strict_mode": True, "data_prop": True,
             "unchanged_computation_sha256_excluding_only_intermediate_value_info": before_core,
             "source_model_unchanged": True, "shape_proofs": proofs,
             "descriptor_additions_only": sorted(additions), "model_sessions": 0, "model_calls": 0}
    del enriched
    gc.collect()
    return additions, proof


def static_graph_audit(plan, out):
    import onnx
    import numpy as np
    import onnxruntime as ort
    from onnx import numpy_helper
    audits = {}
    for role in ("fp32", "candidate"):
        model = onnx.load(plan["models"][role]["path"], load_external_data=False)
        require(not any(x.data_location == onnx.TensorProto.EXTERNAL for x in model.graph.initializer),
                "unexpected-external-weights")
        floating = []
        for tensor in model.graph.initializer:
            if tensor.data_type in (onnx.TensorProto.FLOAT, onnx.TensorProto.FLOAT16, onnx.TensorProto.DOUBLE):
                array = numpy_helper.to_array(tensor)
                item = output_summary(array)
                item.update(name=tensor.name, kind="initializer")
                # Small values are metadata about fixed public weights, not image inputs.
                if array.size <= 8 and item["all_finite"]:
                    item["small_values"] = array.reshape(-1).astype(float).tolist()
                floating.append(item)
        for node in model.graph.node:
            for attribute in node.attribute:
                if attribute.type == onnx.AttributeProto.TENSOR and attribute.t.data_type in (1, 10, 11):
                    array = numpy_helper.to_array(attribute.t)
                    item = output_summary(array)
                    item.update(name=node.name + ":" + attribute.name, kind="node-tensor-attribute")
                    if array.size <= 8 and item["all_finite"]:
                        item["small_values"] = array.reshape(-1).astype(float).tolist()
                    floating.append(item)
        descriptors = {v.name: d for v in [*model.graph.input, *model.graph.value_info, *model.graph.output]
                       if (d := floating_descriptor(v)) is not None}
        shape_proof = None
        if role == "candidate":
            additions, shape_proof = prove_expand_boundary_shapes(model, onnx)
            # Preserve all already-known descriptors so architecture selection is unchanged.
            require(not set(additions) & set(descriptors), "shape-proof-replaces-existing-descriptor")
            descriptors.update(additions)
            write_json(out / "candidate.boundary-shape-proof.json", shape_proof)
        nodes = [{"name": n.name, "op_type": n.op_type, "domain": n.domain,
                  "inputs": list(n.input), "outputs": list(n.output)} for n in model.graph.node]
        normalization = []
        for index, node in enumerate(nodes):
            if node["op_type"] in {"Cast", "Div", "Gemm", "ReduceL2", "ReduceMean", "Sqrt", "Clip", "Expand", "BatchNormalization", "Softmax"}:
                normalization.append(dict(node, topological_index=index,
                                          known_inputs=[descriptors.get(x) for x in node["inputs"]],
                                          known_outputs=[descriptors.get(x) for x in node["outputs"]]))
        audit = {"role": role, "source_sha256": sha(plan["models"][role]["path"]),
                 "node_count": len(nodes), "floating_tensors": floating,
                 "all_stored_floats_finite": all(x["all_finite"] for x in floating),
                 "normalization_nodes": normalization,
                 "type_information_limit": "Missing original intermediate descriptors remain unknown; no dtype is guessed."}
        if role == "candidate":
            require(len(model.graph.output) == 1 and model.graph.output[0].name == "embedding", "fixed-output")
            selection = choose_boundaries(nodes, descriptors, "embedding")
            available_scopes = {architecture_scope(n["name"]) for n in nodes} - {None}
            selected_scopes = {row["selection_reason"] for row in selection}
            write_json(out / "frozen-boundaries.json", {"schema": 1, "selected": selection,
                       "total_bytes": bounded_outputs(selection), "selection_before_any_forward": True,
                       "omitted_architecture_scopes": sorted(available_scopes - selected_scopes),
                       "scope": "Architecture endpoints and terminal normalization, not exhaustive earliest-node proof."})
            audit["selected_boundaries"] = selection
            audit["gelu_audit_sha256"] = plan["gelu_audit_sha256"]
            audit["boundary_shape_proof"] = shape_proof
        write_json(out / (role + ".static.json"), audit)
        audits[role] = {"node_count": len(nodes), "floating_tensors": len(floating),
                        "all_stored_floats_finite": audit["all_stored_floats_finite"]}
        del model, floating, normalization, nodes, descriptors
        gc.collect()
    return {"graphs": audits, "onnx_version": onnx.__version__, "onnxruntime_version": ort.__version__,
            "runtime_build_info": ort.get_build_info(), "available_providers": ort.get_available_providers(),
            "model_sessions": 0, "forward_attempts": 0}


def load_session(model_path, metadata, optimized_path=None):
    import onnxruntime as ort
    from local_image_filter.inference.onnx_session import OnnxSession
    original_options = ort.SessionOptions
    if optimized_path is not None:
        require(not optimized_path.exists(), "optimized-artifact-already-exists")
        def options_with_serialization():
            options = original_options()
            options.optimized_model_filepath = str(optimized_path)
            return options
        # Process-local diagnostic hook; the pinned constructor sets all compute options.
        ort.SessionOptions = options_with_serialization
    try:
        session = OnnxSession(Path(model_path), ["CPUExecutionProvider"], 1, 1, metadata)
    finally:
        ort.SessionOptions = original_options
    options = session.session.get_session_options()
    require(session.session.get_providers() == ["CPUExecutionProvider"], "provider-changed")
    require(options.intra_op_num_threads == options.inter_op_num_threads == 1, "threads-changed")
    require(options.execution_mode == ort.ExecutionMode.ORT_SEQUENTIAL, "execution-mode-changed")
    require(options.graph_optimization_level == ort.GraphOptimizationLevel.ORT_ENABLE_ALL, "optimization-changed")
    require(options.enable_mem_pattern and options.enable_cpu_mem_arena, "allocator-option-changed")
    return session


def instrument_graph(out):
    import onnx
    source = out / "candidate.optimized.onnx"
    selection = json.loads((out / "frozen-boundaries.json").read_text())["selected"]
    model = onnx.load(str(source), load_external_data=False)
    require(not any(x.data_location == onnx.TensorProto.EXTERNAL for x in model.graph.initializer),
            "optimized-external-weights")
    producers = {name for node in model.graph.node for name in node.output}
    selected = [row for row in selection if row["name"] in producers]
    skipped = [row for row in selection if row["name"] not in producers]
    require(any(row["name"] == "embedding" for row in selected), "optimized-final-output-missing")
    bounded_outputs(selected)
    before_core = graph_core_sha(model)
    existing = {v.name for v in model.graph.output}
    added = []
    for row in selected:
        if row["name"] not in existing:
            model.graph.output.append(onnx.helper.make_tensor_value_info(row["name"], row["dtype"], row["shape"]))
            added.append(row["name"])
    require(graph_core_sha(model) == before_core, "instrumentation-changed-computation")
    require(set(x.name for x in model.graph.output) == {x["name"] for x in selected}, "unexpected-exported-output")
    path = out / "candidate.selected-boundaries.onnx"
    require(not path.exists(), "instrumented-artifact-already-exists")
    onnx.checker.check_model(model, full_check=False)
    onnx.save(model, str(path))
    proof = {"source_optimized_sha256": sha(source), "instrumented_sha256": sha(path),
             "unchanged_core_sha256": before_core, "selected": selected, "skipped_after_optimization": skipped,
             "added_output_names": added, "selected_output_bytes": bounded_outputs(selected),
             "all_nodes_initializers_attributes_inputs_metadata_unchanged": True}
    write_json(out / "instrumentation-proof.json", proof)
    del model
    gc.collect()
    return path, proof


def run_phase(plan, phase, out):
    import resource
    from run_v5_continuation import attest_cgroup
    observed = attest_cgroup(plan)
    events_path = Path(observed["cgroup_path"]) / "memory.events"
    record = {"schema": 1, "phase": phase, "started_utc": utc(), "complete": False,
              "model_session_attempts": 0, "model_sessions": 0, "forward_attempts": 0,
              "forward_returns": 0, "image_calls": 0, "source_script_sha256": sha(__file__),
              "plan_sha256": plan["observed_plan_sha256"], "observed_cgroup": observed,
              "memory_events_before": events_path.read_text()}
    started = time.monotonic()
    try:
        verify(plan)
        from runtime_contract import prepare_runtime
        prepare_runtime()
        record["tooling"] = bootstrap_graph_tooling(plan)
        if phase == "static":
            record.update(static_graph_audit(plan, out))
        else:
            import numpy as np
            metadata = next(x for x in json.loads(Path(plan["runtime_manifest"]).read_text())["models"]
                            if x["role"] == "mobileCLIP2")
            optimized_path = out / "candidate.optimized.onnx" if phase == "candidate" else None
            proof = None
            if phase == "instrumented":
                model_path, proof = instrument_graph(out)
                record["instrumentation_proof"] = proof
                require(bool(proof["added_output_names"]), "no-surviving-extra-boundary-no-third-forward")
                metadata = None
            else:
                model_path = Path(plan["models"][phase]["path"])
            record["model_session_attempts"] += 1
            load_started = time.perf_counter()
            session = load_session(model_path, metadata, optimized_path)
            record["model_sessions"] += 1
            record["session_load_wall_ms"] = (time.perf_counter() - load_started) * 1000
            record["session"] = session.describe()
            options = session.session.get_session_options()
            record["session_options"] = {"intra_op_threads": options.intra_op_num_threads,
                                         "inter_op_threads": options.inter_op_num_threads,
                                         "optimization": str(options.graph_optimization_level),
                                         "execution": str(options.execution_mode),
                                         "enable_mem_pattern": options.enable_mem_pattern,
                                         "enable_cpu_mem_arena": options.enable_cpu_mem_arena,
                                         "optimized_model_filepath": options.optimized_model_filepath}
            require(len(session.inputs) == 1 and session.inputs[0].name == "image" and
                    session.inputs[0].shape == [1, 3, 256, 256] and session.inputs[0].type == "tensor(float)",
                    "input-contract-changed")
            if proof is not None:
                expected = {x["name"]: x for x in proof["selected"]}
                require(set(x.name for x in session.outputs) == set(expected), "instrumented-output-membership")
                for value in session.outputs:
                    row = expected[value.name]
                    require(value.shape == row["shape"] and value.type == ("tensor(float)" if row["dtype"] == 1 else "tensor(float16)"),
                            "instrumented-output-metadata-changed")
            else:
                expected = {"embedding": {"dtype": 1, "shape": [1, 512], "bytes": 2048}}
            tensor = np.zeros((1, 3, 256, 256), dtype=np.float32)
            record["input_sha256"] = hashlib.sha256(tensor.tobytes()).hexdigest()
            require(plan["input"] == {"kind": "all-zero", "shape": [1, 3, 256, 256],
                                      "dtype": "float32", "bytes": 786432,
                                      "sha256": record["input_sha256"]}, "declared-zero-input-mismatch")
            names = list(expected)
            record["forward_attempts"] += 1
            wall, cpu = time.perf_counter(), time.process_time()
            outputs = session.run({"image": tensor}, names)  # Exactly one call in this phase.
            record["forward_returns"] += 1
            record["forward_wall_ms"] = (time.perf_counter() - wall) * 1000
            record["forward_cpu_ms"] = (time.process_time() - cpu) * 1000
            require(len(outputs) == len(names), "output-count")
            summaries = []
            for name, value in zip(names, outputs, strict=True):
                array = np.asarray(value)
                want = expected[name]
                require(list(array.shape) == want["shape"] and array.nbytes == want["bytes"] and
                        array.dtype == (np.float32 if want["dtype"] == 1 else np.float16), "actual-output-contract")
                summary = output_summary(array)
                summary["name"] = name
                summaries.append(summary)
                # Both final raw 512-vectors are retained even when invalid.
                if name == "embedding":
                    raw = out / (phase + ".embedding.npy")
                    require(not raw.exists(), "raw-output-exists")
                    np.save(raw, array, allow_pickle=False)
                    record["embedding_file_sha256"] = sha(raw)
            record["outputs"] = summaries
            final = next(x for x in summaries if x["name"] == "embedding")
            record["finite_positive_norm"] = final["finite_positive_norm"]
            if optimized_path is not None:
                require(optimized_path.is_file(), "optimized-model-not-serialized")
                record["optimized_model_sha256"] = sha(optimized_path)
            if proof is not None:
                previous = json.loads((out / "candidate.json").read_text())
                previous_final = next(x for x in previous["outputs"] if x["name"] == "embedding")
                record["instrumentation_reproduced_exact_final_bytes"] = (
                    final["raw_tensor_sha256"] == previous_final["raw_tensor_sha256"])
                rank = {x["name"]: x["topological_index"] for x in proof["selected"]}
                ordered = sorted(summaries, key=lambda x: rank[x["name"]])
                record["first_observed_nonfinite_boundary"] = next((x["name"] for x in ordered if not x["all_finite"]), None)
                record["zero_norm_boundaries"] = [x["name"] for x in ordered if x["zero_norm"]]
                record["interpretation_limit"] = "Selected boundaries only; zero intermediate activations may be valid. A changed final output invalidates causal attribution to the original execution."
        record["complete"] = True
    except Exception as error:
        record["error_type"], record["error"] = type(error).__name__, str(error)
    finally:
        record.update(finished_utc=utc(), wall_seconds=time.monotonic() - started,
                      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      memory_events_after=events_path.read_text())
        write_json(out / (phase + ".json"), record)
    return 0 if record["complete"] else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--approved-cpu-slot")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    plan["observed_plan_sha256"] = sha(args.plan)
    require(plan.get("prepared_for_review_only") is False, "approved-opt-in-copy-required")
    require(os.getuid() == os.getgid() == 1002, "runtime-owner-required")
    require(not os.environ.get("PURELINE_RUNTIME_ROOT") and not os.environ.get("PURELINE_CLASSIFIER_SOURCE"), "runtime-override")
    if args.phase:
        require(os.environ.get("PURELINE_ZERO_DIAG_CHILD_PLAN") == plan["observed_plan_sha256"], "bounded-supervisor-required")
        return run_phase(plan, args.phase, Path(plan["output_dir"]))
    require(bool(args.approved_cpu_slot), "explicit-root-cpu-slot-required")
    from run_v5_continuation import attest_cgroup
    observed = attest_cgroup(plan)
    verify(plan)
    out = Path(plan["output_dir"])
    out.mkdir(exist_ok=False)
    record = {"schema": 1, "started_utc": utc(), "plan_sha256": plan["observed_plan_sha256"],
              "cpu_slot": args.approved_cpu_slot, "observed_cgroup": observed, "phases": [],
              "model_session_attempts": 0, "forward_attempts": 0, "image_calls": 0,
              "production_activation": False, "precision_variant_change": False, "complete": False}
    deadline = time.monotonic() + 115
    child = None
    def stop_child():
        nonlocal child
        if child is not None and child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=2)
            except ProcessLookupError:
                pass
    def stop(signum, frame):
        stop_child()
        raise RuntimeError("supervisor-signal-" + str(signum))
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               PURELINE_ZERO_DIAG_CHILD_PLAN=plan["observed_plan_sha256"])
    try:
        for phase in PHASES:
            if phase == "candidate":
                reference = json.loads((out / "fp32.json").read_text())
                require(reference["finite_positive_norm"], "reference-zero-output-invalid-stop")
            if phase == "instrumented":
                candidate = json.loads((out / "candidate.json").read_text())
                if candidate["finite_positive_norm"]:
                    record["instrumentation_skipped"] = "Candidate zero failure did not reproduce; no retry."
                    break
            remaining = deadline - time.monotonic()
            require(remaining > 0, "overall-deadline")
            with (out / (phase + ".log")).open("x") as log:
                child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--plan", str(args.plan.resolve()), "--phase", phase],
                                         cwd=plan["source_worktree"], env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                code = child.wait(timeout=min(35, remaining))
            receipt_path = out / (phase + ".json")
            require(receipt_path.is_file(), "missing-phase-receipt:" + phase)
            value = json.loads(receipt_path.read_text())
            record["model_session_attempts"] += value["model_session_attempts"]
            record["forward_attempts"] += value["forward_attempts"]
            record["phases"].append({"phase": phase, "exit_code": code, "complete": value["complete"], "receipt_sha256": sha(receipt_path)})
            require(record["model_session_attempts"] <= 3 and record["forward_attempts"] <= 3, "diagnostic-budget-exceeded")
            require(code == 0 and value["complete"], "incomplete-phase:" + phase)
            before = dict(line.split() for line in value["memory_events_before"].splitlines())
            after = dict(line.split() for line in value["memory_events_after"].splitlines())
            require(all(before[x] == after[x] for x in ("max", "oom", "oom_kill")), "resource-failure-stop")
            child = None
        record["complete"] = True
    except Exception as error:
        record["error_type"], record["error"] = type(error).__name__, str(error)
    finally:
        stop_child()
        record["finished_utc"] = utc()
        record["memory_events_after"] = (Path(observed["cgroup_path"]) / "memory.events").read_text()
        write_json(out / "runner-receipt.json", record)
    return 0 if record["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
