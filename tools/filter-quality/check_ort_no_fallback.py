"""Qualify the pinned ORT Python fallback branches with fake native work only."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from unittest.mock import patch

import onnxruntime as ort
from onnxruntime.capi import onnxruntime_inference_collection as collection
from ort_no_fallback import without_ort_fallback

results = []
original_outer = ort.InferenceSession
original_native = collection.C.InferenceSession
native_attempts = []
forward_attempts = []
options = ort.SessionOptions()
options.intra_op_num_threads = 1
options.inter_op_num_threads = 1
options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
names = ["intra_op_num_threads", "inter_op_num_threads", "execution_mode",
         "graph_optimization_level", "enable_mem_pattern", "enable_cpu_mem_arena",
         "enable_mem_reuse", "enable_profiling", "use_deterministic_compute"]
before = {name: getattr(options, name) for name in names}
providers = ["CPUExecutionProvider"]
constructor_error = RuntimeError("controlled-native-constructor-failure")


def fail_native(*args):
    native_attempts.append(args)
    assert args[0] is options
    raise constructor_error


# Execute the actual pinned Python constructor. The C constructor is a raising
# stub, so the absence of a second C call tests its internal fallback branch.
with patch.object(collection.C, "InferenceSession", fail_native):
    try:
        with without_ort_fallback() as audit:
            ort.InferenceSession("fixture.onnx", sess_options=options, providers=providers)
        raise AssertionError("expected-constructor-failure")
    except RuntimeError as error:
        assert error is constructor_error
    assert len(native_attempts) == 1 and len(audit["attempts"]) == 1
    assert not audit["attempts"][0]["completed"]
results.append("actual-ORT-Python-constructor-propagates-one-fake-native-failure")


class FakeNative:
    error = None
    result = object()

    def run(self, outputs, feeds, run_options):
        forward_attempts.append((outputs, feeds, run_options))
        if self.error is not None:
            raise self.error
        return self.result


native = FakeNative()


def fake_create(session, supplied_providers, provider_options, disabled_optimizers=None):
    assert session._sess_options is options and supplied_providers is providers
    assert provider_options is None and disabled_optimizers is None
    session._sess = native
    session._inputs_meta = []
    session._outputs_meta = []
    session._providers = providers


def forbid_real_native(*args):
    raise AssertionError("real-native-work-is-forbidden-in-controls")


# Exercise actual ORT Session.run with a fake delegate raising its own EPFail.
# With fallback enabled, this branch would rebuild providers and retry.
with patch.object(original_outer, "_create_inference_session", fake_create), \
        patch.object(collection.C, "InferenceSession", forbid_real_native):
    with without_ort_fallback() as audit:
        session = ort.InferenceSession("fixture.onnx", sess_options=options, providers=providers)
        assert session._enable_fallback is False
        outputs, feeds = ["fixture-output"], {"fixture-input": object()}
        forward_error = collection.C.EPFail("controlled-provider-forward-failure")
        native.error = forward_error
        try:
            session.run(outputs, feeds)
            raise AssertionError("expected-forward-failure")
        except collection.C.EPFail as error:
            assert error is forward_error
        assert len(forward_attempts) == 1 and len(audit["attempts"]) == 1
        assert forward_attempts[0][0] is outputs and forward_attempts[0][1] is feeds
        results.append("actual-ORT-Python-run-propagates-one-fake-EPFail-without-retry")
        native.error = None
        assert session.run(outputs, feeds) is native.result
        assert len(forward_attempts) == 2
        results.append("successful-forward-preserves-arguments-and-result-identity")
        assert before == {name: getattr(options, name) for name in names}
        for key in ("session.intra_op.allow_spinning", "session.inter_op.allow_spinning"):
            try:
                options.get_session_config_entry(key)
            except RuntimeError:
                pass
            else:
                raise AssertionError("guard-added-a-session-option")
        results.append("one-thread-options-unchanged-no-spinning-option-added")
        try:
            ort.InferenceSession("fixture.onnx", sess_options=options,
                                 providers=providers, enable_fallback=True)
            raise AssertionError("explicit-fallback-should-fail")
        except RuntimeError as error:
            assert str(error) == "evaluation-forbids-ort-fallback"
        assert len(audit["attempts"]) == 1
        results.append("explicit-fallback-rejected-before-construction")

assert ort.InferenceSession is original_outer
assert collection.C.InferenceSession is original_native
results.append("all-global-hooks-restored-after-success-and-error")
report = {"passed": True, "controls": results, "controls_passed": len(results),
          "real_native_constructors": 0, "real_model_forwards": 0,
          "controlled_fake_native_constructor_calls": len(native_attempts),
          "controlled_fake_forward_calls": len(forward_attempts),
          "sample_images_loaded": 0}
Path(sys.argv[1]).write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
