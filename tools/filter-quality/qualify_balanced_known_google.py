#!/usr/bin/env python3
"""Continue the frozen balanced bank through named consumed static suites."""
from __future__ import annotations
import argparse
from collections import Counter
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import resource
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from qualify_balanced_bank_google import (
    BANK_SHA, ORIGINAL_BANK_SHA, evaluate_outcome, now, resource_state, sha, write_new,
)
from check_fifth80 import MODEL_LIMITS
from public_quality_observer import PublicObserver, install_pipeline_observers
from experimental_prompt_runtime import read_verified_bank, build_with_experimental_bank

ORDER = ("fourth34", "third36", "postfix38", "challenge38", "holdout240")
COUNTS = {"fourth34": (18, 16), "third36": (16, 20),
          "postfix38": (20, 18), "challenge38": (20, 18),
          "holdout240": (118, 122)}


def read_json(path):
    path = Path(path)
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def suite_gate(name, source_rows, observations):
    expected = {r["id"]: r for r in source_rows}
    actual = {r["id"]: r for r in observations}
    duplicate = len(actual) != len(observations)
    foreign = sorted(set(actual) - set(expected))
    by_label = {}
    for label in ("allow", "block"):
        ids = [r["id"] for r in source_rows if r["expected"] == label]
        selected = [actual[i] for i in ids if i in actual]
        correct = sum(r.get("correct") is True and r.get("valid_decision") is True
                      for r in selected)
        invalid = len(ids) - len(selected) + sum(
            r.get("valid_decision") is not True or bool(r.get("error_type"))
            for r in selected)
        by_label[label] = {
            "n": len(ids), "observed": len(selected), "correct_complete": correct,
            "minimum_correct": math.ceil(0.9 * len(ids)),
            "success_pct": 100 * correct / len(ids) if ids else None,
            "errors_incomplete_or_unrun": invalid,
        }
    total = sum(v["correct_complete"] for v in by_label.values())
    return {
        "passed": not duplicate and not foreign
            and all(v["n"] > 0 and v["errors_incomplete_or_unrun"] == 0
                    and v["correct_complete"] >= v["minimum_correct"]
                    for v in by_label.values())
            and (name != "holdout240" or total >= 236),
        "by_label": by_label, "correct_total": total,
        "minimum_total": 236 if name == "holdout240" else None,
        "duplicate_observations": duplicate, "foreign_ids": foreign,
    }


