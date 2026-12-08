"""Annotate Pureline QA cases with Cloudflare catalogue identifiers.
Requires operator-selected app names and a validated local metadata snapshot.
No inference from network traffic. No changes to enforcement.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import catalog

STATES={"not_tested","transport_probe_only","native_launch_only","native_acceptance_failed","native_acceptance_passed"}
EVIDENCE_LEVELS={"not_tested":0,"transport_probe_only":1,"native_launch_only":2,"native_acceptance_failed":3,"native_acceptance_passed":3}

def make_report(snapshot,cases):
    status=catalog.validate(snapshot)
    if not isinstance(cases,list) or len(cases)>200:
        raise ValueError("invalid cases")
    entries=[]
    seen=set()
    for case in cases:
        if not isinstance(case,dict) or set(case)!={"app","status","evidence_ref"}:
            raise ValueError("invalid case fields")
        app,state,ref=case["app"],case["status"],case["evidence_ref"]
        if not isinstance(app,str) or not app.strip() or len(app)>200 or catalog.key(app) in seen or state not in STATES:
            raise ValueError("invalid or duplicate case")
        if ref is not None and (not isinstance(ref,str) or not ref.strip() or len(ref)>256):
            raise ValueError("invalid evidence reference")
        if EVIDENCE_LEVELS[state] and ref is None:
            raise ValueError("tested case needs evidence")
        if state=="not_tested" and ref is not None:
            raise ValueError("untested case cannot carry evidence")
        seen.add(catalog.key(app))
        match=catalog.find_name(snapshot,app)["matches"]
        entries.append({"app":app,"catalog_status":"matched" if len(match)==1 else "ambiguous" if match else "not_found",
                        "catalog_matches":match,"catalog_fresh":status["fresh"],
                        "qa_status":state,"evidence_ref":ref})
    return {"catalog":status,"cases":entries,
            "scope":"operator-declared QA cases; catalog match is not proof of app compatibility",
            "native_acceptance_passed":sum(row["qa_status"]=="native_acceptance_passed" for row in entries),
            "total_cases":len(entries)}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot",required=True,type=Path)
    ap.add_argument("--cases",required=True,type=Path)
    args=ap.parse_args()
    try:
        obj,_=catalog.load(args.snapshot)
        if args.cases.stat().st_size>65536:
            raise ValueError("too many case bytes")
        print(json.dumps(make_report(obj,json.loads(args.cases.read_text(encoding="utf-8-sig"))),ensure_ascii=True))
        return 0
    except Exception as exc:
        print(json.dumps({"error":type(exc).__name__}),file=sys.stderr)
        return 1
if __name__=="__main__":
    raise SystemExit(main())
