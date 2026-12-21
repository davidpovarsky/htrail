#!/usr/bin/env python3
"""Describe the fixed failed-v2 trace graph; metadata only, no model session."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, "/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/deps")
import numpy as np
import onnx
from onnx import numpy_helper

EXPECTED_GRAPH = "146bc73c80725dbaae9efc7a8c3556e8e98c38a9d8c3835a2fef9f9edf6a60c7"


def sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preparation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    preparation_bytes = args.preparation.read_bytes()
    preparation = json.loads(preparation_bytes)
    graph_path = Path(preparation["trace_graph_path"])
    graph_bytes = graph_path.read_bytes()
    if sha_bytes(graph_bytes) != EXPECTED_GRAPH:
        raise RuntimeError("trace-graph-changed")
    model = onnx.load_model_from_string(graph_bytes)
    del graph_bytes
    producers = {value: node for node in model.graph.node for value in node.output}
    initializers = {value.name: value for value in model.graph.initializer}
    selected = preparation["selected"]
    if len(selected) != 76 or sum(row["bytes"] for row in selected) != 10010688:
        raise RuntimeError("output-contract-changed")
    rows, constants = [], {}
    for row in selected:
        node = producers[row["name"]]
        rows.append({"name": row["name"], "node": node.name,
            "domain": node.domain, "op": node.op_type,
            "node_sha256": sha_bytes(node.SerializeToString()),
            "inputs": list(node.input), "outputs": list(node.output),
            "attributes": [{"name": attr.name, "type": attr.type,
                "protobuf_sha256": sha_bytes(attr.SerializeToString())} for attr in node.attribute]})
        for name in node.input:
            if name not in initializers or name in constants:
                continue
            initializer = initializers[name]
            value = numpy_helper.to_array(initializer)
            if value.dtype.kind not in "fiu":
                raise RuntimeError("unexpected-constant-dtype")
            finite = np.isfinite(value)
            finite_values = value[finite]
            constants[name] = {"dtype": str(value.dtype), "shape": list(value.shape),
                "elements": int(value.size), "finite_elements": int(finite.sum()),
                "nan_elements": int(np.isnan(value).sum()),
                "positive_infinity_elements": int(np.isposinf(value).sum()),
                "negative_infinity_elements": int(np.isneginf(value).sum()),
                "minimum_finite": float(finite_values.min()) if finite_values.size else None,
                "maximum_finite": float(finite_values.max()) if finite_values.size else None,
                "protobuf_sha256": sha_bytes(initializer.SerializeToString()),
                "raw_sha256": sha_bytes(value.tobytes(order="C"))}
    result = {"schema": 1, "trace_graph_sha256": EXPECTED_GRAPH,
        "preparation_receipt_sha256": sha_bytes(preparation_bytes),
        "script_sha256": sha_bytes(Path(__file__).read_bytes()),
        "outputs": rows, "initializers": constants,
        "model_sessions": 0, "model_forwards": 0}
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({"outputs": len(rows), "static_inputs": len(constants),
        "output_sha256": sha_bytes(args.output.read_bytes()),
        "model_sessions": 0, "model_forwards": 0}))


if __name__ == "__main__":
    main()
