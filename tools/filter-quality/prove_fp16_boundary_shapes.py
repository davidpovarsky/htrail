#!/usr/bin/env python3
"""One bounded static proof; opens no ONNX Runtime session and performs no forward."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import time

from diagnose_fp16_zero import (
    bootstrap_graph_tooling, bounded_outputs, choose_boundaries, floating_descriptor,
    prove_expand_boundary_shapes, require, sha, utc, verify, write_json,
)
from run_v5_continuation import attest_cgroup


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    require(plan["static_proof_only"] is True and os.getuid() == os.getgid() == 1002, "static-owner-scope")
    require(sha(__file__) == plan["proof_script_sha256"], "proof-source-changed")
    observed = attest_cgroup(plan)
    out = Path(plan["proof_output_dir"])
    out.mkdir(exist_ok=False)
    cg = Path(observed["cgroup_path"])
    record = {"schema": 1, "started_utc": utc(), "plan_sha256": sha(args.plan),
              "proof_script_sha256": sha(__file__), "observed_cgroup": observed,
              "memory_events_before": (cg / "memory.events").read_text(),
              "model_sessions": 0, "model_calls": 0, "passed": False}
    started = time.monotonic()
    try:
        verify(plan)
        from runtime_contract import prepare_runtime
        prepare_runtime()
        record["tooling"] = bootstrap_graph_tooling(plan)
        import onnx
        path = Path(plan["models"]["candidate"]["path"])
        before = sha(path)
        model = onnx.load(str(path), load_external_data=False)
        require(not any(x.data_location == onnx.TensorProto.EXTERNAL for x in model.graph.initializer),
                "unexpected-external-data")
        descriptors = {v.name: d for v in [*model.graph.input, *model.graph.value_info, *model.graph.output]
                       if (d := floating_descriptor(v)) is not None}
        nodes = [{"name": n.name, "op_type": n.op_type, "domain": n.domain,
                  "inputs": list(n.input), "outputs": list(n.output)} for n in model.graph.node]
        previous_error = None
        try:
            choose_boundaries(nodes, descriptors, "embedding")
        except RuntimeError as error:
            previous_error = str(error)
        require(previous_error == "unknown-terminal-shape-or-type:/Expand_output_0",
                "prior-boundary-rejection-not-reproduced-statically")
        record["previous_selection_error"] = previous_error
        additions, proof = prove_expand_boundary_shapes(model, onnx)
        require(set(additions) == {"/Expand_output_0"}, "unexpected-extra-descriptor-resolution")
        require(not set(additions) & set(descriptors), "known-descriptor-replacement")
        descriptors.update(additions)
        selected = choose_boundaries(nodes, descriptors, "embedding")
        record["shape_proof"] = proof
        record["selected"] = selected
        record["selected_output_bytes"] = bounded_outputs(selected)
        record["selected_output_count"] = len(selected)
        record["source_model_sha256_before"] = before
        record["source_model_sha256_after"] = sha(path)
        require(before == record["source_model_sha256_after"] == plan["models"]["candidate"]["sha256"],
                "candidate-model-file-changed")
        record["passed"] = True
    except Exception as error:
        record["error_type"], record["error"] = type(error).__name__, str(error)
    finally:
        record.update(finished_utc=utc(), wall_seconds=time.monotonic() - started,
                      peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      cgroup_memory_peak_bytes=int((cg / "memory.peak").read_text()),
                      memory_events_after=(cg / "memory.events").read_text())
        write_json(out / "static-proof.json", record)
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
