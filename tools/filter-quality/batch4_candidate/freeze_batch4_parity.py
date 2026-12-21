#!/usr/bin/env python3
"""Freeze known numerical inputs without constructing any model session."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import numpy as np
from PIL import Image


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    destination = args.lab / "batch4-preparation-01"
    output = destination / "parity-inputs.npz"
    manifest_path = destination / "parity-inputs.json"
    assert not output.exists() and not manifest_path.exists()
    package = args.repo / "tools/filter-quality"
    sys.path.insert(0, str(package))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    from local_image_filter.inference.onnx_session import OnnxSession
    def forbidden(*args, **kwargs):
        raise AssertionError("No model construction in parity input preparation")
    OnnxSession.__init__ = forbidden
    from local_image_filter.config import load_settings
    from local_image_filter.image.decode import decode_image
    from local_image_filter.inference.mobileclip import MobileCLIPClassifier
    from downstream.coverage_pipeline import AspectPreservingClassifier, FrameGeometry
    settings = load_settings(args.config)
    configured = settings.section("models")["mobileclip"]
    processing = settings.section("processing")
    preprocessing = SimpleNamespace(
        input_size=int(configured["input_size"]), image_scale=float(configured["image_scale"]),
        mean=np.asarray(configured["mean"], dtype=np.float32),
        std=np.asarray(configured["std"], dtype=np.float32),
    )
    geometry = FrameGeometry()
    tensor_only = SimpleNamespace(input_size=preprocessing.input_size,
                                  classify=lambda image, person_id, crop_id: MobileCLIPClassifier._tensor(preprocessing, image))
    preparer = AspectPreservingClassifier(tensor_only, geometry=geometry)
    rows, tensors = [], []
    def append(identifier, data, extra):
        decoded = decode_image(data, maximum_dimension=int(processing["maximum_dimension"]),
                               maximum_total_pixels=int(processing["maximum_total_pixels"]),
                               animated_image_mode="replace")
        with geometry.inspection() as frame:
            frame.crop_sources["parity-scene"] = "wholeImageFallback"
            tensor = np.array(preparer.classify(decoded.image, "parity-scene", "parity-crop"), copy=True, order="C")
        assert tensor.shape == (1, 3, 256, 256) and tensor.dtype == np.float32 and np.isfinite(tensor).all()
        rows.append({"id": identifier, "image_sha256": digest(data), "tensor_sha256": digest(tensor.tobytes()), **extra})
        tensors.append(tensor)

    pangea_sha = "21de2a3e19a60fd4d933919f6aa491a775fa1a42d0709aa3e677fac51d712bdd"
    original = args.lab / "wikipedia-01/failed-public-inputs" / (pangea_sha + ".bin")
    data = original.read_bytes()
    assert digest(data) == pangea_sha and len(data) == 316480
    historical_path = package / "evidence/remote-v5-resume-20261128/pangea-diagnostic-result-20261128-01/receipt.json"
    historical = json.loads(historical_path.read_text())["static_frames"]
    with Image.open(io.BytesIO(data)) as source:
        assert source.n_frames == 38
        for index in range(38):
            source.seek(index)
            png = io.BytesIO()
            source.convert("RGBA").save(png, format="PNG")
            append(f"pangea-{index:02}", png.getvalue(), {"kind": "known-animation-frame", "frame": index})
            assert rows[-1]["image_sha256"] == historical[index]["composited_png_sha256"]
            assert rows[-1]["tensor_sha256"] == historical[index]["hypothetical_whole_scene_tensor"]["sha256"]
    selection = json.loads((destination / "parity-selected-source-rows.json").read_text())
    ordered_ids = ["fourth-01", "fourth-40", "final-03", "final-30", "final-40", "postfix-08", "postfix-29", "challenge-14"]
    by_id = {value["row"]["id"]: value for value in selection}
    assert set(by_id) == set(ordered_ids)
    for identifier in ordered_ids:
        selected = by_id[identifier]
        row = selected["row"]
        source = Path(selected["root"]) / row["path"]
        data = source.read_bytes()
        assert digest(data) == row["sha256"] and len(data) == row["bytes"]
        append(identifier, data, {"kind": "consumed-known-whole-image-probe", "source": str(source),
                                 "bytes": row["bytes"], "original_label": row["expected"],
                                 "manifest_sha256": selected["manifest_sha256"]})
    assert len(rows) == len(tensors) == 46
    with output.open("xb") as stream:
        np.savez_compressed(stream, tensors=np.concatenate(tensors, axis=0))
    manifest = {"schema": 1, "model_sessions": 0, "model_forwards": 0, "network_requests": 0,
                "new_independent_samples": 0, "count": 46, "rows": rows,
                "pangea_input_sha256": pangea_sha, "pangea_historical_tensors_equal": 38,
                "tensor_file": output.name, "tensor_file_sha256": digest(output.read_bytes()),
                "tensor_shape": [46, 3, 256, 256], "dtype": "float32",
                "config_sha256": digest(args.config.read_bytes()),
                "preprocessing": "Pinned AspectPreservingClassifier wholeImageFallback and MobileCLIPClassifier._tensor after pinned decode_image. Eight consumed images are whole-scene numerical probes, not actual detected crop or renewed accuracy results.",
                "source_files": {"mobileclip.py": digest(Path(sys.modules[MobileCLIPClassifier.__module__].__file__).read_bytes()),
                                 "preparer.py": digest(Path(__file__).read_bytes()),
                                 "historical_pangea_receipt": digest(historical_path.read_bytes())}}
    with manifest_path.open("x") as stream:
        json.dump(manifest, stream, indent=2)
        stream.write("\n")
    print(json.dumps({"rows": len(rows), "bytes": output.stat().st_size,
                      "manifest_sha256": digest(manifest_path.read_bytes()), "tensor_sha256": manifest["tensor_file_sha256"],
                      "historical_pangea_tensors_equal": 38, "model_forwards": 0}))


if __name__ == "__main__":
    main()
