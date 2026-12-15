"""Pure report and fake-session controls; no real model, process worker or Modal calls."""
from __future__ import annotations
import ast
import copy
import json
import sys
import time
from common import ROOT, load_frozen
from launch import final_report_passed
from worker import create_no_retry_session


def successful_report():
    return {"rows": [{"status": "complete"} for _ in range(101)],
            "remote_cleanup_verified": True, "production_identity_unchanged": True,
            "ephemeral_claim_context_closed": True, "owned_app_stop_returned": True,
            "cleanup": {"worker": {"proc_absent": True}, "controller_thread_exited": True}}


def report_cases():
    cases = []
    good = successful_report()
    assert final_report_passed(good) is True
    cases.append({"case": "all-results-and-cleanup-success", "passed": True})
    for field in ("error_type", "stop_error_type", "claim_context_error_type", "production_check_error_type"):
        bad = copy.deepcopy(good)
        bad[field] = "TimeoutError"
        assert final_report_passed(bad) is False
        cases.append({"case": "completed-results-with-" + field, "passed": True})
    for value in (False, 1, None):
        bad = copy.deepcopy(good)
        if value is None:
            del bad["owned_app_stop_returned"]
        else:
            bad["owned_app_stop_returned"] = value
        assert final_report_passed(bad) is False
        cases.append({"case": "stop-missing-or-not-boolean-true:" + repr(value), "passed": True})
    bad = copy.deepcopy(good)
    bad["error_type"] = None
    assert final_report_passed(bad) is False
    cases.append({"case": "recorded-error-key-rejected-even-if-null", "passed": True})
    return {"cases": cases, "row_count_each": 101, "all_prior_cleanup_fields_true": True}


class FakeEPFailure(RuntimeError):
    pass


class FakeSession:
    def __init__(self, enabled, providers):
        self._enable_fallback = enabled
        self.providers = providers
        self.disable_calls = 0
        self.run_attempts = 0
        self.recovery_attempts = 0

    def disable_fallback(self):
        self.disable_calls += 1
        self._enable_fallback = False

    def run(self):
        self.run_attempts += 1
        if self._enable_fallback:
            self.recovery_attempts += 1
        raise FakeEPFailure("synthetic EP error")


def failure_no_retry():
    calls = []
    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    def factory(path, **kwargs):
        calls.append({"path": path, **kwargs})
        return FakeSession(kwargs["enable_fallback"], kwargs["providers"])
    session = create_no_retry_session(factory, "synthetic.onnx",
                                      sess_options="synthetic-options", providers=providers)
    assert len(calls) == 1 and calls[0]["enable_fallback"] is False
    assert session._enable_fallback is False and session.disable_calls == 1
    assert session.providers is providers
    try:
        session.run()
    except FakeEPFailure:
        pass
    else:
        raise AssertionError("fake EP failure swallowed")
    assert session.run_attempts == 1 and session.recovery_attempts == 0
    constructor_attempts = []
    def failed_factory(*args, **kwargs):
        constructor_attempts.append(kwargs)
        assert kwargs["enable_fallback"] is False
        raise FakeEPFailure("synthetic constructor error")
    try:
        create_no_retry_session(failed_factory, "synthetic.onnx",
                                sess_options=None, providers=providers)
    except FakeEPFailure:
        pass
    else:
        raise AssertionError("fake constructor failure swallowed")
    assert len(constructor_attempts) == 1
    return {"fake_constructor_attempts": 1, "fake_run_attempts": 1,
            "automatic_recovery_attempts": 0, "failed_constructor_attempts": 1,
            "cuda_cpu_node_priority_preserved": True}


def fail_closed_state():
    calls = []
    class BrokenDisable(FakeSession):
        def disable_fallback(self):
            self.disable_calls += 1
    def broken(*args, **kwargs):
        calls.append(kwargs)
        return BrokenDisable(True, kwargs["providers"])
    try:
        create_no_retry_session(broken, "synthetic.onnx", sess_options=None,
                                providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
    except RuntimeError as error:
        assert str(error) == "automatic-ep-recovery-not-disabled"
    else:
        raise AssertionError("ineffective public disable accepted")
    assert len(calls) == 1
    try:
        create_no_retry_session(broken, "synthetic.onnx", sess_options=None,
                                providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
                                enable_fallback=True)
    except RuntimeError as error:
        assert str(error) == "automatic-ep-recovery-override"
    else:
        raise AssertionError("fallback override accepted")
    assert len(calls) == 1
    return {"ineffective_disable_rejected_before_warmup": True,
            "true_override_rejected_before_factory": True}


def wiring():
    plan, corpus, lock = load_frozen()
    tree = ast.parse((ROOT / "worker.py").read_text())
    factory = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "session_factory")
    calls = [n for n in ast.walk(factory) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "create_no_retry_session"]
    assert len(calls) == 1 and ast.unparse(calls[0].args[0]) == "original_session_factory"
    assert not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                   and n.func.id == "original_session_factory" for n in ast.walk(factory))
    guard = next(n for n in factory.body if isinstance(n, ast.If) and "session_attempts" in ast.unparse(n.test))
    assert guard.lineno < calls[0].lineno
    helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "create_no_retry_session")
    assert not any(isinstance(n, (ast.Try, ast.For, ast.While)) for n in ast.walk(helper))
    launch_tree = ast.parse((ROOT / "launch.py").read_text())
    main = next(n for n in launch_tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    assignments = [n for n in ast.walk(main) if isinstance(n, ast.Assign)
                   and any(ast.unparse(t) == "report['passed']" for t in n.targets)]
    assert len(assignments) == 1 and ast.unparse(assignments[0].value) == "final_report_passed(report)"
    assert plan["ort_automatic_ep_recovery"]["enabled"] is False
    assert plan["final_acceptance"]["requires_explicit_owned_app_stop"] is True
    assert len(corpus["rows"]) == 100
    return {"factory_wired_once_before_return_and_warmup": True, "no_retry_handler": True,
            "final_acceptance_is_pure_predicate": True, "plan_sha256": lock["plan_sha256"]}


def main():
    started = time.monotonic()
    rows = []
    try:
        for name, check in [("final-report-post-completion-errors", report_cases),
                            ("fake-factory-and-run-failure-no-retry", failure_no_retry),
                            ("fallback-state-and-override-fail-closed", fail_closed_state),
                            ("real-source-wiring-and-frozen-plan", wiring)]:
            try:
                rows.append({"id": name, "passed": True, "details": check()})
            except BaseException as error:
                rows.append({"id": name, "passed": False, "error_type": type(error).__name__})
                raise
    finally:
        forbidden = sorted({"modal", "onnxruntime", "numpy", "cv2", "PIL"} & set(sys.modules))
        report = {"passed": len(rows) == 4 and all(r["passed"] for r in rows) and not forbidden,
                  "controls": rows, "elapsed_ms": (time.monotonic()-started)*1000,
                  "forbidden_imports": forbidden, "real_sessions": 0, "real_forwards": 0,
                  "worker_processes": 0, "modal_account_calls": 0,
                  "scope": "Pure final-report checks and fake factory/session failures; no platform or GPU qualification"}
        print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
