#!/usr/bin/env python3
"""Analyze and archive retained tensors; no model runtime import or inference."""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import resource
import sys
import tarfile
import numpy as np

RECEIPT_SHA = "a424d9284fd83fc99535ca8b0e07b0e11e751bf3fc0eeb741081596c364c9b9a"


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sha(args.receipt) != RECEIPT_SHA:
        raise RuntimeError("retained-trace-receipt-changed")
    if args.output.exists():
        raise RuntimeError("archive-target-already-exists")
    receipt = json.loads(args.receipt.read_text())
    if not receipt["diagnostic_complete"] or not receipt["all_three_anchors_match"]:
        raise RuntimeError("trace-not-qualified-for-analysis")
    rows = receipt["boundaries"]
    if len(rows) != 76 or sum(row["bytes"] for row in rows) != 10010688:
        raise RuntimeError("typed-boundaries-changed")
    source = json.loads(args.source_audit.read_text())
    block0 = source["frozen_logits_roundtrips"][0]
    if block0["softmax"]["attributes"] != {"axis": -1}:
        raise RuntimeError("softmax-axis-changed")
    by_name = {row["name"]: row for row in rows}

    def load(name):
        row = by_name[name]
        path = Path(row["npy_path"])
        if sha(path) != row["npy_sha256"]:
            raise RuntimeError("retained-tensor-file-changed")
        value = np.load(path, allow_pickle=False)
        if hashlib.sha256(value.tobytes(order="C")).hexdigest() != row["raw_sha256"]:
            raise RuntimeError("retained-tensor-raw-bytes-changed")
        return value

    logits = load(block0["matmul"]["outputs"][0])
    narrowed = load(block0["downcast"]["outputs"][0])
    restored = load(block0["upcast"]["outputs"][0])
    softmax = load(block0["softmax"]["outputs"][0])
    if not np.isfinite(logits).all():
        raise RuntimeError("original-fp32-logits-not-finite")
    with np.errstate(over="ignore", invalid="ignore"):
        reconstructed_cast = logits.astype(np.float16)
    cast_exact = reconstructed_cast.tobytes(order="C") == narrowed.tobytes(order="C")
    upcast_exact = narrowed.astype(np.float32).tobytes(order="C") == restored.tobytes(order="C")
    positive_rows = np.isposinf(restored).any(axis=-1)
    all_negative_rows = np.isneginf(restored).all(axis=-1)
    any_nan_rows = np.isnan(softmax).any(axis=-1)
    all_nan_rows = np.isnan(softmax).all(axis=-1)
    if not cast_exact or not upcast_exact:
        raise RuntimeError("cast-byte-reconstruction-differs")
    analysis = {"schema": 1, "source_trace_receipt_sha256": RECEIPT_SHA,
        "source_audit_sha256": sha(args.source_audit), "script_sha256": sha(Path(__file__)),
        "model_sessions": 0, "model_forwards": 0, "image_calls": 0,
        "uses_only_retained_tensors": True, "numerical_candidate_edits": False,
        "fp32_logits_all_finite": True, "logits_min": float(logits.min()),
        "logits_max": float(logits.max()),
        "numpy_fp32_to_fp16_cast_bytes_match_observed": cast_exact,
        "numpy_fp16_to_fp32_cast_bytes_match_observed": upcast_exact,
        "positive_infinity_count": int(np.isposinf(narrowed).sum()),
        "negative_infinity_count": int(np.isneginf(narrowed).sum()),
        "softmax_axis": -1, "softmax_row_width": int(softmax.shape[-1]),
        "rows_with_positive_infinity": int(positive_rows.sum()),
        "rows_all_negative_infinity": int(all_negative_rows.sum()),
        "softmax_rows_with_any_nan": int(any_nan_rows.sum()),
        "softmax_rows_all_nan": int(all_nan_rows.sum()),
        "softmax_nan_rows_exactly_positive_infinity_rows": bool(np.array_equal(any_nan_rows, positive_rows)),
        "softmax_nan_count": int(np.isnan(softmax).sum()),
        "upstream_observed_tensors_all_finite": all(
            row["finite_elements"] == row["elements"]
            for row in rows[:next(i for i, row in enumerate(rows)
                                 if row["name"] == block0["downcast"]["outputs"][0])]),
        "attribution": "The recorded v2 FP32 logits are finite; a pure dtype conversion exactly "
            "reproduces its first infinities. All observed Softmax NaN rows correspond to rows "
            "with positive infinity. This analyzes retained data and does not run an alternate "
            "Softmax, model, candidate, image or quality case.",
        "repair_limit": "The earlier four-chain repair removed this exact source edge in all four "
            "attention blocks, yet its only saved embedding is NaN. No intermediate from that "
            "repaired execution was saved, so the remaining first-failure location is unresolved. "
            "The repaired graph and failed-v2 trace are distinct runs/graphs; equal all-NaN "
            "embedding bytes cannot identify an identical internal failure."}
    args.output.mkdir()
    archive_path = args.output / "raw-outputs.tar.gz"
    manifest = []
    with archive_path.open("xb") as file_stream:
        with gzip.GzipFile(filename="", mode="wb", fileobj=file_stream, mtime=0, compresslevel=6) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as archive:
                for index, row in enumerate(rows):
                    path = Path(row["npy_path"])
                    if sha(path) != row["npy_sha256"]:
                        raise RuntimeError("retained-output-changed-before-archive")
                    info = tarfile.TarInfo(f"outputs/{index:03d}.npy")
                    info.size = path.stat().st_size
                    info.mtime = 0
                    info.mode = 0o644
                    with path.open("rb") as stream:
                        archive.addfile(info, stream)
                    manifest.append({"archive_name": info.name, "tensor_name": row["name"],
                        "file_bytes": info.size, "file_sha256": row["npy_sha256"],
                        "raw_sha256": row["raw_sha256"], "shape": row["shape"],
                        "dtype": row["dtype_name"]})
    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive.getmembers()
        if [member.name for member in members] != [row["archive_name"] for row in manifest]:
            raise RuntimeError("archive-membership-mismatch")
        for member, row in zip(members, manifest, strict=True):
            stream = archive.extractfile(member)
            if stream is None or hashlib.sha256(stream.read()).hexdigest() != row["file_sha256"]:
                raise RuntimeError("archive-file-digest-mismatch")
    analysis["archive"] = {"path": str(archive_path), "sha256": sha(archive_path),
        "bytes": archive_path.stat().st_size, "files": 76,
        "npy_bytes": sum(row["file_bytes"] for row in manifest),
        "every_file_reopened_and_digest_verified": True}
    analysis["archive_manifest"] = manifest
    analysis["ru_maxrss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if "onnxruntime" in sys.modules:
        raise RuntimeError("unexpected-model-runtime-import")
    with (args.output / "analysis.json").open("x") as stream:
        json.dump(analysis, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({key: value for key, value in analysis.items() if key != "archive_manifest"}))


if __name__ == "__main__":
    main()
