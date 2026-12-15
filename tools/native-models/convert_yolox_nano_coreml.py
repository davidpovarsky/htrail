#!/usr/bin/env python3
"""Qualify an isolated FP32 Core ML export of the existing official detector.

This is an export/numerical experiment. It neither edits app resources nor
changes filtering policy, thresholds, server models or production services.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime, timezone

CHECKPOINT_SHA = "cd28f55fbbc1829f99d9ac9b38a16d259a22889739c8728ea877610201feff7b"
YOLOX_COMMIT = "419778480ab6ec0590e5d3831b3afb3b46ab2aa3"
CORPUS_SHA = "8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0"
IDS = [f"challenge-{n:02d}" for n in (2, 6, 13, 14, 15, 16, 30, 34, 35, 39)]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decode_people(output, width, height, scale, np):
    """Pinned YOLOX decoded-output semantics; class-aware NMS, person class 0."""
    boxes = []
    values = np.asarray(output, dtype=np.float32).reshape(3549, 85)
    if not np.isfinite(values).all():
        raise ValueError("nonfinite-detector-output")
    for index, row in enumerate(values):
        category = int(np.argmax(row[5:]))
        confidence = float(row[4]) * float(row[5 + category])
        if not 0 <= confidence <= 1:
            raise ValueError("invalid-detector-confidence")
        if category != 0 or confidence < 0.30:
            continue
        cx, cy, w, h = (float(x) / scale for x in row[:4])
        left, top = max(0, min(width, cx - w / 2)), max(0, min(height, cy - h / 2))
        right, bottom = max(left, min(width, cx + w / 2)), max(top, min(height, cy + h / 2))
        if right - left >= 1 and bottom - top >= 1:
            boxes.append({"row": index, "confidence": confidence,
                          "box": [left / width, top / height, (right-left) / width, (bottom-top) / height]})
    boxes.sort(key=lambda x: x["confidence"], reverse=True)
    kept = []
    for candidate in boxes:
        x, y, w, h = candidate["box"]
        suppress = False
        for previous in kept:
            a, b, c, d = previous["box"]
            intersection = max(0, min(x+w, a+c)-max(x, a))*max(0, min(y+h, b+d)-max(y, b))
            union = w*h+c*d-intersection
            if union > 0 and intersection / union >= 0.50:
                suppress = True
                break
        if not suppress:
            kept.append(candidate)
    return sorted(kept, key=lambda x: x["box"][2]*x["box"][3], reverse=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--fixture-root", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--attempt", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    root = args.work_dir.resolve()
    assert os.getuid() == 501 and root.name == "pureline-yolox-coreml-20261128"
    assert len(args.source_commit) == 40 and all(c in "0123456789abcdef" for c in args.source_commit)
    out = root / f"conversion-v{args.attempt}"
    assert not out.exists()
    out.mkdir()
    report = {"schema": 1, "source_commit": args.source_commit, "script_sha256": sha(Path(__file__)),
              "started_utc": datetime.now(timezone.utc).isoformat(),
              "scope": "Same official YOLOX Nano weights, FP32 CoreML/Torch numerical qualification only",
              "product_activation": False, "threshold_change": False, "rows": [],
              "tolerances": {"raw_coordinate_atol": 0.05, "raw_coordinate_rtol": 0.0005,
                             "raw_probability_atol": 0.0001, "raw_probability_rtol": 0.0001,
                             "post_nms_confidence_and_normalized_box_atol": 0.001,
                             "post_nms_count_and_order": "exact"}}
    def save():
        (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    save()
    try:
        import numpy as np
        import torch
        import coremltools as ct
        from PIL import Image, ImageOps

        assert torch.__version__.split("+")[0] == "2.7.0" and ct.__version__ == "9.0"
        assert np.__version__ == "1.26.4"
        boundary = np.zeros((1, 3549, 85), dtype=np.float32)
        boundary[0, 0, :6] = [50, 50, 100, 100, 1, 0.9]
        boundary[0, 1, :6] = [25, 50, 50, 100, 1, 0.8]
        assert len(decode_people(boundary, 100, 100, 1, np)) == 1
        boundary[0, 1, :] = 0
        boundary[0, 1, :5] = [50, 50, 100, 100, 1]
        boundary[0, 1, 6] = 0.99
        assert len(decode_people(boundary, 100, 100, 1, np)) == 1
        report["nms_boundary_and_class_isolation_controls"] = "PASS"
        torch.set_num_threads(2)
        torch.set_num_interop_threads(1)
        source = root / "yolox-source"
        head = subprocess.check_output(["/usr/bin/git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        assert head == YOLOX_COMMIT and not subprocess.check_output(["/usr/bin/git", "-C", str(source), "status", "--porcelain"])
        checkpoint = root / "yolox_nano.pth"
        assert sha(checkpoint) == CHECKPOINT_SHA
        manifest = args.fixture_root / "manifest.json"
        assert sha(manifest) == CORPUS_SHA
        corpus = json.loads(manifest.read_text())
        fixtures = {r["id"]: r for r in corpus["rows"] if r["id"] in IDS}
        assert set(fixtures) == set(IDS)
        for fixture in fixtures.values():
            p = args.fixture_root / fixture["path"]
            assert p.stat().st_size == fixture["bytes"] and sha(p) == fixture["sha256"]
        sys.path.insert(0, str(source))
        from yolox.exp import get_exp
        experiment = get_exp(None, "yolox-nano")
        experiment.test_size = (416, 416)
        model = experiment.get_model().eval()
        weights = torch.load(checkpoint, map_location="cpu", weights_only=True)
        model.load_state_dict(weights["model"], strict=True)
        model.head.decode_in_inference = True
        # Core ML 9 cannot lower the upstream decoder's in-place slice writes.
        # Keep an independent, unchanged decoded reference; export the exact
        # same arithmetic as a functional concat over the model's raw output.
        raw_model = copy.deepcopy(model)
        raw_model.head.decode_in_inference = False
        class FunctionalDecoded(torch.nn.Module):
            def __init__(self, raw):
                super().__init__()
                self.raw = raw
                grids, strides = [], []
                for stride in (8, 16, 32):
                    side = 416 // stride
                    y, x = torch.meshgrid(torch.arange(side), torch.arange(side), indexing="ij")
                    grids.append(torch.stack((x, y), 2).reshape(1, -1, 2).float())
                    strides.append(torch.full((1, side*side, 1), float(stride)))
                self.register_buffer("grid", torch.cat(grids, dim=1))
                self.register_buffer("stride", torch.cat(strides, dim=1))

            def forward(self, image):
                raw = self.raw(image)
                return torch.cat(((raw[..., :2]+self.grid)*self.stride,
                                  torch.exp(raw[..., 2:4])*self.stride, raw[..., 4:]), dim=-1)
        functional = FunctionalDecoded(raw_model).eval()
        zero = torch.zeros(1, 3, 416, 416, dtype=torch.float32)
        calls = {"reference": 0, "functional": 0}
        hook = model.register_forward_pre_hook(lambda *_: calls.__setitem__("reference", calls["reference"] + 1))
        functional_hook = functional.register_forward_pre_hook(lambda *_: calls.__setitem__("functional", calls["functional"] + 1))
        with torch.inference_mode():
            warmed = model(zero)
            assert tuple(warmed.shape) == (1, 3549, 85) and bool(torch.isfinite(warmed).all())
            assert torch.equal(warmed, functional(zero))
            traced = torch.jit.trace(functional, zero, strict=True, check_trace=True)
        hook.remove()
        functional_hook.remove()
        report.update(checkpoint_sha256=CHECKPOINT_SHA, upstream_source_commit=head,
                      torch_version=torch.__version__, coremltools_version=ct.__version__,
                      numpy_version=np.__version__, synthetic_torch_forwards=calls,
                      export_only_functional_decoder=True, zero_decoder_parity="EXACT",
                      compute_precision="FLOAT32", compute_units="CPU_ONLY",
                      input={"name": "images", "shape": [1, 3, 416, 416], "dtype": "float32",
                             "channels": "BGR", "range": [0, 255], "letterbox": "top-left,114",
                             "resize": "Pillow BILINEAR; floor(width*scale),floor(height*scale)"},
                      output={"name": "output", "shape": [1, 3549, 85], "dtype": "float32",
                              "layout": "decoded cx,cy,w,h,objectness,80 class probabilities"})
        save()
        converted = ct.convert(traced, source="pytorch", convert_to="mlprogram",
                               inputs=[ct.TensorType(name="images", shape=(1, 3, 416, 416), dtype=np.float32)],
                               outputs=[ct.TensorType(name="output", dtype=np.float32)],
                               minimum_deployment_target=ct.target.iOS16,
                               compute_precision=ct.precision.FLOAT32,
                               compute_units=ct.ComputeUnit.CPU_ONLY)
        converted.author = "Pureline; original YOLOX Nano by Megvii"
        converted.short_description = "Pinned YOLOX Nano decoded detector, FP32, experimental native parity"
        converted.license = "Apache-2.0; upstream YOLOX source and checkpoint"
        package = out / "PurelineYOLOXNanoDecoded416.mlpackage"
        converted.save(str(package))
        tested = ct.models.MLModel(str(package), compute_units=ct.ComputeUnit.CPU_ONLY)
        tensors = {}
        failures = []
        for fixture_id in IDS:
            fixture = fixtures[fixture_id]
            with Image.open(args.fixture_root / fixture["path"]) as source_image:
                image = ImageOps.exif_transpose(source_image).convert("RGB")
                width, height = image.size
                scale = min(416 / width, 416 / height)
                target = (max(1, int(width*scale)), max(1, int(height*scale)))
                resized = image.resize(target, Image.Resampling.BILINEAR)
                canvas = np.full((416, 416, 3), 114, dtype=np.uint8)
                canvas[:target[1], :target[0]] = np.asarray(resized)[:, :, ::-1]
                tensor = np.ascontiguousarray(canvas.transpose(2, 0, 1), dtype=np.float32)[None]
            started = time.perf_counter()
            with torch.inference_mode():
                reference_tensor = model(torch.from_numpy(tensor))
            torch_ms = (time.perf_counter()-started)*1000
            started = time.perf_counter()
            with torch.inference_mode():
                functional_tensor = functional(torch.from_numpy(tensor))
                assert torch.equal(reference_tensor, functional_tensor), "Functional decoder changed original Torch output"
                reference = reference_tensor.detach().cpu().numpy()
            functional_parity_ms = (time.perf_counter()-started)*1000
            started = time.perf_counter()
            actual = np.asarray(tested.predict({"images": tensor})["output"], dtype=np.float32)
            coreml_ms = (time.perf_counter()-started)*1000
            assert reference.shape == actual.shape == (1, 3549, 85)
            assert np.isfinite(reference).all() and np.isfinite(actual).all()
            reference_people = decode_people(reference, width, height, scale, np)
            actual_people = decode_people(actual, width, height, scale, np)
            same_people = len(reference_people) == len(actual_people)
            if same_people:
                same_people = all(abs(a["confidence"]-b["confidence"]) <= 0.001 and
                                  np.max(np.abs(np.array(a["box"])-np.array(b["box"]))) <= 0.001
                                  for a, b in zip(reference_people, actual_people))
            coordinate_pass = bool(np.allclose(actual[..., :4], reference[..., :4], atol=0.05, rtol=0.0005))
            probability_pass = bool(np.allclose(actual[..., 4:], reference[..., 4:], atol=0.0001, rtol=0.0001))
            passed = coordinate_pass and probability_pass and same_people
            if not passed:
                failures.append(fixture_id)
            row = {"id": fixture_id, "source_sha256": fixture["sha256"], "width": width, "height": height,
                   "functional_decoder_torch_parity": "EXACT",
                   "scale": scale, "resized": list(target), "tensor_sha256": hashlib.sha256(tensor.tobytes()).hexdigest(),
                   "torch_ms": torch_ms, "functional_parity_ms": functional_parity_ms, "coreml_ms": coreml_ms,
                   "max_coordinate_difference": float(np.max(np.abs(actual[..., :4]-reference[..., :4]))),
                   "max_probability_difference": float(np.max(np.abs(actual[..., 4:]-reference[..., 4:]))),
                   "coordinate_pass": coordinate_pass, "probability_pass": probability_pass,
                   "post_nms_pass": same_people, "passed": passed,
                   "torch_people": reference_people, "coreml_people": actual_people}
            report["rows"].append(row)
            tensors[fixture_id+"_input"] = tensor
            tensors[fixture_id+"_torch"] = reference
            tensors[fixture_id+"_coreml"] = actual
            save()
        batch = out / "reference-batch.npz"
        np.savez_compressed(batch, **tensors)
        report.update(public_image_torch_forwards=10, public_image_functional_torch_forwards=10,
                      public_image_coreml_forwards=10,
                      full_tensor_archive_sha256=sha(batch), full_tensor_archive_bytes=batch.stat().st_size,
                      failures=failures, numerical_passed=not failures,
                      package_files=[{"path": str(p.relative_to(package)), "bytes": p.stat().st_size, "sha256": sha(p)}
                                     for p in sorted(package.rglob("*")) if p.is_file()],
                      outcome="NUMERICAL_PASS_PENDING_SERVER_AND_SWIFT_PARITY" if not failures else "FAIL")
        assert sha(checkpoint) == CHECKPOINT_SHA and sha(manifest) == CORPUS_SHA
    except Exception as error:
        report.update(outcome="FAIL", error_type=type(error).__name__, error=str(error))
    finally:
        report["finished_utc"] = datetime.now(timezone.utc).isoformat()
        save()
    return 0 if report.get("numerical_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
