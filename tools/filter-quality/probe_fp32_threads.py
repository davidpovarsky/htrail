#!/usr/bin/env python3
"""One frozen FP32 thread feasibility probe. No product or acceptance change."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import multiprocessing
import os
from pathlib import Path
import signal
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace


def utc():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def mem_available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise RuntimeError("missing-host-memory-observation")


def resources():
    relative = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
                    if line.startswith("0::"))
    current = Path("/sys/fs/cgroup") / relative.lstrip("/")
    inherited = []
    for parent in (current, *current.parents):
        if parent == Path("/sys/fs"):
            break
        row = {"path": str(parent)}
        for name in ("cpu.max", "cpu.weight", "cpuset.cpus.effective", "memory.max",
                     "memory.high", "pids.max"):
            path = parent / name
            row[name] = path.read_text().strip() if path.is_file() else None
        inherited.append(row)
        if parent == Path("/sys/fs/cgroup"):
            break
    counters = {name: (current / name).read_text().strip()
                for name in ("memory.events", "memory.peak", "memory.current", "cpu.stat")}
    return {"path": str(current), "inheritance": inherited, "counters": counters,
            "affinity": sorted(os.sched_getaffinity(0)), "cpu_count": os.cpu_count(),
            "oom_score_adj": Path("/proc/self/oom_score_adj").read_text().strip(),
            "mem_available_bytes": mem_available()}


def production():
    raw = subprocess.run(
        ["systemctl", "show", "pureline-poc.service",
         "--property=MainPID,NRestarts,ActiveState,SubState,MemoryCurrent"],
        check=True, capture_output=True, text=True).stdout
    return dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)


def validate_plan(plan):
    assert plan["schema"] == 1
    assert plan["product_source_base"] == "811fd1bbded19b8e7637e4a97b372b5e804a33dd"
    assert plan["frames"] == list(range(6))
    assert plan["schedule"] == [[0, 1], [0, 2], [1, 2], [1, 1],
                                [2, 1], [2, 2], [3, 2], [3, 1],
                                [4, 1], [4, 2], [5, 2], [5, 1]]
    assert plan["maximum_actual_forwards"] == 12
    assert plan["model_sessions"] == 2
    assert plan["implicit_warmups"] == 0
    assert plan["new_independent_samples"] == 0
    assert plan["fifth80_access"] is False
    assert plan["cpu_max"] == "150000 100000"
    assert plan["memory_high"] == 805306368
    assert plan["memory_max"] == 1073741824
    assert plan["pids_max"] == 64
    assert plan["minimum_mem_available"] == 2147483648
    assert plan["runtime_max_seconds"] == 90
    assert plan["model_sha256"] == "f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f"
    assert plan["prompt_sha256"] == "26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b"


def verify_inputs(plan):
    for name, expected in plan["pinned_files"].items():
        if digest(name) != expected:
            raise RuntimeError("pinned-input-changed")
    if digest(plan["model_path"]) != plan["model_sha256"]:
        raise RuntimeError("fp32-graph-changed")
    if digest(plan["prompt_path"]) != plan["prompt_sha256"]:
        raise RuntimeError("original-prompt-bank-changed")
    if digest(plan["pangea_path"]) != plan["pangea_sha256"]:
        raise RuntimeError("public-pangea-source-changed")


def session_worker(connection, plan, threads):
    """Owned child; the inactive child is process-stopped, including ORT threads."""
    try:
        from runtime_contract import prepare_runtime
        prepare_runtime()
        import numpy as np
        from local_image_filter.inference.onnx_session import OnnxSession

        begun = time.perf_counter()
        session = OnnxSession(Path(plan["model_path"]), ["CPUExecutionProvider"],
                              threads, 1, plan["model_metadata"])
        opts = session.session.get_session_options()
        actual_options = {
            "intra_op_num_threads": opts.intra_op_num_threads,
            "inter_op_num_threads": opts.inter_op_num_threads,
            "execution_mode": str(opts.execution_mode),
            "graph_optimization_level": str(opts.graph_optimization_level),
            "enable_mem_pattern": opts.enable_mem_pattern,
            "enable_cpu_mem_arena": opts.enable_cpu_mem_arena,
            "providers": session.session.get_providers(),
        }
        assert actual_options["intra_op_num_threads"] == threads
        assert actual_options["inter_op_num_threads"] == 1
        assert actual_options["providers"] == ["CPUExecutionProvider"]
        assert actual_options["execution_mode"].endswith("ORT_SEQUENTIAL")
        assert actual_options["graph_optimization_level"].endswith("ORT_ENABLE_ALL")
        connection.send({"kind": "ready", "pid": os.getpid(), "threads": threads,
                         "startup_ms": (time.perf_counter() - begun) * 1000,
                         "options": actual_options})
        count = 0
        while True:
            command = connection.recv()
            if command is None:
                break
            index, tensor = command
            assert count < 6 and index in plan["frames"]
            assert tensor.shape == (1, 3, 256, 256) and tensor.dtype == np.float32
            count += 1
            wall_start, cpu_start = time.perf_counter(), time.process_time()
            output = session.run({"image": tensor}, ["embedding"])[0]
            wall_ms = (time.perf_counter() - wall_start) * 1000
            cpu_ms = (time.process_time() - cpu_start) * 1000
            assert output.shape == (1, 512) and output.dtype == np.float32
            assert np.isfinite(output).all()
            connection.send({"kind": "result", "frame": index, "threads": threads,
                             "wall_ms": wall_ms, "cpu_ms": cpu_ms,
                             "output": np.asarray(output).copy()})
        connection.send({"kind": "stopped", "forwards": count})
    except BaseException as error:
        try:
            connection.send({"kind": "error", "type": type(error).__name__})
        except BaseException:
            pass
        raise
    finally:
        connection.close()


def start_ticks(pid):
    raw = Path(f"/proc/{pid}/stat").read_text()
    return int(raw[raw.rfind(")") + 2:].split()[19])


def owned_signal(process, pidfd, expected_start, action):
    if start_ticks(process.pid) != expected_start:
        raise RuntimeError("owned-child-identity-changed")
    signal.pidfd_send_signal(pidfd, action)


def stop_child(process, pidfd, expected_start):
    owned_signal(process, pidfd, expected_start, signal.SIGSTOP)
    until = time.monotonic() + 2
    while time.monotonic() < until:
        status = Path(f"/proc/{process.pid}/status").read_text()
        state = next(line for line in status.splitlines() if line.startswith("State:"))
        if "\tT" in state:
            return
        time.sleep(0.005)
    raise RuntimeError("inactive-model-child-did-not-stop")


def execute(plan, output_dir):
    import numpy as np
    from PIL import Image
    from runtime_contract import prepare_runtime
    prepare_runtime()
    from local_image_filter.config import load_settings
    from local_image_filter.image.decode import decode_image
    from local_image_filter.inference.mobileclip import MobileCLIPClassifier
    from downstream.coverage_pipeline import FrameGeometry, AspectPreservingClassifier

    output_dir.mkdir(exist_ok=False)
    journal = (output_dir / "events.jsonl").open("x")
    def event(value):
        journal.write(json.dumps({"utc": utc(), **value}) + "\n")
        journal.flush()
        os.fsync(journal.fileno())

    observed = resources()
    assert os.getuid() == 1002
    assert observed["path"].endswith("/" + plan["unit"])
    limits = observed["inheritance"][0]
    assert limits["cpu.max"] == plan["cpu_max"]
    for item in ("memory.high", "memory.max", "pids.max"):
        assert limits[item] == str(plan[item.replace(".", "_")])
    assert observed["oom_score_adj"] == "700"
    assert observed["mem_available_bytes"] >= plan["minimum_mem_available"]
    before = production()
    assert before["MainPID"] == plan["production_main_pid"]
    assert before["NRestarts"] == plan["production_nrestarts"]
    assert before["ActiveState"] == "active" and before["SubState"] == "running"
    event({"stage": "begin", "resources": observed, "production": before,
           "new_independent_samples": 0, "model_load_attempts": 0, "actual_forwards": 0})

    settings = load_settings(Path(plan["source_worktree"]) / "tools/filter-quality/candidate.toml")
    assert settings.section("proxy")["request_timeout_seconds"] == 18
    assert not settings.section("cache")["enabled"]
    assert settings.section("runtime")["intra_op_threads"] == 1
    stub = SimpleNamespace(inputs=[SimpleNamespace(name="image", type="tensor(float)")],
                           outputs=[SimpleNamespace(name="embedding")])
    classifier = MobileCLIPClassifier(stub, settings.section("models")["mobileclip"],
                                      Path(plan["prompt_path"]))
    geometry = FrameGeometry()
    tensor_only = SimpleNamespace(input_size=classifier.input_size,
        classify=lambda image, person_id, crop_id: classifier._tensor(image))
    preparer = AspectPreservingClassifier(tensor_only, geometry=geometry)
    prior = json.loads(Path(plan["prior_diagnostic"]).read_text())
    processing = settings.section("processing")
    tensors = []
    with Image.open(plan["pangea_path"]) as original:
        assert original.n_frames == 38
        for index in plan["frames"]:
            original.seek(index)
            buffer = io.BytesIO()
            original.convert("RGBA").save(buffer, format="PNG")
            body = buffer.getvalue()
            expected = prior["static_frames"][index]
            assert hashlib.sha256(body).hexdigest() == expected["composited_png_sha256"]
            decoded = decode_image(body, maximum_dimension=processing["maximum_dimension"],
                maximum_total_pixels=processing["maximum_total_pixels"], animated_image_mode="replace")
            with geometry.inspection() as frame:
                frame.crop_sources["diagnostic-scene"] = "wholeImageFallback"
                tensor = np.ascontiguousarray(preparer.classify(
                    decoded.image, "diagnostic-scene", "diagnostic-crop"))
            tensor_hash = hashlib.sha256(memoryview(tensor).cast("B")).hexdigest()
            assert tensor_hash == expected["hypothetical_whole_scene_tensor"]["sha256"]
            tensors.append(tensor)
            event({"stage": "tensor-verified", "frame": index, "tensor_sha256": tensor_hash})
    ctx = multiprocessing.get_context("spawn")
    workers, sessions, calls, embeddings = {}, [], [], {}
    report = {"schema": 1, "started_utc": utc(), "plan_sha256": plan["_plan_sha256"],
              "actual_forward_maximum": 12, "implicit_warmups": 0, "sessions": sessions,
              "calls": calls, "resource_before": observed, "production_before": before,
              "fifth80_access": False, "new_independent_samples": 0,
              "product_acceptance_claim": False, "completed": False}
    try:
        for threads in (1, 2):
            assert mem_available() >= plan["minimum_mem_available"]
            parent, child = ctx.Pipe()
            process = ctx.Process(target=session_worker, args=(child, plan, threads))
            process.start()
            expected_start = start_ticks(process.pid)
            pidfd = os.pidfd_open(process.pid)
            assert start_ticks(process.pid) == expected_start
            workers[threads] = (process, parent, pidfd, expected_start)
            child.close()
            event({"stage": "model-load-attempt", "threads": threads, "pid": process.pid})
            if not parent.poll(30):
                raise RuntimeError("model-load-timeout")
            ready = parent.recv()
            assert ready["kind"] == "ready"
            sessions.append(ready)
            stop_child(process, pidfd, expected_start)
            ready["start_ticks"] = expected_start
            event({"stage": "session-ready-and-stopped", **ready})
        for index, threads in plan["schedule"]:
            assert len(calls) < 12
            assert mem_available() >= plan["minimum_mem_available"]
            process, connection, pidfd, expected_start = workers[threads]
            owned_signal(process, pidfd, expected_start, signal.SIGCONT)
            connection.send((index, tensors[index]))
            if not connection.poll(10):
                raise RuntimeError("model-forward-timeout")
            result = connection.recv()
            stop_child(process, pidfd, expected_start)
            assert result["kind"] == "result"
            assert result["frame"] == index and result["threads"] == threads
            value = result.pop("output")
            embeddings[index, threads] = value
            result["output_sha256"] = hashlib.sha256(memoryview(value).cast("B")).hexdigest()
            result["output_shape"] = list(value.shape)
            result["output_dtype"] = str(value.dtype)
            calls.append(result)
            event({"stage": "forward", **result, "resources": resources()})
        assert len(calls) == 12 and len(embeddings) == 12
        comparisons = []
        for index in plan["frames"]:
            first, second = embeddings[index, 1], embeddings[index, 2]
            a, b = first.astype(np.float64).ravel(), second.astype(np.float64).ravel()
            cosine = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))
            comparisons.append({"frame": index, "bitwise_equal": bool(np.array_equal(first, second)),
                "maximum_absolute_delta": float(np.max(np.abs(a-b))), "cosine_similarity": cosine})
        timings = {}
        for threads in (1, 2):
            selected = [row for row in calls if row["threads"] == threads]
            timings[str(threads)] = {
                "n": len(selected),
                "wall_median_ms": statistics.median(row["wall_ms"] for row in selected),
                "wall_mean_ms": statistics.mean(row["wall_ms"] for row in selected),
                "cpu_median_ms": statistics.median(row["cpu_ms"] for row in selected),
                "cpu_mean_ms": statistics.mean(row["cpu_ms"] for row in selected),
            }
        paired = []
        for index in plan["frames"]:
            row = {value["threads"]: value for value in calls if value["frame"] == index}
            paired.append(row[1]["wall_ms"] / row[2]["wall_ms"])
        report.update(completed=True, comparisons=comparisons, timings=timings,
            median_paired_speedup=statistics.median(paired),
            all_outputs_bitwise_equal=all(row["bitwise_equal"] for row in comparisons))
    except BaseException as error:
        report["error_type"] = type(error).__name__
        event({"stage": "failed", "type": type(error).__name__,
               "actual_completed_forwards": len(calls)})
        raise
    finally:
        cleanup = []
        for threads, (process, connection, pidfd, expected_start) in workers.items():
            if process.pid is None:
                continue
            if process.is_alive():
                owned_signal(process, pidfd, expected_start, signal.SIGCONT)
                try:
                    connection.send(None)
                except (BrokenPipeError, EOFError):
                    pass
                process.join(2)
            if process.is_alive():
                owned_signal(process, pidfd, expected_start, signal.SIGKILL)
                process.join(2)
            cleanup.append({"threads": threads, "pid": process.pid,
                            "start_ticks": expected_start, "exitcode": process.exitcode,
                            "alive": process.is_alive()})
            connection.close()
            os.close(pidfd)
        report["children_cleanup"] = cleanup
        report["finished_utc"] = utc()
        report["resource_after"] = resources()
        report["production_after"] = production()
        report["production_identity_unchanged"] = all(
            report["production_before"][key] == report["production_after"][key]
            for key in ("MainPID", "NRestarts", "ActiveState", "SubState"))
        verify_inputs(plan)
        (output_dir / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
        event({"stage": "end", "completed": report["completed"],
               "actual_completed_forwards": len(calls), "children_cleanup": cleanup})
        journal.close()
    print(json.dumps({key: report[key] for key in (
        "completed", "timings", "median_paired_speedup", "all_outputs_bitwise_equal",
        "production_identity_unchanged", "children_cleanup")}), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    validate_plan(plan)
    verify_inputs(plan)
    plan["_plan_sha256"] = digest(args.plan)
    if args.verify_only:
        print(json.dumps({"verified": True, "plan_sha256": plan["_plan_sha256"],
                          "model_sessions": 0, "actual_forwards": 0}))
        return 0
    return execute(plan, args.output_dir)


if __name__ == "__main__":
    raise SystemExit(main())
