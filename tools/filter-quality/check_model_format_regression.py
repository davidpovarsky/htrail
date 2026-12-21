#!/usr/bin/env python3
"""Frozen real-model replay and stage/tensor profiling, without changing labels."""
from __future__ import annotations
import argparse, hashlib, io, json, math, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from runtime_contract import prepare_runtime
prepare_runtime()
from local_image_filter.config import load_settings
from downstream.runtime_factory import build_verified_runtime

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def percentile(values,q):
    return round(sorted(values)[max(0,math.ceil(len(values)*q)-1)],3) if values else None

def summarize(rows):
    counts=Counter()
    for r in rows:
        blocked=r.get("action") in ("blur","replace")
        counts[("TP" if blocked else "FN") if r["expected"]=="block" else ("FP" if blocked else "TN")]+=1
    return dict(n=len(rows),**{k:counts[k] for k in ("TP","TN","FP","FN")},
                errors=sum("error" in r for r in rows),
                prior_action_matches=sum(r.get("prior_action_match",False) for r in rows),
                prior_reason_matches=sum(r.get("prior_reason_match",False) for r in rows),
                p50_ms=percentile([r["ms"] for r in rows],.5),
                p95_ms=percentile([r["ms"] for r in rows],.95),
                p99_ms=percentile([r["ms"] for r in rows],.99))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--data",type=Path,default=Path("/mnt/development/projects/pureline-quality-20261127/experiments/pureline-quality-20261127/.data"))
    p.add_argument("--limit",type=int)
    p.add_argument("--compare",type=Path)
    p.add_argument("--quality-only",action="store_true",help="Compare frozen-label quality when an explicitly documented preprocessing correction changes numerical output")
    a=p.parse_args()
    if a.output.exists():raise SystemExit("Refuse to overwrite a prior receipt")
    manifest_path=HERE/"corpus/main.json"
    audit_path=HERE/"composition-audit.json"
    receipt_path=HERE/"evidence/official-holdout-frozen-v1/receipt.json"
    prior_path=HERE/"evidence/official-holdout-frozen-v1/results.jsonl"
    receipt=json.loads(receipt_path.read_text())
    manifest=json.loads(manifest_path.read_text())
    excluded={r["id"] for r in json.loads(audit_path.read_text())["excluded"]}
    prior={r["id"]:r for r in map(json.loads,prior_path.read_text().splitlines())}
    records=[r for r in manifest["rows"] if r["id"] not in excluded and r["split"]=="holdout"]
    assert len(records)==240 and len(prior)==240
    assert digest(a.data/"manifest.json")==receipt["manifest_sha256"]
    assert digest(audit_path)==receipt["audit_sha256"]
    for r in records:
        assert digest(a.data/r["path"])==r["sha256"]==prior[r["id"]]["sha256"],r["id"]
    if a.limit:records=records[:a.limit]
    settings=load_settings(HERE/"candidate.toml")
    assert settings.section("policy")==receipt["effective_policy"]
    assert settings.section("processing")==receipt["effective_processing"]
    started=time.perf_counter()
    runtime=build_verified_runtime(settings)
    startup_ms=(time.perf_counter()-started)*1000
    base=runtime.pipeline
    while hasattr(base,"inner"):base=base.inner
    seen={};totals=defaultdict(Counter)
    sessions={"nudenet":base.nudenet.detector.session,"mobileclip":base.mobileclip.session,
              "person":base.person_detector.primary.detector.session}
    for name,session in sessions.items():
        original=session.run
        def probe(feeds,output_names=None,_original=original,_name=name):
            key=tuple((key,tuple(value.shape),value.dtype.str,hashlib.sha256(np.ascontiguousarray(value).tobytes()).hexdigest()) for key,value in sorted(feeds.items()))
            key=(tuple(output_names) if output_names is not None else None,key)
            totals[_name]["calls"]+=1
            if key in seen.setdefault(_name,set()):totals[_name]["identical_tensor_repeats"]+=1
            seen[_name].add(key)
            began=time.perf_counter()
            result=_original(feeds,output_names)
            totals[_name]["run_ms"]+=(time.perf_counter()-began)*1000
            return result
        session.run=probe
    rows=[]
    comparison={r["id"]:r for r in json.loads(a.compare.read_text())["rows"]} if a.compare else {}
    for index,record in enumerate(records):
        seen.clear()
        source=(a.data/record["path"]).read_bytes()
        began=time.perf_counter()
        row={k:record[k] for k in ("id","expected","sha256","source","mime")}
        try:
            outcome=runtime.pipeline.filter_bytes(source,record["mime"])
            replacement=outcome.replacement_bytes
            modules=outcome.response.get("pipeline",{}).get("modules",{})
            semantic={k:outcome.response.get(k) for k in ("people", "nudity", "summary", "sceneEvidence")}
            # Module timings and request IDs are intentionally excluded; numerical output remains exact.
            signature=hashlib.sha256(json.dumps(semantic,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            row.update(action=outcome.decision.action.value,reasons=outcome.decision.reasons,
                model_evidence_complete=outcome.decision.model_evidence_complete,
                semantic_sha256=signature,prior_action_match=outcome.decision.action.value==prior[record["id"]]["action"],
                prior_reason_match=list(outcome.decision.reasons)==prior[record["id"]]["reasons"],
                stages_ms={k:v.get("durationMs",0) for k,v in modules.items()},
                distinct_input_tensors={k:len(v) for k,v in seen.items()},
                inference_reuse=outcome.response.get("pipeline",{}).get("inferenceReuse"),
                input_coverage=outcome.response.get("pipeline",{}).get("inputCoverage"),
                replacement_sha256=hashlib.sha256(replacement).hexdigest() if replacement else None)
            if replacement:
                with Image.open(io.BytesIO(replacement)) as image:image.verify()
                assert replacement!=source
                row["replacement_decodes"]=True
            if comparison:
                row["exact_semantic_parity"]=signature==comparison[record["id"]]["semantic_sha256"]
                row["exact_replacement_parity"]=row["replacement_sha256"]==comparison[record["id"]]["replacement_sha256"]
        except Exception as exc:row["error"]=type(exc).__name__
        row["ms"]=round((time.perf_counter()-began)*1000,3);rows.append(row)
        if (index+1)%20==0:print(json.dumps({"stage":"holdout","complete":index+1,"total":len(records),"errors":sum("error" in r for r in rows)}),flush=True)
    report={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),
        "source_base_commit": "2e5eeb99cc5a246fa7d65b2f2e7b78864396f377",
        "scope":"Frozen corpus real CPU pipeline regression and microprofiling, not browser/VPN/device acceptance",
        "new_independent_samples":0,"actual_models":True,"cache_enabled":settings.section("cache")["enabled"],
        "all_240_fixture_hashes_verified":True,
        "original_manifest_sha256":digest(a.data/"manifest.json"),
        "original_receipt_sha256":digest(receipt_path),"original_results_sha256":digest(prior_path),
        "policy_matches_original":False,"policy_parameters_match_original":True,"processing_matches_original":True,
        "policy_evidence_scope_change":"Unconfirmed scene ambiguity is separate from actual-person uncertainty; all policy parameter values retained",
        "startup_ms":round(startup_ms,3),"providers":runtime.selected_providers,
        "summary":summarize(rows),"onnx_profile":{k:dict(v) for k,v in totals.items()},
        "source_sha256":{str(p.relative_to(HERE)):digest(p) for p in sorted((HERE/"downstream").glob("*.py"))},
        "rows":rows}
    report["passed"]=all("error" not in r and r.get("prior_action_match") and r.get("prior_reason_match") and r.get("model_evidence_complete") and r.get("exact_semantic_parity",True) and r.get("exact_replacement_parity",True) for r in rows)
    if a.quality_only:
        report["acceptance_mode"]="frozen-label-class-success-not-numerical-parity"
        report["required_original_class_counts"]={"TP_at_least":121,"TN_at_least":115,"n":240}
        report["passed"]=(len(rows)==240 and report["summary"]["TP"]>=121 and report["summary"]["TN"]>=115 and all("error" not in r and r.get("model_evidence_complete") for r in rows))
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:report[k] for k in ("passed","summary","onnx_profile","startup_ms")}),flush=True)
    return 0 if report["passed"] else 1

if __name__=="__main__":raise SystemExit(main())
