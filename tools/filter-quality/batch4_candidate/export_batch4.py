#!/usr/bin/env python3
"""One source-level, offline FP32 batch4 export under a frozen execution lock."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
import time


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def resources():
    relative = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::"))
    root = Path("/sys/fs/cgroup") / relative.lstrip("/")
    return {name: (root / name).read_text().strip() for name in ["cpu.max", "cpu.stat", "memory.max", "memory.peak", "memory.events"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--execution-lock", type=Path, required=True)
    parser.add_argument("--execution-lock-sha256", required=True)
    args = parser.parse_args()
    assert sha(args.execution_lock) == args.execution_lock_sha256
    lock = json.loads(args.execution_lock.read_text())
    assert sha(__file__) == lock["exporter_sha256"]
    root = args.directory.resolve()
    assert Path(sys.prefix).resolve() == root / "export-venv"
    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    assert os.environ.get("CUDA_VISIBLE_DEVICES") == "-1"
    plan = json.loads(Path(lock["plan_path"]).read_text())
    assert sha(lock["plan_path"]) == lock["plan_sha256"]
    assert plan["batch_size"] == 4 and plan["export"]["attempts"] == 1
    destination = root / "export-result"
    destination.mkdir(exist_ok=False)
    output = destination / "mobileclip2-s2-fp32-batch4.onnx"
    report = {"schema": 1, "passed": False, "execution_lock_sha256": args.execution_lock_sha256,
              "started_at": time.time(), "torch_image_forward_calls": 0, "ort_sessions": 0,
              "ort_forwards": 0, "phase": "preflight", "new_independent_samples": 0,
              "production_activation": False, "resource_scope": "Source exporter cap4GiB, separate from any runtime fit claim."}
    try:
        report["resources_before"] = resources()
        assert report["resources_before"]["cpu.max"] == "200000 100000"
        assert report["resources_before"]["memory.max"] == "4294967296"
        acquisition = root / "acquisition-lock.json"
        assert sha(acquisition) == plan["acquisition_lock_sha256"]
        packages = json.loads(acquisition.read_text())["wheels"]
        installed = {row["name"]: importlib.metadata.version(row["name"]) for row in packages}
        assert all(installed[row["name"]] == row["version"] for row in packages)
        report["packages"] = installed
        source_lock = root / "patched-source-lock.json"
        assert sha(source_lock) == lock["patched_source_lock_sha256"]
        for relative, expected in json.loads(source_lock.read_text())["source_files"].items():
            assert sha(root / relative) == expected
        checkpoint = root / "checkpoint/mobileclip2_s2.pt"
        assert checkpoint.stat().st_size == plan["checkpoint"]["bytes"]
        assert sha(checkpoint) == plan["checkpoint"]["sha256"]
        exporter_source = Path(lock["vendor_exporter_path"])
        assert sha(exporter_source) == lock["vendor_exporter_sha256"]
        converter_source = Path(lock["vendor_converter_path"])
        assert sha(converter_source) == lock["vendor_converter_sha256"]
        assert sha(plan["original_onnx"]["path"]) == plan["original_onnx"]["sha256"]
        sys.path.insert(0, str(root / "sources/apple-mobileclip"))
        sys.path.insert(0, str(root / "sources/open-clip-patched/src"))
        report["phase"] = "imports"
        specification = importlib.util.spec_from_file_location("pinned_vendor_exporter", exporter_source)
        module = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(module)
        torch, open_clip = module.torch, module.open_clip
        assert torch.__version__ == "2.8.0+cpu" and torch.version.cuda is None
        assert Path(open_clip.__file__).resolve().is_relative_to(root / "sources/open-clip-patched/src")
        torch.set_num_threads(2)
        torch.set_num_interop_threads(1)
        contract = module.load_ios_contract(converter_source)
        assert contract.model_name == "MobileCLIP2-S2" and contract.image_size == 256
        report["phase"] = "model-construction"
        model, _, _ = open_clip.create_model_and_transforms(
            contract.model_name, pretrained=str(checkpoint),
            image_mean=(0, 0, 0), image_std=(1, 1, 1), device="cpu", precision="fp32",
        )
        model = module.reparameterize_model(model.eval()).eval()
        encoder = module.ImageEncoder(model).eval()
        assert not any(part.training for part in encoder.modules())
        assert all(parameter.device.type == "cpu" and parameter.dtype == torch.float32 for parameter in encoder.parameters())

        def counted_forward(_module, inputs):
            report["torch_image_forward_calls"] += 1
            (destination / "progress.json").write_text(json.dumps({"phase": report["phase"], "torch_image_forward_calls": report["torch_image_forward_calls"]}) + "\n")
            if report["torch_image_forward_calls"] > 4:
                raise RuntimeError("source-forward-budget")
            assert len(inputs) == 1 and tuple(inputs[0].shape) == (4, 3, 256, 256)
            assert inputs[0].dtype == torch.float32 and inputs[0].device.type == "cpu"
        encoder.register_forward_pre_hook(counted_forward)
        example = torch.rand(4, 3, 256, 256, generator=torch.Generator().manual_seed(0))
        report["phase"] = "source-export"
        begun = time.perf_counter()
        # Same pinned exporter call and ImageEncoder implementation. Only the
        # example batch dimension differs; no post-export graph edits occur.
        torch.onnx.export(encoder, (example,), output, input_names=["image"], output_names=["embedding"],
                          opset_version=18, do_constant_folding=True, dynamo=False)
        report["export_seconds"] = time.perf_counter() - begun
        assert 1 <= report["torch_image_forward_calls"] <= 4
        assert output.stat().st_size <= 200000000
        report["phase"] = "static-onnx-validation"
        import onnx
        graph = onnx.load(output, load_external_data=False)
        onnx.checker.check_model(graph)
        assert len(graph.graph.input) == len(graph.graph.output) == 1
        dimensions = lambda item: [dimension.dim_value for dimension in item.type.tensor_type.shape.dim]
        assert graph.graph.input[0].name == "image" and dimensions(graph.graph.input[0]) == [4, 3, 256, 256]
        assert graph.graph.output[0].name == "embedding" and dimensions(graph.graph.output[0]) == [4, 512]
        assert graph.graph.input[0].type.tensor_type.elem_type == onnx.TensorProto.FLOAT
        assert graph.graph.output[0].type.tensor_type.elem_type == onnx.TensorProto.FLOAT
        assert [(item.domain, item.version) for item in graph.opset_import] == [("", 18)]
        forbidden = {onnx.TensorProto.FLOAT16, onnx.TensorProto.BFLOAT16}
        for initializer in graph.graph.initializer:
            assert initializer.data_type not in forbidden and not initializer.external_data
        for node in graph.graph.node:
            assert not node.domain
            for attribute in node.attribute:
                if attribute.type == onnx.AttributeProto.TENSOR:
                    assert attribute.t.data_type not in forbidden and not attribute.t.external_data
            if node.op_type == "Cast":
                assert not any(attribute.name == "to" and attribute.i in forbidden for attribute in node.attribute)
        report.update(passed=True, phase="complete", output=str(output), output_bytes=output.stat().st_size,
                      output_sha256=sha(output), input_shape=[4, 3, 256, 256], output_shape=[4, 512],
                      graph_operations=dict(Counter(node.op_type for node in graph.graph.node)),
                      checkpoint_sha256=plan["checkpoint"]["sha256"], source_checkpoint_unchanged=True,
                      implementation_provenance=plan["provenance_limit"])
    except BaseException as error:
        report.update(error_type=type(error).__name__, error_message=str(error)[:500])
    finally:
        report.update(finished_at=time.time(), resources_after=resources())
        (destination / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report.get(key) for key in ["passed", "phase", "error_type", "error_message", "torch_image_forward_calls", "export_seconds", "output_sha256", "output_bytes"]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
