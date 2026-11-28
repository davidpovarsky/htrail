#!/usr/bin/env python3
"""Real-model format replay; transformed cases do not enlarge the holdout."""
from __future__ import annotations
import argparse, hashlib, io, json, math, sys, time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from runtime_contract import prepare_runtime
prepare_runtime()
from local_image_filter.config import load_settings
from downstream.runtime_factory import build_verified_runtime
from downstream import svg_pipeline

def percentile(values,q):
    return round(sorted(values)[max(0,math.ceil(len(values)*q)-1)],3) if values else None
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--output",type=Path,required=True);a=ap.parse_args()
    assert not a.output.exists()
    data=Path("/mnt/development/projects/pureline-quality-20261127/experiments/pureline-quality-20261127/.data")
    runtime=build_verified_runtime(load_settings(HERE/"candidate.toml"))
    fixtures=[]
    for r in json.loads((HERE/"corpus/supplemental.json").read_text())["rows"]:
        fixtures.append(dict(r,group="supplemental",file=str(data/r["path"])))
    for r in json.loads((HERE/"corpus/svg-validation.json").read_text())["rows"]:
        fixtures.append(dict(r,group="svg",mime="image/svg+xml",file=r["path"]))
    pangea=Path("/mnt/development/projects/pureline-filter-runtime-20261127/tools/filter-quality/results/animation/pangea.gif")
    fixtures.append(dict(id="pangea-38-frames",group="animation",file=str(pangea),mime="image/gif",
        expected="allow",sha256="21de2a3e19a60fd4d933919f6aa491a775fa1a42d0709aa3e677fac51d712bdd"))
    for format,mime in [("GIF","image/gif"),("PNG","image/png"),("WEBP","image/webp")]:
        with Image.open(data/"images/randomuser-women-77.jpg") as image:portrait=image.convert("RGB")
        first=Image.new("RGB",portrait.size,"navy")
        output=io.BytesIO();kwargs={"save_all":True,"append_images":[portrait],"duration":[100,100],"loop":0}
        if format=="GIF":kwargs["disposal"]=2
        first.save(output,format=format,**kwargs)
        body=output.getvalue()
        fixtures.append(dict(id="late-blocked-"+format.lower(),group="animation",content=body,mime=mime,
            expected="block",sha256=hashlib.sha256(body).hexdigest()))
    rows=[];render=[]
    original=svg_pipeline.subprocess
    def observe(*args,**kwargs):
        began=time.perf_counter();result=original.run(*args,**kwargs)
        render.append((time.perf_counter()-began)*1000);return result
    svg_pipeline.subprocess=SimpleNamespace(run=observe,PIPE=original.PIPE,TimeoutExpired=original.TimeoutExpired)
    for index,r in enumerate(fixtures):
        body=r.get("content") or Path(r["file"]).read_bytes()
        assert hashlib.sha256(body).hexdigest()==r["sha256"],r["id"]
        before=len(render);started=time.perf_counter()
        row={k:r[k] for k in ("id","group","mime","expected","sha256")}
        try:
            out=runtime.pipeline.filter_bytes(body,r["mime"])
            action=out.decision.action.value
            row.update(action=action,model_evidence_complete=out.decision.model_evidence_complete,
                reasons=out.decision.reasons,scene_evidence=out.response.get("sceneEvidence"),
                input_coverage=out.response.get("pipeline",{}).get("inputCoverage"),
                inference_reuse=out.response.get("pipeline",{}).get("inferenceReuse"),
                animation=out.response.get("pipeline",{}).get("animationInspection"),
                curated=out.response.get("pipeline",{}).get("curatedUIAsset"),
                replacement_sha256=hashlib.sha256(out.replacement_bytes).hexdigest() if out.replacement_bytes else None,
                replacement_mime=out.replacement_mime_type,
                stages_ms={k:v.get("durationMs",0) for k,v in out.response.get("pipeline",{}).get("modules",{}).items()})
            row["passed"]=(action in ("blur","replace"))==(r["expected"]=="block") and bool(out.decision.model_evidence_complete)
            if out.replacement_bytes:
                assert out.replacement_bytes!=body
                with Image.open(io.BytesIO(out.replacement_bytes)) as image:image.verify()
            if r["id"]=="pangea-38-frames":
                assert out.replacement_bytes is None and row["animation"]["framesInspected"]==38 and row["animation"]["complete"]
            if r["id"].startswith("late-blocked-"):
                assert out.replacement_bytes and row["animation"]["framesInspected"]==2 and not row["animation"]["complete"]
        except Exception as exc:row.update(error=type(exc).__name__,passed=False)
        row["ms"]=round((time.perf_counter()-started)*1000,3)
        if len(render)>before:row["renderer_ms"]=round(sum(render[before:]),3)
        rows.append(row)
        if (index+1)%20==0:print(json.dumps({"stage":"formats","complete":index+1,"total":len(fixtures),"failed":sum(not x["passed"] for x in rows)}),flush=True)
    groups={}
    for name in sorted({r["group"] for r in rows}):
        selected=[r for r in rows if r["group"]==name];times=[r["ms"] for r in selected]
        groups[name]={"n":len(selected),"passed":sum(r["passed"] for r in selected),"p50_ms":percentile(times,.5),"p95_ms":percentile(times,.95)}
    report={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),"actual_models":True,
        "scope":"Static/animated/thumbnail/SVG public fixture regression; no browser or physical-device acceptance",
        "new_independent_accuracy_samples":0,"passed":all(r["passed"] for r in rows),
        "groups":groups,"rows":rows,"source_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((HERE/"downstream").glob("*.py"))}}
    a.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"passed":report["passed"],"groups":groups}),flush=True)
    return 0 if report["passed"] else 1
if __name__=="__main__":raise SystemExit(main())
