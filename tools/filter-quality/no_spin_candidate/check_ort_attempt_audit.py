"""Exercise the actual pinned ORT Python constructor with no native/model work."""
import json
from pathlib import Path
import sys

import onnxruntime as ort
from onnxruntime.capi import onnxruntime_inference_collection as collection

from ort_attempt_audit import ORTAttemptAudit, _ObservedNative


def options():
    value = ort.SessionOptions()
    value.intra_op_num_threads = 2
    value.inter_op_num_threads = 1
    value.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    value.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return value


results = []
original_native = collection.C.InferenceSession
original_outer = ort.InferenceSession
native_calls = []


def failed_native(*args):
    native_calls.append(True)
    raise RuntimeError("controlled-native-constructor-failure")


collection.C.InferenceSession = failed_native
audit = ORTAttemptAudit(ort, collection, maximum_sessions=1, maximum_forwards=1)
try:
    audit.install()
    for expected in ["controlled-native-constructor-failure", "outer-session-attempt-budget"]:
        try:
            ort.InferenceSession("fixture.onnx", sess_options=options(), providers=["CPUExecutionProvider"])
            raise AssertionError("expected-failure")
        except RuntimeError as error:
            assert str(error) == expected, str(error)
            results.append(expected)
    assert len(native_calls) == len(audit.native_attempts) == len(audit.outer_attempts) == 1
    assert not audit.native_attempts[0]["completed"] and not audit.outer_attempts[0]["completed"]
    assert not audit.initializations and not audit.forwards
    results.append("native-constructor-failure-no-fallback-or-retry")

    class FailedRun:
        def run(self, *args):
            raise RuntimeError("controlled-native-forward-failure")
    proxy = _ObservedNative(FailedRun(), audit, "fake-model")
    for expected in ["controlled-native-forward-failure", "native-forward-budget"]:
        try:
            proxy.run(None, {}, None)
            raise AssertionError("expected-failure")
        except RuntimeError as error:
            assert str(error) == expected
            results.append(expected)
    assert len(audit.forwards) == 1 and not audit.forwards[0]["completed"]
finally:
    audit.restore()
    collection.C.InferenceSession = original_native
assert ort.InferenceSession is original_outer and collection.C.InferenceSession is original_native
results.append("all-hooks-restored")
report = {"passed": True, "controls": results, "controls_passed": len(results),
          "real_native_constructors": 0, "real_model_forwards": 0,
          "controlled_fake_native_constructor_calls": len(native_calls),
          "source_bound": True}
Path(sys.argv[1]).write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
