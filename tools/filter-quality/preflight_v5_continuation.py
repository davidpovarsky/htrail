#!/usr/bin/env python3
"""Offline-prepared V5 preflight. Reads exact files; never imports or calls models."""
from __future__ import annotations
import argparse, hashlib, json
from datetime import datetime, timezone
from pathlib import Path

def digest_file(path, git_blob=False):
    path=Path(path)
    h=hashlib.sha1() if git_blob else hashlib.sha256()
    if git_blob: h.update(("blob "+str(path.stat().st_size)+"\0").encode())
    with path.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--plan",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    if args.output.exists(): raise SystemExit("Refuse to overwrite a prior preflight receipt")
    plan=json.loads(args.plan.read_text())
    source=Path(plan["source_worktree"])/"tools/filter-quality"
    checks=[]; failures=[]
    def check_file(label,path,expected,git_blob=False,expected_bytes=None):
        try:
            path=Path(path)
            observed=digest_file(path,git_blob)
            size=path.stat().st_size
            good=observed==expected and (expected_bytes is None or size==expected_bytes)
            item={"label":label,"path":str(path),"observed":observed,"expected":expected,"bytes":size,"passed":good}
        except (OSError,ValueError) as error:
            item={"label":label,"path":str(path),"passed":False,"error":type(error).__name__}
        checks.append(item)
        if not item["passed"]: failures.append(item)
    for relative,record in plan["source_blobs"].items():
        check_file("frozen-source:"+relative,source/relative,record["git_blob_sha1"],True,record["bytes"])
    if not failures:
        contract=json.loads((source/"runtime-contract.json").read_text())
        for relative,expected in contract["classifier_files"].items():
            check_file("pinned-classifier:"+relative,Path("/srv/pureline-poc/source")/relative,expected)
        for relative,expected in contract["external_files"].items():
            check_file("pinned-runtime:"+relative,Path("/srv/pureline-poc")/relative,expected)
        data=Path(plan["data_root"])
        check_file("original-data-manifest",data/"manifest.json",plan["historical_inputs"]["manifest_sha256"])
        check_file("historical-results-body",source/"evidence/official-holdout-frozen-v1/results.jsonl",plan["historical_inputs"]["results_jsonl_expected_sha256"])
        check_file("unseen-fourth-manifest-only",source/"corpus/independent-challenge-fourth-20261128.json",plan["fourth34_manifest_sha256"])
        main_manifest=json.loads((source/"corpus/main.json").read_text())
        excluded={row["id"] for row in json.loads((source/"composition-audit.json").read_text())["excluded"]}
        originals=[row for row in main_manifest["rows"] if row["split"]=="holdout" and row["id"] not in excluded]
        if len(originals)!=240: failures.append({"label":"original-count","passed":False})
        # Includes the original portrait used to create the three late-blocked animations.
        originals += [row for row in main_manifest["rows"] if row["id"]=="randomuser-women-77" and row not in originals]
        for row in originals:
            check_file("original-asset:"+row["id"],data/row["path"],row["sha256"],expected_bytes=row["bytes"])
        for row in json.loads((source/"corpus/supplemental.json").read_text())["rows"]:
            check_file("supplemental:"+row["id"],data/row["path"],row["sha256"],expected_bytes=row.get("bytes"))
        for row in json.loads((source/"corpus/svg-validation.json").read_text())["rows"]:
            check_file("svg:"+row["id"],row["path"],row["sha256"])
        for relative,root in plan["challenge_data_roots"].items():
            for row in json.loads((source/relative).read_text())["rows"]:
                check_file("reused-challenge:"+row["id"],Path(root)/row["path"],row["sha256"],expected_bytes=row.get("bytes"))
        pangea=plan["pangea"]
        check_file("pangea-original",pangea["path"],pangea["sha256"],expected_bytes=pangea["bytes"])
        if not (source/".vendor-svg").is_dir():
            failures.append({"label":"existing-svg-runtime-directory","passed":False})
    report={"schema_version":1,"created_utc":datetime.now(timezone.utc).isoformat(),
            "scope":"Source/dependency/public-fixture integrity only; no decoding, inference, host health or quality claim",
            "plan_sha256":digest_file(args.plan),"passed":not failures,"checks":checks,"failures":failures,
            "actual_model_calls":0,"fresh34_model_calls":0,"fresh34_assets_read":False,
            "historical_results_body_verified":any(x["label"]=="historical-results-body" and x["passed"] for x in checks)}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x") as output: json.dump(report,output,indent=2);output.write("\n")
    print(json.dumps({"passed":report["passed"],"checks":len(checks),"failures":len(failures),"model_calls":0}))
    return 0 if report["passed"] else 1
if __name__=="__main__": raise SystemExit(main())

