#!/usr/bin/env python3
"""Remove only proven FP32-logit narrowing roundtrips in the rejected v2 graph."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path

SOURCE_SHA256 = "5ed93c72b5ea5a5dfb5dac52de68bb8a680b047a5223ad0ea4eefbde2b777a69"


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def describe_type(value):
    tensor = value.type.tensor_type
    return (tensor.elem_type, tuple(d.dim_value if d.HasField("dim_value")
                                   else d.dim_param or None for d in tensor.shape.dim))


def find_cuts(model):
    producers, consumers, names = {}, {}, set()
    for node in model.graph.node:
        if not node.name or node.name in names:
            raise ValueError("ambiguous-node-name")
        names.add(node.name)
        if any(attribute.type in {5, 10} for attribute in node.attribute):
            raise ValueError("nested-graph-not-supported")
        for output in node.output:
            if output in producers:
                raise ValueError("duplicate-value-producer")
            producers[output] = node
        for value in node.input:
            consumers.setdefault(value, []).append(node.name)
    values = [*model.graph.input, *model.graph.output, *model.graph.value_info]
    types = {}
    for value in values:
        descriptor = describe_type(value)
        if value.name in types and types[value.name] != descriptor:
            raise ValueError("conflicting-value-metadata")
        types[value.name] = descriptor
    exported = {value.name for value in model.graph.output}
    cuts = []
    for softmax in model.graph.node:
        if softmax.op_type != "Softmax":
            continue
        try:
            if len(softmax.input) != 1 or len(softmax.output) != 1:
                raise ValueError("softmax-arity")
            up = producers[softmax.input[0]]
            if len(up.input) != 1 or len(up.output) != 1:
                raise ValueError("upcast-arity")
            down = producers[up.input[0]]
            if len(down.input) != 1 or len(down.output) != 1:
                raise ValueError("downcast-arity")
            dot = producers[down.input[0]]
            if len(dot.input) != 2 or len(dot.output) != 1:
                raise ValueError("matmul-arity")
            if any(node.domain for node in (dot, down, up, softmax)):
                raise ValueError("nonstandard-operator-domain")
            if dot.op_type != "MatMul" or down.op_type != "Cast" or up.op_type != "Cast":
                raise ValueError("unexpected-logit-path")
            for node, target in ((down, 10), (up, 1)):
                if (len(node.attribute) != 1 or node.attribute[0].name != "to"
                        or node.attribute[0].type != 2 or node.attribute[0].i != target):
                    raise ValueError("nonexact-generated-cast")
            before, half, restored = (types[dot.output[0]], types[down.output[0]], types[up.output[0]])
            if before[0] != 1 or half[0] != 10 or restored != before or half[1] != before[1]:
                raise ValueError("logit-type-or-shape-mismatch")
            if types[softmax.output[0]] != before:
                raise ValueError("softmax-type-or-shape-mismatch")
            if (consumers[down.output[0]] != [up.name]
                    or consumers[up.output[0]] != [softmax.name]):
                raise ValueError("roundtrip-has-other-consumers")
            if {down.output[0], up.output[0]} & exported:
                raise ValueError("roundtrip-output-is-exported")
            cuts.append({"matmul": dot.name, "softmax": softmax.name,
                         "removed_casts": [down.name, up.name],
                         "removed_values": [down.output[0], up.output[0]],
                         "original_softmax_input": up.output[0],
                         "preserved_fp32_logits": dot.output[0],
                         "dtype": before[0], "shape": list(before[1])})
        except (KeyError, IndexError) as error:
            raise ValueError("missing-logit-path-metadata") from error
    if len(cuts) != 4:
        raise ValueError("expected-exactly-four-logit-roundtrips")
    if len({name for cut in cuts for name in cut["removed_casts"]}) != 8:
        raise ValueError("overlapping-logit-roundtrips")
    return cuts


def prove_only_declared_changes(before, after, cuts):
    removed_nodes = {name for cut in cuts for name in cut["removed_casts"]}
    removed_values = {name for cut in cuts for name in cut["removed_values"]}
    changes = {cut["softmax"]: cut for cut in cuts}
    original_nodes = [node for node in before.graph.node if node.name not in removed_nodes]
    if len(before.graph.node) - len(after.graph.node) != 8 or len(original_nodes) != len(after.graph.node):
        raise ValueError("unexpected-node-count-change")
    for old, actual in zip(original_nodes, after.graph.node, strict=True):
        checked = copy.deepcopy(actual)
        if old.name in changes:
            cut = changes[old.name]
            if checked.input[0] != cut["preserved_fp32_logits"]:
                raise ValueError("wrong-rewired-input")
            checked.input[0] = cut["original_softmax_input"]
        if old.SerializeToString() != checked.SerializeToString():
            raise ValueError("other-node-or-attribute-change")
    original_info = [value for value in before.graph.value_info if value.name not in removed_values]
    if len(original_info) != len(after.graph.value_info):
        raise ValueError("unexpected-metadata-count-change")
    if any(a.SerializeToString() != b.SerializeToString()
           for a, b in zip(original_info, after.graph.value_info, strict=True)):
        raise ValueError("other-intermediate-metadata-change")
    old_rest, new_rest = copy.deepcopy(before), copy.deepcopy(after)
    for model in (old_rest, new_rest):
        del model.graph.node[:]
        del model.graph.value_info[:]
    if old_rest.SerializeToString() != new_rest.SerializeToString():
        raise ValueError("weights-or-other-model-fields-changed")
    return {
        "removed_generated_casts": 8, "rewired_softmax_inputs": 4,
        "all_other_nodes_attributes_order_byte_identical": True,
        "all_initializer_data_types_values_order_byte_identical": True,
        "inputs_outputs_opsets_functions_model_graph_metadata_byte_identical": True,
        "only_unused_removed_cast_value_info_omitted": True,
        "initializer_count": len(before.graph.initializer),
        "unchanged_remainder_sha256": hashlib.sha256(old_rest.SerializeToString()).hexdigest(),
        "cuts": cuts,
    }


def repair(model):
    cuts = find_cuts(model)
    candidate = copy.deepcopy(model)
    removed = {name for cut in cuts for name in cut["removed_casts"]}
    values = {name for cut in cuts for name in cut["removed_values"]}
    changes = {cut["softmax"]: cut for cut in cuts}
    for node in candidate.graph.node:
        if node.name in changes:
            node.input[0] = changes[node.name]["preserved_fp32_logits"]
    nodes = [node for node in candidate.graph.node if node.name not in removed]
    del candidate.graph.node[:]
    candidate.graph.node.extend(nodes)
    metadata = [value for value in candidate.graph.value_info if value.name not in values]
    del candidate.graph.value_info[:]
    candidate.graph.value_info.extend(metadata)
    return candidate, prove_only_declared_changes(model, candidate, cuts)


def main():
    import sys
    import resource
    import onnx
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if sha(args.source) != SOURCE_SHA256:
        raise RuntimeError("rejected-v2-source-mismatch")
    if "onnxruntime" in sys.modules:
        raise RuntimeError("unexpected-runtime-import")
    args.output_dir.mkdir(exist_ok=False)
    source = onnx.load(args.source, load_external_data=False)
    candidate, proof = repair(source)
    onnx.checker.check_model(candidate)
    target = args.output_dir / "official-image-mixed-fp16-fp32-logits.onnx"
    with target.open("xb") as stream:
        stream.write(candidate.SerializeToString())
    if sha(args.source) != SOURCE_SHA256:
        raise RuntimeError("source-changed")
    receipt = {"schema": 1, "source_path": str(args.source), "source_sha256": SOURCE_SHA256,
        "candidate_path": str(target), "candidate_sha256": sha(target), "candidate_bytes": target.stat().st_size,
        "script_sha256": sha(Path(__file__)), "onnx_version": onnx.__version__,
        "model_sessions": 0, "model_forwards": 0, "onnxruntime_imported": "onnxruntime" in sys.modules,
        "structural_checker_passed": True, "numerically_qualified": False,
        "production_activation": False, "proof": proof,
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    with (args.output_dir / "conversion-receipt.json").open("x") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
