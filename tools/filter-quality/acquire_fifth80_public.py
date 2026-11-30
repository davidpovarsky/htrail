#!/usr/bin/env python3
"""Bounded public-source acquisition only. Never imports a model/runtime."""
from __future__ import annotations
import argparse, base64, concurrent.futures, datetime, hashlib, json, os
from pathlib import Path
import re, ssl, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request

HOSTS = {"en.wikipedia.org", "commons.wikimedia.org", "upload.wikimedia.org", "thumb.wikimedia.org"}
PROTOCOL_SHA = "3c74330a106f74abed60e47f1d1e34f7b39e12072779874501940b8526f539f1"
PRIOR_SHA = "92aae5c0cc47042689355efb24244289be9fc2422c802a8aed64f405adc0d9a2"
LIMIT = 64 * 1024 * 1024
ONE = 1024 * 1024
UA = "PurelineQualityValidation/20261129 (+https://github.com/davidpovarsky/htrail; public-source study)"
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(b): return hashlib.sha256(b).hexdigest()
def valid_url(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https" or p.hostname not in HOSTS or p.username or p.password or p.port not in (None, 443):
        raise ValueError("non-allowlisted-public-HTTPS-URL")
    return url
class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        valid_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

class Acquisition:
    def __init__(self, out):
        self.out = out
        self.lock = threading.Lock()
        self.used = 0
        self.reserved = 0
        self.calls = []
        self.seen = set()
        p = out / "network-receipt.json"
        if p.exists():
            old = json.loads(p.read_text())
            assert old["limit"] == LIMIT
            self.used = old["payload_bytes"]
            self.calls = old["requests"]
            self.seen = {x["url"] for x in self.calls}
        self.started = now()
    def save(self):
        value = {"schema": 1, "started_utc": self.started, "updated_utc": now(),
                 "limit": LIMIT, "payload_bytes": self.used, "reserved_bytes": self.reserved,
                 "max_concurrency": 2, "automatic_retries": 0,
                 "requests": self.calls, "model_imports_or_calls": 0}
        p = self.out / "network-receipt.json.tmp"
        p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        p.replace(self.out / "network-receipt.json")
    def fetch(self, url, kind, tag, cap=ONE):
        valid_url(url)
        with self.lock:
            if url in self.seen: raise ValueError("duplicate-URL-no-automatic-retry")
            self.seen.add(url)
            entry = {"url": url, "kind": kind, "tag": tag, "started_utc": now(),
                     "received_bytes": 0, "status": "pending"}
            self.calls.append(entry); self.save()
        data = bytearray()
        try:
            opener = urllib.request.build_opener(
                urllib.request.HTTPSHandler(context=ssl.create_default_context()), Redirects())
            request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with opener.open(request, timeout=30) as response:
                final = valid_url(response.geturl())
                entry["final_url"] = final
                entry["http_status"] = response.status
                entry["content_type"] = response.headers.get_content_type()
                length = response.headers.get("Content-Length")
                if length and int(length) > cap:
                    raise ValueError("declared-response-over-per-request-bound")
                while True:
                    with self.lock:
                        amount = min(16384, LIMIT - self.used - self.reserved, cap + 1 - len(data))
                        if amount <= 0: raise ValueError("acquisition-payload-bound")
                        self.reserved += amount
                    try:
                        chunk = response.read(amount)
                    except BaseException:
                        with self.lock: self.reserved -= amount
                        raise
                    with self.lock:
                        self.reserved -= amount; self.used += len(chunk)
                        entry["received_bytes"] += len(chunk)
                    data.extend(chunk)
                    if len(data) > cap: raise ValueError("received-response-over-per-request-bound")
                    if not chunk: break
            entry.update(status="ok", sha256=sha(data), finished_utc=now())
            return bytes(data), dict(entry)
        except Exception as error:
            entry.update(status="failed", error_type=type(error).__name__,
                         error=str(error)[:300], finished_utc=now())
            return None, dict(entry)
        finally:
            with self.lock: self.save()
    def api(self, host, params, tag):
        params = {"action": "query", "format": "json", "formatversion": 2, **params}
        url = "https://" + host + "/w/api.php?" + urllib.parse.urlencode(params)
        data, rec = self.fetch(url, "metadata", tag)
        if data is None: return {}, rec
        try:
            value = json.loads(data)
            if not isinstance(value, dict) or "error" in value: raise ValueError("API-error-or-nonobject")
            return value, rec
        except Exception as error:
            return {"parse_error": str(error)[:300]}, rec

def canonical_file(value):
    if not value: return None
    value = urllib.parse.unquote(str(value))
    if value.startswith("File:"):
        title = value[5:]
    elif value.startswith(("http://", "https://")):
        p = urllib.parse.urlsplit(value)
        if "wikimedia.org" not in p.hostname and "wikipedia.org" not in p.hostname: return None
        parts = p.path.split("/")
        if "/wiki/File:" in p.path: title = p.path.split("/wiki/File:", 1)[1]
        elif "thumb" in parts:
            i = parts.index("thumb")
            if len(parts) <= i + 3: return None
            title = parts[i + 3]
        elif "/wikipedia/" in p.path: title = parts[-1]
        else: return None
    else:
        title = value
    return unicodedata.normalize("NFC", title).replace("_", " ").strip().casefold()

def metadata_seed(a, seed):
    dest = a.out / "metadata" / (seed["key"] + ".json")
    if dest.exists():
        return json.loads(dest.read_text())
    wiki, wr = a.api("en.wikipedia.org",
        {"prop": "pageimages|extracts|info", "titles": seed["seed"], "redirects": 1,
         "piprop": "name|original", "exintro": 1, "explaintext": 1, "inprop": "url"},
        seed["key"] + "-lead")
    pages = wiki.get("query", {}).get("pages", [])
    page = pages[0] if pages else {}
    lead = page.get("pageimage")
    search, sr = a.api("commons.wikimedia.org",
        {"list": "search", "srnamespace": 6, "srlimit": 3, "srsearch": seed["seed"],
         "srprop": "snippet"}, seed["key"] + "-search")
    hits = search.get("query", {}).get("search", [])
    names = ([lead if lead.startswith("File:") else "File:" + lead] if lead else [])
    names += [x["title"] for x in hits[:3]]
    names = list(dict.fromkeys(names))
    if names:
        info, ir = a.api("commons.wikimedia.org",
            {"prop": "imageinfo", "titles": "|".join(names), "redirects": 1,
             "iiprop": "url|size|mime|sha1|extmetadata", "iiextmetadatalanguage": "en",
             "iiurlwidth": 960}, seed["key"] + "-file-metadata")
    else:
        info, ir = {}, None
    found = {}
    for p in info.get("query", {}).get("pages", []):
        found[canonical_file(p.get("title"))] = p
    aliases = {}
    for item in info.get("query", {}).get("normalized", []) + info.get("query", {}).get("redirects", []):
        aliases[canonical_file(item.get("from"))] = canonical_file(item.get("to"))
    candidates = []
    for index, name in enumerate(names):
        key = canonical_file(name); key = aliases.get(key, key)
        p = found.get(key, {})
        im = p.get("imageinfo", [])
        candidates.append({"index": index, "requested_file": name, "canonical_file": p.get("title"),
                           "file_page_id": p.get("pageid"), "info": im[0] if im else None,
                           "discovery": "article-lead" if lead and index == 0 else "commons-first-three"})
    result = {"schema": 1, "seed": seed, "acquired_utc": now(), "article": page,
              "commons_search_order": hits[:3], "candidates": candidates,
              "metadata_receipts": [wr, sr, ir], "predictions": 0}
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result

def thumb_url(info, width):
    original = valid_url(info["url"])
    t = info.get("thumburl")
    if width == 960 and t: return valid_url(t)
    if width == 960: return original
    if width != 128: raise ValueError("unplanned-publisher-thumbnail-width")
    if t and re.search(r"/\d+px-", t):
        return valid_url(re.sub(r"/\d+px-", "/128px-", t, count=1))
    p = urllib.parse.urlsplit(original)
    marker = "/wikipedia/commons/"
    if marker not in p.path: raise ValueError("unrecognized-thumbnail-source")
    tail = p.path.split(marker, 1)[1]
    parts = tail.split("/")
    if len(parts) != 3: raise ValueError("unrecognized-thumbnail-path")
    path = marker + "thumb/" + tail + "/128px-" + parts[-1]
    return valid_url(urllib.parse.urlunsplit((p.scheme, p.netloc, path, "", "")))

def discover(a, protocol, maximum):
    seeds = []
    for st in protocol["strata"]:
        for group in ("primary_seeds", "reserve_seeds"):
            for i, value in enumerate(st[group], 1):
                seeds.append({"key": st["id"] + "-" + ("p" if group == "primary_seeds" else "r") + str(i).zfill(2),
                              "stratum": st["id"], "expected": st["expected"], "category": st["category"],
                              "seed": value, "order": i, "seed_group": group})
    assert len(seeds) == 102
    needed = [x for x in seeds if not (a.out / "metadata" / (x["key"] + ".json")).exists()]
    if maximum: needed = needed[:maximum]
    (a.out / "metadata").mkdir(exist_ok=True)
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for r in pool.map(lambda s: metadata_seed(a, s), needed): results.append(r)
    allrows = [json.loads((a.out / "metadata" / (x["key"] + ".json")).read_text())
               for x in seeds if (a.out / "metadata" / (x["key"] + ".json")).exists()]
    summary = {"schema": 1, "protocol_sha256": PROTOCOL_SHA, "stage": "discovery-only",
               "at_utc": now(), "seed_count": len(allrows), "expected_seeds": 102,
               "candidates": sum(len(x["candidates"]) for x in allrows),
               "candidates_with_metadata": sum(bool(c["info"]) for x in allrows for c in x["candidates"]),
               "predictions": 0, "payload_bytes": a.used,
               "newly_processed": [x["seed"]["key"] for x in results]}
    (a.out / "discovery-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))

def fetch_selected(a, plan, prior):
    expected = set()
    for row in prior["rows"]:
        for k in ("source_group", "source_url", "original_source_url", "file_description_url"):
            c = canonical_file(row.get(k))
            if c: expected.add(c)
    hashes = {x.get("sha256") for x in prior["rows"] if x.get("sha256")}
    for choice in plan:
        assert set(choice) == {"key", "candidate", "width"}
        assert choice["width"] in (128, 960)
        meta = json.loads((a.out / "metadata" / (choice["key"] + ".json")).read_text())
        candidate = meta["candidates"][choice["candidate"]]
        info = candidate["info"]
        if not info: raise ValueError("missing-candidate-metadata")
        canonical = canonical_file(candidate["canonical_file"])
        if canonical in expected: raise ValueError("prior-source-duplicate")
        if info.get("mime") not in {"image/jpeg", "image/png", "image/webp"}:
            raise ValueError("unsupported-static-candidate-type")
        url = thumb_url(info, choice["width"])
        data, rec = a.fetch(url, "asset", choice["key"] + "-" + str(choice["candidate"]))
        row = {"schema": 1, "choice": choice, "source": candidate, "request": rec,
               "received_sha256": sha(data) if data is not None else None,
               "prior_exact_hash_duplicate": data is not None and sha(data) in hashes,
               "visual_label_review": "pending", "predictions": 0}
        name = choice["key"] + "-c" + str(choice["candidate"]) + "-w" + str(choice["width"])
        if data is not None:
            ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[info["mime"]]
            p = a.out / "assets" / (name + ext); p.write_bytes(data); row["asset_path"] = str(p)
        (a.out / "asset-receipts" / (name + ".json")).write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"phase": "fetch", "choices": len(plan), "payload_bytes": a.used, "predictions": 0}))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--protocol", type=Path, required=True)
    p.add_argument("--prior-index", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--phase", choices=("discover", "fetch"), required=True)
    p.add_argument("--maximum-new-seeds", type=int, default=0)
    p.add_argument("--fetch-plan", type=Path)
    args = p.parse_args()
    assert sha(args.protocol.read_bytes()) == PROTOCOL_SHA
    assert sha(args.prior_index.read_bytes()) == PRIOR_SHA
    protocol = json.loads(args.protocol.read_text()); prior = json.loads(args.prior_index.read_text())
    args.out.mkdir(parents=True, exist_ok=True)
    for name in ("metadata", "assets", "asset-receipts"): (args.out/name).mkdir(exist_ok=True)
    a = Acquisition(args.out)
    if args.phase == "discover": discover(a, protocol, args.maximum_new_seeds)
    else:
        assert args.fetch_plan is not None
        fetch_selected(a, json.loads(args.fetch_plan.read_text()), prior)
if __name__ == "__main__": main()
