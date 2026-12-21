#!/usr/bin/env python3
"""Stream ONNX metadata without loading weight payloads or rewriting a graph."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import resource
import sys
sys.path.insert(0, "/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/deps")
import onnx
from onnx import numpy_helper

GRAPH_SHA = "51511518ea12ae94edc589d42b9ffad23478b3f79655939858ac46c193a76ab5"


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            value.update(block)
    return value.hexdigest()


def varint(stream):
    value = 0
    for index in range(10):
        byte = stream.read(1)
        if not byte:
            raise ValueError("truncated-protobuf-varint")
        part = byte[0]
        value |= (part & 127) << (7 * index)
        if not part & 128:
            return value
    raise ValueError("oversized-protobuf-varint")


def fields(stream, end):
    while stream.tell() < end:
        key = varint(stream)
        number, wire = key >> 3, key & 7
        if not number:
            raise ValueError("invalid-protobuf-field")
        if wire == 0:
            start = stream.tell()
            varint(stream)
            stop = stream.tell()
        elif wire in (1, 5):
            start = stream.tell()
            stop = start + {1: 8, 5: 4}[wire]
        elif wire == 2:
            size = varint(stream)
            start, stop = stream.tell(), stream.tell() + size
        else:
            raise ValueError("unsupported-protobuf-wire-kind")
        if stop > end:
            raise ValueError("protobuf-field-crosses-message-boundary")
        yield number, wire, start, stop
        stream.seek(stop)
    if stream.tell() != end:
        raise ValueError("protobuf-message-boundary")


def payload(stream, start, stop, maximum=1048576):
    if stop - start > maximum:
        raise ValueError("unexpected-large-metadata")
    stream.seek(start)
    data = stream.read(stop - start)
    if len(data) != stop - start:
        raise ValueError("truncated-protobuf-payload")
    return data


def tensor_header(stream, start, end):
    stream.seek(start)
    answer = {"dims": []}
    descriptor = onnx.TensorProto.DESCRIPTOR.fields_by_name
    for number, wire, first, last in fields(stream, end):
        if number == descriptor["name"].number:
            if wire != 2:
                raise ValueError("initializer-name-wire")
            answer["name"] = payload(stream, first, last).decode("utf-8")
        elif number == descriptor["data_type"].number:
            if wire != 0:
                raise ValueError("initializer-type-wire")
            stream.seek(first)
            answer["dtype"] = varint(stream)
        elif number == descriptor["dims"].number:
            stream.seek(first)
            if wire == 0:
                answer["dims"].append(varint(stream))
            elif wire == 2:
                while stream.tell() < last:
                    answer["dims"].append(varint(stream))
            else:
                raise ValueError("initializer-dimension-wire")
        # All raw, typed and external weight-data fields are skipped by seek.
    if "name" not in answer or "dtype" not in answer:
        raise ValueError("initializer-header-incomplete")
    return answer


def typed(value):
    tensor = value.type.tensor_type
    return {"dtype": tensor.elem_type, "shape": [
        dim.dim_value if dim.HasField("dim_value") else dim.dim_param or None
        for dim in tensor.shape.dim]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sha(args.graph) != GRAPH_SHA:
        raise RuntimeError("retained-repaired-graph-changed")
    if args.output.exists():
        raise RuntimeError("inventory-output-exists")
    nodes, types, initializers = [], {}, {}
    graph_number = onnx.ModelProto.DESCRIPTOR.fields_by_name["graph"].number
    graph_fields = onnx.GraphProto.DESCRIPTOR.fields_by_name
    with args.graph.open("rb") as stream:
        graph_count = 0
        for number, wire, start, end in fields(stream, args.graph.stat().st_size):
            if number != graph_number:
                continue
            if wire != 2:
                raise ValueError("graph-wire")
            graph_count += 1
            stream.seek(start)
            for item, kind, first, last in fields(stream, end):
                if item == graph_fields["node"].number:
                    node = onnx.NodeProto()
                    node.ParseFromString(payload(stream, first, last))
                    nodes.append(node)
                elif item in {graph_fields[name].number for name in ("input", "output", "value_info")}:
                    value = onnx.ValueInfoProto()
                    value.ParseFromString(payload(stream, first, last))
                    descriptor = typed(value)
                    if value.name in types and types[value.name] != descriptor:
                        raise ValueError("conflicting-value-info")
                    types[value.name] = descriptor
                elif item == graph_fields["initializer"].number:
                    header = tensor_header(stream, first, last)
                    if header["name"] in initializers:
                        raise ValueError("duplicate-initializer-header")
                    initializers[header["name"]] = header
    if graph_count != 1 or len(initializers) != 456:
        raise RuntimeError("unexpected-graph-or-initializer-count")
    producers = {name: node for node in nodes for name in node.output}
    node_by_name = {node.name: node for node in nodes}

    def describe(name):
        node = producers[name]
        return {"name": name, **types[name], "producer": node.name,
            "op": node.op_type, "domain": node.domain, "inputs": list(node.input),
            "node_sha256": hashlib.sha256(node.SerializeToString()).hexdigest(),
            "initializer_inputs": {value: initializers[value] for value in node.input
                                   if value in initializers}}

    def shape_vector(name, history, depth=0):
        if depth > 12:
            raise ValueError("shape-program-depth")
        node = producers[name]
        attributes = {a.name:onnx.helper.get_attribute_value(a) for a in node.attribute}
        if node.op_type == "Constant":
            if set(attributes) != {"value"}:
                raise ValueError("shape-constant-attribute")
            tensor = attributes["value"]
            if tensor.data_type not in {6,7} or math.prod(tensor.dims) > 16:
                raise ValueError("shape-constant-type-size")
            answer = list(map(int,numpy_helper.to_array(tensor).reshape(-1)))
        elif node.op_type == "Shape":
            if attributes or len(node.input) != 1:
                raise ValueError("shape-operator-attributes")
            answer = list(types[node.input[0]]["shape"])
            if not all(type(value) is int and value > 0 for value in answer):
                raise ValueError("symbolic-shape-source")
        elif node.op_type == "Slice":
            if attributes or len(node.input) not in {4,5}:
                raise ValueError("shape-slice-form")
            values = shape_vector(node.input[0],history,depth+1)
            starts = shape_vector(node.input[1],history,depth+1)
            ends = shape_vector(node.input[2],history,depth+1)
            axes = shape_vector(node.input[3],history,depth+1)
            steps = shape_vector(node.input[4],history,depth+1) if len(node.input)==5 else [1]
            if axes != [0] or len(starts)!=1 or len(ends)!=1 or steps != [1]:
                raise ValueError("shape-slice-not-one-dimensional")
            answer = values[slice(starts[0],ends[0],1)]
        elif node.op_type == "Concat":
            if attributes != {"axis":0}:
                raise ValueError("shape-concat-axis")
            answer = [value for parent in node.input for value in shape_vector(parent,history,depth+1)]
        else:
            raise ValueError("unsupported-shape-program-operator:"+node.op_type)
        history.append({"name":name,"operator":node.name,"op":node.op_type,
            "node_sha256":hashlib.sha256(node.SerializeToString()).hexdigest(),"computed_integer_vector":answer})
        return answer

    suffixes = [
        "norm/BatchNormalization_output_0_cast_to_fp16", "norm/BatchNormalization_output_0",
        "token_mixer/qkv/MatMul_output_0_cast_to_fp16", "token_mixer/qkv/MatMul_output_0",
        "token_mixer/MatMul_output_0_cast_to_fp16",
        "token_mixer/Softmax_output_0_cast_to_fp16",
        "token_mixer/proj/MatMul_output_0_cast_to_fp16",
        "Add_output_0", "mlp/conv/conv/Conv_output_0", "mlp/fc1/Conv_output_0",
        "mlp/act/Mul_1_output_0_cast_to_fp16", "mlp/fc2/Conv_output_0", "Add_1_output_0",
    ]
    selected, shape_proofs, resolved_qkv = [], [], {}
    for block in range(4):
        prefix = f"/visual/trunk/stages.3/blocks/blocks.{block}/"
        logit = prefix + "token_mixer/MatMul_output_0_cast_to_fp16"
        softmax = producers[prefix + "token_mixer/Softmax_output_0_cast_to_fp16"]
        if list(softmax.input) != [logit] or types[logit]["dtype"] != 1:
            raise RuntimeError("retained-logit-repair-edge-changed")
        for suffix in suffixes:
            name = prefix + suffix
            row = describe(name)
            if suffix == "token_mixer/qkv/MatMul_output_0_cast_to_fp16":
                # Prove its symbolic dimensions through its following exact
                # [1,64,3,20,32] reshape and [640,1920] MatMul weight.
                after_cast = producers[prefix + "token_mixer/qkv/MatMul_output_0"]
                reshape = producers[prefix + "token_mixer/Reshape_1_output_0"]
                assert after_cast.op_type == "Cast" and list(after_cast.input) == [name]
                assert reshape.op_type == "Reshape" and reshape.input[0] == after_cast.output[0]
                reshape_shape = types[reshape.output[0]]["shape"]
                weight = initializers[producers[name].input[1]]
                assert reshape_shape == [1,64,3,20,32] and weight["dims"] == [640,1920] and weight["dtype"] == 1
                assert row["dtype"] == 1 and len(row["shape"]) == 3 and row["shape"][-1] == 1920
                # The MatMul leading axes equal the pre-existing fixed
                # Reshape/Transpose of norm[1,640,8,8]; record their exact nodes.
                norm = types[prefix+"norm/BatchNormalization_output_0"]
                assert norm == {"dtype":10,"shape":[1,640,8,8]}
                chain = [node_by_name[prefix + key] for key in (
                    "token_mixer/Reshape", "token_mixer/Transpose",
                    "token_mixer/Transpose_output_0_cast_to_fp32_node")]
                assert [node.op_type for node in chain] == ["Reshape","Transpose","Cast"]
                assert chain[0].input[0] == prefix+"norm/BatchNormalization_output_0"
                assert chain[1].input[0] == chain[0].output[0] and chain[2].input[0] == chain[1].output[0]
                assert producers[name].input[0] == chain[2].output[0]
                transpose = {a.name:onnx.helper.get_attribute_value(a) for a in chain[1].attribute}
                assert transpose == {"perm":[0,2,1]}
                shape_program=[]
                requested=shape_vector(chain[0].input[1],shape_program)
                assert requested==[1,640,-1]
                norm_elements=math.prod(norm["shape"])
                assert norm_elements==1*640*8*8 and norm_elements%(1*640)==0
                flattened=[1,640,norm_elements//640]
                transposed=[flattened[axis]for axis in transpose["perm"]]
                assert transposed==[1,64,640] and transposed[-1]==weight["dims"][0]
                derived=[*transposed[:-1],weight["dims"][1]]
                assert derived==[1,64,1920]
                resolved_qkv[name]=derived
                proof={"name":name,"declared_shape":row["shape"],"derived_shape":[1,64,1920],
                    "following_reshape_shape":reshape_shape,"matmul_weight":weight,
                    "fixed_norm_descriptor":norm,"shape_program":shape_program,
                    "requested_reshape_vector":requested,"resolved_reshape":flattened,"resolved_transpose":transposed,
                    "chain_node_sha256":{n.name:hashlib.sha256(n.SerializeToString()).hexdigest() for n in chain},
                    "following_cast_sha256":hashlib.sha256(after_cast.SerializeToString()).hexdigest(),
                    "following_reshape_sha256":hashlib.sha256(reshape.SerializeToString()).hexdigest()}
                shape_proofs.append(proof)
                row["shape"]=derived
            elif suffix=="token_mixer/qkv/MatMul_output_0":
                cast=producers[name]
                parent=prefix+"token_mixer/qkv/MatMul_output_0_cast_to_fp16"
                assert cast.op_type=="Cast" and list(cast.input)==[parent]
                assert {a.name:onnx.helper.get_attribute_value(a)for a in cast.attribute}=={"to":10}
                assert row["dtype"]==10 and len(row["shape"])==3 and row["shape"][-1]==1920
                row["shape"]=resolved_qkv[parent]
                shape_proofs.append({"name":name,"derived_shape":row["shape"],"rule":"Exact Cast to FP16 preserves the proved FP32 QKV shape",
                    "parent":parent,"node_sha256":hashlib.sha256(cast.SerializeToString()).hexdigest()})
            if not all(type(value) is int and value > 0 for value in row["shape"]):
                raise RuntimeError("unproved-checkpoint-shape")
            row["bytes"] = math.prod(row["shape"]) * {1:4,10:2}[row["dtype"]]
            selected.append(row)
    extras = []
    for node in nodes:
        if "/visual/trunk/final_conv/" in node.name or node.name in {
                "/visual/trunk/head/fc/Gemm", "/ReduceL2", "/Clip", "/Expand", "/Div", "graph_output_cast0"}:
            for name in node.output:
                if name in types:
                    extras.append(describe(name))
    additional_names=[
        "/visual/trunk/stages.2/blocks/blocks.23/Add_output_0",
        "/visual/trunk/final_conv/reparam_conv/Conv_output_0",
        "/visual/trunk/final_conv/se/Mul_output_0",
        "/visual/trunk/final_conv/act/Mul_1_output_0_cast_to_fp16",
        "/visual/trunk/final_conv/act/Mul_1_output_0",
        "/visual/trunk/head/fc/Gemm_output_0_cast_to_fp16",
        "/visual/trunk/head/fc/Gemm_output_0",
        "/visual/trunk/head/fc/Gemm_output_0_cast_to_fp32",
        "/ReduceL2_output_0_cast_to_fp16","/ReduceL2_output_0",
        "/Clip_output_0","graph_output_cast_0","embedding"]
    all_selected=list(selected)
    for name in additional_names:
        row=describe(name)
        assert all(type(value)is int and value>0 for value in row["shape"])
        row["bytes"]=math.prod(row["shape"])*{1:4,10:2}[row["dtype"]]
        all_selected.append(row)
    positions={value:index for index,node in enumerate(nodes)for value in node.output}
    all_selected.sort(key=lambda row:positions[row["name"]])
    assert len(all_selected)==len({row["name"]for row in all_selected})==65
    total=sum(row["bytes"]for row in all_selected)
    assert total==12460040 and total<=12582912
    result = {"schema":1,"graph_path":str(args.graph),"graph_sha256":GRAPH_SHA,
        "script_sha256":sha(Path(__file__)),"onnx_version":onnx.__version__,
        "node_count":len(nodes),"initializer_header_count":len(initializers),
        "initializer_payloads_loaded":False,"graph_rewrites":0,"model_sessions":0,"model_forwards":0,
        "selected_stage3_checkpoints":selected,"stage3_checkpoint_count":len(selected),
        "stage3_checkpoint_bytes":sum(row["bytes"]for row in selected),
        "qkv_shape_derivations":shape_proofs,"final_path_available_descriptors":extras,
        "proposed_selected_outputs":all_selected,"proposed_output_count":len(all_selected),
        "proposed_output_bytes":total,"maximum_output_bytes":12582912,
        "ru_maxrss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    if "onnxruntime" in sys.modules:
        raise RuntimeError("unexpected-model-runtime-import")
    with args.output.open("x")as stream:
        json.dump(result,stream,indent=2);stream.write("\n")
    print(json.dumps({key:value for key,value in result.items()if key not in {
        "selected_stage3_checkpoints","qkv_shape_derivations","final_path_available_descriptors","proposed_selected_outputs"}}))
    print(json.dumps({"final_path_descriptors":[{"name":row["name"],"dtype":row["dtype"],"shape":row["shape"]}for row in extras]}))


if __name__ == "__main__":
    main()
