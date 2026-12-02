#!/usr/bin/env python3
"""One preregistered full-pipeline FP32 Pangea probe, without deployment."""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time


PANGEA_SHA = "21de2a3e19a60fd4d933919f6aa491a775fa1a42d0709aa3e677fac51d712bdd"
HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def resources():
    relative = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
                    if line.startswith("0::"))
    root = Path("/sys/fs/cgroup") / relative.lstrip("/")
    names = ["cpu.max", "cpu.stat", "cpuset.cpus.effective", "memory.max", "memory.peak", "memory.current", "memory.events"]
    return {"cgroup": str(root), "values": {name: ((root / name).read_text().strip() if (root / name).exists() else None) for name in names},
            "affinity": sorted(os.sched_getaffinity(0)), "cpu_count": os.cpu_count(),
            "mem_available": next(line for line in Path("/proc/meminfo").read_text().splitlines()
                                  if line.startswith("MemAvailable:"))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert sha(args.plan) == args.plan_sha256
    plan = json.loads(args.plan.read_text())
    assert plan["input_sha256"] == PANGEA_SHA and plan["frames"] == 38
    assert plan["intra_op_threads"] == 2 and plan["process_workers"] == 1
    assert plan["maximum_sessions"] == 3 and plan["maximum_forwards"] == 256
    assert plan["deadline_seconds"] == 18 and plan["candidate_attempts"] == 1
    assert plan["harness_sha256"] == sha(__file__)
    assert sha(args.config) == plan["baseline_config_sha256"]
    assert sha(args.input) == PANGEA_SHA and args.input.stat().st_size == 316480
    assert os.environ.get("OPENBLAS_NUM_THREADS") == "1" and os.environ.get("OMP_NUM_THREADS") == "1"
    args.output.mkdir(exist_ok=False)
    before = resources()
    assert before["values"]["cpu.max"] == "200000 100000"
    assert before["values"]["memory.max"] == "1073741824"
    sys.path.insert(0, str(HERE))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    from local_image_filter.config import load_settings
    from local_image_filter.inference.onnx_session import OnnxSession

    settings = load_settings(args.config)
    original_settings = copy.deepcopy(settings.data)
    assert settings.data["runtime"]["intra_op_threads"] == 1
    assert settings.data["runtime"]["mock_models"] is False
    assert settings.data["cache"]["enabled"] is False
    assert settings.data["proxy"]["request_timeout_seconds"] == 18
    settings.data["runtime"]["intra_op_threads"] = 2
    expected = copy.deepcopy(original_settings)
    expected["runtime"]["intra_op_threads"] = 2
    assert settings.data == expected

    attempts = []
    forwards = []
    frame_rows = []
    phase = "startup"
    original_init = OnnxSession.__init__
    original_run = OnnxSession.run

    def observed_init(self, model_path, *positional, **keywords):
        if len(attempts) >= 3:
            raise RuntimeError("session-bound")
        row = {"model": Path(model_path).name, "completed": False}
        attempts.append(row)
        original_init(self, model_path, *positional, **keywords)
        self.session.disable_fallback()
        options = self.session.get_session_options()
        assert options.intra_op_num_threads == 2 and options.inter_op_num_threads == 1
        assert self.providers == ["CPUExecutionProvider"]
        row.update(completed=True, intra=options.intra_op_num_threads, inter=options.inter_op_num_threads,
                   execution_mode=str(options.execution_mode), graph_optimization=str(options.graph_optimization_level),
                   fallback_disabled=True)

    def observed_run(self, feeds, output_names=None):
        if len(forwards) >= 256:
            raise RuntimeError("forward-bound")
        row = {"model": self.path.name, "phase": phase, "completed": False}
        forwards.append(row)
        began, cpu = time.perf_counter(), time.process_time()
        try:
            result = original_run(self, feeds, output_names)
            row["completed"] = True
            return result
        finally:
            row.update(wall_ms=(time.perf_counter()-began)*1000, cpu_ms=(time.process_time()-cpu)*1000)

    OnnxSession.__init__ = observed_init
    OnnxSession.run = observed_run
    report = {"schema": 1, "kind": "single-worker-two-thread-full-pangea", "passed": False,
              "plan_sha256": args.plan_sha256, "source_parent": plan["source_parent"],
              "started_at": time.time(), "input_sha256": PANGEA_SHA, "original_deadline_seconds": 18,
              "config_sha256": sha(args.config), "runtime_contract_sha256": sha(HERE / "runtime-contract.json"),
              "only_config_change": {"runtime.intra_op_threads": [1, 2]}, "architecture": platform.machine(),
              "resources_before": before, "new_independent_samples": 0, "deployment": False,
              "comparison_scope": "One candidate; retained historical failures are not paired or same-capacity timing baselines."}
    event_file = (args.output / "frames.jsonl").open("x")
    started = cpu_started = None
    try:
        from downstream.runtime_factory import build_verified_runtime
        startup = time.perf_counter()
        runtime = build_verified_runtime(settings)
        import cv2
        report["opencv_threads_unchanged"] = cv2.getNumThreads()
        report["count_scope"] = "Three ORT model sessions and their calls; OpenCV YuNet calls are not counted."
        report["startup_seconds"] = time.perf_counter()-startup
        report["warmups"] = len(forwards)
        assert len(attempts) == 3 and len(forwards) == 3
        current = runtime.pipeline
        while type(current).__name__ != "AnimationInspectingPipeline":
            current = current.inner
        assert current.maximum_seconds == 18
        inner = current.inner

        class FrameObserver:
            def __getattr__(self, name):
                return getattr(inner, name)

            def filter_bytes(self, content, mime_type, source_url=None):
                row = {"index": len(frame_rows), "frame_sha256": hashlib.sha256(content).hexdigest(),
                       "mime": mime_type, "complete": False}
                frame_rows.append(row)
                began, cpu = time.perf_counter(), time.process_time()
                try:
                    outcome = inner.filter_bytes(content, mime_type, source_url)
                    row.update(complete=True, action=outcome.decision.action.value)
                    return outcome
                finally:
                    row.update(wall_ms=(time.perf_counter()-began)*1000, cpu_ms=(time.process_time()-cpu)*1000)
                    event_file.write(json.dumps(row)+"\n")
                    event_file.flush()

        current.inner = FrameObserver()
        phase = "inspection"
        started, cpu_started = time.perf_counter(), time.process_time()
        outcome = runtime.pipeline.filter_bytes(args.input.read_bytes(), "image/gif")
        elapsed = time.perf_counter()-started
        animation = outcome.response.get("pipeline", {}).get("animationInspection", {})
        report.update(elapsed_seconds=elapsed, process_cpu_seconds=time.process_time()-cpu_started,
                      action=outcome.decision.action.value, animation=animation,
                      original_animation_preserved=outcome.replacement_bytes is None,
                      inference_reuse=outcome.response.get("pipeline", {}).get("inferenceReuse"))
        report["passed"] = (elapsed < 18 and outcome.decision.action.value == "allow"
                            and outcome.replacement_bytes is None and animation.get("complete") is True
                            and animation.get("framesInspected") == 38 and animation.get("uniqueFramesInspected") == 38
                            and len(frame_rows) == 38 and all(row.get("complete") and row.get("action") == "allow" for row in frame_rows))
    except Exception as error:
        report["error_type"] = type(error).__name__
        if started is not None:
            report.update(elapsed_seconds=time.perf_counter()-started, process_cpu_seconds=time.process_time()-cpu_started)
    finally:
        event_file.close()
        report.update(sessions=attempts, forwards=forwards, frames=frame_rows,
                      completed_frames=sum(row["complete"] for row in frame_rows),
                      forward_counts=dict(Counter(row["model"] for row in forwards)),
                      resources_after=resources(), finished_at=time.time())
        (args.output / "result.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({key: report.get(key) for key in ["passed", "error_type", "elapsed_seconds", "process_cpu_seconds",
                                                     "completed_frames", "warmups", "forward_counts"]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
