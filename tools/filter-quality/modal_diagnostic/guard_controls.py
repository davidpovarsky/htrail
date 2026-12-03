"""Focused source/fake-store checks: no Modal SDK import, no processes/models/assets."""
from __future__ import annotations
import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib
import json
import sys
import threading
import time

from common import ROOT, consume_initialization_claim, initialization_binding

RESULTS = []


class FakeAtomicStore:
    def __init__(self, response=True, lose_ack=False):
        self.lock = threading.Lock()
        self.data = {}
        self.calls = []
        self.response = response
        self.lose_ack = lose_ack

    def put(self, key, value, *, skip_if_exists):
        with self.lock:
            self.calls.append((key, value, skip_if_exists))
            assert skip_if_exists is True
            if key in self.data:
                return False
            self.data[key] = value
            if self.lose_ack:
                raise TimeoutError("synthetic lost acknowledgement")
            return self.response


def binding():
    return initialization_binding("a"*32, "b"*64, "c"*64, "d"*64)


def atomic_winner():
    store = FakeAtomicStore()
    def attempt(_):
        try:
            return consume_initialization_claim(store, binding())
        except RuntimeError as error:
            assert str(error) == "initialization-claim-consumed"
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(attempt, range(16)))
    winners = [r for r in rows if r is not None]
    assert len(winners) == len(store.data) == 1
    assert len(store.data["model-worker"].encode()) == 64
    assert all(call[2] is True for call in store.calls)
    return {"fake_contenders": 16, "winners": 1, "keys": 1, "value_bytes": 64,
            "actual_platform_calls": 0}


def ambiguous_and_replay():
    store = FakeAtomicStore(lose_ack=True)
    workers = []
    for expected in (TimeoutError, RuntimeError):
        try:
            consume_initialization_claim(store, binding())
            workers.append("would-start")
        except expected:
            pass
        else:
            raise AssertionError("ambiguous/replayed claim accepted")
    assert not workers and len(store.calls) == 2 and len(store.data) == 1
    return {"initial_lost_ack_worker_starts": 0, "replay_worker_starts": 0,
            "claim_resets": 0, "put_calls_per_attempt": 1}


def explicit_true_only():
    rejected = []
    for response in (False, None, 1, "true", {}):
        store = FakeAtomicStore(response=response)
        try:
            consume_initialization_claim(store, binding())
        except RuntimeError as error:
            assert str(error) == "initialization-claim-consumed"
            rejected.append(type(response).__name__)
        else:
            raise AssertionError("nonboolean acknowledgement accepted")
        assert len(store.calls) == 1
    return {"non_true_acknowledgements_rejected": rejected}


def binding_identity():
    arguments = ["a"*32, "b"*64, "c"*64, "d"*64]
    original = initialization_binding(*arguments)
    for index in range(4):
        changed = arguments.copy()
        changed[index] = "e"*len(changed[index])
        assert initialization_binding(*changed)["binding_sha256"] != original["binding_sha256"]
    store = FakeAtomicStore()
    bad = dict(original, binding_sha256="f"*64)
    try:
        consume_initialization_claim(store, bad)
    except RuntimeError as error:
        assert str(error) == "initialization-binding-identity"
    else:
        raise AssertionError("invalid identity accepted")
    assert store.calls == []
    return {"bound_components": ["run", "plan", "source_lock", "model_upload_manifest"],
            "invalid_identity_store_calls": 0}


