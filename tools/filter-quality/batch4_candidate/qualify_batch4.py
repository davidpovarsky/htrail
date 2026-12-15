#!/usr/bin/env python3
"""One frozen numerical/score parity pass; never a renewed accuracy trial."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np

from fixed_batch_contract import FixedBatchFour, PendingInput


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
    assert sha(__file__) == lock["parity_harness_sha256"]
    assert sha(Path(__file__).with_name("fixed_batch_contract.py")) == lock["batch_helper_sha256"]
    root = args.directory.resolve()
    assert sha(lock["plan_path"]) == lock["plan_sha256"]
    plan = json.loads(Path(lock["plan_path"]).read_text())
    destination = root / "parity-result"
    destination.mkdir(exist_ok=False)
    report = {"schema": 1, "passed": False, "started_at": time.time(), "sessions": [],
              "calls": [], "rows": [], "new_independent_samples": 0, "accuracy_claim": False,
              "production_activation": False, "full_pipeline_or_delivery_test": False,
              "execution_lock_sha256": args.execution_lock_sha256,
              "resource_scope": "1.5GiB numerical probe; higher than prior1GiB thread probe and not production2-worker/2GiB fit evidence."}
    baseline = []
    candidate_outputs = []
    try:
        report["resources_before"] = resources()
        assert report["resources_before"]["cpu.max"] == "200000 100000"
        assert report["resources_before"]["memory.max"] == "1610612736"
        assert sha(root / "parity-inputs.json") == plan["input_manifest_sha256"]
        metadata = json.loads((root / "parity-inputs.json").read_text())
        assert metadata["count"] == plan["parity_rows"] == 46
        assert sha(root / "parity-inputs.npz") == plan["tensor_file_sha256"]
        with np.load(root / "parity-inputs.npz", allow_pickle=False) as stored:
            tensors = stored["tensors"]
        assert tensors.shape == (46, 3, 256, 256) and tensors.dtype == np.float32
        assert np.isfinite(tensors).all()
        for index, row in enumerate(metadata["rows"]):
            assert hashlib.sha256(tensors[index:index + 1].tobytes()).hexdigest() == row["tensor_sha256"]
        export = json.loads((root / "export-result/receipt.json").read_text())
        assert export["passed"] and export["execution_lock_sha256"] == args.execution_lock_sha256
        candidate = Path(export["output"])
        assert sha(candidate) == export["output_sha256"]
        original = Path(plan["original_onnx"]["path"])
        assert sha(original) == plan["original_onnx"]["sha256"]
        banks = []
        for path, specification in zip(lock["prompt_bank_paths"], plan["parity"]["banks"], strict=True):
            assert sha(path) == specification["sha256"]
            with np.load(path, allow_pickle=False) as stored:
                names = [str(value) for value in stored["class_names"].tolist()]
                embeddings = np.asarray(stored["embeddings"], dtype=np.float32).copy()
            assert names == plan["parity"]["class_order"] and embeddings.shape == (4, 512)
            embeddings /= np.maximum(np.linalg.norm(embeddings, axis=1, keepdims=True), 1e-12)
            banks.append((specification["name"], embeddings))

        import onnxruntime as ort
        assert ort.__version__ == lock["onnxruntime_version"]
        def session(path, role, shape):
            if len(report["sessions"]) >= 2:
                raise RuntimeError("session-budget")
            row = {"role": role, "completed": False}
            report["sessions"].append(row)
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            options.enable_mem_pattern = True
            options.enable_cpu_mem_arena = True
            value = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
            value.disable_fallback()
            assert value.get_providers() == ["CPUExecutionProvider"]
            assert len(value.get_inputs()) == len(value.get_outputs()) == 1
            assert value.get_inputs()[0].shape == shape and value.get_inputs()[0].type == "tensor(float)"
            assert value.get_inputs()[0].name == "image" and value.get_outputs()[0].name == "embedding"
            row.update(completed=True, fallback_disabled=True, warmups=0, input_shape=shape)
            return value

        def forward(value, role, array, indices):
            maximum = 46 if role == "original" else 12
            if sum(row["role"] == role for row in report["calls"]) >= maximum:
                raise RuntimeError("forward-budget")
            row = {"role": role, "indices": indices, "completed": False}
            report["calls"].append(row)
            (destination / "progress.json").write_text(json.dumps({"sessions": report["sessions"], "calls": report["calls"]}) + "\n")
            began, cpu = time.perf_counter(), time.process_time()
            try:
                output = value.run(["embedding"], {"image": array})
                assert len(output) == 1 and output[0].dtype == np.float32
                assert output[0].shape == (array.shape[0], 512) and np.isfinite(output[0]).all()
                row["completed"] = True
                return output[0]
            finally:
                row.update(wall_ms=(time.perf_counter() - began) * 1000, cpu_ms=(time.process_time() - cpu) * 1000)

        def probabilities(embedding, bank):
            vector = embedding.astype(np.float32, copy=True)
            vector /= max(float(np.linalg.norm(vector)), 1e-12)
            logits = 100.0 * (bank @ vector)
            logits -= float(np.max(logits))
            scores = np.exp(logits)
            scores /= max(float(np.sum(scores)), 1e-12)
            assert np.isfinite(scores).all()
            return scores

        original_session = session(original, "original", [1, 3, 256, 256])
        for index in range(46):
            baseline.append(forward(original_session, "original", tensors[index:index + 1], [index])[0].copy())
        del original_session
        candidate_session = session(candidate, "batch4", [4, 3, 256, 256])
        scope = object()
        for start in range(0, 46, 4):
            indices = list(range(start, min(start + 4, 46)))
            batch = FixedBatchFour(scope, [PendingInput(scope, (index, 0), tensors[index:index + 1]) for index in indices])
            outputs = batch.dispatch(scope, lambda array: forward(candidate_session, "batch4", array, indices))
            assert len(outputs) == len(indices)
            batch_passed = True
            for index, item in zip(indices, outputs, strict=True):
                assert item.key == (index, 0) and item.input_sha256 == metadata["rows"][index]["tensor_sha256"]
                expected = baseline[index]
                actual = item.embedding[0]
                candidate_outputs.append(actual.copy())
                expected64, actual64 = expected.astype(np.float64), actual.astype(np.float64)
                expected_norm, actual_norm = np.linalg.norm(expected64), np.linalg.norm(actual64)
                cosine = float(np.dot(expected64, actual64) / (expected_norm * actual_norm))
                maximum_delta = float(np.max(np.abs(expected64 - actual64)))
                row = {"index": index, "id": metadata["rows"][index]["id"], "bitwise_equal": bool(np.array_equal(expected, actual)),
                       "max_absolute_delta": maximum_delta, "cosine": cosine,
                       "norms": [float(expected_norm), float(actual_norm)], "banks": []}
                passed = maximum_delta <= 1e-5 and cosine >= 0.999999 and abs(expected_norm - 1) <= 1e-4 and abs(actual_norm - 1) <= 1e-4
                for name, bank in banks:
                    before, after = probabilities(expected, bank), probabilities(actual, bank)
                    winner_equal = int(np.argmax(before)) == int(np.argmax(after))
                    ranking_equal = bool(np.array_equal(np.argsort(before), np.argsort(after)))
                    threshold_equal = bool(before[0] >= 0.20) == bool(after[0] >= 0.20)
                    score_delta = float(np.max(np.abs(before.astype(np.float64) - after.astype(np.float64))))
                    passed = passed and winner_equal and ranking_equal and threshold_equal and score_delta <= 1e-4
                    row["banks"].append({"name": name, "original": before.tolist(), "candidate": after.tolist(),
                                         "maximum_probability_delta": score_delta, "winner_equal": winner_equal,
                                         "ranking_equal": ranking_equal, "woman_threshold_equal": threshold_equal})
                row["passed"] = bool(passed)
                report["rows"].append(row)
                batch_passed = batch_passed and passed
            if not batch_passed:
                raise RuntimeError("frozen-numerical-parity-rejected")
        report["passed"] = len(report["rows"]) == 46 and all(row["passed"] for row in report["rows"]) and len(report["calls"]) == 58
        report["candidate_sha256"] = export["output_sha256"]
    except BaseException as error:
        report.update(error_type=type(error).__name__, error_message=str(error)[:500])
    finally:
        if baseline:
            with (destination / "embeddings.npz").open("xb") as stream:
                np.savez_compressed(stream, original=np.asarray(baseline), candidate=np.asarray(candidate_outputs))
        report.update(finished_at=time.time(), resources_after=resources(), completed_rows=len(report["rows"]),
                      maximum_embedding_delta=max((row["max_absolute_delta"] for row in report["rows"]), default=None),
                      minimum_cosine=min((row["cosine"] for row in report["rows"]), default=None))
        (destination / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report.get(key) for key in ["passed", "error_type", "error_message", "completed_rows", "maximum_embedding_delta", "minimum_cosine"]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
