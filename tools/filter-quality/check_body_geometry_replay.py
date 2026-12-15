#!/usr/bin/env python3
"""Replay safety controls using fake delegates; no learned libraries/models."""
from __future__ import annotations
import argparse
from collections import Counter
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("replay_under_test", HERE / "run_body_geometry_replay.py")
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


def rejects(function, text):
    try:
        function()
    except (ValueError, RuntimeError) as error:
        assert text in str(error), (text, str(error))
    else:
        raise AssertionError("Required rejection did not occur: " + text)


def outcome_row(identifier="case", expected="block", action="blur"):
    return {"id": identifier, "expected": expected, "sha256": "a" * 64, "action": action,
            "model_evidence_complete": True, "replacement_sha256": "b" * 64,
            "protected_output_valid": True,
            "input_coverage": {"allowEvidenceComplete": True, "blockEvidenceSufficient": True}}


def fake_plan(root):
    suites = {name: {"n": count, "rows": [{"id": str(i), "expected": "allow", "frames": 1}
              for i in range(count)]} for name, count in replay.COUNTS.items()}
    suites["formats116"]["rows"][0]["frames"] = 38
    for index in (1, 2, 3):
        suites["formats116"]["rows"][index]["frames"] = 2
    return {"schema": 1, "prepared_for_review_only": True, "suites": suites,
        "review_plan_path": str(root / "review.json"), "coverage_sha256": replay.SOURCE_SHA,
        "frame_limits": replay.FRAME_LIMITS,
        "resource": {"unit": "pureline-body-v6-replay-20261129-01", "uid": 1002, "cpu_percent": 100,
            "memory_high": 805306368, "memory_max": 1073741824, "tasks_max": 128,
            "oom_score_adj": 700, "runtime_seconds": 2880, "host_memory_floor": 1610612736}}


