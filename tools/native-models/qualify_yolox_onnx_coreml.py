#!/usr/bin/env python3
"""Ten frozen prepared inputs: actual server ONNX vs original Torch/Core ML.

This experiment never changes model assets, policy, thresholds, network routing,
or app resources. Replaying captured outputs through the existing server decoder
adds no model calls. Pixel decoding on Apple and Pillow is a separate boundary.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ARCHIVE_SHA = "160caa4dee4b3772bc3c95e71ee7dfe3159309b3a9896dc59e24f2dfedf182bd"
CONVERSION_SHA = "5e97e51ee7123c8520c80b2d5623f50f59159d8334a5a982980356b4ac3f9f57"
MODEL_SHA = "72d105dbb8e6b4b2e8f8b37127c4fa330ada5b40c08e7270de96a3eb96ed290d"
IDS = [f"challenge-{number:02d}" for number in (2, 6, 13, 14, 15, 16, 30, 34, 35, 39)]
PINNED_SOURCE = {
    "inference/yolox_decoder.py": "4b84be76d31bae17f7d604193d899f09ca2fdad11481b8c58578a695f00f1900",
    "inference/detection_utils.py": "f5f5c8c0c9270e28c9e0ee08f39c4016ea0ac07a44a0bda0dfdc89edb2639aad",
    "inference/person_detector.py": "edc50b0c2c6a6fa8d5c4614fc82778fe447e3c9c3b971020b66bc4612def982d",
    "inference/onnx_session.py": "a31512b78666ab7ce6cd3cc5dd5417e6be539edd5e2e131fd682f24726c8467c",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    assert os.getuid() == 1002
    assert os.environ.get("PURELINE_YOLOX_PARITY_OPT_IN") == "ten-prepared-inputs-v1"
    root = args.root.resolve()
    assert str(root) == "/srv/pureline-poc/quality-20261128/native-yolox-coreml-20261128"
    out = root / "server-onnx-parity-v1"
    assert not out.exists(), "Preserve all previous attempts; no implicit retries"
    assert len(args.source_commit) == 40 and all(c in "0123456789abcdef" for c in args.source_commit)
    out.mkdir(mode=0o700)
    report = {
        "schema": 1, "source_commit": args.source_commit,
        "script_sha256": sha(Path(__file__)),
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Same server ONNX weights vs frozen Torch/CoreML prepared tensors and actual server decoder",
        "product_activated": False, "quality_samples_added": 0,
        "apple_image_pixel_parity": False, "threshold_changes": False,
        "model_loads": 0, "actual_forwards": 0, "decoder_replays": 0,
        "maximum_actual_forwards": 10, "rows": [], "passed": False,
        "tolerances": {"coordinate_atol": 0.05, "coordinate_rtol": 0.0005,
                       "probability_atol": 0.0001, "probability_rtol": 0.0001,
                       "confidence_and_normalized_box_atol": 0.001},
    }
    outputs = {}

    def save() -> None:
        (out / "receipt.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")

    save()
    try:
        import numpy as np
        import onnxruntime as ort
        from PIL import Image

        assert ort.__version__ == "1.27.0"
        source = Path("/srv/pureline-poc/source/CrossPlatformImageFilter/src/local_image_filter")
        for relative, expected in PINNED_SOURCE.items():
            assert sha(source / relative) == expected, relative
        archive = root / "reference-batch.npz"
        conversion = root / "receipt.json"
        model = Path("/srv/pureline-poc/models/person_detector_official_decoded.onnx")
        assert sha(archive) == ARCHIVE_SHA and sha(conversion) == CONVERSION_SHA
        assert sha(model) == MODEL_SHA
        prior = json.loads(conversion.read_text())
        assert prior["numerical_passed"] is True
        assert [r["id"] for r in prior["rows"]] == IDS
        report.update(archive_sha256=ARCHIVE_SHA, conversion_sha256=CONVERSION_SHA,
                      model_sha256=MODEL_SHA, pinned_source=PINNED_SOURCE,
                      ort_version=ort.__version__, numpy_version=np.__version__)
        save()
        sys.path.insert(0, str(source.parent))
        from local_image_filter.inference.onnx_session import OnnxSession
        from local_image_filter.inference.person_detector import PersonDetector

        report["model_loads"] = 1
        save()
        session = OnnxSession(model, ["CPUExecutionProvider"], 1, 1)
        assert session.providers == ["CPUExecutionProvider"]
        assert len(session.inputs) == len(session.outputs) == 1
        assert list(session.inputs[0].shape) == [1, 3, 416, 416]
        report["session"] = session.describe()
        configuration = {"adapter": "yolox", "input_size": 416, "class_count": 80,
                         "class_index": 0, "confidence_threshold": 0.30, "iou_threshold": 0.50}
        with np.load(archive, allow_pickle=False) as batch:
            for row in prior["rows"]:
                fixture = row["id"]
                tensor = batch[fixture + "_input"]
                assert tensor.shape == (1, 3, 416, 416) and tensor.dtype == np.float32
                assert hashlib.sha256(tensor.tobytes()).hexdigest() == row["tensor_sha256"]
                assert np.isfinite(tensor).all()
                report["actual_forwards"] += 1
                assert report["actual_forwards"] <= 10
                save()
                start = time.perf_counter()
                actual = np.asarray(session.run({session.inputs[0].name: tensor})[0])
                elapsed = (time.perf_counter() - start) * 1000
                assert actual.shape == (1, 3549, 85) and actual.dtype == np.float32
                assert np.isfinite(actual).all()
                outputs[fixture + "_onnx"] = actual
                comparisons = []
                for name in ("torch", "coreml"):
                    expected = batch[fixture + "_" + name]
                    coordinate = bool(np.allclose(actual[..., :4], expected[..., :4], atol=0.05, rtol=0.0005))
                    probability = bool(np.allclose(actual[..., 4:], expected[..., 4:], atol=0.0001, rtol=0.0001))
                    comparisons.append({"reference": name, "coordinate_passed": coordinate,
                        "probability_passed": probability,
                        "max_coordinate_difference": float(np.max(np.abs(actual[..., :4] - expected[..., :4]))),
                        "max_probability_difference": float(np.max(np.abs(actual[..., 4:] - expected[..., 4:])))})

                class ReplaySession:
                    inputs, outputs = session.inputs, session.outputs
                    calls = 0

                    def run(self, feeds):
                        assert set(feeds) == {session.inputs[0].name}
                        assert np.array_equal(feeds[session.inputs[0].name], tensor)
                        self.calls += 1
                        assert self.calls == 1
                        return [actual]

                replay = ReplaySession()
                detector = PersonDetector(replay, configuration)
                # Only the prepared tensor is replaced; existing detect/NMS/
                # PersonDetector sort and BoundingBox mapping run unchanged.
                detector.detector._tensor = lambda image: (tensor, row["scale"])
                image = Image.new("RGB", (row["width"], row["height"]))
                people = detector.detect(image)
                assert replay.calls == 1
                report["decoder_replays"] += 1
                decoded = [{"confidence": p.confidence, "box": [p.bounding_box.x, p.bounding_box.y,
                              p.bounding_box.width, p.bounding_box.height]} for p in people]
                decoder_pass = len(decoded) == len(row["coreml_people"])
                if decoder_pass:
                    decoder_pass = all(abs(a["confidence"] - b["confidence"]) <= 0.001
                        and max(abs(x-y) for x, y in zip(a["box"], b["box"], strict=True)) <= 0.001
                        for a, b in zip(decoded, row["coreml_people"], strict=True))
                passed = decoder_pass and all(c["coordinate_passed"] and c["probability_passed"] for c in comparisons)
                report["rows"].append({"id": fixture, "input_sha256": row["tensor_sha256"],
                    "inference_ms": elapsed, "comparisons": comparisons, "actual_server_people": decoded,
                    "decoder_passed": decoder_pass, "passed": passed})
                save()
        report["passed"] = len(report["rows"]) == 10 and all(r["passed"] for r in report["rows"])
    except Exception as error:
        report["failure_type"] = type(error).__name__
        report["failure_detail"] = str(error)[:1000]
    finally:
        if outputs:
            import numpy as np
            archive_out = out / "server-outputs.npz"
            np.savez_compressed(archive_out, **outputs)
            report["outputs_sha256"] = sha(archive_out)
        report["finished_utc"] = datetime.now(timezone.utc).isoformat()
        save()
    print(json.dumps({k: report.get(k) for k in ["passed", "model_loads", "actual_forwards", "decoder_replays", "failure_type", "failure_detail"]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