def source_order():
    tree = ast.parse((ROOT / "launch.py").read_text())
    cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "Diagnostic")
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
    calls = lambda n, name: [v for v in ast.walk(n) if isinstance(v, ast.Call)
                            and isinstance(v.func, ast.Name) and v.func.id == name]
    assert not calls(methods["enter"], "OwnedWorker")
    assert not calls(methods["inspect"], "OwnedWorker")
    ready = methods["ready"]
    claim = calls(ready, "consume_initialization_claim")
    owned = calls(ready, "OwnedWorker")
    assert len(claim) == len(owned) == 1 and claim[0].lineno < owned[0].lineno
    plan_checks = calls(ready, "load_frozen")
    assert len(plan_checks) == 1 and plan_checks[0].lineno < claim[0].lineno
    perform = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "perform")
    ready_calls = [n for n in ast.walk(perform) if isinstance(n, ast.Call)
                   and ast.unparse(n.func) == "instance.ready.remote.aio"]
    creates = [n for n in ast.walk(perform) if isinstance(n, ast.Call)
               and ast.unparse(n.func) == "modal.Dict.ephemeral"]
    assert len(ready_calls) == len(creates) == 1
    source = (ROOT / "common.py").read_text()
    common_tree = ast.parse(source)
    consume = next(n for n in common_tree.body if isinstance(n, ast.FunctionDef)
                   and n.name == "consume_initialization_claim")
    assert not any(isinstance(n, (ast.For, ast.While, ast.Try)) for n in ast.walk(consume))
    store_calls = [n for n in ast.walk(consume) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                   and n.func.value.id == "store"]
    assert len(store_calls) == 1 and store_calls[0].func.attr == "put"
    assert ast.unparse(consume.body[-2].test) == "added is not True"
    return {"claim_before_worker": True, "source_identity_before_claim": True,
            "ready_call_sites": 1, "ephemeral_store_creation_sites": 1,
            "retry_reset_delete_paths": 0, "enter_model_calls": 0}


def explicit_serialization():
    tree = ast.parse((ROOT / "launch.py").read_text())
    cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "Diagnostic")
    options = next(n for n in cls.decorator_list if isinstance(n, ast.Call)
                   and ast.unparse(n.func) == "app.cls")
    keywords = {k.arg: k.value for k in options.keywords}
    assert ast.literal_eval(keywords["serialized"]) is True
    assert ast.literal_eval(keywords["include_source"]) is False
    assert ast.literal_eval(keywords["retries"]) == 0
    app = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "modal.App")
    assert any(k.arg == "include_source" and ast.literal_eval(k.value) is False for k in app.keywords)
    return {"serialized": True, "automatic_source_inclusion": False, "configured_retries": 0}


def current_source_and_gate():
    import controls
    details = {"imports": controls.imports_safe(), "unapproved": controls.approval_gate(),
               "contract": controls.frozen_contract()}
    assert not ({"modal", "numpy", "onnxruntime", "PIL", "cv2"} & set(sys.modules))
    return details


def main():
    start = time.monotonic()
    checks = [
        ("atomic-fake-store-single-winner", atomic_winner),
        ("lost-acknowledgement-and-replay-fail-closed", ambiguous_and_replay),
        ("explicit-true-acknowledgement-only", explicit_true_only),
        ("run-source-model-binding", binding_identity),
        ("claim-before-model-construction-source", source_order),
        ("explicit-serialization-no-auto-source", explicit_serialization),
        ("current-source-gates-imports-policy", current_source_and_gate),
    ]
    try:
        for name, function in checks:
            began = time.monotonic()
            try:
                detail = function()
                RESULTS.append({"id": name, "passed": True, "details": detail,
                                "elapsed_ms": (time.monotonic()-began)*1000})
            except BaseException as error:
                RESULTS.append({"id": name, "passed": False, "error_type": type(error).__name__})
                raise
    finally:
        report = {"passed": len(RESULTS) == len(checks) and all(r["passed"] for r in RESULTS),
                  "controls": RESULTS, "elapsed_ms": (time.monotonic()-start)*1000,
                  "model_sessions": 0, "model_forwards": 0, "assets_read": 0,
                  "modal_imported": "modal" in sys.modules, "modal_account_calls": 0,
                  "real_preemption_qualification": False,
                  "scope": "Source and fake atomic-store semantics only; no real distributed store or Modal container"}
        print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
