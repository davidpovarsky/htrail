#!/usr/bin/env python3
"""Retain failed reproduction and its raw finite tensors; no model inference."""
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

RECEIPT_SHA = "01f3fad7523cd17ffc9379c61ab7d76d9f9739cf7f49074cdcbe28c3b50d5607"
FP32_REFERENCE_SHA = "028e9b40cbcb69fbed6c24ee5568c6f325b1d03501cc0c86b1f800efcf4241bd"
FP32_REFERENCE_RAW = "b42fb38cd21305b8ff016d9b29aef9732a89968035220c1ed247235209dfb3d9"


def sha(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            result.update(block)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--fp32-reference", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sha(args.receipt) != RECEIPT_SHA:
        raise RuntimeError("failed-reproduction-receipt-changed")
    if args.output.exists():
        raise RuntimeError("output-already-exists")
    receipt = json.loads(args.receipt.read_text())
    if receipt["diagnostic_complete"] is not False or receipt["required_identity_checks"] != {
            "retained_repaired_embedding_matches": False,
            "unchanged_prefix_stage2_matches_separate_v2_control": True}:
        raise RuntimeError("failed-identity-result-changed")
    if receipt["model_sessions"] != 1 or receipt["forward_attempts"] != 1 or receipt["forward_returns"] != 1:
        raise RuntimeError("recorded-execution-count-changed")
    rows = receipt["checkpoints"]
    if len(rows) != 65 or sum(row["bytes"] for row in rows) != 12460040:
        raise RuntimeError("retained-output-membership-changed")
    effective = receipt["effective_graph"]
    if sha(effective["path"]) != effective["sha256"]:
        raise RuntimeError("same-session-effective-graph-changed")
    if sha(args.fp32_reference) != FP32_REFERENCE_SHA:
        raise RuntimeError("saved-original-fp32-reference-changed")
    reference = np.load(args.fp32_reference, allow_pickle=False)
    if (reference.dtype != np.float32 or reference.shape != (1,512)
            or not np.isfinite(reference).all()
            or hashlib.sha256(reference.tobytes(order="C")).hexdigest() != FP32_REFERENCE_RAW):
        raise RuntimeError("saved-fp32-tensor-invalid")
    embedding_row = next(row for row in rows if row["name"] == "embedding")
    embedding = np.load(embedding_row["npy_path"], allow_pickle=False)
    if (sha(embedding_row["npy_path"]) != embedding_row["npy_sha256"]
            or hashlib.sha256(embedding.tobytes(order="C")).hexdigest() != embedding_row["raw_sha256"]
            or embedding.dtype != np.float32 or embedding.shape != (1,512)):
        raise RuntimeError("retained-embedding-invalid")
    finite = bool(np.isfinite(embedding).all())
    comparison = {"observational_only": True, "all_finite": finite,
        "cosine": None, "maximum_absolute_delta": None, "rms_delta": None,
        "does_not_override_failed_reproduction_or_qualify_candidate": True}
    if finite:
        first, second = embedding.astype(np.float64).ravel(), reference.astype(np.float64).ravel()
        norm = float(np.linalg.norm(first))
        reference_norm = float(np.linalg.norm(second))
        comparison.update(norm_l2_float64=norm,
            maximum_absolute_delta=float(np.max(np.abs(first-second))),
            rms_delta=float(np.sqrt(np.mean((first-second)**2))))
        if norm > 0 and reference_norm > 0:
            comparison["cosine"] = float(first @ second / (norm * reference_norm))
    args.output.mkdir()
    path = args.output / "raw-outputs.tar.gz"
    manifest = []
    with path.open("xb") as file_stream:
        with gzip.GzipFile(filename="", mode="wb", fileobj=file_stream, mtime=0, compresslevel=6) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as archive:
                for index, row in enumerate(rows):
                    source = Path(row["npy_path"])
                    if sha(source) != row["npy_sha256"]:
                        raise RuntimeError("retained-file-changed")
                    info = tarfile.TarInfo(f"outputs/{index:03d}.npy")
                    info.size, info.mode, info.mtime = source.stat().st_size, 0o644, 0
                    with source.open("rb") as stream:
                        archive.addfile(info, stream)
                    manifest.append({"archive_name": info.name, "tensor_name": row["name"],
                        "file_bytes": info.size, "file_sha256": row["npy_sha256"],
                        "raw_sha256": row["raw_sha256"], "shape": row["shape"], "dtype": row["dtype_name"]})
    with tarfile.open(path, "r:gz") as archive:
        members = archive.getmembers()
        if [member.name for member in members] != [row["archive_name"] for row in manifest]:
            raise RuntimeError("archive-membership-mismatch")
        for member, row in zip(members, manifest, strict=True):
            stream = archive.extractfile(member)
            if stream is None or hashlib.sha256(stream.read()).hexdigest() != row["file_sha256"]:
                raise RuntimeError("archive-member-digest-mismatch")
    result = {"schema": 1, "source_receipt_sha256": RECEIPT_SHA,
        "script_sha256": sha(Path(__file__)), "model_sessions": 0, "model_forwards": 0,
        "image_calls": 0, "only_retained_tensors_read": True,
        "reproduction_qualified": False, "candidate_qualified": False, "production_activation": False,
        "required_identity_checks": receipt["required_identity_checks"],
        "all_65_checkpoints_observed_finite": all(row["finite_elements"] == row["elements"] for row in rows),
        "embedding_raw_sha256": embedding_row["raw_sha256"],
        "saved_fp32_reference_file_sha256": FP32_REFERENCE_SHA,
        "saved_fp32_reference_raw_sha256": FP32_REFERENCE_RAW,
        "observational_saved_fp32_comparison": comparison,
        "effective_graph_retained_in_place": effective,
        "archive": {"path": str(path), "sha256": sha(path), "bytes": path.stat().st_size,
            "files": 65, "npy_bytes": sum(row["file_bytes"] for row in manifest),
            "every_member_reopened_and_digest_verified": True},
        "archive_manifest": manifest, "ru_maxrss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "interpretation": "The instrumented execution is finite but fails the required "
            "repaired-embedding identity check. It does not reproduce or qualify the "
            "uninstrumented repair. The observed tensor comparison is not a substitute "
            "for that failed diagnostic contract."}
    if "onnxruntime" in sys.modules:
        raise RuntimeError("unexpected-model-runtime-import")
    with (args.output / "analysis.json").open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({key: value for key, value in result.items() if key != "archive_manifest"}))


if __name__ == "__main__":
    main()
