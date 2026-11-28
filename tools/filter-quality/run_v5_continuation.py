#!/usr/bin/env python3
"""Prepared-only sequential V5 replay launcher; no blind fourth corpus command."""
from __future__ import annotations
import argparse, hashlib, json, os, signal, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

def utc(): return datetime.now(timezone.utc).isoformat()
def attest_cgroup(plan):
    unit=plan["cgroup"]["unit"]+".service"
    lines=Path("/proc/self/cgroup").read_text().splitlines()
    unified=[line.split(":",2)[2] for line in lines if line.startswith("0::")]
    if len(unified)!=1 or unit not in Path(unified[0]).parts:
        raise RuntimeError("Approved transient cgroup v2 was not observed; no inference permitted")
    root=Path("/sys/fs/cgroup")/unified[0].lstrip("/")
    actual={name:(root/name).read_text().strip() for name in ("cpu.max","memory.max","memory.high","pids.max")}
    quota,period=actual["cpu.max"].split()
    if quota=="max" or not 0<int(quota)<=int(period):
        raise RuntimeError("CPU quota exceeds the approved one-CPU cap")
    for field,maximum in (("memory.max",1073741824),("memory.high",805306368),("pids.max",128)):
        if actual[field]=="max" or not 0<int(actual[field])<=maximum:
            raise RuntimeError("Resource cap missing or excessive: "+field)
    actual["oom_score_adj"]=Path("/proc/self/oom_score_adj").read_text().strip()
    if int(actual["oom_score_adj"])<700:
        raise RuntimeError("Expected OOMScoreAdjust>=700")
    actual["OOMPolicy"]=subprocess.check_output(["systemctl","show",unit,"--property=OOMPolicy","--value"],text=True,timeout=10).strip()
    if actual["OOMPolicy"]!="stop": raise RuntimeError("Expected OOMPolicy=stop")
    actual["cgroup_path"]=str(root)
    return actual
def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as source:
        for part in iter(lambda:source.read(1024*1024),b""): h.update(part)
    return h.hexdigest()
def verify_source(plan):
    root=Path(plan["source_worktree"])/"tools/filter-quality"
    for relative,expected in plan["source_blobs"].items():
        p=root/relative
        h=hashlib.sha1(("blob "+str(p.stat().st_size)+"\0").encode())
        with p.open("rb") as source:
            for part in iter(lambda:source.read(1024*1024),b""): h.update(part)
        if h.hexdigest()!=expected["git_blob_sha1"]:
            raise RuntimeError("Frozen direct-pipeline source changed: "+relative)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--plan",required=True,type=Path)
    parser.add_argument("--preflight-script",required=True,type=Path)
    parser.add_argument("--cpu-slot-label",required=True)
    args=parser.parse_args()
    plan=json.loads(args.plan.read_text())
    if os.getuid()!=plan["cgroup"]["uid"]:
        raise SystemExit("Run this launcher in the approved chatgpt-agent transient cgroup")
    observed_cgroup=attest_cgroup(plan)
    directory=Path(plan["attempt_output_dir"])
    directory.mkdir(exist_ok=False)
    journal=(directory/"runner-journal.jsonl").open("x")
    def record(item):
        journal.write(json.dumps(dict(utc=utc(),**item))+"\n");journal.flush();os.fsync(journal.fileno())
    record({"stage":"begin","plan_sha256":sha(args.plan),"cpu_slot_label":args.cpu_slot_label,
            "resource_context":plan["cgroup"],"observed_cgroup":observed_cgroup,"fourth34_hold":True,"reused_sets_new_independent_samples":0})
    phase_results=[]; overall=False; current_child=None
    env=os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"]="1"
    env["PYTHONNOUSERSITE"]="1"
    env.pop("PYTHONPATH",None)
    # Existing candidate.toml, model weights and ORT thread settings are unchanged.
    def stop_process(process):
        if process and process.poll() is None:
            try: os.killpg(process.pid,signal.SIGTERM)
            except ProcessLookupError: pass
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try: os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                process.wait()
    def interrupted(signum,frame):
        stop_process(current_child)
        record({"stage":"interrupted","signal":signum})
        raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM,interrupted)
    signal.signal(signal.SIGINT,interrupted)
    def run(command,log_path,timeout):
        nonlocal current_child
        started=time.monotonic()
        timed_out=False
        with Path(log_path).open("x") as output:
            current_child=subprocess.Popen(command,cwd=plan["source_worktree"],env=env,
                                           stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
            try: code=current_child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out=True;stop_process(current_child);code=current_child.returncode
        current_child=None
        return {"exit_code":code,"timed_out":timed_out,"wall_seconds":round(time.monotonic()-started,3)}
    try:
        verify_source(plan)
        preflight=run([sys.executable,str(args.preflight_script),"--plan",str(args.plan),
                       "--output",plan["preflight_output"]],directory/"preflight.log",180)
        record({"stage":"preflight","result":preflight})
        if preflight["exit_code"]!=0 or preflight["timed_out"]:
            raise RuntimeError("Integrity preflight failed; no model suites started")
        for phase in plan["phases"]:
            verify_source(plan)
            if Path(phase["output"]).exists() or Path(phase["resource"]).exists():
                raise RuntimeError("Refuse to overwrite a prior phase artifact")
            record({"stage":"phase-start","id":phase["id"],"argv":phase["argv"]})
            observed=run(phase["argv"],phase["log"],phase["timeout_seconds"])
            receipt_path=Path(phase["output"])
            receipt=None
            if receipt_path.exists():
                receipt=json.loads(receipt_path.read_text())
            expected_n={"holdout240":240,"challenge38":38,"postfix38":38,"third36":36,"formats116":116}[phase["id"]]
            quality_pass=bool(receipt and receipt.get("passed") is True and len(receipt.get("rows",[]))==expected_n)
            item={"id":phase["id"],**observed,"expected_n":expected_n,
                  "observed_n":len(receipt.get("rows",[])) if receipt else None,
                  "receipt":str(receipt_path),"receipt_sha256":sha(receipt_path) if receipt_path.exists() else None,
                  "quality_pass":quality_pass,"new_independent_samples":0}
            phase_results.append(item);record({"stage":"phase-finish",**item})
            # Preserve genuine completed quality failures and finish the other reused suites.
            # An interrupted/incomplete process is an infrastructure stop, not a new test result.
            if observed["timed_out"] or not receipt or observed["exit_code"] not in (0,1):
                raise RuntimeError("Incomplete phase; stop further model work and retain partial logs")
        verify_source(plan)
        overall=len(phase_results)==5 and all(x["quality_pass"] and x["exit_code"]==0 for x in phase_results)
    except Exception as error:
        record({"stage":"runner-error","error_type":type(error).__name__,"detail":str(error)})
    finally:
        stop_process(current_child)
        summary={"schema_version":1,"finished_utc":utc(),"plan_sha256":sha(args.plan),
                 "resource_context":plan["cgroup"],"observed_cgroup":observed_cgroup,"phases":phase_results,
                 "all_reused_suites_passed":overall,"fresh34_run":False,
                 "new_independent_accuracy_samples":0,"production_or_release_authorized":False}
        with Path(plan["runner_receipt"]).open("x") as output:
            json.dump(summary,output,indent=2);output.write("\n")
        record({"stage":"end","all_reused_suites_passed":overall,"fresh34_run":False})
        journal.close()
    return 0 if overall else 1

if __name__=="__main__": raise SystemExit(main())

