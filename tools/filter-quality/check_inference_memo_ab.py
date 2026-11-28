#!/usr/bin/env python3
"""Alternating warm-process A/B for exact-tensor memoization."""
import argparse, hashlib, json, statistics, sys, time
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from runtime_contract import prepare_runtime
prepare_runtime()
from local_image_filter.config import load_settings
from downstream.runtime_factory import build_verified_runtime

def main():
    p=argparse.ArgumentParser();p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    assert not a.output.exists()
    lab=Path("/srv/pureline-poc/quality-20261128")
    prior=json.loads((lab/"model-format-optimized-20261128.json").read_text())["rows"]
    repeated=sorted((r for r in prior if r["inference_reuse"]["reusedTensorCalls"]),key=lambda r:r["sha256"])[:12]
    controls=sorted((r for r in prior if not r["inference_reuse"]["reusedTensorCalls"]),key=lambda r:r["sha256"])[:4]
    meta={r["id"]:r for r in json.loads((HERE/"corpus/main.json").read_text())["rows"]}
    data=Path("/mnt/development/projects/pureline-quality-20261127/experiments/pureline-quality-20261127/.data")
    runtime=build_verified_runtime(load_settings(HERE/"candidate.toml"))
    assert runtime.settings.section("cache")["enabled"] is False
    rows=[]
    for repeat in range(2):
        for index,r in enumerate(repeated+controls):
            record=meta[r["id"]];body=(data/record["path"]).read_bytes()
            assert hashlib.sha256(body).hexdigest()==r["sha256"]
            pair={"id":r["id"],"repeat":repeat,"has_duplicate":r in repeated,"measurements":{}}
            for mode in (("baseline","memo") if (index+repeat)%2==0 else ("memo","baseline")):
                pipeline=runtime.pipeline if mode=="memo" else runtime.pipeline.inner
                start=time.perf_counter();out=pipeline.filter_bytes(body,record["mime"]);elapsed=(time.perf_counter()-start)*1000
                semantic={k:out.response.get(k) for k in ("people","nudity","summary")}
                stages=out.response["pipeline"]["modules"]
                pair["measurements"][mode]={"ms":round(elapsed,3),"action":out.decision.action.value,
                    "semantic_sha256":hashlib.sha256(json.dumps(semantic,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
                    "replacement_sha256":hashlib.sha256(out.replacement_bytes).hexdigest() if out.replacement_bytes else None,
                    "nudenet_ms":sum(stages[k].get("durationMs",0) for k in ("nudeNetFullImage","nudeNetPersonCrops")),
                    "reuse":out.response.get("pipeline",{}).get("inferenceReuse")}
            x=pair["measurements"]["baseline"];y=pair["measurements"]["memo"]
            pair["parity"]=all(x[k]==y[k] for k in ("action","semantic_sha256","replacement_sha256"))
            pair["improvement_pct"]=round(100*(x["ms"]-y["ms"])/x["ms"],3)
            rows.append(pair)
    groups={}
    for name,wanted in (("repeated_tensor",True),("no_repeated_tensor",False)):
        pairs=[r for r in rows if r["has_duplicate"]==wanted]
        groups[name]={"pairs":len(pairs),"median_paired_improvement_pct":statistics.median(r["improvement_pct"] for r in pairs),
            "baseline_p50_ms":statistics.median(r["measurements"]["baseline"]["ms"] for r in pairs),
            "memo_p50_ms":statistics.median(r["measurements"]["memo"]["ms"] for r in pairs),
            "baseline_nudenet_p50_ms":statistics.median(r["measurements"]["baseline"]["nudenet_ms"] for r in pairs),
            "memo_nudenet_p50_ms":statistics.median(r["measurements"]["memo"]["nudenet_ms"] for r in pairs)}
    report={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),"passed":all(r["parity"] for r in rows),
        "scope":"Alternating order in one warmed model process; shared-host microbenchmark, not browser/VPN timing",
        "actual_models":True,"cache_enabled":False,"new_independent_accuracy_samples":0,
        "groups":groups,"rows":rows}
    a.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"passed":report["passed"],"groups":groups}),flush=True)
    return 0 if report["passed"] else 1
if __name__=="__main__":raise SystemExit(main())
