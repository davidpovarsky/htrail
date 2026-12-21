#!/usr/bin/env python3
"""Exactly fourteen fixed-page lead lookups, no searches or model imports."""
import argparse, hashlib, importlib.util, json
from pathlib import Path

V3_SHA = "22098f372f24d258e5dafad7cd9748e905e7a1c3975db5284f4f4d2b1f30ff11"
IO_SHA = "32ec07c138d177b65aac24c312f107068d465d7113bebac50c396a3f0eb76022"
def sha(b): return hashlib.sha256(b).hexdigest()

def main():
    p = argparse.ArgumentParser(); p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(); root = Path(__file__).resolve().parent
    protocol = root / "corpus/fifth80/acquisition-v3-protocol.json"
    assert sha(protocol.read_bytes()) == V3_SHA
    plan = json.loads(protocol.read_text()); pages = plan["fixed_biography_pages"]
    assert len(pages) == len({x["page_id"] for x in pages}) == 14
    io = root / "acquire_fifth80_public.py"; assert sha(io.read_bytes()) == IO_SHA
    spec = importlib.util.spec_from_file_location("public_io", io)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    dest = args.out / "metadata-v3"; dest.mkdir(exist_ok=False)
    a = m.Acquisition(args.out)
    wiki, wiki_receipt = a.api("en.wikipedia.org", {
        "pageids": "|".join(str(x["page_id"]) for x in pages),
        "prop": "pageimages", "piprop": "name|original"}, "v3-fixed14-lead-images")
    (dest / "lead-response.json").write_text(json.dumps({"response": wiki, "receipt": wiki_receipt}, indent=2) + "\n")
    assert wiki_receipt["status"] == "ok", "lead-lookup-failed-no-retry"
    by_id = {r["pageid"]: r for r in wiki.get("query", {}).get("pages", [])}
    assert set(by_id).issubset({x["page_id"] for x in pages})
    names = list(dict.fromkeys("File:" + by_id[x["page_id"]]["pageimage"]
                 for x in pages if by_id.get(x["page_id"], {}).get("pageimage")))
    assert len(names) <= 14
    response, receipt = a.api("commons.wikimedia.org", {
        "titles": "|".join(names), "prop": "imageinfo", "redirects": 1,
        "iiprop": "url|size|mime|sha1|extmetadata", "iiextmetadatalanguage": "en",
        "iiurlwidth": 960}, "v3-fixed14-file-metadata") if names else ({}, None)
    (dest / "file-response.json").write_text(json.dumps({"response": response, "receipt": receipt}, indent=2) + "\n")
    assert not names or receipt["status"] == "ok", "file-lookup-failed-no-retry"
    found = {m.canonical_file(r.get("title")): r for r in response.get("query", {}).get("pages", [])}
    aliases = {m.canonical_file(r.get("from")): m.canonical_file(r.get("to"))
               for r in response.get("query", {}).get("normalized", []) + response.get("query", {}).get("redirects", [])}
    rows = []
    for page in pages:
        old_path = args.out / "metadata-v2" / (page["key"] + ".json")
        old = json.loads(old_path.read_text()); result = dict(old)
        result.update(protocol_v3_sha256=V3_SHA, v2_metadata_sha256=sha(old_path.read_bytes()))
        result["candidates"] = list(old["candidates"])
        lead = by_id.get(page["page_id"], {}).get("pageimage")
        c = m.canonical_file("File:" + lead) if lead else None; c = aliases.get(c, c)
        f = found.get(c, {}); info = f.get("imageinfo", [])
        duplicate = c is not None and c in {m.canonical_file(x["canonical_file"]) for x in old["candidates"]}
        if lead and not duplicate:
            result["candidates"].append({"index": len(result["candidates"]),
                "requested_file": "File:" + lead, "canonical_file": f.get("title"),
                "file_page_id": f.get("pageid"), "info": info[0] if info else None,
                "discovery": "v3-fixed-biography-lead-after-v2-candidates"})
        result["v3"] = {"page": page, "lead": lead, "duplicate_v2_source": duplicate,
                        "receipts": [wiki_receipt, receipt], "predictions": 0}
        (dest / (page["key"] + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        rows.append({"key": page["key"], "lead": lead, "duplicate": duplicate,
                     "added_index": len(old["candidates"]) if lead and not duplicate else None,
                     "has_info": bool(info)})
    summary = {"schema": 3, "at_utc": m.now(), "protocol_v3_sha256": V3_SHA,
               "source_sha256": sha(Path(__file__).read_bytes()), "rows": rows,
               "payload_bytes": a.used, "predictions": 0, "search_queries": 0}
    (args.out / "discovery-v3-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))

if __name__ == "__main__": main()