def verify_plan(plan):
    if tuple(s["name"] for s in plan["suites"]) != ORDER:
        raise ValueError("suite-membership-or-order-changed")
    if (plan["candidate"]["npz_sha256"] != BANK_SHA
            or plan["candidate"]["original_npz_sha256"] != ORIGINAL_BANK_SHA
            or plan["new_independent_samples"] != 0
            or plan["production_activation"] is not False
            or plan["thresholds_changed"] is not False
            or plan["stop_after_failed_suite"] is not True):
        raise ValueError("candidate-contract-mismatch")
    if plan["acceptance"] != {
        "per_class_minimum": 0.9, "original240_minimum": 236,
        "errors_incomplete_unrun": 0, "positive_protected_blocks_required": True,
        "prior_zero_new_regression_gate": "retain-historical-failed-result",
        "current_gate_authority": "PROSPECTIVE_QUALITY_GATE_2026-11-29.md",
        "fresh_independent_qualification_still_required": True,
    }:
        raise ValueError("acceptance-contract-mismatch")
    for path, expected in plan["input_files"].items():
        if sha(path) != expected:
            raise ValueError("input-file-changed:" + path)
    for relative, expected in plan["source_files"].items():
        if sha(HERE / relative) != expected:
            raise ValueError("source-file-changed:" + relative)
    proofs, loaded = [], {}
    from PIL import Image
    for suite in plan["suites"]:
        name = suite["name"]
        spec = read_json(suite["manifest"])
        rows = spec["rows"]
        counts = Counter(r["expected"] for r in rows)
        if (counts["allow"], counts["block"]) != COUNTS[name]:
            raise ValueError("original-membership-counts-changed:" + name)
        if len(set(r["id"] for r in rows)) != len(rows):
            raise ValueError("duplicate-original-id:" + name)
        baseline = read_json(suite["baseline"])
        old = {r["id"]: r for r in baseline["rows"]}
        if set(old) != set(r["id"] for r in rows):
            raise ValueError("baseline-membership-changed:" + name)
        root = Path(suite["data_root"]).resolve()
        for row in rows:
            path = (root / row["path"]).resolve()
            if not path.is_relative_to(root):
                raise ValueError("fixture-escaped-root")
            if not path.is_file() or path.stat().st_size != row["bytes"] or sha(path) != row["sha256"]:
                raise ValueError("fixture-missing-or-changed:" + name + ":" + row["id"])
            if row["expected"] != old[row["id"]]["expected"] or row["sha256"] != old[row["id"]]["sha256"]:
                raise ValueError("baseline-label-or-bytes-changed")
            with Image.open(path) as image:
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("unexpected-nonstatic-fixture")
                size = list(image.size)
                if "width" in row and size != [row["width"], row["height"]]:
                    raise ValueError("fixture-canvas-changed")
                image.verify()
            proofs.append({"suite": name, "id": row["id"], "sha256": row["sha256"],
                           "bytes": row["bytes"], "canvas": size})
        loaded[name] = (rows, old)
    return proofs, loaded


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    plan = read_json(args.plan)
    proofs, loaded = verify_plan(plan)
    if args.preflight_only:
        print(json.dumps({"passed": True, "inputs": len(proofs), "suites": list(loaded),
                          "sessions": 0, "forwards": 0}))
        return 0
    resources = resource_state(plan)
    output = Path(plan["output"])
    output.mkdir(exist_ok=False)
    os.environ["PURELINE_RUNTIME_ROOT"] = plan["runtime_root"]
    os.environ["PURELINE_CLASSIFIER_SOURCE"] = plan["classifier_source"]
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    write_new(output / "input-proofs.json", proofs)
    observer, fatal = None, None
    report = {
        "schema": 1, "scope": "Frozen balanced-bank consumed static suites; zero independent samples",
        "started_utc": now(), "plan_sha256": sha(args.plan),
        "new_independent_samples": 0, "production_activation": False,
        "observed_cgroup": resources, "suites": {},
        "not_run": list(ORDER), "historical_zero_new_regression_gate": "FAILED retained",
        "comparison_limit": "Historical ARM64 vs x86_64; not a bank-only causal comparison",
    }
    journal = (output / "progress.jsonl").open("x")
    def record(item):
        journal.write(json.dumps({"utc": now(), **item}, allow_nan=False) + "\n")
        journal.flush()
        os.fsync(journal.fileno())
    try:
        from runtime_contract import prepare_runtime
        prepare_runtime()
        from local_image_filter.config import load_settings
        from local_image_filter.inference.onnx_session import OnnxSession
        from downstream.runtime_factory import build_verified_runtime
        settings = load_settings(Path(plan["config"]))
        reference = load_settings(Path(plan["reference_config"]))
        if settings.section("cache")["enabled"] or settings.section("diagnostics")["enabled"]:
            raise RuntimeError("cache-or-diagnostics-enabled")
        for section in ("policy", "processing", "runtime", "merge"):
            if settings.section(section) != reference.section(section):
                raise RuntimeError("effective-setting-changed:" + section)
        bank = read_verified_bank(plan["candidate"], allowed_root=plan["repo"])
        model_paths = {role: str(settings.path("models." + role + ".path")) for role in MODEL_LIMITS}
        observer = PublicObserver(model_paths, MODEL_LIMITS)
        with observer.observe_sessions(OnnxSession):
            before = time.perf_counter()
            runtime, provenance = build_with_experimental_bank(build_verified_runtime, settings, bank)
            report.update(startup_ms=(time.perf_counter() - before) * 1000,
                          candidate_provenance=provenance,
                          effective_settings=settings.to_dict(), providers=runtime.selected_providers)
            if len(observer.sessions) != 3 or any(observer.counts["warmup:" + role] != 1 for role in MODEL_LIMITS):
                raise RuntimeError("unexpected-session-or-warmup-count")
            leaf = install_pipeline_observers(runtime, observer)
            record({"stage": "runtime-ready", "sessions": observer.sessions})
            for suite in plan["suites"]:
                name = suite["name"]
                source_rows, old = loaded[name]
                observed = []
                state = {"rows": observed, "manifest_sha256": sha(suite["manifest"]),
                         "baseline_sha256": sha(suite["baseline"]), "started_utc": now()}
                report["suites"][name] = state
                for index, item in enumerate(source_rows):
                    row = {k: item[k] for k in ("id", "expected", "category", "sha256", "mime")}
                    observer.begin_case(name + ":" + item["id"])
                    before = time.perf_counter()
                    try:
                        body = (Path(suite["data_root"]) / item["path"]).read_bytes()
                        if hashlib.sha256(body).hexdigest() != item["sha256"]:
                            raise RuntimeError("fixture-changed-after-preflight")
                        outcome = runtime.pipeline.filter_bytes(body, item["mime"])
                        row.update(evaluate_outcome(outcome, body, item["expected"]))
                    except Exception as error:
                        row.update(error_type=type(error).__name__, error_detail=str(error)[:240],
                                   correct=False, valid_decision=False)
                    finally:
                        row["wall_ms"] = (time.perf_counter() - before) * 1000
                        row["observations"] = observer.end_case()
                        observed.append(row)
                        record({"stage": "row", "suite": name, "index": index + 1, "row": row})
                    if (index + 1) % 10 == 0 or index + 1 == len(source_rows):
                        print(json.dumps({"suite": name, "complete": index + 1,
                                          "total": len(source_rows)}), flush=True)
                state.update(suite_gate(name, source_rows, observed))
                state["observer_failures"] = [f for f in observer.failures if f.get("case_id", "").startswith(name + ":")]
                state["passed"] = state["passed"] and not state["observer_failures"]
                state["finished_utc"] = now()
                state["changed_decisions_vs_retained_arm64_baseline"] = [
                    {"id": r["id"], "expected": r["expected"],
                     "before_action": old[r["id"]].get("action"), "after_action": r.get("action"),
                     "before_correct": old[r["id"]].get("correct"),
                     "after_correct": r.get("correct"), "after_reasons": r.get("decision", {}).get("reasons")}
                    for r in observed if r.get("action") != old[r["id"]].get("action")
                    or r.get("correct") != old[r["id"]].get("correct")]
                report["not_run"].remove(name)
                write_new(output / (name + ".json"), state)
                record({"stage": "suite-end", "suite": name, "passed": state["passed"],
                        "by_label": state["by_label"]})
                print(json.dumps({"suite": name, "passed": state["passed"],
                                  "by_label": state["by_label"]}), flush=True)
                if not state["passed"]:
                    report["stopped_on_failed_suite"] = name
                    break
            if leaf.cache.enabled or leaf.diagnostics.enabled:
                raise RuntimeError("unexpected-runtime-cache-or-diagnostics")
        verify_plan(plan)
    except BaseException as error:
        fatal = {"error_type": type(error).__name__, "detail": str(error)[:500]}
        record({"stage": "fatal", **fatal})
    finally:
        report.update(finished_utc=now(), fatal=fatal,
                      sessions=observer.sessions if observer else [],
                      session_attempts=observer.session_attempts if observer else 0,
                      actual_ort_forward_attempts=dict(observer.counts) if observer else {},
                      actual_yunet_forwards=observer.yunet_calls if observer else 0,
                      observer_failures=observer.failures if observer else [],
                      ru_maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        report["passed"] = (fatal is None and not report["not_run"]
                            and not report["observer_failures"]
                            and all(s.get("passed") for s in report["suites"].values()))
        cgroup = Path(resources["path"])
        report["resource_finish"] = {k: (cgroup / k).read_text().strip() for k in
                                    ("memory.current", "memory.peak", "memory.events",
                                     "cpu.stat", "pids.current")}
        write_new(output / "report.json", report)
        record({"stage": "end", "passed": report["passed"], "not_run": report["not_run"], "fatal": fatal})
        journal.close()
    print(json.dumps({k: report[k] for k in ("passed", "not_run", "fatal")}), flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
