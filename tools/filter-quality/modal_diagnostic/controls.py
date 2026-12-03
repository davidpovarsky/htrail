"""Bounded synthetic process/pipe controls; no image or model imports."""
from __future__ import annotations
import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import time

from common import ROOT, OwnedWorker, SerialBroker, WorkerStartupFailure, load_frozen, nearest_rank, verify_approval

RUNTIME = "/mnt/development/projects/pureline-fifth80-20261130/runtime"
RESULTS = []


def check(name, function):
    began = time.monotonic()
    try:
        details = function()
        RESULTS.append({"id": name, "passed": True, "details": details,
                        "elapsed_ms": (time.monotonic()-began)*1000})
    except BaseException as error:
        RESULTS.append({"id": name, "passed": False, "error_type": type(error).__name__})
        raise


def row(index=0):
    body = ("synthetic-" + str(index)).encode()
    return {"id": "synthetic-" + str(index), "sha256": hashlib.sha256(body).hexdigest(),
            "mime": "application/octet-stream", "bytes": len(body)}, body


def worker(mode):
    return OwnedWorker([sys.executable, "-B", str(ROOT / "worker.py"), "--fake", mode],
                       dict(os.environ, PURELINE_BENCHMARK_RUNTIME=RUNTIME, PYTHONDONTWRITEBYTECODE="1"),
                       startup_seconds=3, grace_seconds=.04)


def cleanup_ok(value):
    assert value["reaped"] and value["proc_absent"]
    return {"reaped": True, "proc_absent": True, "returncode": value["returncode"],
            "last_terminal": value["last_terminal"]}


def imports_safe():
    for name in ("common", "worker", "launch"):
        importlib.import_module(name)
    forbidden = {"modal", "onnxruntime", "cv2", "numpy", "PIL"} & set(sys.modules)
    assert not forbidden
    return {"forbidden_imports": [], "sessions": 0, "forwards": 0}


def approval_gate():
    try:
        verify_approval(ROOT / "approval.example.json")
    except RuntimeError as error:
        assert str(error) == "unmet-launch-prerequisite:root_launch_authorized"
    else:
        raise AssertionError("unapproved plan accepted")
    assert "modal" not in sys.modules
    return {"rejected_before_modal_import": True}


def frozen_contract():
    import tomllib
    plan, corpus, lock = load_frozen()
    cpu = tomllib.loads((ROOT / "cpu-config.toml").read_text())
    gpu = tomllib.loads((ROOT / "gpu-config.toml").read_text())
    assert gpu["runtime"]["provider_priority"] == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    gpu["runtime"]["provider_priority"] = cpu["runtime"]["provider_priority"]
    assert gpu == cpu
    assert len(corpus["rows"]) == len({r["sha256"] for r in corpus["rows"]}) == 100
    assert not any(r["id"].startswith("fifth-") for r in corpus["rows"])
    assert plan["hard_total_ort_max"] == 3 + (100+38)*(1+12+25) == 5247
    assert plan["execution_authorized"] is False
    return {"only_provider_config_changed": True, "static_unique": 100,
            "image_requests": 101, "forward_ceiling": 5247}


def success_duplicate():
    data, body = row()
    owned = worker("success")
    broker = SerialBroker(owned, [data], deadline_seconds=.5)
    try:
        result = broker.submit(data["id"], body, data["mime"])
        assert result["outcome"]["response"] == {"synthetic": True}
        assert result["generation"] == owned.generation and owned.request_id == 1
        try:
            broker.submit(data["id"], body, data["mime"])
        except RuntimeError as error:
            assert str(error) == "input-identity"
        else:
            raise AssertionError("duplicate accepted")
    finally:
        closed = broker.close()
    assert closed["controller_thread_exited"]
    return cleanup_ok(closed["worker"])


def foreign_input():
    data, body = row()
    owned = worker("success")
    broker = SerialBroker(owned, [data])
    try:
        try:
            broker.submit(data["id"], body+b"changed", data["mime"])
        except RuntimeError as error:
            assert str(error) == "input-identity"
        else:
            raise AssertionError("foreign bytes accepted")
        assert owned.request_id == 0
    finally:
        closed = broker.close()
    return cleanup_ok(closed["worker"])


def timeout(mode):
    data, body = row()
    owned = worker(mode)
    broker = SerialBroker(owned, [data], deadline_seconds=.025)
    try:
        try:
            broker.submit(data["id"], body, data["mime"])
        except RuntimeError:
            pass
        else:
            raise AssertionError("timed out synthetic input accepted")
    finally:
        closed = broker.close()
    terminal = closed["worker"]["last_terminal"]
    assert terminal["phase"] == "inspection-timeout"
    assert terminal["terminal"] == ("cancelled" if mode == "cooperative" else "unacknowledged")
    assert closed["controller_thread_exited"]
    return cleanup_ok(closed["worker"])


