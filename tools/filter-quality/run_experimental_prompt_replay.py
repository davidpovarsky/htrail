#!/usr/bin/env python3
"""Run an unchanged V5 harness with explicit in-memory experimental prototypes."""
from __future__ import annotations
import argparse, hashlib, json, os, runpy, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from experimental_prompt_runtime import read_verified_bank, build_with_experimental_bank, file_sha
from run_v5_continuation import attest_cgroup, verify_source

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--plan",required=True,type=Path)
    parser.add_argument("--suite",required=True,choices=("holdout240","challenge38","postfix38","third36","formats116"))
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args();plan=json.loads(args.plan.read_text())
    assert os.getuid()==plan["cgroup"]["uid"]==1002
    observed=attest_cgroup(plan);verify_source(plan)
    output=args.output.resolve();directory=Path(plan["attempt_output_dir"]).resolve()
    assert output == directory/(args.suite+".json") and not output.exists()
    provenance=output.with_suffix(".experiment.json");assert not provenance.exists()
    directory.mkdir(exist_ok=True)
    suite=plan["experimental_suites"][args.suite]
    baseline=Path(suite["baseline_receipt"])
    assert file_sha(baseline)==suite["baseline_sha256"]
    bank=read_verified_bank(plan["experimental_bank"],allowed_root="/srv/pureline-poc/quality-20261128")
    from runtime_contract import prepare_runtime
    prepare_runtime()
    import downstream.runtime_factory as factory
    original_builder=factory.build_verified_runtime
    injection=[]
    def builder(settings):
        if injection: raise RuntimeError("multiple-runtime-builds-in-one-phase")
        runtime,proof=build_with_experimental_bank(original_builder,settings,bank)
        injection.append(proof);return runtime
    target=HERE/suite["script"]
    assert target.parent==HERE and target.is_file()
    argv=[str(target),*suite["arguments"],"--output",str(output)]
    record={"schema":1,"started_utc":datetime.now(timezone.utc).isoformat(),
        "wrapper_sha256":file_sha(__file__),"adapter_sha256":file_sha(HERE/"experimental_prompt_runtime.py"),
        "plan_sha256":file_sha(args.plan),"suite":args.suite,"observed_cgroup":observed,
        "source_harness_unchanged":True,"baseline_receipt_sha256":suite["baseline_sha256"],
        "new_independent_accuracy_samples":0,"fresh34_run":False,"production_activation":False}
    code=1
    saved_argv=sys.argv[:]
    try:
        factory.build_verified_runtime=builder
        sys.argv=argv
        try:runpy.run_path(str(target),run_name="__main__");code=0
        except SystemExit as error:code=int(error.code or 0)
        assert len(injection)==1
        verify_source(plan)
        assert file_sha(Path(plan["experimental_bank"]["original_npz_path"]))==bank.original_file_sha256
        if output.exists():
            current=json.loads(output.read_text());prior=json.loads(baseline.read_text())
            assert len(current["rows"])==suite["expected_n"]
            old={row["id"]:row for row in prior["rows"]}
            assert {row["id"] for row in current["rows"]}==set(old)
            changes=[]
            for row in current["rows"]:
                prior_row=old[row["id"]]
                assert row["expected"]==prior_row["expected"] and row["sha256"]==prior_row["sha256"]
                if (row.get("action"),row.get("error"),row.get("model_evidence_complete")) != (prior_row.get("action"),prior_row.get("error"),prior_row.get("model_evidence_complete")):
                    changes.append({"id":row["id"],"expected":row["expected"],"before_action":prior_row.get("action"),
                        "after_action":row.get("action"),"before_error":prior_row.get("error"),"after_error":row.get("error"),
                        "before_complete":prior_row.get("model_evidence_complete"),"after_complete":row.get("model_evidence_complete"),
                        "before_reasons":prior_row.get("reasons"),"after_reasons":row.get("reasons")})
            record.update(harness_receipt_sha256=file_sha(output),harness_passed=current.get("passed"),
                          baseline_harness_passed=prior.get("passed"),changed_decisions=changes)
    except Exception as error:
        code=1;record["wrapper_error_type"]=type(error).__name__
    finally:
        factory.build_verified_runtime=original_builder;sys.argv=saved_argv
        record.update(finished_utc=datetime.now(timezone.utc).isoformat(),exit_code=code,injection=injection)
        with provenance.open("x") as stream:json.dump(record,stream,indent=2);stream.write("\n")
    return code

if __name__=="__main__":raise SystemExit(main())
