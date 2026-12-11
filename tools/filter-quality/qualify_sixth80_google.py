#!/usr/bin/env python3
"""One prospective independent80 pass of the unchanged balanced bank; no tuning."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import gzip
import io
import json
import os
from pathlib import Path
import resource
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from collections import Counter
from check_fifth80 import acceptance_gates, MODEL_LIMITS
from public_quality_observer import PublicObserver, install_pipeline_observers
from experimental_prompt_runtime import read_verified_bank, build_with_experimental_bank
from ort_no_fallback import without_ort_fallback

BANK_SHA = "43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567"
ORIGINAL_BANK_SHA = "26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b"


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def write_new(path, value):
    with Path(path).open("x") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def verify_plan(plan):
    if (plan["candidate"]["npz_sha256"] != BANK_SHA or
            plan["candidate"]["original_npz_sha256"] != ORIGINAL_BANK_SHA or
            sha(plan["corpus"]["path"]) != plan["corpus"]["sha256"] or
            plan["new_independent_samples"] != 80 or
            plan["production_activation"] is not False or
            plan["thresholds_changed"] is not False):
        raise ValueError("frozen-candidate-contract-mismatch")
    if plan["acceptance"] != {
        "allow_minimum_correct": 36, "block_minimum_correct": 36,
        "errors_incomplete_unrun": 0, "protected_outputs_required": True,
        "prior_zero_new_regression_gate": "retain-historical-failed-result",
        "current_gate_authority": "PROSPECTIVE_QUALITY_GATE_2026-11-29.md",
        "prospective_frozen_source_qualification": True,
    }:
        raise ValueError("frozen-acceptance-contract-mismatch")
    for path, expected in plan["input_files"].items():
        if sha(path) != expected:
            raise ValueError("frozen-input-file-changed:" + str(path))
    for relative, expected in plan["source_files"].items():
        if sha(HERE / relative) != expected:
            raise ValueError("frozen-source-file-changed:" + relative)


def verify_inputs(plan):
    from PIL import Image
    source=json.loads(Path(plan["corpus"]["path"]).read_text())
    if (source["stage"]!="frozen-before-first-prediction" or source["n"]!=80
            or source["class_counts"]!={"allow":40,"block":40}
            or source["candidate_model_predictions"]!=0 or source["model_imports_or_calls"]!=0
            or source["annotation"]["full_canvas_review_complete"] is not True):
        raise ValueError("source-not-prospectively-frozen-and-reviewed")
    cases=source["cases"]
    if (len(cases)!=80 or len({x["id"] for x in cases})!=80 or len({x["sha256"] for x in cases})!=80
            or dict(Counter(x["expected"] for x in cases))!={"allow":40,"block":40}
            or dict(Counter(x["stratum"] for x in cases))!=plan["strata"]):
        raise ValueError("source-membership-or-strata-changed")
    rows=[];proofs=[];root=Path(plan["corpus"]["data_root"]).resolve()
    mime={"JPEG":"image/jpeg","PNG":"image/png","WEBP":"image/webp"}
    for x in cases:
        if x["format"] not in mime or x["predictions_at_freeze"]!=0:
            raise ValueError("unexpected-image-format-or-observed-source")
        path=(root/x["asset_file"]).resolve()
        if not path.is_relative_to(root) or path.stat().st_size!=x["bytes"] or sha(path)!=x["sha256"]:
            raise ValueError("frozen-source-bytes-changed")
        with Image.open(path) as image:
            if getattr(image,"n_frames",1)!=1 or image.format!=x["format"] or list(image.size)!=x["dimensions"]:
                raise ValueError("frozen-full-canvas-changed")
            if image.width*image.height>4194304:raise ValueError("frozen-input-pixel-bound")
            image.verify()
        row={"id":x["id"],"expected":x["expected"],"category":x["stratum"],"mime":mime[x["format"]],
             "path":x["asset_file"],"bytes":x["bytes"],"sha256":x["sha256"]}
        rows.append(row);proofs.append(dict(row,dimensions=x["dimensions"]))
    if [{k:r[k] for k in ("id","expected","mime","path","bytes","sha256")} for r in rows]!=plan["rows"]:
        raise ValueError("frozen-source-order-changed")
    return dict(source,rows=rows),proofs


def resource_state(plan):
    if os.getuid() != plan["cgroup"]["uid"]:
        raise RuntimeError("unexpected-evaluation-user")
    entries = [line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
               if line.startswith("0::")]
    if len(entries) != 1 or plan["cgroup"]["unit"] + ".service" not in Path(entries[0]).parts:
        raise RuntimeError("missing-owned-cgroup")
    root = Path("/sys/fs/cgroup") / entries[0].lstrip("/")
    state = {key: (root/key).read_text().strip() for key in
             ("cpu.max", "memory.high", "memory.max", "pids.max", "memory.events")}
    quota, period = state["cpu.max"].split()
    if quota == "max" or int(quota) > int(period):
        raise RuntimeError("missing-one-cpu-bound")
    for key, cap in (("memory.high", 805306368), ("memory.max", 1073741824), ("pids.max", 128)):
        if state[key] == "max" or not 0 < int(state[key]) <= cap:
            raise RuntimeError("missing-resource-bound:" + key)
    if int(Path("/proc/self/oom_score_adj").read_text()) < 700:
        raise RuntimeError("missing-low-priority-oom-bound")
    state["path"] = str(root)
    return state


def evaluate_outcome(outcome, body, expected):
    from PIL import Image
    action = outcome.decision.action.value
    coverage = outcome.response.get("pipeline", {}).get("inputCoverage", {})
    complete = outcome.decision.model_evidence_complete is True
    protected = False
    if action == "blur" and outcome.replacement_bytes and outcome.replacement_bytes != body:
        with Image.open(io.BytesIO(outcome.replacement_bytes)) as image:
            image.verify()
        protected = coverage.get("blockEvidenceSufficient") is True
    elif action == "allow" and outcome.replacement_bytes is None:
        protected = coverage.get("allowEvidenceComplete") is True
    valid = complete and protected and action in {"allow", "blur"} and outcome.cache_hit is False
    semantic = {key: outcome.response.get(key) for key in ("people", "nudity", "summary", "sceneEvidence")}
    return {
        "action": action, "decision": outcome.decision.to_dict(),
        "model_evidence_complete": complete, "valid_decision": valid,
        "correct": valid and ((action == "blur") == (expected == "block")),
        "protected_output_valid": protected, "cache_hit": outcome.cache_hit,
        "semantic": semantic, "pipeline": outcome.response.get("pipeline"),
        "replacement_sha256": hashlib.sha256(outcome.replacement_bytes).hexdigest() if outcome.replacement_bytes else None,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--execute-reviewed", action="store_true", help="Explicit coordinator review checkpoint satisfied")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    verify_plan(plan)
    manifest, proofs = verify_inputs(plan)
    if args.preflight_only:
        print(json.dumps({"preflight_passed": True, "inputs": len(proofs), "model_sessions": 0,
                          "model_forwards": 0, "candidate_bank": BANK_SHA}))
        return 0
    if not args.execute_reviewed:
        raise RuntimeError("coordinator-source-review-required-before-predictions")
    resources = resource_state(plan)
    output = Path(plan["output"])
    output.mkdir(exist_ok=False)
    os.environ["PURELINE_RUNTIME_ROOT"] = plan["runtime_root"]
    os.environ["PURELINE_CLASSIFIER_SOURCE"] = plan["classifier_source"]
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    write_new(output/"input-proofs.json", proofs)
    rows, observer, fatal = [], None, None
    started = now()
    journal = (output/"progress.jsonl").open("x")
    def record(item):
        journal.write(json.dumps({"utc": now(), **item}, allow_nan=False) + "\n")
        journal.flush()
        os.fsync(journal.fileno())
    report = {"schema": 1, "scope": "Single prospective independent80 pass; frozen source/labels and unchanged balanced bank",
              "started_utc": started, "plan_sha256": sha(args.plan), "new_independent_samples": 80,
              "production_activation": False, "source_manifest_sha256": plan["corpus"]["sha256"],
              "observed_cgroup": resources, "rows": rows}
    try:
        from runtime_contract import prepare_runtime
        prepare_runtime()
        from local_image_filter.config import load_settings
        from local_image_filter.inference.onnx_session import OnnxSession
        from downstream.runtime_factory import build_verified_runtime
        settings = load_settings(Path(plan["config"]))
        effective_sha = hashlib.sha256(json.dumps(settings.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        if effective_sha != plan["effective_settings_sha256"]:
            raise RuntimeError("frozen-effective-settings-changed")
        if settings.section("cache")["enabled"] or settings.section("diagnostics")["enabled"]:
            raise RuntimeError("evaluation-cache-or-diagnostics-enabled")
        reference = load_settings(Path(plan["reference_config"]))
        for section in ("policy", "processing", "runtime", "merge"):
            if settings.section(section) != reference.section(section):
                raise RuntimeError("unexpected-effective-setting-change:" + section)
        bank = read_verified_bank(plan["candidate"], allowed_root=plan["repo"])
        model_paths = {role: str(settings.path("models."+role+".path")) for role in MODEL_LIMITS}
        observer = PublicObserver(model_paths, MODEL_LIMITS)
        with without_ort_fallback() as fallback_audit, observer.observe_sessions(OnnxSession):
            report["ort_fallback_guard"] = fallback_audit
            before = time.perf_counter()
            runtime, provenance = build_with_experimental_bank(build_verified_runtime, settings, bank)
            report.update(startup_ms=(time.perf_counter()-before)*1000, candidate_provenance=provenance,
                          providers=runtime.selected_providers, effective_settings=settings.to_dict())
            if len(observer.sessions) != 3 or any(observer.counts["warmup:"+role] != 1 for role in MODEL_LIMITS):
                raise RuntimeError("unexpected-session-or-warmup-count")
            leaf = install_pipeline_observers(runtime, observer)
            record({"stage":"runtime-ready","sessions":observer.sessions})
            for index,item in enumerate(manifest["rows"]):
                row={key:item[key] for key in ("id","expected","category","sha256","mime")}
                observer.begin_case(item["id"])
                before=time.perf_counter()
                try:
                    body=(Path(plan["corpus"]["data_root"])/item["path"]).read_bytes()
                    if hashlib.sha256(body).hexdigest()!=item["sha256"]:
                        raise RuntimeError("input-changed-after-preflight")
                    outcome=runtime.pipeline.filter_bytes(body,item["mime"])
                    row.update(evaluate_outcome(outcome,body,item["expected"]))
                except Exception as error:
                    row.update(error_type=type(error).__name__,error_detail=str(error)[:240],
                               correct=False,valid_decision=False)
                finally:
                    row["wall_ms"]=(time.perf_counter()-before)*1000
                    row["observations"]=observer.end_case()
                    rows.append(row)
                    record({"stage":"row","index":index+1,"row":row})
                print(json.dumps({"complete":index+1,"total":80,"id":item["id"],
                                  "correct":row.get("correct"),"valid":row.get("valid_decision")}),flush=True)
            if leaf.cache.enabled or leaf.diagnostics.enabled:
                raise RuntimeError("unexpected-cache-or-diagnostics")
        verify_plan(plan)
        verify_inputs(plan)
    except BaseException as error:
        fatal={"error_type":type(error).__name__,"detail":str(error)[:500]}
        record({"stage":"fatal",**fatal})
    finally:
        report.update(acceptance_gates(rows,fatal,observer))
        report.update(finished_utc=now(),fatal=fatal,sessions=observer.sessions if observer else [],
                      session_attempts=observer.session_attempts if observer else 0,
                      actual_ort_forward_attempts=dict(observer.counts) if observer else {},
                      actual_yunet_forwards=observer.yunet_calls if observer else 0,
                      ru_maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        cgroup=Path(resources["path"])
        report["resource_finish"]={key:(cgroup/key).read_text().strip() for key in
                                   ("memory.current","memory.peak","memory.events","cpu.stat","pids.current")}
        write_new(output/"report.json",report)
        record({"stage":"end","passed":report["passed"],"by_label":report["by_label"],"fatal":fatal})
        journal.close()
    print(json.dumps({key:report[key] for key in ("passed","by_label","confusion","fatal")}),flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