def fatal_failure():
    data, body = row()
    owned = worker("failure")
    broker = SerialBroker(owned, [data])
    try:
        try:
            broker.submit(data["id"], body, data["mime"])
        except RuntimeError as error:
            assert str(error) == "worker-failure"
            assert "synthetic-private-error" not in str(error)
        else:
            raise AssertionError("fatal worker failure accepted")
    finally:
        closed = broker.close()
    return cleanup_ok(closed["worker"])


def wrong_handshake():
    try:
        worker("wrong-handshake")
    except WorkerStartupFailure as error:
        return cleanup_ok(error.receipt["cleanup"])
    raise AssertionError("wrong generation accepted")


def bounded_admission():
    pairs = [row(i) for i in range(7)]
    owned = worker("cooperative")
    broker = SerialBroker(owned, [r for r, _ in pairs], deadline_seconds=.25)
    def submit(pair):
        data, body = pair
        try:
            broker.submit(data["id"], body, data["mime"])
        except RuntimeError:
            return "failed"
        return "unexpected"
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(submit, pair) for pair in pairs[:6]]
            deadline = time.monotonic() + .15
            while len(broker.seen) < 6 and time.monotonic() < deadline:
                time.sleep(.002)
            assert len(broker.seen) == 6
            data, body = pairs[6]
            try:
                broker.submit(data["id"], body, data["mime"])
            except RuntimeError as error:
                assert str(error) == "admission-capacity"
            else:
                raise AssertionError("seventh live input accepted")
            assert all(future.result(timeout=2) == "failed" for future in futures)
    finally:
        closed = broker.close()
    assert len(broker.seen) == 6 and owned.request_id <= 1
    assert closed["controller_thread_exited"]
    return {"maximum_admitted": 6, "maximum_dispatched": owned.request_id,
            "cleanup": cleanup_ok(closed["worker"])}


def missing_executable():
    before = len(list(Path("/proc/self/fd").iterdir()))
    try:
        OwnedWorker(["/nonexistent/pureline-source-control"], os.environ, startup_seconds=.1)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("nonexistent command accepted")
    assert before == len(list(Path("/proc/self/fd").iterdir()))
    return {"cancel_pipe_descriptors_released": True}


def archive_bound():
    from launch import Archive
    archive = object.__new__(Archive)
    archive.root = ROOT
    archive.used = 32*1024*1024
    try:
        archive.save("not-created", b"x")
    except RuntimeError as error:
        assert str(error) == "archive-budget"
    else:
        raise AssertionError("archive budget exceeded")
    archive.used = 0
    try:
        archive.save("../not-created", b"x")
    except RuntimeError as error:
        assert str(error) == "archive-path"
    else:
        raise AssertionError("archive escape accepted")
    return {"no_file_written": True}


def static_single_initialization():
    tree = ast.parse((ROOT / "launch.py").read_text())
    cls = next(node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "Diagnostic")
    methods = {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}
    owned_calls = lambda node: [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "OwnedWorker"]
    assert not owned_calls(methods["enter"])
    assert not owned_calls(methods["inspect"])
    assert len(owned_calls(methods["ready"])) == 1
    perform = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "perform")
    ready_calls = [n for n in ast.walk(perform) if isinstance(n, ast.Call) and ast.unparse(n.func) == "instance.ready.remote.aio"]
    assert len(ready_calls) == 1
    return {"automatic_container_start_models": 0, "explicit_ready_call_sites": 1}


def statistics():
    values = list(range(1, 101))
    assert [nearest_rank(values, p) for p in (.5, .95, .99)] == [50, 95, 99]
    assert nearest_rank([], .95) is None
    return {"method": "nearest-rank", "n": 100, "p50": 50, "p95": 95, "p99": 99}


def main():
    started = time.monotonic()
    try:
        check("safe-import", imports_safe)
        check("unapproved-launch-gate", approval_gate)
        check("frozen-source-policy-and-inputs", frozen_contract)
        check("synthetic-success-and-no-duplicate", success_duplicate)
        check("foreign-byte-rejected-before-dispatch", foreign_input)
        check("cooperative-cancel-and-reap", lambda: timeout("cooperative"))
        check("noncooperative-cancel-kill-and-reap", lambda: timeout("ignore-cancel"))
        check("fatal-worker-fixed-category", fatal_failure)
        check("wrong-generation-handshake-cleanup", wrong_handshake)
        check("six-input-admission-ceiling", bounded_admission)
        check("failed-spawn-descriptors-released", missing_executable)
        check("bounded-archive-no-write", archive_bound)
        check("replacement-container-cannot-initialize", static_single_initialization)
        check("nearest-rank-reporting", statistics)
    finally:
        report = {"passed": len(RESULTS) == 14 and all(r["passed"] for r in RESULTS), "controls": RESULTS,
                  "elapsed_ms": (time.monotonic()-started)*1000, "model_sessions": 0, "model_forwards": 0,
                  "modal_imported": "modal" in sys.modules, "assets_read": 0,
                  "scope": "Only synthetic byte payloads and owned stdlib child processes; no product inference"}
        print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