def fake_runtime_control(root, mode):
    records = Counter()
    modules = {name: ModuleType(name) for name in (
        "local_image_filter", "local_image_filter.inference", "local_image_filter.inference.onnx_session",
        "downstream", "downstream.runtime_factory", "downstream.svg_pipeline", "onnxruntime", "cv2")}
    modules["local_image_filter"].__path__ = []
    modules["local_image_filter.inference"].__path__ = []
    modules["downstream"].__path__ = []
    modules["downstream"].runtime_factory = modules["downstream.runtime_factory"]
    modules["downstream"].svg_pipeline = modules["downstream.svg_pipeline"]
    ort = modules["onnxruntime"]
    ort.ExecutionMode = SimpleNamespace(ORT_SEQUENTIAL="sequential")
    ort.GraphOptimizationLevel = SimpleNamespace(ORT_ENABLE_ALL="all")
    options = SimpleNamespace(intra_op_num_threads=1, inter_op_num_threads=1,
                              execution_mode="sequential", graph_optimization_level="all")
    returned = object()

    class Session:
        def __init__(self, model_path, *args, **kwargs):
            records["session_init"] += 1
            self.providers = ["CPUExecutionProvider"]
            self.session = SimpleNamespace(get_session_options=lambda: options,
                                           get_providers=lambda: ["CPUExecutionProvider"])
        def run(self, feeds, output_names=None):
            records["raw_run"] += 1
            records["last_feed_id"] = id(feeds)
            return returned
    modules["local_image_filter.inference.onnx_session"].OnnxSession = Session

    class Face:
        def setInputSize(self, size):
            records["set_size"] += 1
        def detect(self, image):
            records["face_detect"] += 1
            return returned
    def face_create(*args, **kwargs):
        records["face_create"] += 1
        return Face()
    modules["cv2"].FaceDetectorYN_create = face_create
    renderer = SimpleNamespace(run=lambda *args, **kwargs: returned)
    modules["downstream.svg_pipeline"].subprocess = renderer
    body = b"frozen public fixture bytes"
    fixture = {"id": "fixture", "expected": "allow", "sha256": hashlib.sha256(body).hexdigest(),
               "mime": "image/jpeg", "frames": 1}
    suite = {"rows": [fixture]}
    model_paths = {name: str(root / (name + ".onnx")) for name in ("person", "mobileclip", "nudenet")}
    plan = {"model_paths": model_paths, "yunet_model_path": str(root / "yunet.onnx"),
            "effective_contract": {name: {"fixed": name} for name in ("policy", "processing", "models", "runtime")},
            "resource": {"host_memory_floor": 1}, "stage_root": str(root)}
    settings_values = dict(plan["effective_contract"], cache={"enabled": False}, diagnostics={"enabled": False},
                           proxy={"request_timeout_seconds": 18})
    settings = SimpleNamespace(section=lambda name: settings_values[name])
    decision = SimpleNamespace(action=SimpleNamespace(value="allow"), model_evidence_complete=True,
                               reasons=("fake-complete",), to_dict=lambda: {"action": "allow"})
    result = SimpleNamespace(decision=decision, response={"pipeline": {"inputCoverage": {
        "allowEvidenceComplete": True, "blockEvidenceSufficient": False}}}, replacement_bytes=None, cache_hit=False)
    sessions = {}
    def build(actual_settings):
        records["build"] += 1
        for role, path in model_paths.items():
            sessions[role] = Session(Path(path))
            assert sessions[role].run({"zero": 0}) is returned
        face = modules["cv2"].FaceDetectorYN_create(Path(plan["yunet_model_path"]), "", (320, 320))
        # Face is nested inside the same kind of delegation layer as the real
        # cancellation wrapper. Assigning an attribute on that wrapper would
        # miss this actual once-only detect call.
        wrapped_detector = SimpleNamespace(inner=SimpleNamespace(_face=face))
        def inspect(actual_body, mime, source_url=None):
            records["inspect"] += 1
            assert actual_body is body and mime == "image/jpeg" and source_url is None
            for session in sessions.values():
                feeds = {"exact": actual_body}
                assert session.run(feeds, ["embedding"]) is returned
                assert records["last_feed_id"] == id(feeds)
            wrapped_detector.inner._face.setInputSize((1, 1))
            assert wrapped_detector.inner._face.detect(body) is returned
            return result
        return SimpleNamespace(pipeline=SimpleNamespace(filter_bytes=inspect))
    factory = modules["downstream.runtime_factory"]
    factory.build_verified_runtime = build
    ledger = replay.ModelLedger(plan, suite, root)
    with patch.dict(sys.modules, modules):
        restore = ledger.install()
        try:
            runtime = factory.build_verified_runtime(settings)
            if mode == "identity":
                assert runtime.pipeline.filter_bytes(body, "image/jpeg") is result
                assert records["inspect"] == 1 and records["raw_run"] == 6 and records["face_detect"] == 1
                assert ledger.loads == Counter(person=1, mobileclip=1, nudenet=1, yunet=1)
                assert ledger.calls == Counter(person=2, mobileclip=2, nudenet=2, yunet=1)
                assert len(ledger.rows) == 1 and not ledger.failures
            elif mode == "wrong-body":
                rejects(lambda: runtime.pipeline.filter_bytes(b"changed", "image/jpeg"), "inspection-input")
                assert records["inspect"] == 0 and records["raw_run"] == 3
            elif mode == "extra-load":
                rejects(lambda: modules["cv2"].FaceDetectorYN_create(Path(plan["yunet_model_path"])), "extra-yunet")
                assert records["face_create"] == 1
            else:
                raise AssertionError("unknown control")
        finally:
            restore()
        assert factory.build_verified_runtime is build
        assert modules["cv2"].FaceDetectorYN_create is face_create
        assert modules["downstream.svg_pipeline"].subprocess is renderer
    return dict(records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    assert not args.output.exists()
    checks = []
    def check(name, function):
        function()
        checks.append({"id": name, "passed": True})
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        def plans():
            plan = fake_plan(root)
            review = root / "review.json"
            review.write_text(json.dumps(plan))
            rejects(lambda: replay.load_plan(review, True), "reviewed-copy")
            approved = root / "approved.json"
            approved.write_text(json.dumps(dict(plan, prepared_for_review_only=False)))
            assert replay.load_plan(approved, True)["prepared_for_review_only"] is False
            changed = dict(plan, prepared_for_review_only=False, extra_unreviewed_value=1)
            approved.write_text(json.dumps(changed))
            rejects(lambda: replay.load_plan(approved, True), "changed-more-than")
            plan["schema"] = True
            review.write_text(json.dumps(plan))
            rejects(lambda: replay.load_plan(review), "schema")
        check("exact-opt-in-copy-and-strict-schema", plans)
        def proof():
            block = outcome_row()
            assert replay.valid_result(block)
            block["input_coverage"]["allowEvidenceComplete"] = False
            assert replay.valid_result(block)
            allow = dict(block, action="allow")
            assert not replay.valid_result(allow)
            assert not replay.valid_result(dict(block, action="replace"))
            assert not replay.valid_result(dict(block, protected_output_valid=False))
            without = dict(block)
            without.pop("protected_output_valid")
            assert not replay.valid_result(without)
        check("positive-partial-proof-versus-incomplete-allow-and-placeholder", proof)
        def historical():
            old = outcome_row()
            old.pop("protected_output_valid")
            old["replacement_decodes"] = True
            live = dict(old, action="allow", protected_output_valid=True)
            summary = replay.summarize([live], {"rows": [old]})
            assert summary["new_regressions"] == ["case"] and not summary["passed"]
            assert "protected_output_valid" not in old
        check("literal-historical-decode-proof-and-regression-denominator", historical)
        def budget():
            ledger = replay.ModelLedger({"resource": {"host_memory_floor": 1}}, {}, root)
            ledger.current = {"calls": Counter(), "frames": 1}
            for _ in range(12):
                ledger.call("mobileclip")
            rejects(lambda: ledger.call("mobileclip"), "call-budget")
            rejects(lambda: ledger.call("nudenet"), "sticky")
            assert ledger.calls == Counter(mobileclip=12)
        check("call-cap-denies-extra-delegate-and-stays-failed", budget)
        def warmup():
            ledger = replay.ModelLedger({"resource": {"host_memory_floor": 1}}, {}, root)
            ledger.call("person")
            rejects(lambda: ledger.call("person"), "out-of-case")
            assert ledger.calls == Counter(person=1)
        check("one-out-of-case-warmup-per-model", warmup)
        def final_ownership():
            snapshot = {"memory.peak": "100", "memory.current": "90", "pids.current": "1",
                        "memory.events": "low 0\nhigh 3\nmax 0\noom 0\noom_kill 0\n", "cpu.stat": "usage_usec 200\n"}
            assert not replay.final_observation_failures(snapshot, ["7"], 7)
            assert "final-process-ownership" in replay.final_observation_failures(snapshot, ["7", "8"], 7)
            assert "final-resource-observation-unavailable" in replay.final_observation_failures(
                dict(snapshot, **{"memory.peak": {"unavailable": "FileNotFoundError"}}), ["7"], 7)
            assert "unit-memory-limit-or-oom-event" in replay.final_observation_failures(
                dict(snapshot, **{"memory.events": "high 0\nmax 1\noom 0\noom_kill 0\n"}), ["7"], 7)
        check("final-resource-and-process-observations-are-mandatory", final_ownership)
        for mode in ("identity", "wrong-body", "extra-load"):
            child = root / mode
            child.mkdir()
            check("once-only-delegates-and-restore-" + mode, lambda child=child, mode=mode: fake_runtime_control(child, mode))
    receipt = {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(), "passed": True,
               "checks": checks, "real_model_imports": 0, "real_model_sessions": 0, "real_model_forwards": 0,
               "source_sha256": {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in (
                   "run_body_geometry_replay.py", "prepare_body_geometry_replay.py", Path(__file__).name)}}
    with args.output.open("x") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
    print(json.dumps({"passed": True, "checks": len(checks), "real_model_sessions": 0, "real_model_forwards": 0}))


if __name__ == "__main__":
    main()
