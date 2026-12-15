#!/usr/bin/env python3
"""Acquire fixed v2 public candidates; exact cache reuse, no model imports/calls."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

V2_SHA = "0f692355ac9a2fdaf03321473baaab56565fa97b390c8cf37113b280577e45c5"
V3_SHA = "22098f372f24d258e5dafad7cd9748e905e7a1c3975db5284f4f4d2b1f30ff11"
IO_SHA = "32ec07c138d177b65aac24c312f107068d465d7113bebac50c396a3f0eb76022"
PRIOR_SHA = "92aae5c0cc47042689355efb24244289be9fc2422c802a8aed64f405adc0d9a2"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--batch", required=True)
    p.add_argument("--metadata-version", type=int, choices=(2, 3), default=2)
    args = p.parse_args()
    assert args.batch.isdigit() and len(args.batch) == 2
    root = Path(__file__).resolve().parent
    io = root / "acquire_fifth80_public.py"
    assert digest(io.read_bytes()) == IO_SHA
    assert digest((root / "corpus/fifth80/acquisition-v2-protocol.json").read_bytes()) == V2_SHA
    if args.metadata_version == 3:
        assert digest((root / "corpus/fifth80/acquisition-v3-protocol.json").read_bytes()) == V3_SHA
    prior_path = root / "corpus/fifth80/prior-source-index.json"
    assert digest(prior_path.read_bytes()) == PRIOR_SHA
    spec = importlib.util.spec_from_file_location("public_io", io)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    prior = json.loads(prior_path.read_text())
    previous_sources = {m.canonical_file(r.get(k)) for r in prior["rows"]
                        for k in ("source_group", "source_url", "original_source_url", "file_description_url")}
    previous_hashes = {r.get("sha256") for r in prior["rows"] if r.get("sha256")}
    choices = json.loads(args.plan.read_text())
    assert isinstance(choices, list) and 0 < len(choices) <= 506
    assert len({(c["key"], c["candidate"], c["width"]) for c in choices}) == len(choices)
    receipts = args.out / ("asset-receipts-v" + str(args.metadata_version))
    receipts.mkdir(exist_ok=True)
    assets = args.out / ("assets-v" + str(args.metadata_version))
    assets.mkdir(exist_ok=True)
    a = m.Acquisition(args.out)
    selected = []
    for choice in choices:
        assert set(choice) == {"key", "candidate", "width"}
        assert type(choice["candidate"]) is int and choice["candidate"] >= 0
        assert choice["width"] in (128, 960)
        f = args.out / ("metadata-v" + str(args.metadata_version)) / (choice["key"] + ".json")
        metadata = json.loads(f.read_text())
        assert metadata["protocol_v2_sha256"] == V2_SHA
        if args.metadata_version == 3:
            assert metadata["protocol_v3_sha256"] == V3_SHA
        candidate = metadata["candidates"][choice["candidate"]]
        assert candidate["index"] == choice["candidate"]
        info = candidate["info"]
        assert info and info["mime"] in ("image/jpeg", "image/png", "image/webp")
        canonical = m.canonical_file(candidate["canonical_file"])
        assert canonical and canonical not in previous_sources
        name = choice["key"] + "-c" + str(choice["candidate"]) + "-w" + str(choice["width"])
        assert not (receipts / (name + ".json")).exists()
        selected.append((choice, candidate, info, canonical, name, digest(f.read_bytes())))
    # Ask the publisher for a supported thumbnail. Never construct a width URL.
    thumb_cache_path = args.out / "thumbnail-v2-cache.json"
    thumb_cache = json.loads(thumb_cache_path.read_text()) if thumb_cache_path.exists() else {}
    names = list(dict.fromkeys(c[1]["canonical_file"] for c in selected
                             if c[0]["width"] == 128 and c[3] not in thumb_cache))
    for start in range(0, len(names), 30):
        batch_names = names[start:start + 30]
        value, rec = a.api("commons.wikimedia.org", {
            "prop": "imageinfo", "titles": "|".join(batch_names), "redirects": 1,
            "iiprop": "url|size|mime|sha1", "iiurlwidth": 128},
            "v2-supported-thumbnails-" + args.batch + "-" + str(start))
        assert rec["status"] == "ok", "publisher-thumbnail-metadata-failed-no-retry"
        for page in value.get("query", {}).get("pages", []):
            info = page.get("imageinfo", [])
            if info:
                thumb_cache[m.canonical_file(page["title"])] = {
                    "info": info[0], "request": rec, "requested_width": 128}
        thumb_cache_path.write_text(json.dumps(thumb_cache, ensure_ascii=False, indent=2) + "\n")
    # Reuse only byte-verified assets from this owned acquisition and exact URL.
    reusable = {}
    for directory in dict.fromkeys((args.out / "asset-receipts", args.out / "asset-receipts-v2", receipts)):
        for f in sorted(directory.glob("*.json")):
            row = json.loads(f.read_text())
            path = Path(row["asset_path"]) if row.get("asset_path") else None
            if path is None:
                continue
            assert path.resolve().is_relative_to(args.out.resolve())
            data = path.read_bytes()
            assert digest(data) == row["received_sha256"]
            request = row["request"]
            for url in (request.get("url"), request.get("final_url")):
                if url:
                    reusable[url] = (str(path), row["received_sha256"], str(f), digest(f.read_bytes()), request)
    done = []
    for choice, candidate, info, canonical, name, metadata_sha in selected:
        thumbnail_proof = thumb_cache.get(canonical) if choice["width"] == 128 else None
        selected_info = thumbnail_proof["info"] if thumbnail_proof else info
        if choice["width"] == 128:
            assert thumbnail_proof is not None, "missing-supported-thumbnail-source"
        url = m.valid_url(selected_info.get("thumburl") or selected_info["url"])
        row = {"schema": 2, "choice": choice, "source": candidate,
               "metadata_sha256": metadata_sha, "protocol_v2_sha256": V2_SHA,
               "plan_sha256": digest(args.plan.read_bytes()),
               "publisher_thumbnail": thumbnail_proof, "visual_label_review": "pending",
               "predictions": 0, "acquired_utc": m.now()}
        row["metadata_version"] = args.metadata_version
        if args.metadata_version == 3:
            row["protocol_v3_sha256"] = V3_SHA
        if url in reusable:
            path, sha, reference, reference_sha, rec = reusable[url]
            row.update(asset_path=path, received_sha256=sha, request=rec,
                       reused_exact_public_bytes={"receipt": reference, "receipt_sha256": reference_sha})
        elif url in a.seen:
            rec = next(r for r in reversed(a.calls) if r["url"] == url)
            row.update(request=rec, received_sha256=None,
                       acquisition_failure="prior-request-retained-no-repeat-or-retry")
        else:
            data, rec = a.fetch(url, "asset", "v2-" + name)
            row.update(request=rec, received_sha256=digest(data) if data is not None else None)
            if data is not None:
                ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[info["mime"]]
                dest = assets / (name + ext)
                assert not dest.exists()
                dest.write_bytes(data)
                row["asset_path"] = str(dest)
        row["prior_exact_hash_duplicate"] = row.get("received_sha256") in previous_hashes
        target = receipts / (name + ".json")
        target.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n")
        if row.get("asset_path"):
            reusable[url] = (row["asset_path"], row["received_sha256"], str(target),
                             digest(target.read_bytes()), row["request"])
        done.append({"choice": choice, "asset_path": row.get("asset_path"),
                     "reused": "reused_exact_public_bytes" in row,
                     "sha256": row.get("received_sha256"),
                     "prior_exact_hash_duplicate": row["prior_exact_hash_duplicate"],
                     "error": row.get("acquisition_failure") or row["request"].get("error")})
    summary = {"schema": 2, "at_utc": m.now(), "choices": len(done), "rows": done,
               "payload_bytes": a.used, "predictions": 0,
               "plan_sha256": digest(args.plan.read_bytes()), "source_sha256": digest(Path(__file__).read_bytes())}
    summary["metadata_version"] = args.metadata_version
    (args.out / ("assets-v" + str(args.metadata_version) + "-summary-" + args.batch + ".json")).write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"choices": len(done), "assets": sum(bool(r["asset_path"]) for r in done),
                      "reused": sum(r["reused"] for r in done), "payload_bytes": a.used,
                      "predictions": 0}))

if __name__ == "__main__":
    main()
