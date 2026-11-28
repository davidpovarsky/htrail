#!/usr/bin/env python3
"""Prepare one isolated CPU mixed-precision graph; never instantiate a model.

The active graph, runtime environment, prototypes, thresholds and service are
read-only. Numerical, quality and timing qualification is a separate gate.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

ORIGINAL_SHA = "f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f"
CONVERTER_SHA = "db615887c7362c866c2ab7f02aa7e4beac0f28052487079dfe0efb7dd053798d"
ROOT = Path("/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128")
GELU_V2_ROOT = Path("/srv/pureline-poc/quality-20261128/cpu-fp16-gelu-v2-qualification-20261128")
ORIGINAL = Path("/srv/pureline-poc/models/official_mobileclip2_s2_image_encoder.onnx")
KEEP_FLOAT32 = {"BatchNormalization", "Gemm", "MatMul", "ReduceL2", "ReduceMean", "Sigmoid", "Softmax", "Sqrt"}
GELU_TOPOLOGY_SHA = "ae71fab73dd5aa5053c1dc69c8d7c7fbf36066cfa7ee3a27c5fbe7e59108d14e"
GELU_MANIFEST_SHA = "8180a7a2525f2d0d7dbd47958cb53a9f04de5ec802673fc0453ebba380e1dfab"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stable_topological_order(graph):
    """Order inserted Cast nodes without changing any computation or attribute."""
    available = {v.name for v in graph.input} | {v.name for v in graph.initializer}
    remaining = list(graph.node)
    ordered = []
    while remaining:
        ready = [n for n in remaining if all(not name or name in available for name in n.input)]
        if not ready:
            raise ValueError("cycle-or-missing-graph-input")
        ready_ids = {id(n) for n in ready}
        remaining = [n for n in remaining if id(n) not in ready_ids]
        for node in ready:
            available.update(node.output)
        ordered.extend(ready)
    del graph.node[:]
    graph.node.extend(ordered)


def deduplicate_identical_casts(graph):
    """Repair repeated identical Cast outputs emitted by the pinned converter.

    Only an exact input/output/type-equivalent Cast is removable. Conflicting
    writers and every other duplicate operation remain a hard failure.
    """
    writers = {}
    kept = []
    removed = 0
    for node in graph.node:
        duplicate = [writers[name] for name in node.output if name in writers]
        if duplicate:
            previous = duplicate[0]
            same = (len(node.output) == 1 and len(duplicate) == 1
                    and node.op_type == previous.op_type == "Cast"
                    and node.domain == previous.domain
                    and list(node.input) == list(previous.input)
                    and list(node.output) == list(previous.output)
                    and sorted(a.SerializeToString() for a in node.attribute)
                        == sorted(a.SerializeToString() for a in previous.attribute))
            if not same:
                raise ValueError("conflicting-or-non-Cast-duplicate-output")
            removed += 1
            continue
        kept.append(node)
        for name in node.output:
            writers[name] = node
    del graph.node[:]
    graph.node.extend(kept)
    return removed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--attempt", type=int, choices=(1, 2), default=1)
    parser.add_argument("--gelu-fp32-v2", action="store_true",
                        help="Preserve complete exact-original GELU regions as FP32 in a separate compatibility candidate")
    args = parser.parse_args()
    assert len(args.source_commit) == 40 and all(c in "0123456789abcdef" for c in args.source_commit)
    assert os.getuid() == 1002
    output_root = GELU_V2_ROOT if args.gelu_fp32_v2 else ROOT
    output = output_root / ("official-image-mixed-fp16-gelu-fp32-v2.onnx" if args.gelu_fp32_v2
                            else "official-image-mixed-fp16-v1.onnx")
    receipt = output_root / ("conversion-receipt.json" if args.attempt == 1 else "conversion-receipt-02.json")
    assert output_root.is_dir()
    assert not output.exists() and not receipt.exists()
    record = {
        "schema": 1,
        "source_commit": args.source_commit,
        "attempt": args.attempt,
        "script_sha256": sha(Path(__file__)),
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "One fixed mixed-precision graph preparation, not model qualification",
        "image_calls": 0,
        "model_sessions": 0,
        "production_activation": False,
        "active_environment_mutation": False,
        "threshold_or_prompt_change": False,
        "compatibility_repair": "complete-original-gelu-fp32" if args.gelu_fp32_v2 else None,
        "original_model_sha256": sha(ORIGINAL),
    }
    try:
        assert record["original_model_sha256"] == ORIGINAL_SHA
        sys.path.insert(0, str(ROOT / "deps"))
        import onnx
        from onnxruntime.capi import _pybind_state
        from onnxruntime.transformers import float16

        assert onnx.__version__ == "1.17.0"
        assert importlib.metadata.version("onnxruntime") == "1.27.0"
        assert sha(Path(float16.__file__)) == CONVERTER_SHA
        original = onnx.load(str(ORIGINAL), load_external_data=False)
        original_gelu = None
        if args.gelu_fp32_v2:
            from gelu_fp32_groups import (
                normalize_graph, discover_gelu_groups, verify_complete_fp32_groups,
                plan_internal_roundtrip_repair, apply_internal_roundtrip_repair,
            )
            original_snapshot = normalize_graph(original.graph, onnx)
            original_gelu = discover_gelu_groups(original_snapshot, expected_erf_count=54)
            assert original_gelu["topology_sha256"] == GELU_TOPOLOGY_SHA
            topology_path = output_root / "original-gelu-topology.json"
            assert not topology_path.exists()
            topology_path.write_text(json.dumps(original_gelu, indent=2) + "\n")
            assert sha(topology_path) == GELU_MANIFEST_SHA
            record["original_gelu"] = {
                "path": str(topology_path), "sha256": sha(topology_path),
                "topology_sha256": original_gelu["topology_sha256"],
                "group_count": original_gelu["group_count"],
                "arithmetic_node_count": original_gelu["arithmetic_node_count"],
                "blocked_node_count": len(original_gelu["node_block_list"]),
            }
        ops = set(n.op_type for n in original.graph.node)
        registered = collections.defaultdict(set)
        for kernel in _pybind_state.get_all_opkernel_def():
            if kernel.provider == "CPUExecutionProvider" and kernel.op_name in ops:
                for values in kernel.type_constraints.values():
                    registered[kernel.op_name].update(values)
        unsupported = {op for op, types in registered.items() if "tensor(float16)" not in types}
        assert unsupported == KEEP_FLOAT32
        assert all(not initializer.external_data for initializer in original.graph.initializer)
        assert all(attribute.type not in (onnx.AttributeProto.GRAPH, onnx.AttributeProto.GRAPHS)
                   for node in original.graph.node for attribute in node.attribute)
        block = sorted(set(float16.DEFAULT_OP_BLOCK_LIST) | KEEP_FLOAT32)
        record["conversion"] = {
            "onnx": onnx.__version__, "onnxruntime": "1.27.0",
            "converter_sha256": CONVERTER_SHA,
            "keep_io_types": True, "op_block_list": block,
            "minimum_positive_value": 5.960464477539063e-8,
            "maximum_finite_value": 65504.0,
            "force_fp16_initializers": False,
            "shape_inference_enabled": True,
            "stable_topological_order_only": True,
            "node_block_list": original_gelu["node_block_list"] if original_gelu else [],
        }
        candidate = float16.convert_float_to_float16(
            original, min_positive_val=5.960464477539063e-8,
            max_finite_val=65504.0, keep_io_types=True,
            disable_shape_infer=False, op_block_list=block,
            force_fp16_initializers=False,
            node_block_list=original_gelu["node_block_list"] if original_gelu else None,
        )
        record["identical_cast_duplicates_removed"] = deduplicate_identical_casts(candidate.graph)
        stable_topological_order(candidate.graph)
        onnx.checker.check_model(candidate)
        if original_gelu is not None:
            # Blocking isolated nodes is insufficient if the converter inserts
            # a half-precision cast between adjacent blocked nodes. Re-infer
            # actual types and reject any incomplete FP32 region before saving.
            cast_pins = {dtype: hashlib.sha256(onnx.helper.make_attribute("to", dtype).SerializeToString()).hexdigest()
                         for dtype in (onnx.TensorProto.FLOAT, onnx.TensorProto.FLOAT16)}
            repair, _ = plan_internal_roundtrip_repair(
                original_snapshot, normalize_graph(candidate.graph, onnx), original_gelu, cast_pins)
            repair_path = output_root / "gelu-internal-roundtrip-repair.json"
            assert not repair_path.exists()
            repair_path.write_text(json.dumps(repair, indent=2) + "\n")
            apply_internal_roundtrip_repair(candidate.graph, repair)
            stable_topological_order(candidate.graph)
            record["gelu_internal_cast_repair"] = {
                "path": str(repair_path), "sha256": sha(repair_path), "repair_sha256": repair["repair_sha256"],
                "original_internal_edges_rewired": len(repair["rewires"]),
                "dead_converter_casts_removed": len(repair["removed_cast_nodes"]),
                "shared_casts_retained": len(repair["retained_shared_cast_names"]),
            }
            candidate = onnx.shape_inference.infer_shapes(candidate, check_type=True, strict_mode=True)
            verified_gelu = verify_complete_fp32_groups(
                original_snapshot, normalize_graph(candidate.graph, onnx), original_gelu)
            audit_path = output_root / "candidate-gelu-fp32-audit.json"
            assert not audit_path.exists()
            audit_path.write_text(json.dumps(verified_gelu, indent=2) + "\n")
            record["candidate_gelu_audit"] = {
                "path": str(audit_path), "sha256": sha(audit_path),
                "all_original_gelu_activations_float32": True,
                "group_count": verified_gelu["group_count"],
            }
            onnx.checker.check_model(candidate)
        assert len(candidate.graph.input) == len(candidate.graph.output) == 1
        for value, expected_shape in [(candidate.graph.input[0], [1, 3, 256, 256]),
                                      (candidate.graph.output[0], [1, 512])]:
            assert value.type.tensor_type.elem_type == onnx.TensorProto.FLOAT
            assert [d.dim_value for d in value.type.tensor_type.shape.dim] == expected_shape
        temporary = output.with_suffix(".tmp")
        onnx.save(candidate, str(temporary))
        temporary.replace(output)
        record["candidate"] = {
            "path": str(output), "sha256": sha(output), "bytes": output.stat().st_size,
            "ops": dict(collections.Counter(n.op_type for n in candidate.graph.node)),
            "initializer_types": dict(collections.Counter(onnx.TensorProto.DataType.Name(v.data_type)
                                                           for v in candidate.graph.initializer)),
            "structural_checker_passed": True,
        }
        assert sha(ORIGINAL) == ORIGINAL_SHA
        record["outcome"] = "PREPARED_NOT_QUALIFIED"
    except Exception as error:
        record["outcome"] = "FAIL"
        record["error_type"] = type(error).__name__
        record["error"] = str(error)
    finally:
        record["finished_utc"] = datetime.now(timezone.utc).isoformat()
        receipt.write_text(json.dumps(record, indent=2) + "\n")
    return 0 if record["outcome"] == "PREPARED_NOT_QUALIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
