#!/usr/bin/env python3
"""Four fake-native guard groups, importing neither OpenCV nor ONNX Runtime."""
import json
from types import SimpleNamespace
from yunet_attempt_audit import YuNetAttemptAudit


class Pixels:
    dtype = "uint8"
    shape = (128, 128, 3)
    def tobytes(self):
        return b"fake-pixels"


def rejected(function):
    try:
        function()
    except RuntimeError:
        return
    raise AssertionError("expected-guard-rejection")


def make(*, fail_create=False, fail_detect=False):
    counts = {"constructors": 0, "detects": 0}
    current = {"request_id": 1, "frame": 0}
    result = object()
    pixels = Pixels()
    class Detector:
        def setInputSize(self, size):
            assert size == (128, 128)
        def detect(self, value):
            assert value is pixels
            counts["detects"] += 1
            if fail_detect:
                raise RuntimeError("native-detect-failed")
            return result
    def factory(*args):
        counts["constructors"] += 1
        if fail_create:
            raise RuntimeError("native-create-failed")
        return Detector()
    module = SimpleNamespace(FaceDetectorYN_create=factory)
    audit = YuNetAttemptAudit(module, "/known/face_yunet_2026may.onnx", maximum_detects=2,
                             context=lambda: current.copy(), changed=lambda: None)
    audit.install()
    create = lambda: module.FaceDetectorYN_create("/known/face_yunet_2026may.onnx", "", (320, 320), 0.65, 0.3, 100)
    return module, audit, create, current, counts, result, pixels, factory


def main():
    groups = []
    module, audit, create, current, counts, result, pixels, factory = make()
    value = create()
    value.setInputSize((128, 128))
    assert value.detect(pixels) is result
    rejected(create)
    rejected(lambda: value.detect(pixels))
    current["frame"] = 1
    assert value.detect(pixels) is result
    current["frame"] = 2
    rejected(lambda: value.detect(pixels))
    assert counts == {"constructors": 1, "detects": 2}
    assert len(audit.constructors) == 1 and len(audit.detects) == 2
    audit.restore()
    assert module.FaceDetectorYN_create is factory
    groups.append("exact-input-return-pass-through-and-constructor-detect-bounds")
    module, audit, create, current, counts, result, pixels, factory = make(fail_create=True)
    rejected(create)
    rejected(create)
    assert counts == {"constructors": 1, "detects": 0} and audit.constructors[0]["completed"] is False
    audit.restore()
    groups.append("failed-native-constructor-consumes-attempt")
    module, audit, create, current, counts, result, pixels, factory = make(fail_detect=True)
    value = create()
    rejected(lambda: value.detect(pixels))
    rejected(lambda: value.detect(pixels))
    assert counts == {"constructors": 1, "detects": 1} and audit.detects[0]["completed"] is False
    audit.restore()
    groups.append("failed-native-detect-consumes-frame-and-attempt")
    module, audit, create, current, counts, result, pixels, factory = make()
    rejected(lambda: module.FaceDetectorYN_create("/wrong/model.onnx", "", (320, 320), 0.65, 0.3, 100))
    value = create()
    current["request_id"] = None
    rejected(lambda: value.detect(pixels))
    assert counts == {"constructors": 1, "detects": 0}
    audit.restore()
    groups.append("wrong-model-and-outside-frame-work-rejected-before-native-call")
    print(json.dumps({"schema": 1, "passed": True, "groups_passed": len(groups), "groups": groups,
                      "real_yunet_constructors": 0, "real_yunet_detects": 0,
                      "real_ort_constructors": 0, "real_ort_forwards": 0}, indent=2))


if __name__ == "__main__":
    main()
