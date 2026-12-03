#!/usr/bin/env python3
"""Add only fixed output observations to the already rejected repaired graph."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
import resource
import sys

sys.path.insert(0, "/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/deps")
import onnx

SOURCE_SHA = "51511518ea12ae94edc589d42b9ffad23478b3f79655939858ac46c193a76ab5"
INVENTORY_SHA = "bd586fbc456809962fa2bc3eebab9e049db0620f80d4b35ccaf963195284d3d4"


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def core(model):
    outputs = [copy.deepcopy(value) for value in model.graph.output]
    del model.graph.output[:]
    digest = hashlib.sha256(model.SerializeToString()).hexdigest()
    model.graph.output.extend(outputs)
    return digest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if sha(args.inventory) != INVENTORY_SHA:
        raise RuntimeError("fixed-inventory-changed")
    inventory = json.loads(args.inventory.read_text())
    source = Path(inventory["graph_path"])
    if sha(source) != SOURCE_SHA or inventory["graph_sha256"] != SOURCE_SHA:
        raise RuntimeError("preserved-rejected-candidate-changed")
    if args.output_dir.exists():
        raise RuntimeError("output-directory-already-exists")
    rows = inventory["proposed_selected_outputs"]
    if (len(rows) != 65 or sum(row["bytes"] for row in rows) != 12460040
            or sum(row["bytes"] for row in rows) > 12582912):
        raise RuntimeError("fixed-output-budget-changed")
    model = onnx.load(source, load_external_data=False)
    if len(model.graph.node) != 1124 or len(model.graph.initializer) != 456:
        raise RuntimeError("source-structure-changed")
    if [value.name for value in model.graph.output] != ["embedding"]:
        raise RuntimeError("source-embedding-declaration-changed")
    embedding = copy.deepcopy(model.graph.output[0])
    embedding_bytes = embedding.SerializeToString()
    original_core = core(model)
    value_info_digest = hashlib.sha256(b"".join(value.SerializeToString()
                                                for value in model.graph.value_info)).hexdigest()
    producers = {name: node for node in model.graph.node for name in node.output}
    for row in rows:
        if hashlib.sha256(producers[row["name"]].SerializeToString()).hexdigest() != row["node_sha256"]:
            raise RuntimeError("checkpoint-producer-changed")
    del model.graph.output[:]
    for row in rows:
        model.graph.output.append(copy.deepcopy(embedding) if row["name"] == "embedding"
            else onnx.helper.make_tensor_value_info(row["name"], row["dtype"], row["shape"]))
    if core(model) != original_core:
        raise RuntimeError("non-output-graph-field-changed")
    if hashlib.sha256(b"".join(value.SerializeToString()
            for value in model.graph.value_info)).hexdigest() != value_info_digest:
        raise RuntimeError("existing-value-info-changed")
    if next(value for value in model.graph.output
            if value.name == "embedding").SerializeToString() != embedding_bytes:
        raise RuntimeError("original-embedding-declaration-changed")
    onnx.checker.check_model(model)
    args.output_dir.mkdir()
    target = args.output_dir / "candidate.repaired-checkpoints.onnx"
    with target.open("xb") as stream:
        stream.write(model.SerializeToString())
    if sha(source) != SOURCE_SHA:
        raise RuntimeError("source-mutated-during-preparation")
    receipt = {"schema": 1, "source_path": str(source), "source_sha256": SOURCE_SHA,
        "inventory_path": str(args.inventory), "inventory_sha256": INVENTORY_SHA,
        "script_sha256": sha(Path(__file__)), "instrumented_graph_path": str(target),
        "instrumented_graph_sha256": sha(target), "instrumented_graph_bytes": target.stat().st_size,
        "outputs": rows, "expected_output_count": 65, "expected_tensor_bytes": 12460040,
        "maximum_tensor_bytes": 12582912, "model_sessions": 0, "model_forwards": 0,
        "graph_arithmetic_changes": 0, "precision_changes": False, "onnx_checker_passed": True,
        "proof": {"only_graph_output_annotations_changed": True,
            "all_other_graph_fields_nodes_attributes_initializers_opsets_byte_identical": True,
            "original_embedding_declaration_byte_identical": True,
            "all_existing_value_info_byte_identical": True,
            "core_sha256_excluding_only_graph_outputs": original_core,
            "value_info_sha256": value_info_digest, "node_count": 1124, "initializer_count": 456},
        "ru_maxrss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    if "onnxruntime" in sys.modules:
        raise RuntimeError("unexpected-model-runtime-import")
    with (args.output_dir / "preparation-receipt.json").open("x") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
    print(json.dumps({key: value for key, value in receipt.items() if key != "outputs"}))


if __name__ == "__main__":
    main()
