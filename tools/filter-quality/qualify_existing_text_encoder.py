#!/usr/bin/env python3
"""Bounded original-bank text qualification; never calls an image model."""
from __future__ import annotations
import argparse, ast, hashlib, json, os, subprocess, time
from datetime import datetime, timezone
from pathlib import Path

def utc(): return datetime.now(timezone.utc).isoformat()
def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for part in iter(lambda: stream.read(1024*1024), b""): digest.update(part)
    return digest.hexdigest()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    assert os.getuid() == plan["uid"] == 1002
    unified = [line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::")]
    assert len(unified) == 1 and plan["unit"]+".service" in Path(unified[0]).parts
    cgroup = Path("/sys/fs/cgroup") / unified[0].lstrip("/")
    controls = {name: (cgroup/name).read_text().strip() for name in ("cpu.max", "memory.max", "memory.high", "pids.max")}
    quota, period = controls["cpu.max"].split()
    assert quota != "max" and 0 < int(quota) <= int(period)
    assert 0 < int(controls["memory.max"]) <= 1536*1024*1024
    assert 0 < int(controls["memory.high"]) <= 1024*1024*1024
    assert 0 < int(controls["pids.max"]) <= 128
    controls["oom_score_adj"] = Path("/proc/self/oom_score_adj").read_text().strip()
    assert int(controls["oom_score_adj"]) >= 700
    controls["OOMPolicy"] = subprocess.check_output(["systemctl", "show", plan["unit"]+".service", "-p", "OOMPolicy", "--value"], text=True).strip()
    assert controls["OOMPolicy"] == "stop"
    args.output_dir.mkdir(exist_ok=False)
    journal = (args.output_dir/"events.jsonl").open("x")
    def event(record):
        journal.write(json.dumps(dict(utc=utc(), **record))+"\n");journal.flush();os.fsync(journal.fileno())
    report = {"schema": 1, "started_utc": utc(), "plan_sha256": sha(args.plan),
        "script_sha256": sha(__file__), "observed_controls": controls,
        "image_model_calls": 0, "new_prompts": 0, "fourth34_calls": 0,
        "actual_text_model_calls": 0, "passed": False, "scope": plan["scope"], "integrity": {}, "rows": []}
    event({"stage": "begin", "plan_sha256": report["plan_sha256"], "observed_controls": controls})
    try:
        for name, expected in plan["files"].items():
            path = Path(expected["path"])
            actual = {"bytes": path.stat().st_size, "sha256": sha(path)}
            assert actual["sha256"] == expected["sha256"], "file-hash-mismatch"
            if "bytes" in expected: assert actual["bytes"] == expected["bytes"], "file-size-mismatch"
            report["integrity"][name] = actual
        converter = Path(plan["files"]["converter"]["path"])
        constants = {}
        for statement in ast.parse(converter.read_text()).body:
            if isinstance(statement, ast.Assign):
                for target in statement.targets:
                    if isinstance(target, ast.Name) and target.id in {"PROMPTS", "CONTEXT_LENGTH"}:
                        constants[target.id] = ast.literal_eval(statement.value)
        prompts = constants["PROMPTS"]
        assert constants["CONTEXT_LENGTH"] == 77
        assert list(prompts) == plan["classes"] and [len(v) for v in prompts.values()] == plan["class_counts"]
        flat = [text for values in prompts.values() for text in values]
        assert len(flat) == plan["prompt_count"] == 27
        native = json.loads(Path(plan["files"]["native_prompt_json"]["path"]).read_text())
        assert native["promptConfigurationHash"] == "\n".join(flat)
        import numpy as np
        import onnxruntime as ort
        import tokenizers
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(plan["files"]["tokenizer.json"]["path"])
        tokens = []
        for text in flat:
            ids = tokenizer.encode(text).ids
            assert 2 <= len(ids) <= 77 and ids[0] == 49406 and ids[-1] == 49407
            tensor = np.zeros((1, 77), dtype=np.int64)
            tensor[0, :len(ids)] = ids
            tokens.append((tensor, ids))
        references = np.load(plan["files"]["official_prompt_npz"]["path"], allow_pickle=False)
        assert references["class_names"].tolist() == plan["classes"]
        official = np.asarray(references["embeddings"], dtype=np.float32)
        native_vectors = np.asarray([native["embeddings"][name] for name in plan["classes"]], dtype=np.float32)
        assert official.shape == native_vectors.shape == (4, 512)
        assert np.isfinite(official).all() and np.isfinite(native_vectors).all()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1; options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        start = time.perf_counter()
        session = ort.InferenceSession(plan["files"]["text.onnx"]["path"], sess_options=options, providers=["CPUExecutionProvider"])
        report["startup_ms"] = round((time.perf_counter()-start)*1000, 3)
        inputs, outputs = session.get_inputs(), session.get_outputs()
        assert len(inputs) == len(outputs) == 1
        assert inputs[0].name == "input_ids" and inputs[0].type == "tensor(int64)" and inputs[0].shape == ["batch_size", 77]
        assert outputs[0].name == "text_embeddings" and outputs[0].type == "tensor(float)" and outputs[0].shape == ["batch_size", 512]
        report["versions"] = {"numpy": np.__version__, "onnxruntime": ort.__version__, "tokenizers": tokenizers.__version__}
        report["actual_contract"] = {"input": {"name": inputs[0].name, "shape": inputs[0].shape, "type": inputs[0].type},
            "output": {"name": outputs[0].name, "shape": outputs[0].shape, "type": outputs[0].type}, "providers": session.get_providers()}
        event({"stage": "before-first-forward", "integrity": report["integrity"], "contract": report["actual_contract"], "startup_ms": report["startup_ms"]})
        vectors = []
        for index, (tensor, ids) in enumerate(tokens):
            start = time.perf_counter()
            report["actual_text_model_calls"] += 1
            value = session.run(["text_embeddings"], {"input_ids": tensor})[0]
            duration = (time.perf_counter()-start)*1000
            assert value.shape == (1, 512) and value.dtype == np.float32 and np.isfinite(value).all()
            assert float(np.linalg.norm(value)) > 0
            vectors.append(value[0].copy())
            row = {"index": index, "token_ids_before_padding": ids, "padded_tensor_sha256": hashlib.sha256(tensor.tobytes()).hexdigest(),
                   "ms": round(duration, 3), "output_norm": float(np.linalg.norm(value)),
                   "output_sha256": hashlib.sha256(value.tobytes()).hexdigest()}
            report["rows"].append(row);event({"stage": "text-forward", **row})
        def normalized_mean(values):
            values = values / np.maximum(np.linalg.norm(values, axis=1, keepdims=True), 1e-12)
            mean = values.mean(axis=0)
            return mean / max(float(np.linalg.norm(mean)), 1e-12)
        values = np.asarray(vectors, dtype=np.float32)
        means, offset = [], 0
        for count in plan["class_counts"]:
            means.append(normalized_mean(values[offset:offset+count]));offset += count
        means = np.stack(means).astype(np.float32)
        tolerance = plan["comparison"]
        def metrics(a, b):
            a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
            a = a/np.linalg.norm(a);b = b/np.linalg.norm(b)
            error = a-b
            result = {"cosine": float(a@b), "max_abs": float(np.max(np.abs(error))), "rms": float(np.sqrt(np.mean(error*error)))}
            result["passed"] = result["cosine"] >= tolerance["minimum_cosine"] and result["max_abs"] <= tolerance["maximum_absolute_error"] and result["rms"] <= tolerance["maximum_rms_error"]
            return result
        report["comparisons"] = {name: {"official_npz": metrics(means[i], official[i]), "native_json": metrics(means[i], native_vectors[i]),
            "native_vs_official": metrics(native_vectors[i], official[i])} for i, name in enumerate(plan["classes"])}
        report["passed"] = all(m["passed"] for row in report["comparisons"].values() for m in row.values())
        np.savez(args.output_dir/"computed-original-bank.npz", prompt_vectors=values, class_names=np.asarray(plan["classes"]), class_means=means)
        report["computed_bank_sha256"] = sha(args.output_dir/"computed-original-bank.npz")
    except Exception as error:
        report["error_type"] = type(error).__name__
        allowed = {"file-hash-mismatch", "file-size-mismatch"}
        report["error_category"] = error.args[0] if error.args and error.args[0] in allowed else "qualification-control-or-runtime-failure"
    finally:
        report["finished_utc"] = utc()
        report["resource_counters"] = {name: (cgroup/name).read_text().strip() for name in ("memory.events", "memory.peak", "cpu.stat")}
        (args.output_dir/"receipt.json").write_text(json.dumps(report, indent=2)+"\n")
        event({"stage": "end", "passed": report["passed"], "actual_text_model_calls": report["actual_text_model_calls"], "image_model_calls": 0})
        journal.close()
        print(json.dumps({key: report.get(key) for key in ("passed", "actual_text_model_calls", "image_model_calls", "error_type", "comparisons", "resource_counters")}), flush=True)
    return 0 if report["passed"] else 1

if __name__ == "__main__": raise SystemExit(main())
