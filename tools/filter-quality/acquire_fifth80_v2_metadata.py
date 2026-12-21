#!/usr/bin/env python3
"""One fixed bitmap-only retrieval revision. Source metadata only, no models."""
from __future__ import annotations
import argparse, concurrent.futures, hashlib, importlib.util, json
from pathlib import Path

V2_SHA = "0f692355ac9a2fdaf03321473baaab56565fa97b390c8cf37113b280577e45c5"
BASE_SHA = "32ec07c138d177b65aac24c312f107068d465d7113bebac50c396a3f0eb76022"
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    args = argparse.ArgumentParser()
    args.add_argument("--protocol-v2", type=Path, required=True)
    args.add_argument("--out", type=Path, required=True)
    args = args.parse_args()
    assert sha(args.protocol_v2) == V2_SHA
    helper = Path(__file__).with_name("acquire_fifth80_public.py")
    assert sha(helper) == BASE_SHA
    spec = importlib.util.spec_from_file_location("bounded_public_acquisition_v1", helper)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    protocol = json.loads(args.protocol_v2.read_text())
    old_protocol_path = args.protocol_v2.with_name("sampling-protocol.json")
    assert sha(old_protocol_path) == protocol["original_protocol_sha256"]
    old_protocol = json.loads(old_protocol_path.read_text())
    seeds = []
    for st in old_protocol["strata"]:
        for group in ("primary_seeds", "reserve_seeds"):
            for i, value in enumerate(st[group], 1):
                seeds.append({"key": st["id"]+"-"+("p" if group == "primary_seeds" else "r")+str(i).zfill(2),
                              "seed": value, "stratum": st["id"], "category": st["category"],
                              "expected": st["expected"], "seed_group": group, "order": i})
    assert len(seeds) == 102 and len(protocol["fullbody_query_map"]) == 14
    old = {}
    info_cache = {}
    for seed in seeds:
        p = args.out/"metadata"/(seed["key"]+".json")
        old[seed["key"]] = (json.loads(p.read_text()), sha(p))
        for c in old[seed["key"]][0]["candidates"]:
            if c["info"]:
                value = {"candidate": c, "source_metadata": str(p), "source_metadata_sha256": sha(p)}
                for title in (c["requested_file"], c["canonical_file"]):
                    info_cache.setdefault(m.canonical_file(title), value)
    target = args.out/"metadata-v2"; target.mkdir(exist_ok=False)
    a = m.Acquisition(args.out)
    def one(seed):
        previous, previous_sha = old[seed["key"]]
        special = protocol["fullbody_query_map"].get(seed["key"])
        query = (special["query"] if special else seed["seed"]) + protocol["file_search_suffix"]
        maximum = protocol["fullbody_search_limit"] if special else protocol["ordinary_search_limit"]
        search, search_receipt = a.api("commons.wikimedia.org",
            {"list": "search", "srnamespace": 6, "srlimit": maximum, "srsearch": query,
             "srprop": "snippet"}, seed["key"]+"-v2-bitmap-search")
        hits = search.get("query", {}).get("search", [])[:maximum]
        lead = previous["article"].get("pageimage")
        names = ([lead if lead.startswith("File:") else "File:"+lead] if lead else [])
        names += [x["title"] for x in hits]
        names = list(dict.fromkeys(names))
        assert len(names) <= maximum+1
        missing = [n for n in names if m.canonical_file(n) not in info_cache]
        if missing:
            info, info_receipt = a.api("commons.wikimedia.org",
                {"prop": "imageinfo", "titles": "|".join(missing), "redirects": 1,
                 "iiprop": "url|size|mime|sha1|extmetadata", "iiextmetadatalanguage": "en",
                 "iiurlwidth": 960}, seed["key"]+"-v2-new-file-metadata")
        else: info, info_receipt = {}, None
        by_name = {m.canonical_file(x.get("title")): x for x in info.get("query", {}).get("pages", [])}
        aliases = {m.canonical_file(x.get("from")): m.canonical_file(x.get("to"))
                   for x in info.get("query", {}).get("normalized", [])+info.get("query", {}).get("redirects", [])}
        candidates = []
        for index, name in enumerate(names):
            key = m.canonical_file(name)
            cached = info_cache.get(key)
            if cached:
                c = dict(cached["candidate"])
                c.update(index=index, requested_file=name,
                         metadata_reused_from=cached["source_metadata"],
                         metadata_reused_sha256=cached["source_metadata_sha256"])
            else:
                p = by_name.get(aliases.get(key, key), {})
                values = p.get("imageinfo", [])
                c = {"index": index, "requested_file": name, "canonical_file": p.get("title"),
                     "file_page_id": p.get("pageid"), "info": values[0] if values else None}
            c["discovery"] = "unchanged-v1-article-lead" if lead and index == 0 else "v2-fixed-bitmap-search"
            candidates.append(c)
        biography, bio_receipt = None, None
        if special:
            bio, bio_receipt = a.api("en.wikipedia.org",
                {"prop": "extracts|info", "titles": special["article"], "redirects": 1,
                 "exintro": 1, "explaintext": 1, "inprop": "url"}, seed["key"]+"-v2-source-label-biography")
            pages = bio.get("query", {}).get("pages", [])
            biography = pages[0] if pages else None
        row = {"schema": 2, "at_utc": m.now(), "protocol_v2_sha256": V2_SHA, "seed": seed,
               "v1_metadata_sha256": previous_sha, "article": previous["article"],
               "biography_label_reference_only": biography, "commons_query": query,
               "commons_search_order": hits, "commons_searchinfo": search.get("query", {}).get("searchinfo"),
               "candidates": candidates, "receipts": [search_receipt, info_receipt, bio_receipt], "predictions": 0}
        (target/(seed["key"]+".json")).write_text(json.dumps(row, ensure_ascii=False, indent=2)+"\n")
        return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(one, seeds))
    summary = {"schema": 2, "at_utc": m.now(), "protocol_v2_sha256": V2_SHA,
               "seeds": len(rows), "candidate_slots": sum(len(x["candidates"]) for x in rows),
               "candidates_with_metadata": sum(bool(c["info"]) for x in rows for c in x["candidates"]),
               "payload_bytes_both_versions": a.used, "predictions": 0}
    (args.out/"discovery-v2-summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps(summary))
if __name__ == "__main__": main()
