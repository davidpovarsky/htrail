"""Recognize complete exact-ERF GELU regions without using node-name heuristics.

Topology discovery is pure Python. Normalizing an ONNX graph reads protobufs
only; this module never creates a runtime session or invokes an image model.
"""
from __future__ import annotations

import hashlib
import json
import math
import struct

FLOAT = 1  # ONNX TensorProto.FLOAT (float32).


def require(value, reason):
    if not value:
        raise ValueError(reason)


def float32_hex(value):
    return struct.pack("<f", value).hex()


def normalize_graph(graph, onnx):
    """Keep topology, scalar bits and attribute hashes; never retain weight data."""
    from onnx import numpy_helper
    def scalar(tensor):
        if tensor.data_type != FLOAT or math.prod(tensor.dims) != 1:
            return None
        array = numpy_helper.to_array(tensor)
        require(array.size == 1, "unexpected-scalar-size")
        bits = array.astype("<f4", copy=False).tobytes()
        return {"dtype": FLOAT, "shape": list(tensor.dims), "float32_hex": bits.hex(),
                "tensor_sha256": hashlib.sha256(tensor.SerializeToString()).hexdigest()}
    nodes = []
    for index, node in enumerate(graph.node):
        attrs = [attribute.SerializeToString() for attribute in node.attribute]
        view = {"index": index, "name": node.name, "op_type": node.op_type, "domain": node.domain,
                "inputs": list(node.input), "outputs": list(node.output),
                "attributes_sha256": hashlib.sha256(b"".join(sorted(attrs))).hexdigest(),
                "has_subgraphs": any(a.type in (onnx.AttributeProto.GRAPH, onnx.AttributeProto.GRAPHS)
                                     for a in node.attribute)}
        if node.op_type == "Constant":
            attributes = [a for a in node.attribute if a.name == "value" and a.type == onnx.AttributeProto.TENSOR]
            if len(attributes) == 1:
                view["scalar"] = scalar(attributes[0].t)
        if node.op_type == "Cast":
            targets = [a.i for a in node.attribute if a.name == "to" and a.type == onnx.AttributeProto.INT]
            if len(targets) == 1:
                view["cast_to"] = targets[0]
        nodes.append(view)
    values = {value.name: value.type.tensor_type.elem_type
              for value in list(graph.input) + list(graph.output) + list(graph.value_info)
              if value.type.HasField("tensor_type")}
    initializers = {}
    for value in graph.initializer:
        values[value.name] = value.data_type
        candidate = scalar(value)
        if candidate is not None:
            initializers[value.name] = candidate
    for node in nodes:
        if node.get("scalar") is not None and len(node["outputs"]) == 1:
            values[node["outputs"][0]] = node["scalar"]["dtype"]
    return {"nodes": nodes, "scalar_initializers": initializers, "tensor_types": values,
            "graph_inputs": [value.name for value in graph.input],
            "graph_outputs": [value.name for value in graph.output]}


