#!/usr/bin/env python3
"""One frozen public-corpus quality pass through the qualified product runtime.

This is a direct quality check, not a WireGuard or throughput benchmark. It uses
the immutable runtime staged for the final controls, a new disabled-cache config,
and test-only observation with no extra forwards. Review-only plans cannot run.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
import tomllib

from public_quality_observer import PublicObserver, install_pipeline_observers


CORPUS_SHA = "925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0"
RUNTIME_ID = "cd25adbdaf5aa5ddee35429332fafb611183d1a0ed75e404dbfd88fca1487131"
CLASS_COUNTS = {"allow": 40, "block": 40}
MINIMUM_CORRECT = {"allow": 36, "block": 36}
MODEL_LIMITS = {"person": 1, "mobileclip": 12, "nudenet": 25}


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def write_json(path, value):
    # Never overwrite earlier evidence, including an incomplete prior attempt.
    with Path(path).open("x") as output:
        json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write("\n")


def validate_plan(plan):
    if type(plan.get("schema")) is not int or plan["schema"] != 1:
        raise ValueError("invalid-plan-schema")
    if type(plan.get("prepared_for_review_only")) is not bool:
        raise ValueError("invalid-plan-review-flag")
    if (plan["corpus"]["sha256"] != CORPUS_SHA or
            plan["runtime_recipe"]["identity"] != RUNTIME_ID or
            plan["class_counts"] != CLASS_COUNTS or
            plan["minimum_correct"] != MINIMUM_CORRECT or
            plan["per_row_ort_limits"] != MODEL_LIMITS):
        raise ValueError("fixed-public-acceptance-contract-changed")
    rows = plan["rows"]
    if (len(rows) != 80 or len({r["id"] for r in rows}) != 80 or
            len({r["sha256"] for r in rows}) != 80 or
            dict(Counter(r["expected"] for r in rows)) != CLASS_COUNTS):
        raise ValueError("fixed-public-membership-changed")
    if plan["cgroup"] != {"unit": "pureline-fifth80-remote-20261130-01",
                           "uid": 1002, "cpu_percent": 100,
                           "memory_high": 805306368, "memory_max": 1073741824,
                           "tasks_max": 128, "oom_score_adj": 700,
                           "oom_policy": "stop", "runtime_seconds": 900}:
        raise ValueError("fixed-resource-contract-changed")


def derive_owned_config(text, output_root):
    section = None
    changes = set()
    result = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
        if "=" in line and not stripped.startswith("#"):
            key = line.split("=", 1)[0].strip()
            if section in {"cache", "diagnostics"} and key == "enabled":
                line = "enabled = false"
                changes.add((section, key))
            elif (section, key) == ("cache", "sqlite_path"):
                line = "sqlite_path = " + json.dumps(str(output_root / "unused-cache.sqlite3"))
                changes.add((section, key))
            elif (section, key) == ("diagnostics", "directory"):
                line = "directory = " + json.dumps(str(output_root / "disabled-product-diagnostics"))
                changes.add((section, key))
        result.append(line)
    if changes != {("cache", "enabled"), ("cache", "sqlite_path"),
                   ("diagnostics", "enabled"), ("diagnostics", "directory")}:
        raise ValueError("owned-config-exact-changes-not-found")
    return "\n".join(result) + "\n"


def attest_cgroup(plan):
    if os.getuid() != plan["cgroup"]["uid"]:
        raise RuntimeError("expected-runtime-user")
    unit = plan["cgroup"]["unit"] + ".service"
    unified = [line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
               if line.startswith("0::")]
    if len(unified) != 1 or unit not in Path(unified[0]).parts:
        raise RuntimeError("expected-owned-cgroup")
    root = Path("/sys/fs/cgroup") / unified[0].lstrip("/")
    actual = {name: (root / name).read_text().strip() for name in
              ("cpu.max", "memory.max", "memory.high", "pids.max", "memory.events")}
    quota, period = actual["cpu.max"].split()
    if quota == "max" or not 0 < int(quota) <= int(period):
        raise RuntimeError("expected-one-cpu-budget")
    for field, maximum in (("memory.max", 1073741824), ("memory.high", 805306368), ("pids.max", 128)):
        if actual[field] == "max" or not 0 < int(actual[field]) <= maximum:
            raise RuntimeError("missing-or-excessive-resource-limit")
    actual["oom_score_adj"] = int(Path("/proc/self/oom_score_adj").read_text())
    actual["oom_policy"] = subprocess.check_output(
        ["systemctl", "show", unit, "--property=OOMPolicy", "--value"], text=True, timeout=10).strip()
    actual["runtime_max_usec"] = subprocess.check_output(
        ["systemctl", "show", unit, "--property=RuntimeMaxUSec", "--value"], text=True, timeout=10).strip()
    if actual["oom_score_adj"] < 700 or actual["oom_policy"] != "stop":
        raise RuntimeError("missing-low-priority-oom-guard")
    if actual["runtime_max_usec"] != "15min":
        raise RuntimeError("expected-exact-900-second-outer-bound")
    actual["path"] = str(root)
    return actual


def summarize(rows):
    by_label = {}
    confusion = Counter()
    for expected, total in CLASS_COUNTS.items():
        selected = [r for r in rows if r["expected"] == expected]
        correct = sum(r.get("correct") is True for r in selected)
        invalid = total - sum(r.get("valid_decision") is True for r in selected)
        by_label[expected] = {"n": total, "observed": len(selected), "correct_complete": correct,
                              "success_pct": round(100 * correct / total, 4),
                              "errors_incomplete_or_unrun": invalid,
                              "minimum_correct": MINIMUM_CORRECT[expected]}
    for row in rows:
        if row.get("valid_decision") is not True:
            confusion["errors_or_incomplete"] += 1
            continue
        block = row["action"] == "blur"
        confusion[("TP" if block else "FN") if row["expected"] == "block" else ("FP" if block else "TN")] += 1
    confusion["unrun"] = 80 - len(rows)
    passed = len(rows) == 80 and all(
        item["correct_complete"] >= item["minimum_correct"] and
        item["errors_incomplete_or_unrun"] == 0 for item in by_label.values())
    return {"passed": passed, "by_label": by_label,
            "confusion": {key: confusion[key] for key in ("TP", "TN", "FP", "FN", "errors_or_incomplete", "unrun")}}


def acceptance_gates(rows, fatal, observer):
    result = summarize(rows)
    result["quality_floors_passed"] = result["passed"]
    result["observation_failures"] = list(observer.failures) if observer else []
    result["observations_complete"] = observer is not None and not observer.failures
    result["passed"] = result["passed"] and fatal is None and result["observations_complete"]
    return result


def verify_inputs(plan):
    from PIL import Image
    manifest_path = Path(plan["corpus"]["path"])
    if sha(manifest_path) != CORPUS_SHA:
        raise RuntimeError("frozen-corpus-digest-mismatch")
    source = json.loads(manifest_path.read_text())
    if (source["manifest_revision"] != 2 or source["n"] != 80 or
            source["class_counts"] != CLASS_COUNTS or
            source["candidate_model_predictions"] != 0 or source["model_imports_or_calls"] != 0):
        raise RuntimeError("frozen-preprediction-source-declaration-mismatch")
    rows = []
    for item in source["cases"]:
        if item["format"] not in {"JPEG", "PNG"} or item["predictions_at_freeze"] != 0:
            raise RuntimeError("frozen-static-source-contract-mismatch")
        rows.append({"id": item["id"], "expected": item["expected"], "category": item["stratum"],
                     "mime": "image/jpeg" if item["format"] == "JPEG" else "image/png",
                     "path": item["asset_file"], "bytes": item["bytes"], "sha256": item["sha256"]})
    projection = [{key: row[key] for key in ("id", "expected", "mime", "path", "bytes", "sha256")}
                  for row in rows]
    if projection != plan["rows"]:
        raise RuntimeError("frozen-corpus-order-or-membership-mismatch")
    data = Path(plan["corpus"]["data_root"]).resolve()
    proofs = []
    for row, original in zip(rows, source["cases"], strict=True):
        path = (data / row["path"]).resolve()
        if not path.is_relative_to(data) or path.stat().st_size != row["bytes"] or sha(path) != row["sha256"]:
            raise RuntimeError("public-asset-integrity-failure")
        with Image.open(path) as image:
            frames = getattr(image, "n_frames", 1)
            if frames != 1 or image.format != original["format"] or list(image.size) != original["dimensions"]:
                raise RuntimeError("expected-frozen-static-canvas")
            proofs.append({"id": row["id"], "sha256": row["sha256"], "size": list(image.size),
                           "format": image.format, "frames": frames})
            image.verify()
    manifest = dict(source, rows=rows, labels_frozen_utc=source["created_utc"],
                    limitations={"annotation": source["annotation"], "deduplication": source["deduplication"]})
    return manifest, proofs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--validate-plan-only", action="store_true")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    validate_plan(plan)
    for relative, expected in plan["harness_files"].items():
        if sha(Path(__file__).parent / relative) != expected:
            raise RuntimeError("frozen-test-harness-mismatch")
    if args.validate_plan_only:
        print(json.dumps({"plan_valid": True, "model_sessions": 0, "model_forwards": 0}))
        return 0
    if args.preflight_only:
        _, proofs = verify_inputs(plan)
        print(json.dumps({"preflight_valid": True, "public_inputs": len(proofs), "model_sessions": 0, "model_forwards": 0}))
        return 0
    if plan["prepared_for_review_only"] is not False:
        raise RuntimeError("review-only-plan-cannot-run")
    if any(os.environ.get(key) for key in ("PYTHONPATH", "PURELINE_CLASSIFIER_SOURCE", "PURELINE_RUNTIME_ROOT")):
        raise RuntimeError("unexpected-runtime-environment-override")
    observed_cgroup = attest_cgroup(plan)
    output = Path(plan["output_root"])
    output.mkdir(exist_ok=False)
    rows, fatal, observer = [], None, None
    started = utc()
    journal = (output / "progress.jsonl").open("x")

    def record(value):
        journal.write(json.dumps({"utc": utc(), **value}, allow_nan=False) + "\n")
        journal.flush()
        os.fsync(journal.fileno())

    record({"stage": "begin", "plan_sha256": sha(args.plan), "observed_cgroup": observed_cgroup})
    report = {"schema": 1, "started_utc": started, "plan_sha256": sha(args.plan),
              "source_manifest_sha256": CORPUS_SHA, "runtime_identity": RUNTIME_ID,
              "scope": "Single direct-pipeline quality pass of fixed public80; no browser, VPN, or throughput claim",
              "original_bank_and_fp32_unchanged": True, "extra_observation_model_forwards": 0,
              "modelEvidenceComplete_meaning": "Sufficient evidence for chosen action; partial known coverage is retained separately",
              "observed_cgroup": observed_cgroup, "rows": rows}
    try:
        runtime_path = Path(plan["runtime_root"]).resolve()
        runtime_manifest = runtime_path / "runtime-manifest.json"
        if sha(runtime_manifest) != plan["runtime_manifest_sha256"]:
            raise RuntimeError("immutable-runtime-manifest-mismatch")
        if json.loads(runtime_manifest.read_text()) != plan["runtime_recipe"]:
            raise RuntimeError("immutable-runtime-recipe-mismatch")
        if json_sha(plan["runtime_recipe"]["files"]) != RUNTIME_ID:
            raise RuntimeError("runtime-content-identity-mismatch")
        for relative, expected in plan["runtime_recipe"]["files"].items():
            path = (runtime_path / relative).resolve()
            if not path.is_relative_to(runtime_path) or sha(path) != expected:
                raise RuntimeError("immutable-runtime-file-mismatch")
        for proof in plan["file_proofs"]:
            if sha(proof["path"]) != proof["sha256"]:
                raise RuntimeError("pinned-runtime-input-mismatch")
        manifest, input_proofs = verify_inputs(plan)
        report["source_labels_frozen_utc"] = manifest["labels_frozen_utc"]
        report["corpus_limitations"] = manifest["limitations"]
        write_json(output / "public-input-proofs.json", input_proofs)
        sys.path.insert(0, str(runtime_path))
        from runtime_contract import prepare_runtime
        contract = prepare_runtime()
        from local_image_filter.config import load_settings
        from local_image_filter.inference.onnx_session import OnnxSession
        from downstream.runtime_factory import build_verified_runtime
        import downstream.runtime_factory as factory_module
        if Path(factory_module.__file__).resolve() != runtime_path / "downstream/runtime_factory.py":
            raise RuntimeError("wrong-runtime-imported")
        staged_config = Path(plan["staged_config"]["path"])
        if sha(staged_config) != plan["staged_config"]["sha256"]:
            raise RuntimeError("staged-config-mismatch")
        owned_config = output / "quality-config.toml"
        owned_config.write_text(derive_owned_config(staged_config.read_text(), output))
        original_settings = load_settings(staged_config)
        settings = load_settings(owned_config)
        expected_settings = original_settings.to_dict()
        expected_settings["cache"].update(enabled=False, sqlite_path=str(output / "unused-cache.sqlite3"))
        expected_settings["diagnostics"].update(enabled=False, directory=str(output / "disabled-product-diagnostics"))
        if settings.to_dict() != expected_settings:
            raise RuntimeError("unexpected-effective-settings-change")
        if settings.section("policy")["block_action"] != "blur":
            raise RuntimeError("expected-original-positive-block-action")
        write_json(output / "effective-settings.json", settings.to_dict())
        report.update(policy_sha256=json_sha(settings.section("policy")),
                      processing_sha256=json_sha(settings.section("processing")),
                      model_settings_sha256=json_sha(settings.section("models")),
                      owned_config_sha256=sha(owned_config), cache_enabled=False,
                      production_diagnostics_enabled=False,
                      classifier_commit=contract["classifier_base_commit"])
        model_paths = {role: str(settings.path("models." + role + ".path")) for role in MODEL_LIMITS}
        observer = PublicObserver(model_paths, MODEL_LIMITS)
        with observer.observe_sessions(OnnxSession):
            startup = time.perf_counter()
            runtime = build_verified_runtime(settings)
            report["startup_ms"] = (time.perf_counter() - startup) * 1000
            if len(observer.sessions) != 3 or {r["role"] for r in observer.sessions} != set(MODEL_LIMITS):
                raise RuntimeError("expected-three-model-sessions")
            if any(observer.counts["warmup:" + role] != 1 for role in MODEL_LIMITS):
                raise RuntimeError("expected-three-warmup-forwards")
            report["warmup_forwards"] = list(observer.forwards)
            leaf = install_pipeline_observers(runtime, observer)
            report["providers"] = runtime.selected_providers
            record({"stage": "startup-complete", "sessions": observer.sessions})
            from PIL import Image
            for index, item in enumerate(manifest["rows"]):
                row = {key: item[key] for key in ("id", "expected", "category", "sha256", "mime")}
                observer.begin_case(item["id"])
                began = time.perf_counter()
                try:
                    body = (Path(plan["corpus"]["data_root"]) / item["path"]).read_bytes()
                    if hashlib.sha256(body).hexdigest() != item["sha256"]:
                        raise RuntimeError("public-asset-changed-after-preflight")
                    outcome = runtime.pipeline.filter_bytes(body, item["mime"])
                    action = outcome.decision.action.value
                    protected = False
                    if action == "blur" and outcome.replacement_bytes and outcome.replacement_bytes != body:
                        with Image.open(io.BytesIO(outcome.replacement_bytes)) as image:
                            image.verify()
                        protected = True
                    elif action == "allow" and outcome.replacement_bytes is None:
                        protected = True
                    complete = outcome.decision.model_evidence_complete is True
                    valid = complete and protected and action in {"allow", "blur"} and outcome.cache_hit is False
                    semantic = {key: outcome.response.get(key) for key in ("people", "nudity", "summary", "sceneEvidence")}
                    row.update(action=action, decision=outcome.decision.to_dict(),
                               model_evidence_complete=complete, valid_decision=valid,
                               correct=valid and (action == "blur") == (item["expected"] == "block"),
                               protected_output_valid=protected, cache_hit=outcome.cache_hit,
                               semantic=semantic, semantic_sha256=json_sha(semantic),
                               pipeline=outcome.response.get("pipeline"),
                               replacement_sha256=hashlib.sha256(outcome.replacement_bytes).hexdigest() if outcome.replacement_bytes else None)
                except Exception as error:
                    row.update(error_type=type(error).__name__, correct=False, valid_decision=False)
                finally:
                    row["wall_ms"] = (time.perf_counter() - began) * 1000
                    row["observations"] = observer.end_case()
                    rows.append(row)
                    record({"stage": "row", "index": index + 1, "row": row})
                print(json.dumps({"complete": index + 1, "total": 80, "id": item["id"],
                                  "valid_decision": row.get("valid_decision"), "correct": row.get("correct")}), flush=True)
            if leaf.cache.enabled or leaf.diagnostics.enabled:
                raise RuntimeError("unexpected-cache-or-diagnostics-activation")
        # Re-attest source/config after all calls; no result can hide a changed runtime.
        for relative, expected in plan["runtime_recipe"]["files"].items():
            if sha(runtime_path / relative) != expected:
                raise RuntimeError("runtime-changed-during-test")
        if sha(staged_config) != plan["staged_config"]["sha256"] or sha(plan["corpus"]["path"]) != CORPUS_SHA:
            raise RuntimeError("source-contract-changed-during-test")
    except BaseException as error:
        fatal = {"error_type": type(error).__name__, "detail": str(error)[:400]}
        record({"stage": "fatal", **fatal})
    finally:
        report.update(acceptance_gates(rows, fatal, observer))
        report["finished_utc"] = utc()
        report["fatal"] = fatal
        report["sessions"] = observer.sessions if observer else []
        report["session_attempts"] = observer.session_attempts if observer else 0
        report["actual_ort_forward_attempts"] = dict(observer.counts) if observer else {}
        report["actual_yunet_forwards"] = observer.yunet_calls if observer else 0
        report["ru_maxrss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        cgroup = Path(observed_cgroup["path"])
        report["resource_finish"] = {name: (cgroup / name).read_text().strip() for name in
                                     ("memory.current", "memory.peak", "memory.events", "cpu.stat", "pids.current")}
        write_json(output / "report.json", report)
        record({"stage": "end", **acceptance_gates(rows, fatal, observer), "fatal": fatal})
        journal.close()
    print(json.dumps({key: report[key] for key in ("passed", "by_label", "confusion", "fatal")}), flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
