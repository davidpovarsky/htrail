#!/usr/bin/env python3
"""Export already-computed public numerical fixtures; performs no inference."""
from __future__ import annotations
import argparse
import hashlib
import json
import pathlib
import numpy as np
from PIL import Image, __version__ as pillow_version

CHECKPOINT = "cd28f55fbbc1829f99d9ac9b38a16d259a22889739c8728ea877610201feff7b"
SOURCE = "419778480ab6ec0590e5d3831b3afb3b46ab2aa3"
ARCHIVE = "160caa4dee4b3772bc3c95e71ee7dfe3159309b3a9896dc59e24f2dfedf182bd"
IDS = [f"challenge-{n:02d}" for n in (2, 6, 13, 14, 15, 16, 30, 34, 35, 39)]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--conversion", type=pathlib.Path, required=True)
    p.add_argument("--compiled-model", type=pathlib.Path, required=True)
    p.add_argument("--output", type=pathlib.Path, required=True)
    args = p.parse_args()
    assert pillow_version == "11.2.1"
    receipt = json.loads((args.conversion / "receipt.json").read_text())
    archive = args.conversion / "reference-batch.npz"
    assert receipt["numerical_passed"] is True
    assert receipt["checkpoint_sha256"] == CHECKPOINT and receipt["upstream_source_commit"] == SOURCE
    assert receipt["full_tensor_archive_sha256"] == ARCHIVE and sha(archive) == ARCHIVE
    assert args.compiled_model.suffix == ".mlmodelc" and args.compiled_model.is_dir() and not args.compiled_model.is_symlink()
    assert not args.output.exists()
    files = []
    for path in sorted(args.compiled_model.rglob("*")):
        assert not path.is_symlink()
        if path.is_file():
            assert path.stat().st_size <= 64 * 1024 * 1024
            files.append({"path": str(path.relative_to(args.compiled_model)), "bytes": path.stat().st_size, "sha256": sha(path)})
    assert 1 <= len(files) <= 128
    args.output.mkdir(mode=0o700)
    report = {"schema": 1, "scope": "test-only-prepared-tensor-parity", "checkpointSHA256": CHECKPOINT,
              "upstreamCommit": SOURCE, "archiveSHA256": ARCHIVE, "compiledFiles": files, "rows": [], "resizeCases": [], "pillowVersion": pillow_version,
              "coordinateAtol": 0.05, "coordinateRtol": 0.0005,
              "probabilityAtol": 0.0001, "probabilityRtol": 0.0001, "boxAtol": 0.001}
    by_id = {row["id"]: row for row in receipt["rows"]}
    with np.load(archive, allow_pickle=False) as batch:
        for fixture in IDS:
            row = by_id[fixture]
            assert row["passed"] is True
            out = {"id": fixture, "width": row["width"], "height": row["height"], "scale": row["scale"],
                   "expectedPeople": row["coreml_people"]}
            for kind, key, shape in [("input", fixture + "_input", (1, 3, 416, 416)),
                                     ("output", fixture + "_coreml", (1, 3549, 85))]:
                value = batch[key]
                assert value.dtype == np.float32 and value.shape == shape and np.isfinite(value).all()
                data = np.ascontiguousarray(value, dtype="<f4").tobytes()
                path = args.output / f"{fixture}.{kind}.f32"
                path.write_bytes(data); path.chmod(0o600)
                out[kind + "Path"] = path.name; out[kind + "SHA256"] = hashlib.sha256(data).hexdigest()
            assert out["inputSHA256"] == row["tensor_sha256"]
            report["rows"].append(out)
    for index, (width, height) in enumerate([(1, 1), (2, 1), (1, 2), (7, 11), (416, 416), (639, 427), (427, 639), (1000, 1), (1, 1000), (2048, 67)]):
        y, x, c = np.indices((height, width, 3))
        rgb = ((x * 17 + y * 29 + c * 53 + (x * y) % 251) % 256).astype(np.uint8)
        scale = min(416 / width, 416 / height)
        target = (max(1, int(width * scale)), max(1, int(height * scale)))
        resized = np.asarray(Image.fromarray(rgb).resize(target, Image.Resampling.BILINEAR))
        canvas = np.full((416, 416, 3), 114, dtype=np.uint8)
        canvas[:target[1], :target[0]] = resized[:, :, ::-1]
        tensor = np.ascontiguousarray(canvas.transpose(2, 0, 1), dtype="<f4")[None]
        path = args.output / f"resize-{index:02d}.rgb"
        path.write_bytes(rgb.tobytes()); path.chmod(0o600)
        report["resizeCases"].append({"id": f"resize-{index:02d}", "width": width, "height": height,
            "path": path.name, "sha256": sha(path), "tensorSHA256": hashlib.sha256(tensor.tobytes()).hexdigest()})
    path = args.output / "manifest.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n"); path.chmod(0o600)
    print(json.dumps({"schema": 1, "inference_calls": 0, "cases": len(report["rows"]), "manifest_sha256": sha(path),
                      "compiled_files": len(files), "output_bytes": sum(p.stat().st_size for p in args.output.iterdir())}))

if __name__ == "__main__":
    main()
