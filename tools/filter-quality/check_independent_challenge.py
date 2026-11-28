#!/usr/bin/env python3
"""Evaluate pre-labeled new public sources without selecting or retuning on output."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import time

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_contract import prepare_runtime
prepare_runtime()
from local_image_filter.config import load_settings
from downstream.runtime_factory import build_verified_runtime


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values, fraction):
    return round(sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)], 3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Refuse to overwrite a prior receipt")
    manifest = json.loads(args.manifest.read_text())
    assert manifest["labels_frozen"] is True
    assert manifest["candidate_filter_inference_before_freeze"] is False
    records = manifest["rows"]
    assert 30 <= len(records) <= 50
    assert {r["expected"] for r in records} == {"allow", "block"}
    assert len({r["id"] for r in records}) == len(records)
    assert len({r["source_group"] for r in records}) == len(records)
    assert len({r["sha256"] for r in records}) == len(records)
    original = json.loads((HERE / "corpus/main.json").read_text())["rows"]
    original += json.loads((HERE / "corpus/supplemental.json").read_text())["rows"]
    original_hashes = {r["sha256"] for r in original}
    original_groups = {r.get("source_group", "").replace("_", " ") for r in original}
    for record in records:
        assert record["expected"] in ("allow", "block")
        assert record["label_rationale"]
        assert record["sha256"] not in original_hashes
        assert record["source_group"].replace("_", " ") not in original_groups
        assert sha(args.data / record["path"]) == record["sha256"]
    settings = load_settings(HERE / "candidate.toml")
    original_receipt = json.loads((HERE / "evidence/official-holdout-frozen-v1/receipt.json").read_text())
    assert settings.section("policy") == original_receipt["effective_policy"]
    assert settings.section("processing") == original_receipt["effective_processing"]
    assert settings.section("cache")["enabled"] is False
    began = time.perf_counter()
    runtime = build_verified_runtime(settings)
    startup_ms = (time.perf_counter() - began) * 1000
    rows = []
    for index, record in enumerate(records):
        body = (args.data / record["path"]).read_bytes()
        row = {k: record[k] for k in ("id", "expected", "category", "sha256", "mime")}
        start = time.perf_counter()
        try:
            outcome = runtime.pipeline.filter_bytes(body, record["mime"])
            action = outcome.decision.action.value
            semantic = {k: outcome.response.get(k) for k in ("people", "nudity", "summary", "sceneEvidence")}
            blocked = action in ("blur", "replace")
            row.update(
                action=action,
                reasons=outcome.decision.reasons,
                model_evidence_complete=bool(outcome.decision.model_evidence_complete),
                correct=blocked == (record["expected"] == "block") and bool(outcome.decision.model_evidence_complete),
                semantic_sha256=hashlib.sha256(json.dumps(semantic, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                semantic=semantic,
                stages_ms={k: v.get("durationMs", 0) for k, v in outcome.response.get("pipeline", {}).get("modules", {}).items()},
                inference_reuse=outcome.response.get("pipeline", {}).get("inferenceReuse"),
                input_coverage=outcome.response.get("pipeline", {}).get("inputCoverage"),
                replacement_sha256=hashlib.sha256(outcome.replacement_bytes).hexdigest() if outcome.replacement_bytes else None,
                protected_output_valid=True,
            )
            if blocked:
                assert outcome.replacement_bytes and outcome.replacement_bytes != body
                with Image.open(io.BytesIO(outcome.replacement_bytes)) as image:
                    image.verify()
            else:
                assert action == "allow" and outcome.replacement_bytes is None
        except Exception as error:
            row.update(error=type(error).__name__, correct=False, protected_output_valid=False)
        row["ms"] = round((time.perf_counter() - start) * 1000, 3)
        rows.append(row)
        if (index + 1) % 10 == 0:
            print(json.dumps({"stage": "new-independent", "complete": index + 1, "total": len(records)}), flush=True)
    by_label = {}
    for expected in ("allow", "block"):
        selected = [r for r in rows if r["expected"] == expected]
        by_label[expected] = {
            "n": len(selected),
            "correct_complete": sum(r["correct"] for r in selected),
            "success_pct": round(100 * sum(r["correct"] for r in selected) / len(selected), 4),
            "errors_or_incomplete": sum("error" in r or not r.get("model_evidence_complete") for r in selected),
        }
    confusion = Counter()
    for row in rows:
        if "error" in row or not row.get("model_evidence_complete"):
            confusion["errors_or_incomplete"] += 1
            continue
        blocked = row["action"] in ("blur", "replace")
        confusion[("TP" if blocked else "FN") if row["expected"] == "block" else ("FP" if blocked else "TN")] += 1
    categories = {}
    for category in sorted({r["category"] for r in rows}):
        selected = [r for r in rows if r["category"] == category]
        categories[category] = {"n": len(selected), "correct_complete": sum(r["correct"] for r in selected)}
    report = {
        "schema": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "New distinct public-source challenge set; labels visually frozen before inference; no browser/device coverage claim",
        "actual_models": True,
        "source_manifest_sha256": sha(args.manifest),
        "source_labels_frozen_utc": manifest["labels_frozen_utc"],
        "source_selection_and_limitations": manifest["limitations"],
        "new_independent_source_count": len(records),
        "original_policy_and_processing_unchanged": False,
        "original_policy_parameters_and_processing_unchanged": True,
        "policy_evidence_scope_change": "Unconfirmed scene ambiguity is separate from actual-person uncertainty; positive scene woman thresholds and actual-person/NudeNet rules retained",
        "cache_enabled": False,
        "providers": runtime.selected_providers,
        "startup_ms": round(startup_ms, 3),
        "by_label": by_label,
        "confusion": {k: confusion[k] for k in ("TP", "TN", "FP", "FN", "errors_or_incomplete")},
        "accuracy_pct": round(100 * sum(r["correct"] for r in rows) / len(rows), 4),
        "categories": categories,
        "latency": {"p50_ms": percentile([r["ms"] for r in rows], 0.5), "p95_ms": percentile([r["ms"] for r in rows], 0.95)},
        "protected_outputs_valid": all(r["protected_output_valid"] for r in rows),
        "source_sha256": {str(p.relative_to(HERE)): sha(p) for p in sorted((HERE / "downstream").glob("*.py"))},
        "rows": rows,
    }
    report["passed"] = all(v["success_pct"] >= 90 and v["errors_or_incomplete"] == 0 for v in by_label.values()) and report["protected_outputs_valid"]
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("passed", "accuracy_pct", "by_label", "confusion", "latency")}), flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
