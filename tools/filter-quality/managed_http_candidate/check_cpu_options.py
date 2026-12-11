"""Focused constructor-option controls; zero real native/model calls."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from downstream.ort_cpu_options import configured_cpu_sessions
import onnxruntime as ort
from onnxruntime.capi import onnxruntime_inference_collection as collection


class Settings:
    def __init__(self, value=None):
        self.data = {} if value is None else {"cpu_thread_spinning": value}
    def section(self, name):
        assert name == "runtime"
        return self.data


passed = []
original = ort.InferenceSession
native_original = collection.C.InferenceSession
with configured_cpu_sessions(Settings()):
    assert ort.InferenceSession is original
passed.append("missing-option-preserves-default-factory")
with configured_cpu_sessions(Settings(True)):
    assert ort.InferenceSession is original
passed.append("explicit-true-preserves-default-factory")
for value in [0, 1, "false", []]:
    try:
        with configured_cpu_sessions(Settings(value)):
            raise AssertionError("invalid-flag-accepted")
    except ValueError:
        pass
passed.append("invalid-flag-types-rejected")
calls = []


class FakeSession:
    _enable_fallback = False
    def get_providers(self):
        return ["CPUExecutionProvider"]


def fake_factory(*args, **kwargs):
    calls.append((args, kwargs))
    return FakeSession()


ort.InferenceSession = fake_factory
try:
    options = ort.SessionOptions()
    options.intra_op_num_threads, options.inter_op_num_threads = 2, 1
    with configured_cpu_sessions(Settings(False)):
        result = ort.InferenceSession("fake.onnx", sess_options=options, providers=["CPUExecutionProvider"])
        assert isinstance(result, FakeSession)
        assert options.intra_op_num_threads == 2 and options.inter_op_num_threads == 1
        assert options.get_session_config_entry("session.intra_op.allow_spinning") == "0"
        assert options.get_session_config_entry("session.inter_op.allow_spinning") == "0"
        assert calls[0][1]["enable_fallback"] is False and calls[0][1]["read_config_from_model"] is False
        try:
            ort.InferenceSession("fake.onnx", sess_options=options, providers=["CUDAExecutionProvider"])
            raise AssertionError("non-cpu-accepted")
        except RuntimeError:
            pass
        assert len(calls) == 1
        try:
            with configured_cpu_sessions(Settings(False)):
                raise AssertionError("overlapping-startup-accepted")
        except RuntimeError:
            pass
    assert ort.InferenceSession is fake_factory
    passed += ["only-qualified-scheduling-options-set", "non-cpu-rejected-before-constructor", "overlap-rejected", "factory-restored"]
finally:
    ort.InferenceSession = original

native_calls = []


def failed_native(*args):
    native_calls.append(True)
    raise RuntimeError("controlled-native-construction-failure")


collection.C.InferenceSession = failed_native
try:
    try:
        with configured_cpu_sessions(Settings(False)):
            ort.InferenceSession("fake.onnx", sess_options=ort.SessionOptions(), providers=["CPUExecutionProvider"])
        raise AssertionError("expected-native-failure")
    except RuntimeError as error:
        assert str(error) == "controlled-native-construction-failure"
    assert len(native_calls) == 1 and ort.InferenceSession is original
    passed.append("actual-pinned-constructor-failure-no-fallback-restored")
finally:
    collection.C.InferenceSession = native_original
report = {"passed": True, "controls": passed, "passed_count": len(passed),
          "real_native_constructors": 0, "real_model_forwards": 0}
Path(sys.argv[1]).write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
