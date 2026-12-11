#!/usr/bin/env python3
"""Bounded original-graph and installed-converter inspection; no model sessions."""
from __future__ import annotations
import collections
from datetime import datetime, timezone
import hashlib
import inspect
import json
import os
from pathlib import Path
import resource
import sys
import time

WORKTREE = Path("/mnt/development/projects/pureline-performance-v5-20261128")
OUTPUT = Path("/srv/pureline-poc/quality-20261128/gelu-source-inspection-20261128-01")
DEPS = Path("/srv/pureline-poc/quality-20261128/cpu-fp16-qualification-20261128/deps")
MODEL = Path("/srv/pureline-poc/models/official_mobileclip2_s2_image_encoder.onnx")
MODEL_SHA = "f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f"
HELPER_SHA = "db615887c7362c866c2ab7f02aa7e4beac0f28052487079dfe0efb7dd053798d"


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as source:
        for part in iter(lambda: source.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def write_json(name, value):
    with (OUTPUT / name).open("x") as target:
        json.dump(value, target, indent=2, allow_nan=False)
        target.write("\n")


def main():
    assert os.getuid() == os.getgid() == 1002
    sys.path.insert(0, str(WORKTREE / "tools/filter-quality"))
    from run_v5_continuation import attest_cgroup
    observed = attest_cgroup({"cgroup": {"unit": "pureline-gelu-source-inspection-20261128-01"}})
    # This owned script directory contains the reviewed pure helper copy.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gelu_fp32_groups
    sys.path.insert(0, str(DEPS))
    OUTPUT.mkdir(exist_ok=False)
    record = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(),
              "scope": "source graph/protobuf and converter inspection only", "model_sessions": 0, "model_calls": 0,
              "production_activation": False, "observed_cgroup": observed,
              "script_sha256": sha(__file__), "matcher_sha256": sha(gelu_fp32_groups.__file__)}
    started_wall, started_cpu = time.perf_counter(), time.process_time()
    try:
        assert sha(MODEL) == MODEL_SHA
        import onnx
        import onnxruntime as ort
        from onnxruntime.capi import _pybind_state
        from onnxruntime.transformers import float16
        assert onnx.__version__ == "1.17.0" and ort.__version__ == "1.27.0"
        helper = Path(float16.__file__)
        assert sha(helper) == HELPER_SHA
        helper_copy = OUTPUT / "installed-float16.py.txt"
        helper_copy.write_bytes(helper.read_bytes())
        signature = str(inspect.signature(float16.convert_float_to_float16))
        assert "node_block_list" in inspect.signature(float16.convert_float_to_float16).parameters
        record.update(model_sha256=MODEL_SHA, converter_sha256=HELPER_SHA,
                      converter_source_path=str(helper), converter_signature=signature,
                      onnx_version=onnx.__version__, onnxruntime_version=ort.__version__)
        kernels = []
        for kernel in _pybind_state.get_all_opkernel_def():
            if kernel.provider == "CPUExecutionProvider" and kernel.op_name in (
                "Erf", "Gelu", "FastGelu", "BiasGelu", "FusedConv", "Conv", "LayerNormalization", "SkipLayerNormalization"
            ):
                kernels.append({"op": kernel.op_name, "domain": getattr(kernel, "domain", None),
                                "types": {key: list(values) for key, values in kernel.type_constraints.items()}})
        record["relevant_cpu_kernel_registry"] = kernels
        original = onnx.load(str(MODEL), load_external_data=False)
        assert all(not item.external_data for item in original.graph.initializer)
        onnx.checker.check_model(original)
        snapshot = gelu_fp32_groups.normalize_graph(original.graph, onnx)
        write_json("original-graph-snapshot.json", snapshot)
        record["original_node_count"] = len(original.graph.node)
        record["original_op_counts"] = dict(collections.Counter(node.op_type for node in original.graph.node))
        proof = gelu_fp32_groups.discover_gelu_groups(snapshot, expected_erf_count=54)
        write_json("original-gelu-topology.json", proof)
        record["topology"] = {key: proof[key] for key in (
            "topology_sha256", "group_count", "arithmetic_node_count", "erf_count", "all_erf_nodes_covered"
        )}
        record["topology"]["node_block_count"] = len(proof["node_block_list"])
        record["topology"]["layouts"] = dict(collections.Counter(group["layout"] for group in proof["groups"]))
        assert sha(MODEL) == MODEL_SHA and sha(helper) == HELPER_SHA
        record["outcome"] = "SOURCE_INSPECTION_PASS_NOT_A_CONVERSION_OR_MODEL_TEST"
    except Exception as error:
        record["outcome"] = "FAIL"
        record["error_type"] = type(error).__name__
        record["error"] = str(error)
    finally:
        cgroup = Path(observed["cgroup_path"])
        record.update(finished_utc=datetime.now(timezone.utc).isoformat(),
                      wall_seconds=time.perf_counter() - started_wall, cpu_seconds=time.process_time() - started_cpu,
                      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      memory_events=(cgroup / "memory.events").read_text())
        record["files"] = [{"name": p.name, "bytes": p.stat().st_size, "sha256": sha(p)}
                           for p in sorted(OUTPUT.iterdir()) if p.is_file()]
        write_json("receipt.json", record)
    return 0 if record["outcome"].startswith("SOURCE_INSPECTION_PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
