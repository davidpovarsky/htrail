#!/usr/bin/env python3
"""Read-only ORT schema/import audit. No session construction or model forward."""
from __future__ import annotations

import argparse
from collections import Counter
import importlib
import json
import os
from pathlib import Path
import resource
import time

from diagnose_fp16_zero import (
    bootstrap_graph_tooling, floating_descriptor, graph_core_sha,
    require, sha, utc, verify, write_json,
)
from run_v5_continuation import attest_cgroup


def primitive(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): primitive(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [primitive(v) for v in value]
    raise TypeError("unexpected-registry-metadata-type:" + type(value).__name__)


def schema_row(value):
    names = ("name", "domain", "since_version", "min_input", "max_input",
             "min_output", "max_output", "deprecated")
    return {name: primitive(getattr(value, name)) for name in names if hasattr(value, name)}


def kernel_row(value):
    names = ("op_name", "domain", "provider", "version_range", "type_constraints")
    return {name: primitive(getattr(value, name)) for name in names if hasattr(value, name)}


def nested_nodes(graph, scope="graph"):
    for index, node in enumerate(graph.node):
        yield scope, index, node
        for attribute in node.attribute:
            if attribute.type == 5:  # AttributeProto.GRAPH, no computation.
                yield from nested_nodes(attribute.g, scope + "/" + node.name + "/" + attribute.name)
            elif attribute.type == 10:  # AttributeProto.GRAPHS.
                for child_index, child in enumerate(attribute.graphs):
                    yield from nested_nodes(child, scope + "/" + node.name + "/" + attribute.name + str(child_index))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    require(plan["static_only"] is True and plan["maximum_model_sessions"] == plan["maximum_forwards"] == 0,
            "static-scope")
    require(os.getuid() == os.getgid() == 1002, "runtime-owner")
    require(sha(__file__) == plan["audit_script_sha256"], "audit-source-changed")
    observed = attest_cgroup(plan)
    out = Path(plan["audit_output_dir"])
    out.mkdir(exist_ok=False)
    cg = Path(observed["cgroup_path"])
    result = {"schema": 1, "started_utc": utc(), "plan_sha256": sha(args.plan),
              "audit_source_sha256": sha(__file__), "observed_cgroup": observed,
              "memory_events_before": (cg / "memory.events").read_text(),
              "model_sessions": 0, "model_forwards": 0, "complete": False}
    started = time.monotonic()
    try:
        for item in (plan["reference_plan"], plan["optimized_graph"], plan["frozen_boundaries"]):
            path = Path(item["path"])
            require(path.stat().st_size == item["bytes"] and sha(path) == item["sha256"], "input-proof")
        reference = json.loads(Path(plan["reference_plan"]["path"]).read_text())
        verify(reference)
        result["tooling"] = bootstrap_graph_tooling(reference)
        import onnx
        import onnxruntime as ort
        state = importlib.import_module("onnxruntime.capi._pybind_state")
        native = importlib.import_module("onnxruntime.capi.onnxruntime_pybind11_state")
        result["runtime"] = {"version": ort.__version__, "build_info": ort.get_build_info(),
                             "native_module_path": str(Path(native.__file__).resolve()),
                             "native_module_sha256": sha(native.__file__),
                             "schema_api": hasattr(state, "get_all_operator_schema"),
                             "kernel_api": hasattr(state, "get_all_opkernel_def")}
        require(result["runtime"]["schema_api"] and result["runtime"]["kernel_api"], "registry-api-unavailable")
        schemas = state.get_all_operator_schema()
        kernels = state.get_all_opkernel_def()
        graph_path = Path(plan["optimized_graph"]["path"])
        model = onnx.load(str(graph_path), load_external_data=False)
        require(not any(t.data_location == onnx.TensorProto.EXTERNAL for t in model.graph.initializer),
                "unexpected-external-weights")
        require(not model.functions, "function-local-import-scope-needs-separate-proof")
        imports = {item.domain: item.version for item in model.opset_import}
        require(len(imports) == len(model.opset_import), "duplicate-import-domain")
        nodes = list(nested_nodes(model.graph))
        missing = sorted({node.domain for _, _, node in nodes} - set(imports))
        result["opset_imports"] = imports
        result["missing_domains"] = missing
        result["node_count_including_subgraphs"] = len(nodes)
        result["missing_domain_nodes"] = [
            {"scope": scope, "index": index, "name": node.name, "domain": node.domain,
             "op_type": node.op_type, "inputs": list(node.input), "outputs": list(node.output)}
            for scope, index, node in nodes if node.domain in missing
        ]
        registrations = []
        for domain in missing:
            used = Counter(node.op_type for _, _, node in nodes if node.domain == domain)
            all_domain_schemas = [item for item in schemas if item.domain == domain]
            rows = []
            for op_type, count in sorted(used.items()):
                operator_schemas = [schema_row(item) for item in all_domain_schemas if item.name == op_type]
                operator_kernels = [kernel_row(item) for item in kernels
                                    if item.domain == domain and item.op_name == op_type]
                versions = sorted({item["since_version"] for item in operator_schemas})
                rows.append({"op_type": op_type, "node_count": count, "schemas": operator_schemas,
                             "kernel_definitions": operator_kernels,
                             "registered_schema_versions": versions,
                             "unique_registered_schema_version": versions[0] if len(versions) == 1 else None})
            registrations.append({"domain": domain,
                                  "all_registered_domain_schema_versions": sorted({item.since_version for item in all_domain_schemas}),
                                  "used_operators": rows,
                                  "original_omitted_import_version": None,
                                  "version_limit": "A kernel version interval alone does not identify an omitted opset version."})
        result["missing_domain_registration_metadata"] = registrations
        frozen = json.loads(Path(plan["frozen_boundaries"]["path"]).read_text())
        require(frozen["selected"] == reference["static_shape_proof"]["selected_outputs"], "frozen-selection-changed")
        require(len(frozen["selected"]) == 15 and frozen["total_bytes"] == 2876424, "frozen-selection-count-or-bytes")
        producers = {name: node for node in model.graph.node for name in node.output}
        descriptors = {v.name: d for v in [*model.graph.input, *model.graph.value_info, *model.graph.output]
                       if (d := floating_descriptor(v)) is not None}
        boundary_rows = []
        for item in frozen["selected"]:
            node = producers.get(item["name"])
            descriptor = descriptors.get(item["name"])
            boundary_rows.append({"frozen": item, "has_optimized_producer": node is not None,
                                  "producer": {"name": node.name, "domain": node.domain, "op_type": node.op_type}
                                  if node is not None else None,
                                  "optimized_descriptor": descriptor,
                                  "descriptor_matches_frozen": descriptor == {k: item[k] for k in ("name", "dtype", "shape", "bytes")}
                                  if descriptor is not None else None})
        result["frozen_boundary_survival"] = boundary_rows
        result["surviving_boundary_count"] = sum(row["has_optimized_producer"] for row in boundary_rows)
        result["surviving_expected_bytes"] = sum(row["frozen"]["bytes"] for row in boundary_rows if row["has_optimized_producer"])
        result["graph_core_sha256_excluding_outputs"] = graph_core_sha(model)
        result["source_graph_sha256_after"] = sha(graph_path)
        require(result["source_graph_sha256_after"] == plan["optimized_graph"]["sha256"], "source-graph-file-mutated")
        result["metadata_repair_attempted"] = False
        result["trace_forward_authorized_or_attempted"] = False
        result["complete"] = True
    except Exception as error:
        result["error_type"], result["error"] = type(error).__name__, str(error)
    finally:
        result.update(finished_utc=utc(), wall_seconds=time.monotonic() - started,
                      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      cgroup_memory_peak_bytes=int((cg / "memory.peak").read_text()),
                      memory_events_after=(cg / "memory.events").read_text())
        write_json(out / "registry-audit.json", result)
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
