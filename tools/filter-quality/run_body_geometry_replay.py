#!/usr/bin/env python3
"""One pinned six-suite replay; unchanged delegates, bounded actual-call ledger.

The legacy raw harness receipts are retained. The authoritative wrapper marks
every set reused, checks positive output proof, and compares every frozen row.
No executable model path exists without the exact approved plan and cgroup.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import resource
import runpy
import signal
import subprocess
import sys
import time


COUNTS = {"holdout240": 240, "challenge38": 38, "postfix38": 38,
          "third36": 36, "fourth34_reused": 34, "formats116": 116}
FRAME_LIMITS = {"person": 1, "mobileclip": 12, "nudenet": 25, "yunet": 1}
SOURCE_SHA = "9c68e887c50cb5585e2ff23d250d50c7c75c052cb086cc8170c816abb0b34fe1"


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def write_json(path, value):
    with Path(path).open("x") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def memory_available():
    values = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    return int(values["MemAvailable"].split()[0]) * 1024


def load_plan(path, execution=False):
    plan = json.loads(Path(path).read_text())
    if type(plan.get("schema")) is not int or plan["schema"] != 1:
        raise ValueError("plan-schema")
    if type(plan.get("prepared_for_review_only")) is not bool:
        raise ValueError("plan-review-flag")
    if list(plan["suites"]) != list(COUNTS):
        raise ValueError("fixed-suite-order")
    if plan["coverage_sha256"] != SOURCE_SHA or plan["frame_limits"] != FRAME_LIMITS:
        raise ValueError("fixed-source-or-call-contract")
    if plan["resource"] != {"unit": "pureline-body-v6-replay-20261129-01", "uid": 1002,
                            "cpu_percent": 100, "memory_high": 805306368, "memory_max": 1073741824,
                            "tasks_max": 128, "oom_score_adj": 700, "runtime_seconds": 2880,
                            "host_memory_floor": 1610612736}:
        raise ValueError("fixed-resource-contract")
    for key, count in COUNTS.items():
        suite = plan["suites"][key]
        if (suite["n"] != count or len(suite["rows"]) != count or
                len({row["id"] for row in suite["rows"]}) != count):
            raise ValueError("fixed-membership-count")
        if any(type(row["frames"]) is not int or row["frames"] < 1 or
               row["expected"] not in {"allow", "block"} for row in suite["rows"]):
            raise ValueError("fixed-label-or-frame-type")
        if key != "formats116" and any(row["frames"] != 1 for row in suite["rows"]):
            raise ValueError("static-suite-frame-bound")
    if sum(row["frames"] for suite in plan["suites"].values() for row in suite["rows"]) != 542:
        raise ValueError("fixed-542-canvas-upper-bound")
    if execution:
        reviewed = json.loads(Path(plan["review_plan_path"]).read_text())
        if reviewed["prepared_for_review_only"] is not True or plan["prepared_for_review_only"] is not False:
            raise ValueError("explicit-reviewed-copy-required")
        equivalent = dict(plan, prepared_for_review_only=True)
        if equivalent != reviewed:
            raise ValueError("approved-copy-changed-more-than-opt-in")
    return plan


def attest_cgroup(plan):
    resource_plan = plan["resource"]
    if os.getuid() != resource_plan["uid"]:
        raise RuntimeError("runtime-uid")
    unit = resource_plan["unit"] + ".service"
    paths = [line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::")]
    if len(paths) != 1 or unit not in Path(paths[0]).parts:
        raise RuntimeError("owned-cgroup-required")
    root = Path("/sys/fs/cgroup") / paths[0].lstrip("/")
    actual = {name: (root / name).read_text().strip() for name in ("cpu.max", "memory.high", "memory.max", "pids.max")}
    quota, period = actual["cpu.max"].split()
    if quota == "max" or int(quota) <= 0 or int(quota) > int(period):
        raise RuntimeError("one-cpu-cap-required")
    for name, maximum in (("memory.high", 805306368), ("memory.max", 1073741824), ("pids.max", 128)):
        if actual[name] == "max" or not 0 < int(actual[name]) <= maximum:
            raise RuntimeError("resource-cap-required")
    actual["oom_score_adj"] = int(Path("/proc/self/oom_score_adj").read_text())
    properties = subprocess.check_output(["systemctl", "show", unit, "--property=OOMPolicy,RuntimeMaxUSec"], text=True, timeout=10)
    actual.update(dict(line.split("=", 1) for line in properties.splitlines()))
    if actual["oom_score_adj"] < 700 or actual["OOMPolicy"] != "stop" or actual["RuntimeMaxUSec"] != "48min":
        raise RuntimeError("oom-or-outer-limit-contract")
    actual["path"] = str(root)
    return actual


def verify_runtime(plan):
    root = Path(plan["stage_root"])
    if hashlib.sha256(canonical(plan["stage_files"]).encode()).hexdigest() != plan["source_manifest_identity"]:
        raise RuntimeError("stage-source-manifest-identity")
    for relative, digest in plan["stage_files"].items():
        path = root / relative
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or sha(path) != digest:
            raise RuntimeError("immutable-stage-mismatch: " + relative)
    if sha(root / "downstream/coverage_pipeline.py") != SOURCE_SHA:
        raise RuntimeError("candidate-coverage-mismatch")
    for path, digest in plan["external_files"].items():
        if sha(path) != digest:
            raise RuntimeError("pinned-external-file-mismatch")
    vendor = root / ".vendor-svg"
    if str(vendor.resolve()) != plan["svg_dependencies"]["root"]:
        raise RuntimeError("svg-dependency-root-mismatch")
    for relative, digest in plan["svg_dependencies"]["files"].items():
        if sha(vendor / relative) != digest:
            raise RuntimeError("svg-dependency-byte-mismatch")


def resource_snapshot(cgroup_path):
    root = Path(cgroup_path)
    result = {"utc": utc()}
    for name in ("memory.events", "memory.peak", "memory.current", "cpu.stat", "pids.current"):
        try:
            result[name] = (root / name).read_text().strip()
        except OSError as error:
            result[name] = {"unavailable": type(error).__name__}
    return result


def final_observation_failures(snapshot, remaining, expected_pid):
    failures = []
    if remaining != [str(expected_pid)]:
        failures.append("final-process-ownership")
    try:
        for key in ("memory.peak", "memory.current", "pids.current"):
            if not isinstance(snapshot[key], str) or int(snapshot[key]) < 0:
                raise ValueError(key)
        if int(snapshot["pids.current"]) != 1:
            failures.append("final-task-ownership")
        for key in ("memory.events", "cpu.stat"):
            if not isinstance(snapshot[key], str):
                raise ValueError(key)
            values = dict(line.split() for line in snapshot[key].splitlines())
            if any(int(value) < 0 for value in values.values()):
                raise ValueError(key)
            if key == "memory.events":
                if any(name not in values for name in ("high", "max", "oom", "oom_kill")):
                    raise ValueError(key)
                if any(int(values[name]) for name in ("max", "oom", "oom_kill")):
                    failures.append("unit-memory-limit-or-oom-event")
            elif "usage_usec" not in values:
                raise ValueError(key)
    except (KeyError, TypeError, ValueError):
        failures.append("final-resource-observation-unavailable")
    return failures


def generated_animation(source, format_name):
    from PIL import Image
    with Image.open(source) as opened:
        portrait = opened.convert("RGB")
    first = Image.new("RGB", portrait.size, "navy")
    output = io.BytesIO()
    options = {"save_all": True, "append_images": [portrait], "duration": [100, 100], "loop": 0}
    if format_name == "GIF":
        options["disposal"] = 2
    first.save(output, format=format_name, **options)
    return output.getvalue()


def preflight(plan):
    from PIL import Image
    verify_runtime(plan)
    checked = []
    for suite_name, suite in plan["suites"].items():
        baseline_path = Path(plan["stage_root"]) / suite["baseline"]
        if sha(baseline_path) != suite["baseline_sha256"]:
            raise RuntimeError("baseline-digest")
        baseline = json.loads(baseline_path.read_text())
        projection = [(r["id"], r["expected"], r["sha256"]) for r in baseline["rows"]]
        if projection != [(r["id"], r["expected"], r["sha256"]) for r in suite["rows"]]:
            raise RuntimeError("baseline-order-or-label-mismatch")
        for row in suite["rows"]:
            if row.get("generate_format"):
                body = generated_animation(row["source_path"], row["generate_format"])
            else:
                body = Path(row["path"]).read_bytes()
            if len(body) > 4194304 or hashlib.sha256(body).hexdigest() != row["sha256"]:
                raise RuntimeError("fixture-byte-mismatch: " + row["id"])
            if row["mime"] != "image/svg+xml":
                with Image.open(io.BytesIO(body)) as opened:
                    if getattr(opened, "n_frames", 1) != row["frames"]:
                        raise RuntimeError("fixture-frame-count: " + row["id"])
                    opened.verify()
            checked.append({"suite": suite_name, "id": row["id"], "sha256": row["sha256"], "bytes": len(body), "frames": row["frames"]})
    return {"schema": 1, "created_utc": utc(), "passed": True, "checks": checked,
            "rows": len(checked), "canvas_upper_bound": sum(r["frames"] for r in checked),
            "model_sessions": 0, "model_forwards": 0, "new_independent_samples": 0}


def valid_result(row):
    coverage = row.get("input_coverage") or row.get("pipeline", {}).get("inputCoverage") or {}
    complete = row.get("model_evidence_complete") is True
    if row.get("error") or not complete:
        return False
    if row.get("action") == "allow":
        return coverage.get("allowEvidenceComplete") is True
    if row.get("action") == "blur":
        return (coverage.get("blockEvidenceSufficient") is True and
                bool(row.get("replacement_sha256")) and row.get("protected_output_valid") is True)
    return False


def is_correct(row):
    return valid_result(row) and ((row["action"] == "allow") == (row["expected"] == "allow"))


class ModelLedger:
    def __init__(self, plan, suite, output):
        self.plan, self.suite = plan, suite
        self.output = output
        self.loads = Counter()
        self.calls = Counter()
        self.warmups = Counter()
        self.roles = {}
        self.rows = []
        self.current = None
        self.failures = []
        self.minimum_available = memory_available()
        self.last_memory_read = 0.0
        self.frames = 0
        self.runtime_builds = 0
        self.renderer_processes = 0

    def fail(self, reason):
        self.failures.append(reason)
        raise RuntimeError(reason)

    def check_memory(self):
        if self.failures:
            raise RuntimeError("sticky-observation-or-resource-failure")
        now = time.monotonic()
        if now - self.last_memory_read >= 1:
            self.last_memory_read = now
            current = memory_available()
            self.minimum_available = min(current, self.minimum_available)
            if current < self.plan["resource"]["host_memory_floor"]:
                self.fail("host-memory-floor")

    def call(self, role):
        self.check_memory()
        if self.current is None:
            if role == "yunet" or self.warmups[role] >= 1:
                self.fail("unexpected-out-of-case-forward")
            self.warmups[role] += 1
        else:
            observed = self.current["calls"][role]
            if observed >= FRAME_LIMITS[role] * self.current["frames"]:
                self.fail("per-case-model-call-budget")
            self.current["calls"][role] += 1
        self.calls[role] += 1

    def install(self):
        from local_image_filter.inference.onnx_session import OnnxSession
        import downstream.runtime_factory as factory
        import downstream.svg_pipeline as svg_pipeline
        import onnxruntime as ort
        import cv2
        ledger = self
        original_init, original_run = OnnxSession.__init__, OnnxSession.run
        original_builder = factory.build_verified_runtime
        original_face_create = cv2.FaceDetectorYN_create
        original_renderer_module = svg_pipeline.subprocess
        paths = {str(Path(value).resolve()): key for key, value in self.plan["model_paths"].items()}

        def initialize(session, model_path, *args, **kwargs):
            role = paths.get(str(Path(model_path).resolve()))
            if role not in ("person", "mobileclip", "nudenet") or ledger.loads[role] >= 1:
                ledger.fail("unexpected-or-extra-session")
            ledger.loads[role] += 1
            ledger.roles[id(session)] = role
            result = original_init(session, model_path, *args, **kwargs)
            options = session.session.get_session_options()
            if (session.providers != ["CPUExecutionProvider"] or session.session.get_providers() != ["CPUExecutionProvider"] or
                    options.intra_op_num_threads != 1 or options.inter_op_num_threads != 1 or
                    options.execution_mode != ort.ExecutionMode.ORT_SEQUENTIAL or
                    options.graph_optimization_level != ort.GraphOptimizationLevel.ORT_ENABLE_ALL):
                ledger.fail("actual-compute-options-mismatch")
            return result

        def run(session, feeds, output_names=None):
            role = ledger.roles.get(id(session))
            if role is None:
                ledger.fail("unregistered-session")
            ledger.call(role)
            try:
                return original_run(session, feeds, output_names)
            except BaseException:
                ledger.failures.append("actual-model-forward-failed:" + role)
                raise

        class FaceProxy:
            def __init__(self, actual):
                self.actual = actual
            def __getattr__(self, name):
                return getattr(self.actual, name)
            def detect(self, image):
                ledger.call("yunet")
                try:
                    return self.actual.detect(image)
                except BaseException:
                    ledger.failures.append("actual-yunet-forward-failed")
                    raise

        def create_face(model_path, *args, **kwargs):
            if str(Path(model_path).resolve()) != ledger.plan["yunet_model_path"] or ledger.loads["yunet"]:
                ledger.fail("unexpected-or-extra-yunet-load")
            ledger.loads["yunet"] += 1
            return FaceProxy(original_face_create(model_path, *args, **kwargs))

        class RendererProxy:
            def __getattr__(self, name):
                return getattr(original_renderer_module, name)
            def run(self, command, *args, **kwargs):
                ledger.check_memory()
                expected = [sys.executable, str(Path(ledger.plan["stage_root"]) / "downstream/svg_worker.py")]
                if (ledger.current is None or ledger.current["mime"] != "image/svg+xml" or
                        ledger.renderer_processes >= 31 or command != expected or kwargs.get("timeout") != 5):
                    ledger.fail("unexpected-or-unbounded-svg-child")
                ledger.renderer_processes += 1
                return original_renderer_module.run(command, *args, **kwargs)

        def build(settings):
            if ledger.runtime_builds:
                ledger.fail("extra-runtime-build")
            ledger.runtime_builds += 1
            expected = self.plan["effective_contract"]
            for key in ("policy", "processing", "models", "runtime"):
                if settings.section(key) != expected[key]:
                    ledger.fail("effective-settings-changed:" + key)
            if (settings.section("cache")["enabled"] is not False or settings.section("diagnostics")["enabled"] is not False or
                    settings.section("proxy")["request_timeout_seconds"] != 18):
                ledger.fail("cache-diagnostics-or-deadline-contract")
            runtime = original_builder(settings)
            delegate = runtime.pipeline.filter_bytes

            def inspect(body, mime_type, source_url=None):
                ledger.check_memory()
                index = len(ledger.rows)
                if index >= len(ledger.suite["rows"]) or ledger.current is not None:
                    ledger.fail("unexpected-top-level-inspection")
                expected_row = ledger.suite["rows"][index]
                digest = hashlib.sha256(body).hexdigest()
                if digest != expected_row["sha256"] or mime_type != expected_row["mime"] or source_url is not None:
                    ledger.fail("inspection-input-order-or-identity")
                row = {key: expected_row[key] for key in ("id", "expected", "sha256", "mime", "frames")}
                row["calls"] = Counter()
                ledger.current = row
                began, cpu = time.perf_counter(), time.process_time()
                try:
                    outcome = delegate(body, mime_type, source_url)
                    row.update(action=outcome.decision.action.value,
                        decision=outcome.decision.to_dict(), model_evidence_complete=outcome.decision.model_evidence_complete,
                        reasons=list(outcome.decision.reasons), input_coverage=outcome.response.get("pipeline", {}).get("inputCoverage"),
                        animation=outcome.response.get("pipeline", {}).get("animationInspection"),
                        curated=outcome.response.get("pipeline", {}).get("curatedUIAsset"),
                        cache_hit=outcome.cache_hit,
                        replacement_sha256=hashlib.sha256(outcome.replacement_bytes).hexdigest() if outcome.replacement_bytes else None,
                        protected_output_valid=False)
                    if outcome.replacement_bytes:
                        from PIL import Image
                        with Image.open(io.BytesIO(outcome.replacement_bytes)) as image:
                            image.verify()
                        row["protected_output_valid"] = outcome.replacement_bytes != body
                    elif outcome.decision.action.value == "allow":
                        row["protected_output_valid"] = True
                    if outcome.cache_hit:
                        ledger.fail("disabled-cache-returned-hit")
                    if expected_row["frames"] > 1:
                        animation = row["animation"] or {}
                        if (expected_row["expected"] == "allow" and
                                (animation.get("complete") is not True or animation.get("framesInspected") != expected_row["frames"])):
                            row["error"] = "incomplete-required-animation"
                        if expected_row["id"].startswith("late-blocked-") and animation.get("framesInspected") != 2:
                            row["error"] = "late-blocked-frame-coverage"
                    return outcome
                except BaseException as error:
                    row["error"] = type(error).__name__
                    if type(error).__name__ == "AnimationInspectionError":
                        row["format_failure_reason"] = str(error)[:160]
                    raise
                finally:
                    row.update(wall_ms=(time.perf_counter() - began) * 1000,
                               cpu_ms=(time.process_time() - cpu) * 1000)
                    row["calls"] = dict(row["calls"])
                    ledger.rows.append(row)
                    ledger.current = None
                    try:
                        with (ledger.output / "row-ledger.jsonl").open("a") as stream:
                            stream.write(json.dumps(row, allow_nan=False) + "\n")
                    except Exception:
                        ledger.failures.append("row-ledger-recording-failed")
                        raise
            runtime.pipeline.filter_bytes = inspect
            return runtime

        OnnxSession.__init__, OnnxSession.run = initialize, run
        factory.build_verified_runtime = build
        cv2.FaceDetectorYN_create = create_face
        svg_pipeline.subprocess = RendererProxy()
        def restore():
            OnnxSession.__init__, OnnxSession.run = original_init, original_run
            factory.build_verified_runtime = original_builder
            cv2.FaceDetectorYN_create = original_face_create
            svg_pipeline.subprocess = original_renderer_module
        return restore


def summarize(live, baseline):
    old = {row["id"]: row for row in baseline["rows"]}
    changed, regressions = [], []
    by_label = {}
    for row in live:
        prior = dict(old[row["id"]])
        # Preserve the historical bytes. These pinned harnesses verified every
        # replacement with Pillow but used different receipt field names.
        if "protected_output_valid" not in prior:
            prior["protected_output_valid"] = (prior.get("replacement_decodes") is True or
                ("groups" in baseline and prior.get("passed") is True and not prior.get("error") and
                 bool(prior.get("replacement_sha256"))))
        if row["expected"] != prior["expected"] or row["sha256"] != prior["sha256"]:
            raise ValueError("baseline-row-identity")
        row["correct"] = is_correct(row)
        row["baseline_correct"] = is_correct(prior)
        if row["baseline_correct"] and not row["correct"]:
            regressions.append(row["id"])
        if row.get("action") != prior.get("action") or row.get("error") != prior.get("error"):
            changed.append({"id": row["id"], "expected": row["expected"], "before_action": prior.get("action"),
                            "after_action": row.get("action"), "before_error": prior.get("error"),
                            "after_error": row.get("error"), "before_reasons": prior.get("reasons") or prior.get("decision", {}).get("reasons"),
                            "after_reasons": row.get("reasons")})
    for label in ("allow", "block"):
        selected = [row for row in live if row["expected"] == label]
        correct = sum(row["correct"] for row in selected)
        by_label[label] = {"n": len(selected), "correct_complete": correct,
                           "success_pct": 100 * correct / len(selected) if selected else 0,
                           "invalid_or_incomplete": sum(not valid_result(row) for row in selected)}
    return {"by_label": by_label, "changed_decisions": changed, "new_regressions": regressions,
            "passed": not regressions and all(x["success_pct"] >= 90 and x["invalid_or_incomplete"] == 0 for x in by_label.values())}


def run_suite(plan, name, plan_path):
    observed = attest_cgroup(plan)
    verify_runtime(plan)
    suite = plan["suites"][name]
    output = Path(plan["output_root"]) / name
    output.mkdir(exist_ok=False)
    root = Path(plan["stage_root"])
    sys.path.insert(0, str(root))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    ledger = ModelLedger(plan, suite, output)
    record = {"schema": 1, "started_utc": utc(), "suite": name, "plan_sha256": sha(plan_path),
              "runtime_identity": plan["runtime_identity"], "source_manifest_identity": plan["source_manifest_identity"],
              "observed_cgroup": observed, "new_independent_accuracy_samples": 0,
              "original_fp32_bank_weights_and_thresholds": True, "passed": False}
    restore = lambda: None
    saved_argv = sys.argv[:]
    harness_code, infrastructure_error = None, None
    try:
        restore = ledger.install()
        target = root / suite["script"]
        raw = output / "legacy-raw-report.json"
        sys.argv = [str(target), *suite["arguments"], "--output", str(raw)]
        try:
            runpy.run_path(str(target), run_name="__main__")
            harness_code = 0
        except SystemExit as error:
            harness_code = int(error.code or 0)
        if harness_code not in (0, 1) or not raw.exists():
            raise RuntimeError("legacy-harness-incomplete")
        baseline = json.loads((root / suite["baseline"]).read_text())
        raw_report = json.loads(raw.read_text())
        if (len(ledger.rows) != suite["n"] or len(raw_report["rows"]) != suite["n"] or
                [r["id"] for r in ledger.rows] != [r["id"] for r in suite["rows"]]):
            raise RuntimeError("complete-case-ledger-required")
        for actual, raw_row in zip(ledger.rows, raw_report["rows"], strict=True):
            for key in ("id", "expected", "sha256", "action", "error", "model_evidence_complete", "replacement_sha256"):
                if actual.get(key) != raw_row.get(key):
                    raise RuntimeError("legacy-and-observer-row-disagreement:" + key)
        if ledger.loads != Counter(person=1, mobileclip=1, nudenet=1, yunet=1) or ledger.warmups != Counter(person=1, mobileclip=1, nudenet=1):
            raise RuntimeError("exact-three-session-warmup-contract")
        if ledger.runtime_builds != 1 or ledger.failures:
            raise RuntimeError("model-or-observation-contract")
        record.update(summarize(ledger.rows, baseline))
        if name == "formats116":
            record["passed"] = record["passed"] and all(row["correct"] for row in ledger.rows)
        record.update(legacy_harness_passed=raw_report.get("passed"), legacy_receipt_sha256=sha(raw),
                      legacy_scope_fields_are_historical_and_not_novelty_evidence=True)
        verify_runtime(plan)
    except BaseException as error:
        infrastructure_error = {"type": type(error).__name__, "detail": str(error)[:240]}
        record["passed"] = False
    finally:
        restore()
        sys.argv = saved_argv
        record.update(finished_utc=utc(), infrastructure_error=infrastructure_error,
            legacy_harness_exit=harness_code, model_load_attempts=dict(ledger.loads),
            actual_forward_attempts=dict(ledger.calls), zero_warmups=dict(ledger.warmups),
            svg_renderer_process_attempts=ledger.renderer_processes,
            observation_failures=ledger.failures, rows=ledger.rows,
            minimum_host_mem_available=ledger.minimum_available,
            ru_maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        write_json(output / "report.json", record)
    return 2 if infrastructure_error else (0 if record["passed"] else 1)


def supervise(plan, plan_path):
    observed = attest_cgroup(plan)
    output = Path(plan["output_root"])
    output.mkdir(exist_ok=False)
    try:
        write_json(output / "preflight.json", preflight(plan))
    except BaseException as error:
        write_json(output / "runner-summary.json", {"schema": 1, "finished_utc": utc(), "passed": False,
            "infrastructure_error": {"type": type(error).__name__, "detail": str(error)[:240]},
            "phase": "preflight", "phases": [], "model_sessions": 0, "model_forwards": 0,
            "new_independent_accuracy_samples": 0, "production_or_release_authorized": False})
        return 2
    records, failure = [], None
    resources_before = resource_snapshot(observed["path"])
    child = None
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               PURELINE_CLASSIFIER_SOURCE="/srv/pureline-poc/source", PURELINE_RUNTIME_ROOT="/srv/pureline-poc")

    def stop():
        try:
            if child is not None and child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait(timeout=5)
            return None
        except BaseException as error:
            return {"type": type(error).__name__, "detail": str(error)[:160]}

    def signal_stop(number, frame):
        stop()
        raise RuntimeError("supervisor-signal-" + str(number))

    signal.signal(signal.SIGTERM, signal_stop)
    signal.signal(signal.SIGINT, signal_stop)
    started = utc()
    try:
        for name, suite in plan["suites"].items():
            if memory_available() < plan["resource"]["host_memory_floor"]:
                raise RuntimeError("host-memory-floor-before-phase")
            print(json.dumps({"stage": "phase-start", "suite": name, "utc": utc(), "new_independent_samples": 0}), flush=True)
            began = time.monotonic()
            with (output / (name + ".log")).open("x") as log:
                child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--plan", str(plan_path), "--suite", name],
                    env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                while child.poll() is None:
                    if time.monotonic() - began > suite["outer_seconds"]:
                        raise RuntimeError("phase-outer-deadline")
                    if memory_available() < plan["resource"]["host_memory_floor"]:
                        raise RuntimeError("host-memory-floor")
                    time.sleep(1)
                code = child.returncode
            child = None
            remaining = [int(value) for value in (Path(observed["path"]) / "cgroup.procs").read_text().split()]
            if remaining != [os.getpid()]:
                raise RuntimeError("unexpected-retained-phase-process")
            path = output / name / "report.json"
            result = json.loads(path.read_text()) if path.exists() else None
            item = {"suite": name, "exit_code": code, "wall_seconds": time.monotonic() - began,
                    "receipt": str(path), "receipt_sha256": sha(path) if path.exists() else None,
                    "passed": bool(result and result.get("passed")), "by_label": result.get("by_label") if result else None,
                    "new_regressions": result.get("new_regressions") if result else None}
            records.append(item)
            print(json.dumps({"stage": "phase-finish", **item}), flush=True)
            write_json(output / (name + "-checkpoint.json"), item)
            if code not in (0, 1) or not result or result.get("infrastructure_error"):
                raise RuntimeError("incomplete-phase-stop")
        verify_runtime(plan)
    except BaseException as error:
        failure = {"type": type(error).__name__, "detail": str(error)[:240]}
    finally:
        cleanup_error = stop()
        resources_after = resource_snapshot(observed["path"])
        try:
            remaining = (Path(observed["path"]) / "cgroup.procs").read_text().split()
        except OSError:
            remaining = None
        final_failures = final_observation_failures(resources_after, remaining, os.getpid())
        if failure is None and (cleanup_error or final_failures):
            failure = {"type": "FinalObservationFailure", "detail": ",".join(final_failures), "cleanup_error": cleanup_error}
        receipt = {"schema": 1, "started_utc": started, "finished_utc": utc(), "observed_cgroup": observed,
                   "plan_sha256": sha(plan_path), "runtime_identity": plan["runtime_identity"],
                   "passed": failure is None and len(records) == 6 and all(r["passed"] for r in records),
                   "phases": records, "infrastructure_error": failure, "new_independent_accuracy_samples": 0,
                   "production_or_release_authorized": False,
                   "resources_before": resources_before, "resources_after": resources_after,
                   "cleanup_error": cleanup_error, "final_observation_failures": final_failures,
                   "phase_process_reaped": child is None or child.poll() is not None,
                   "remaining_cgroup_processes": remaining}
        write_json(output / "runner-summary.json", receipt)
    return 0 if receipt["passed"] else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--suite", choices=tuple(COUNTS))
    parser.add_argument("--preflight-only", type=Path)
    args = parser.parse_args()
    plan = load_plan(args.plan, execution=args.preflight_only is None)
    if args.preflight_only:
        write_json(args.preflight_only, preflight(plan))
        return 0
    return run_suite(plan, args.suite, args.plan) if args.suite else supervise(plan, args.plan)


if __name__ == "__main__":
    raise SystemExit(main())
