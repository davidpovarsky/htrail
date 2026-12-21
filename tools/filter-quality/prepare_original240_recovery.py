#!/usr/bin/env python3
"""Reconstruct original-240 membership from exact frozen public corpus metadata.

No network, image decoding, inference, mutation of labels, or results-row claim.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

EXPECTED_SOURCE_HASHES = {
    "main.json": "592dd80686141d54da26dd84eb66d2e60a5dbadc3f3da75733283026a443182b",
    "composition-audit.json": "baba80f97104d7d2fe36185bb2529ce5bd0e2d78228c352c0c7aefd30e10f7f0",
    "receipt.json": "7f25b2be11b8c4d7abaa3bc0c19dc6ad1a87f4fc9e6a1eacb5eff30b84b29b0e",
}
SOURCE_REF = "5e1c5d440ba66315ae1597dff531e99b9817eafd"
SOURCE_REPOSITORY = "davidpovarsky/htrail"
EXPECTED_EXCLUDED_HOLDOUT_IDS = [
    "wikipedia-689839", "wikipedia-80598007", "wikipedia-31943597",
]
ALLOWED_SOURCE_HOSTS = {"randomuser.me", "thumb.wikimedia.org", "upload.wikimedia.org"}

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    loaded = {}
    observed_hashes = {}
    for filename, expected_hash in EXPECTED_SOURCE_HASHES.items():
        body = (args.source_dir / filename).read_bytes()
        observed_hashes[filename] = sha(body)
        if observed_hashes[filename] != expected_hash:
            raise ValueError(f"Frozen source SHA256 mismatch: {filename}")
        loaded[filename] = json.loads(body)
    source = loaded["main.json"]
    audit = loaded["composition-audit.json"]
    receipt = loaded["receipt.json"]
    if receipt["manifest_sha256"] != EXPECTED_SOURCE_HASHES["main.json"]:
        raise ValueError("Historical receipt manifest identity mismatch")
    if receipt["audit_sha256"] != EXPECTED_SOURCE_HASHES["composition-audit.json"]:
        raise ValueError("Historical receipt audit identity mismatch")
    if audit["holdout_inference_seen"] is not False:
        raise ValueError("Historical composition audit is not pre-inference")
    rows = source["rows"]
    exclusions = audit["excluded"]
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate canonical source ID")
    by_id = {row["id"]: row for row in rows}
    for excluded in exclusions:
        original = by_id[excluded["id"]]
        if original["sha256"] != excluded["sha256"] or original["split"] != excluded["split"]:
            raise ValueError("Composition exclusion differs from frozen source row")
    excluded_ids = {row["id"] for row in exclusions}
    holdout_excluded = [row["id"] for row in exclusions if row["split"] == "holdout"]
    if holdout_excluded != EXPECTED_EXCLUDED_HOLDOUT_IDS:
        raise ValueError("Historical holdout exclusions changed")
    selected = [row for row in rows if row["split"] == "holdout" and row["id"] not in excluded_ids]
    counts = Counter(row["expected"] for row in selected)
    mimes = Counter(row["mime"] for row in selected)
    source_counts = Counter(row["source"] for row in selected)
    byte_count = sum(row["bytes"] for row in selected)
    assert len(selected) == receipt["manifest_count"] == 240
    assert counts == {"block": 122, "allow": 118}
    assert mimes == {"image/jpeg": 230, "image/png": 10}
    assert source_counts == {"randomuser": 137, "wikipedia": 103}
    assert byte_count == 11272063
    assert sum(row["split"] == "holdout" for row in rows) == 243
    for field in ("id", "sha256", "path", "source_group"):
        values = [row[field] for row in selected]
        if len(set(values)) != len(values):
            raise ValueError(f"Repeated original field: {field}")
    for row in selected:
        url = urlsplit(row["source_url"])
        path = PurePosixPath(row["path"])
        if (url.scheme != "https" or url.hostname not in ALLOWED_SOURCE_HOSTS
                or url.username or url.password or url.fragment):
            raise ValueError("Unexpected public source URL")
        if path.is_absolute() or ".." in path.parts or path.parts[0] != "images":
            raise ValueError("Unsafe original relative path")
        if len(row["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in row["sha256"]):
            raise ValueError("Invalid original asset SHA256")
    membership_bytes = ("\n".join(row["id"] for row in selected) + "\n").encode("utf-8")
    asset_identity_bytes = ("\n".join(
        f'{row["id"]}\t{row["sha256"]}\t{row["bytes"]}\t{row["expected"]}\t{row["path"]}'
        for row in selected
    ) + "\n").encode("utf-8")
    manifest = {
        "schema_version": 1,
        "purpose": "Byte-identical recovery of original frozen holdout; no new evaluation",
        "source_repository": SOURCE_REPOSITORY,
        "source_ref": SOURCE_REF,
        "source_hashes": EXPECTED_SOURCE_HASHES,
        "selection": "Keep original manifest order; split == holdout; exclude every composition-audit excluded ID.",
        "historical_holdout_exclusions": holdout_excluded,
        "row_count": 240,
        "expected_counts": dict(sorted(counts.items())),
        "mime_counts": dict(sorted(mimes.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "expected_asset_bytes": byte_count,
        "canonical_ids_in_order_sha256": sha(membership_bytes),
        "asset_identity_lines_sha256": sha(asset_identity_bytes),
        "retention_rule": "All 240 rows remain; missing/hash mismatch is an explicit recovery failure.",
        "download_rule": "Only exact source_url bytes matching original SHA256 and length; no transform/substitution.",
        "results_jsonl_body_verified": False,
        "results_jsonl_limit": "Connector body was empty; do not claim prediction-row comparison.",
        "original_label_method": source["label_method"],
        "original_limitations": source["limitations"],
        "rows": selected,
    }
    body = json_bytes(manifest)
    evidence = {
        "schema_version": 1,
        "kind": "Offline canonical membership proof; no fetch, decode, or inference",
        "input_sha256": observed_hashes,
        "input_identity_matches_historical_receipt": True,
        "composition_audit_created_utc": audit["created_utc"],
        "composition_audit_holdout_inference_seen": audit["holdout_inference_seen"],
        "source_manifest_rows": len(rows),
        "source_holdout_rows_before_exclusions": 243,
        "all_original_exclusion_count": len(exclusions),
        "holdout_exclusions": holdout_excluded,
        "selected_rows": 240,
        "preserved_order_and_all_original_row_fields": True,
        "class_counts": dict(sorted(counts.items())),
        "mime_counts": dict(sorted(mimes.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "source_host_counts": dict(sorted(Counter(urlsplit(row["source_url"]).hostname for row in selected).items())),
        "original_asset_bytes": byte_count,
        "largest_original_asset_bytes": max(row["bytes"] for row in selected),
        "canonical_ids_in_order_sha256": sha(membership_bytes),
        "asset_identity_lines_sha256": sha(asset_identity_bytes),
        "recovery_manifest_sha256": sha(body),
        "results_jsonl_body_verified": False,
        "image_bytes_recovered": 0,
        "real_model_calls": 0,
        "pending": ["Root review before fetch", "Byte-identical public source recovery", "PNG frame-count check", "Separate native replay authorization"],
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "original240-recovery-20261128.json").write_bytes(body)
    (args.output_dir / "original240-recovery-membership-20261128.json").write_bytes(json_bytes(evidence))
    (args.output_dir / "original240-canonical-ids-20261128.txt").write_bytes(membership_bytes)
    print(json.dumps(evidence, indent=2))

if __name__ == "__main__":
    main()