def discover_gelu_groups(snapshot, expected_erf_count=54):
    """Recognize x*0.5*(1+erf(x/sqrt(2))), with commutative Add/Mul layouts.

    Every Erf must belong to exactly one complete region. Scalar literals must
    have the exact original float32 bits; approximations and partial/branching
    internal paths fail closed. Shared constants outside a region are allowed
    and identified so conversion must preserve their types explicitly.
    """
    nodes = snapshot["nodes"]
    by_name = {}
    writers = {}
    consumers = {}
    constants = dict(snapshot["scalar_initializers"])
    for node in nodes:
        require(node["name"] and node["name"] not in by_name, "empty-or-duplicate-node-name")
        require(not node.get("has_subgraphs"), "nested-graph-not-qualified")
        by_name[node["name"]] = node
        for value in node["outputs"]:
            require(value and value not in writers, "empty-or-multiply-written-tensor")
            writers[value] = node
        for value in set(node["inputs"]):
            if value:
                consumers.setdefault(value, []).append(node)
        if node.get("scalar") is not None:
            require(node["op_type"] == "Constant" and len(node["outputs"]) == 1, "scalar-producer-not-constant")
            constants[node["outputs"][0]] = node["scalar"]
    graph_outputs = set(snapshot["graph_outputs"])

    def operation(node, kind, arity):
        require(node is not None and node["op_type"] == kind and node["domain"] in ("", "ai.onnx"),
                "unexpected-operator:" + kind)
        require(len(node["inputs"]) == arity and len(node["outputs"]) == 1, "unexpected-arity:" + kind)
        return node

    def only_consumer(value, kind):
        matches = consumers.get(value, [])
        require(len(matches) == 1 and value not in graph_outputs, "branching-or-exported-internal-tensor")
        return operation(matches[0], kind, 1 if kind == "Erf" else 2)

    def other(node, value):
        require(node["inputs"].count(value) == 1, "ambiguous-repeated-operand")
        return next(item for item in node["inputs"] if item != value)

    def scalar_is(value, number):
        item = constants.get(value)
        return bool(item is not None and item["dtype"] == FLOAT and
                    math.prod(item["shape"]) == 1 and item["float32_hex"] == float32_hex(number))

    erfs = [node for node in nodes if node["op_type"] == "Erf"]
    require(type(expected_erf_count) is int and expected_erf_count > 0 and len(erfs) == expected_erf_count,
            "unqualified-erf-count")
    groups = []
    arithmetic_owned = set()
    for erf in erfs:
        operation(erf, "Erf", 1)
        division = operation(writers.get(erf["inputs"][0]), "Div", 2)
        source, divisor = division["inputs"]
        require(scalar_is(divisor, math.sqrt(2)), "gelu-divisor-is-not-exact-float32-sqrt2")
        require(source not in constants, "gelu-source-is-a-literal")
        require(source in writers or source in snapshot["graph_inputs"], "gelu-source-unresolved")
        require(only_consumer(division["outputs"][0], "Erf")["name"] == erf["name"], "wrong-erf-consumer")
        addition = only_consumer(erf["outputs"][0], "Add")
        one = other(addition, erf["outputs"][0])
        require(scalar_is(one, 1.0), "gelu-addend-is-not-exact-float32-one")
        multiplication = only_consumer(addition["outputs"][0], "Mul")
        operand = other(multiplication, addition["outputs"][0])
        if operand == source:
            tail = only_consumer(multiplication["outputs"][0], "Mul")
            half = other(tail, multiplication["outputs"][0])
            require(scalar_is(half, .5), "gelu-scale-is-not-exact-float32-half")
            multiplications = [multiplication, tail]
            layout = "multiply-input-then-half"
        elif scalar_is(operand, .5):
            half = operand
            tail = only_consumer(multiplication["outputs"][0], "Mul")
            require(other(tail, multiplication["outputs"][0]) == source, "gelu-tail-source-mismatch")
            multiplications = [multiplication, tail]
            layout = "multiply-half-then-input"
        else:
            half_input = operation(writers.get(operand), "Mul", 2)
            require(source in half_input["inputs"], "gelu-pre-scaled-source-mismatch")
            half = other(half_input, source)
            require(scalar_is(half, .5), "gelu-pre-scale-is-not-exact-float32-half")
            require(only_consumer(operand, "Mul")["name"] == multiplication["name"], "gelu-pre-scale-is-shared")
            tail = multiplication
            multiplications = [half_input, multiplication]
            layout = "pre-scale-input-by-half"
        arithmetic = [division, erf, addition, *multiplications]
        names = {node["name"] for node in arithmetic}
        require(len(names) == 5 and not names & arithmetic_owned, "overlapping-gelu-arithmetic")
        arithmetic_owned.update(names)
        constant_records = []
        for role, value in (("sqrt2", divisor), ("one", one), ("half", half)):
            producer = writers.get(value)
            require(producer is None or (producer["op_type"] == "Constant" and producer["domain"] in ("", "ai.onnx")),
                    "gelu-scalar-producer-not-qualified")
            constant_records.append({"role": role, "tensor": value, "node": producer["name"] if producer else None,
                                     "scalar": constants[value],
                                     "outside_consumer_nodes": sorted(node["name"] for node in consumers.get(value, [])
                                                                      if node["name"] not in names)})
        group = {"erf_node": erf["name"], "source_tensor": source, "output_tensor": tail["outputs"][0],
                 "layout": layout, "arithmetic_nodes": sorted(arithmetic, key=lambda node: node["index"]),
                 "constants": constant_records}
        group["group_sha256"] = hashlib.sha256(json.dumps(group, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        groups.append(group)
    block = sorted(arithmetic_owned | {item["node"] for group in groups for item in group["constants"] if item["node"]})
    proof = {"schema": 1, "erf_count": len(erfs), "group_count": len(groups),
             "arithmetic_node_count": len(arithmetic_owned), "node_block_list": block, "groups": groups,
             "all_erf_nodes_covered": True, "model_sessions": 0, "model_calls": 0}
    proof["topology_sha256"] = hashlib.sha256(json.dumps(proof, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return proof


def verify_complete_fp32_groups(original, converted, proof):
    """Reject partial FP32 node blocking or a hidden FP16 inter-node round trip.

    Candidate node ports may be renamed by the converter, but each original
    internal arithmetic edge must remain direct. Boundary source casts are
    allowed only when all uses have the same origin and conversion sequence.
    Scalar constants must remain original float32 bits, without a half cast.
    """
    by_name = {node["name"]: node for node in converted["nodes"]}
    original_by_name = {node["name"]: node for node in original["nodes"]}
    require(len(by_name) == len(converted["nodes"]), "candidate-duplicate-node-name")
    writers = {}
    for node in converted["nodes"]:
        for index, value in enumerate(node["outputs"]):
            require(value not in writers, "candidate-duplicate-tensor-writer")
            writers[value] = (node, index)
    original_writers = {value: (node["name"], index) for node in original["nodes"]
                        for index, value in enumerate(node["outputs"])}
    types = converted["tensor_types"]
    converted_initializers = converted["scalar_initializers"]

    def boundary_origin(value, original_value):
        # No arithmetic substitution can be hidden behind the source boundary.
        casts = []
        seen = set()
        while value != original_value:
            require(value not in seen, "candidate-boundary-cycle")
            seen.add(value)
            producer = writers.get(value)
            require(producer is not None, "candidate-source-origin-missing")
            node, index = producer
            if (node["name"], index) == original_writers.get(original_value):
                return {"origin": original_value, "casts": list(reversed(casts))}
            require(node["op_type"] == "Cast" and node["domain"] in ("", "ai.onnx") and
                    len(node["inputs"]) == len(node["outputs"]) == 1 and node.get("cast_to") in (FLOAT, 10),
                    "candidate-source-arithmetic-or-unknown-cast")
            require(types.get(node["inputs"][0]) in (FLOAT, 10) and types.get(value) == node["cast_to"],
                    "candidate-source-cast-type-unverified")
            casts.append({"from": types.get(node["inputs"][0]), "to": node["cast_to"]})
            value = node["inputs"][0]
        return {"origin": original_value, "casts": list(reversed(casts))}

    checked = []
    for group in proof["groups"]:
        original_nodes = {node["name"]: node for node in group["arithmetic_nodes"]}
        internal_outputs = {value: (node["name"], index) for node in group["arithmetic_nodes"]
                            for index, value in enumerate(node["outputs"])}
        constants = {item["tensor"]: item for item in group["constants"]}
        boundaries = []
        for name, old in original_nodes.items():
            current = by_name.get(name)
            require(current is not None and current["op_type"] == old["op_type"] and current["domain"] == old["domain"] and
                    current["attributes_sha256"] == old["attributes_sha256"], "candidate-activation-operation-changed")
            require(len(current["inputs"]) == len(old["inputs"]) and len(current["outputs"]) == len(old["outputs"]),
                    "candidate-activation-arity-changed")
            require(all(types.get(value) == FLOAT for value in current["inputs"] + current["outputs"]),
                    "candidate-activation-not-completely-float32")
            for original_input, current_input in zip(old["inputs"], current["inputs"], strict=True):
                if original_input in internal_outputs:
                    producer_name, producer_index = internal_outputs[original_input]
                    require(current_input == by_name[producer_name]["outputs"][producer_index],
                            "candidate-internal-cast-or-topology-change")
                elif original_input in constants:
                    expected = constants[original_input]
                    if expected["node"] is None:
                        require(current_input == original_input, "candidate-initializer-scalar-remapped")
                        scalar = converted_initializers.get(current_input)
                    else:
                        constant = by_name.get(expected["node"])
                        original_constant = original_by_name[expected["node"]]
                        require(constant is not None and constant["op_type"] == "Constant" and
                                constant["outputs"] == [current_input] and
                                constant["domain"] == original_constant["domain"] and
                                constant["attributes_sha256"] == original_constant["attributes_sha256"],
                                "candidate-scalar-cast-or-producer-changed")
                        scalar = constant.get("scalar")
                    require(scalar == expected["scalar"], "candidate-scalar-is-not-original-float32")
                else:
                    require(original_input == group["source_tensor"], "unexpected-activation-external-input")
                    boundaries.append(boundary_origin(current_input, original_input))
        require(boundaries and all(item == boundaries[0] for item in boundaries), "candidate-source-precision-paths-differ")
        checked.append({"erf_node": group["erf_node"], "original_group_sha256": group["group_sha256"],
                        "source_boundary": boundaries[0], "all_arithmetic_inputs_outputs_float32": True,
                        "original_scalar_constants_preserved": True, "internal_half_round_trips": 0})
    require(len(checked) == proof["erf_count"], "candidate-incomplete-erf-coverage")
    return {"schema": 1, "groups": checked, "group_count": len(checked),
            "all_original_gelu_activations_float32": True, "model_sessions": 0, "model_calls": 0}
