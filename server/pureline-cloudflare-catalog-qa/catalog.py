"""Cloudflare Resource Library, metadata-only QA inventory.
This module is not an enforcement or network-traffic attribution engine.
It deliberately does not fetch domains, IPs, protocols, policies or exceptions.
No network/user logs are sent to Cloudflare.
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import unicodedata
import sys

PROVIDER = "Cloudflare Resource Library"
SOURCE = "cloudflare"
SCHEMA = 1
PAGE_SIZE = 250
MAX_PAGES = 80
MAX_RECORDS = 20000
MAX_BYTES = 8 * 1024 * 1024
TTL = dt.timedelta(days=7)

def now():
    return dt.datetime.now(dt.timezone.utc)

def key(s):
    return unicodedata.normalize("NFKC", s).casefold().strip()

def valid_row(r):
    if not isinstance(r, dict) or type(r.get("id")) is not int or not 0 < r["id"] <= 4294967295:
        raise ValueError("invalid application id")
    n = r.get("name")
    if not isinstance(n, str) or not n.strip() or len(n) > 512 or any(unicodedata.category(c) in {"Cc","Cf","Cs"} for c in n):
        raise ValueError("invalid application name")
    # Project explicitly onto metadata. Never copy arbitrary vendor fields.
    return {"id": r["id"], "name": n}

def digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",",":")).encode("utf-8")).hexdigest()

def collect(fetch):
    cursor = None
    seen = set()
    rows = {}
    total = None
    for p in range(1, MAX_PAGES+1):
        response = fetch(cursor)
        if not isinstance(response, dict) or response.get("success") is not True:
            raise ValueError("API did not report success")
        page, info = response.get("result"), response.get("result_info")
        if not isinstance(page, list) or not isinstance(info, dict) or len(page)>PAGE_SIZE:
            raise ValueError("invalid page")
        n=info.get("total_count")
        if type(n) is not int or not 1 <= n <= MAX_RECORDS or (total is not None and total != n):
            raise ValueError("missing or changed total")
        total=n
        if "count" in info and info["count"] != len(page):
            raise ValueError("page count mismatch")
        for item in page:
            row=valid_row(item)
            if row["id"] in rows:
                raise ValueError("duplicate application id")
            rows[row["id"]]=row
        if len(rows)>total:
            raise ValueError("received too many records")
        cursor=info.get("cursor")
        if cursor is None or cursor == "":
            if len(rows)!=total:
                raise ValueError("incomplete snapshot")
            break
        if not page or len(rows)==total or not isinstance(cursor,str) or len(cursor)>8192 or cursor in seen:
            raise ValueError("invalid pagination cursor")
        seen.add(cursor)
    else:
        raise ValueError("pagination limit exceeded")
    data=sorted(rows.values(),key=lambda row:row["id"])
    return {"schema":SCHEMA,"provider":PROVIDER,"source":SOURCE,
            "retrieved_at":now().isoformat(),"count":len(data),"pages":p,
            "sha256":digest(data),"applications":data}

def validate(obj, at=None):
    if not isinstance(obj,dict) or set(obj)!={"schema","provider","source","retrieved_at","count","pages","sha256","applications"}:
        raise ValueError("invalid inventory envelope")
    if type(obj["schema"]) is not int or obj["schema"]!=SCHEMA or obj["provider"]!=PROVIDER or obj["source"]!=SOURCE:
        raise ValueError("invalid provenance")
    rows=obj["applications"]
    if not isinstance(rows,list) or not rows or len(rows)>MAX_RECORDS or type(obj["count"]) is not int or obj["count"]!=len(rows):
        raise ValueError("invalid count")
    if type(obj["pages"]) is not int or not 1<=obj["pages"]<=MAX_PAGES:
        raise ValueError("invalid page count")
    if any(not isinstance(x,dict) or set(x)!={"id","name"} for x in rows):
        raise ValueError("unexpected metadata field")
    cleaned=[valid_row(x) for x in rows]
    ids=[r["id"] for r in cleaned]
    if ids!=sorted(set(ids)) or digest(cleaned)!=obj["sha256"]:
        raise ValueError("snapshot integrity mismatch")
    stamp=dt.datetime.fromisoformat(obj["retrieved_at"])
    if stamp.tzinfo is None:
        raise ValueError("timestamp missing timezone")
    age=(at or now())-stamp
    if age < -dt.timedelta(minutes=5):
        raise ValueError("future timestamp")
    return {"provider":PROVIDER,"count":len(rows),"pages":obj["pages"],"retrieved_at":stamp.isoformat(),
            "sha256":obj["sha256"],"fresh":age<=TTL,"scope":"app names and IDs only; no traffic classification or enforcement"}

def load(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES:
        raise ValueError("invalid snapshot path or size")
    obj=json.loads(path.read_text(encoding="utf-8"))
    return obj,validate(obj)

def publish(path,obj):
    validate(obj)
    path=Path(path)
    if not path.parent.is_dir() or path.is_symlink():
        raise ValueError("invalid output path")
    data=(json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
    if len(data)>MAX_BYTES:
        raise ValueError("snapshot too large")
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="wb",prefix=".catalog-",suffix=".tmp",dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
    return validate(obj)

def find_name(obj, name):
    status=validate(obj)
    return {"query":name,"fresh":status["fresh"],"matches":[r for r in obj["applications"] if key(r["name"])==key(name)],
            "scope":"catalog metadata only; not a compatibility verdict"}

def refresh(account, tokenfile, output):
    if not re.fullmatch(r"[0-9a-f]{32}",account):
        raise ValueError("invalid account id")
    tokenfile=Path(tokenfile)
    if tokenfile.is_symlink() or not tokenfile.is_file() or not 0<tokenfile.stat().st_size<=4096:
        raise ValueError("invalid credential file")
    if os.name!="nt" and stat.S_IMODE(tokenfile.stat().st_mode)&0o077:
        raise ValueError("credential file must be private")
    token=tokenfile.read_text(encoding="utf-8-sig").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,256}",token):
        raise ValueError("invalid credential format")
    import httpx
    from cloudflare import Cloudflare
    # Fixed vendor endpoint and ordinary TLS verification; no redirects or environment proxies.
    with httpx.Client(verify=True,follow_redirects=False,trust_env=False,timeout=12.0) as http:
        with Cloudflare(api_token=token,base_url="https://api.cloudflare.com/client/v4",http_client=http,
                        max_retries=1,timeout=12.0) as client:
            resource=client.zero_trust.resource_library.applications.with_raw_response
            def fetch(cursor):
                args={"account_id":account,"fields":"id,name","filter":"source:cloudflare","limit":PAGE_SIZE,"order_by":"id:asc"}
                if cursor:
                    args["cursor"]=cursor
                raw=resource.list(**args)
                return raw.http_response.json()
            obj=collect(fetch)
    return publish(output,obj)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot",type=Path,required=True)
    sub=ap.add_subparsers(dest="action",required=True)
    sync=sub.add_parser("refresh");sync.add_argument("--account",required=True);sync.add_argument("--token-file",type=Path,required=True)
    sub.add_parser("status")
    lookup=sub.add_parser("lookup");lookup.add_argument("names",nargs="+")
    opts=ap.parse_args()
    try:
        if opts.action=="refresh":
            report=refresh(opts.account,opts.token_file,opts.snapshot)
        else:
            obj,status=load(opts.snapshot)
            report=status if opts.action=="status" else {"inventory":status,"queries":[find_name(obj,n) for n in opts.names]}
        print(json.dumps(report,ensure_ascii=True))
        return 0
    except Exception as e:
        # Never log HTTP bodies, headers, cursor values or exception strings.
        print(json.dumps({"error":type(e).__name__,"action":opts.action,"previous_snapshot_unchanged_on_failed_refresh":True}),file=sys.stderr)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
