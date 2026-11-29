#!/usr/bin/env python3
"""Freeze one isolated V6 quality runtime/plan; never import or invoke models."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess


HERE = Path(__file__).resolve().parent
BASE = Path("/mnt/development/projects/pureline-throughput-lab-20261128/phases/ack-0305011-01-controls/runtime")
BASE_ID = "7dbb1d6c0f86bf8f37cd94c97ccf5970c0236af1314cc4d76bea648126d2db47"
BASE_MANIFEST_SHA = "2dc0ea8756058efe8c5129d85a59c9f8d92656c14ea537508c018cb0295eb98a"
BASE_CONFIG_SHA = "a0326602967ac8035d5ce45b46c263565235b6783432075080c13db7b235ece7"
COVERAGE_SHA = "9c68e887c50cb5585e2ff23d250d50c7c75c052cb086cc8170c816abb0b34fe1"
STAGE = Path("/mnt/development/projects/pureline-geometry-quality-v6-20261129")
OUTPUT = "/srv/pureline-poc/quality-20261128/body-v6-replay-20261129-01/result"
DATA = Path("/mnt/development/projects/pureline-quality-20261127/experiments/pureline-quality-20261127/.data")
BASELINES = {
    "holdout240": "04b7fed24c6409da7cb4e4675b4f904fb1c2e6b9e4be34923b8f1a1ec5712646",
    "challenge38": "48e63d53dda88c7be361ce7d27e55fc98c77abf584140e93b92ef662ebae019b",
    "postfix38": "a5fcc560745068f37095c1d85c2238a36ca27dfb165a5bd54b31b5f0ac9df353",
    "third36": "2f3e7f900a41866756a68ad220f20ed8714cc16d2fab9d8c43fc59b07b62a0d3",
    "fourth34_reused": "b2e94a3e5e5b6e8dd05126c6e310fa967ab7f79b2e50b2bc9a3049c0bfb14e49",
    "formats116": "e2705e66229f27cce8bd54d74e3df1d7ba85b055a3c9a532549f79130a5e5b49",
}
CHALLENGES = {
    "challenge38": ("independent-challenge-20261128.json", "independent-challenge", 38),
    "postfix38": ("independent-challenge-postfix-20261128.json", "independent-challenge-postfix", 38),
    "third36": ("independent-challenge-final-20261128.json", "independent-challenge-final", 36),
    "fourth34_reused": ("independent-challenge-fourth-20261128.json", "independent-challenge-fourth", 34),
}


def sha(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def json_write(path, value):
    write_owned(path, (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())


def owner_command(source, payload=None):
    result = subprocess.run(["runuser", "-u", "ubuntu", "--", "/usr/bin/python3", "-c", source],
                            input=json.dumps(payload), text=True, capture_output=True, timeout=20)
    if result.returncode:
        raise RuntimeError("owned-stage-writer-failed: " + result.stderr[-600:])


def write_owned(path, data):
    relative = str(path.relative_to(STAGE))
    payload = {"root": str(STAGE), "relative": relative, "base64": base64.b64encode(data).decode(),
               "sha256": hashlib.sha256(data).hexdigest()}
    owner_command("""import base64,hashlib,json,os,pathlib,sys
p=json.load(sys.stdin);root=pathlib.Path(p['root']);target=root/p['relative']
assert os.getuid()==1001 and target.resolve().is_relative_to(root.resolve()) and not target.exists()
data=base64.b64decode(p['base64'],validate=True);assert hashlib.sha256(data).hexdigest()==p['sha256']
target.parent.mkdir(parents=True,exist_ok=True)
with target.open('xb') as stream:stream.write(data)
target.chmod(0o644)
assert hashlib.sha256(target.read_bytes()).hexdigest()==p['sha256']
""", payload)


def copy_checked(source, relative, expected=None):
    if source.is_symlink() or (expected and sha(source) != expected):
        raise RuntimeError("source-byte-mismatch: " + str(source))
    target = STAGE / relative
    if target.exists():
        raise RuntimeError("stage-file-already-exists")
    write_owned(target, source.read_bytes())
    if sha(source) != sha(target):
        raise RuntimeError("copy-byte-mismatch")
    return sha(target)


def owned_config(text):
    section, changes, output = None, set(), []
    for line in text.splitlines():
        value = line.strip()
        if value.startswith("[") and value.endswith("]"):
            section = value[1:-1]
        if "=" in line and not value.startswith("#"):
            key = line.split("=", 1)[0].strip()
            if section in {"cache", "diagnostics"} and key == "enabled":
                line = "enabled = false"
                changes.add((section, key))
            elif (section, key) == ("cache", "sqlite_path"):
                line = "sqlite_path = " + json.dumps(OUTPUT + "/disabled-cache.sqlite3")
                changes.add((section, key))
            elif (section, key) == ("diagnostics", "directory"):
                line = "directory = " + json.dumps(OUTPUT + "/disabled-diagnostics")
                changes.add((section, key))
        output.append(line)
    if changes != {("cache", "enabled"), ("cache", "sqlite_path"), ("diagnostics", "enabled"), ("diagnostics", "directory")}:
        raise RuntimeError("exact-four-owned-config-changes")
    return "\n".join(output) + "\n"


def static_rows(records, data):
    return [{"id": row["id"], "expected": row["expected"], "sha256": row["sha256"],
             "mime": row["mime"], "path": str(data / row["path"]), "frames": 1} for row in records]


def main():
    parser = argparse.ArgumentParser()
    parser.parse_args()
    if os.getuid() != 0:
        raise RuntimeError("authorized-reader-with-separate-existing-owner-writer-required")
    if STAGE.exists():
        raise RuntimeError("stage-must-be-new")
    if sha(BASE / "runtime-manifest.json") != BASE_MANIFEST_SHA or sha(BASE.parent / "config.toml") != BASE_CONFIG_SHA:
        raise RuntimeError("qualified-base-digest")
    old = json.loads((BASE / "runtime-manifest.json").read_text())
    if old["identity"] != BASE_ID or hashlib.sha256(canonical(old["files"]).encode()).hexdigest() != BASE_ID:
        raise RuntimeError("qualified-base-identity")
    if sha(HERE / "downstream/coverage_pipeline.py") != COVERAGE_SHA:
        raise RuntimeError("candidate-coverage-not-frozen")
    owner_command("import json,pathlib,sys,os;p=json.load(sys.stdin);assert os.getuid()==1001;pathlib.Path(p).mkdir()", str(STAGE))
    product = {}
    for relative, expected in old["files"].items():
        source = BASE / relative
        if sha(source) != expected:
            raise RuntimeError("qualified-base-file-mismatch")
        if relative == "downstream/coverage_pipeline.py":
            source, expected = HERE / relative, COVERAGE_SHA
        product[relative] = copy_checked(source, relative, expected)
    changed = [key for key in product if product[key] != old["files"][key]]
    if changed != ["downstream/coverage_pipeline.py"]:
        raise RuntimeError("one-product-file-delta-required")
    runtime_identity = hashlib.sha256(canonical(product).encode()).hexdigest()
    json_write(STAGE / "runtime-manifest.json", {"schema": 1, "files": product, "identity": runtime_identity,
               "base_identity": BASE_ID, "changed_product_files": changed})
    auxiliary = ["check_model_format_regression.py", "check_independent_challenge.py", "check_format_replay.py",
                 "run_body_geometry_replay.py", "composition-audit.json", "corpus/main.json", "corpus/supplemental.json",
                 "corpus/svg-validation.json", "corpus/animation-validation.json",
                 "evidence/official-holdout-frozen-v1/receipt.json", "evidence/official-holdout-frozen-v1/results.jsonl"]
    auxiliary += ["corpus/" + values[0] for values in CHALLENGES.values()]
    for relative in auxiliary:
        copy_checked(HERE / relative, relative)
    write_owned(STAGE / "candidate.toml", owned_config((BASE.parent / "config.toml").read_text()).encode())
    baselines = {}
    for name, expected in BASELINES.items():
        if name == "fourth34_reused":
            source = HERE / "evidence/final-remote34-20261129/report.json.gz"
            data = gzip.decompress(source.read_bytes())
        else:
            source = HERE / "evidence/remote-v5-resume-20261128/v5-resume-02-20261128" / (name + ".json")
            data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError("qualified-baseline-byte-mismatch")
        target = STAGE / "baselines" / (name + ".json")
        write_owned(target, data)
        baselines[name] = json.loads(data)
    main_manifest = json.loads((STAGE / "corpus/main.json").read_text())
    excluded = {row["id"] for row in json.loads((STAGE / "composition-audit.json").read_text())["excluded"]}
    originals = [row for row in main_manifest["rows"] if row["split"] == "holdout" and row["id"] not in excluded]
    if len(originals) != 240:
        raise RuntimeError("original240-membership")
    suites = {"holdout240": {"n": 240, "rows": static_rows(originals, DATA), "script": "check_model_format_regression.py",
                              "arguments": ["--quality-only", "--data", str(DATA)], "outer_seconds": 900}}
    for name, (manifest, directory, count) in CHALLENGES.items():
        source = json.loads((STAGE / "corpus" / manifest).read_text())
        if source["labels_frozen"] is not True or source["candidate_filter_inference_before_freeze"] is not False:
            raise RuntimeError("frozen-challenge-declaration")
        data = Path("/srv/pureline-poc/quality-20261128") / directory
        suites[name] = {"n": count, "rows": static_rows(source["rows"], data), "script": "check_independent_challenge.py",
                        "arguments": ["--manifest", str(STAGE / "corpus" / manifest), "--data", str(data)], "outer_seconds": 300}
    format_rows = static_rows(json.loads((STAGE / "corpus/supplemental.json").read_text())["rows"], DATA)
    svg = json.loads((STAGE / "corpus/svg-validation.json").read_text())["rows"]
    format_rows += [{"id": row["id"], "expected": row["expected"], "sha256": row["sha256"], "mime": "image/svg+xml",
                     "path": row["path"], "frames": 1} for row in svg]
    format_rows.append({"id": "pangea-38-frames", "expected": "allow", "mime": "image/gif", "frames": 38,
        "path": "/mnt/development/projects/pureline-filter-runtime-20261127/tools/filter-quality/results/animation/pangea.gif",
        "sha256": "21de2a3e19a60fd4d933919f6aa491a775fa1a42d0709aa3e677fac51d712bdd"})
    prior_format = {row["id"]: row for row in baselines["formats116"]["rows"]}
    for format_name, mime in (("GIF", "image/gif"), ("PNG", "image/png"), ("WEBP", "image/webp")):
        identifier = "late-blocked-" + format_name.lower()
        format_rows.append({"id": identifier, "expected": "block", "mime": mime, "frames": 2,
            "source_path": str(DATA / "images/randomuser-women-77.jpg"), "generate_format": format_name,
            "sha256": prior_format[identifier]["sha256"]})
    suites["formats116"] = {"n": 116, "rows": format_rows, "script": "check_format_replay.py", "arguments": [], "outer_seconds": 600}
    for name, suite in suites.items():
        suite.update(baseline="baselines/" + name + ".json", baseline_sha256=BASELINES[name])
        if len(suite["rows"]) != suite["n"] or [(r["id"], r["expected"], r["sha256"]) for r in suite["rows"]] != [
                (r["id"], r["expected"], r["sha256"]) for r in baselines[name]["rows"]]:
            raise RuntimeError("literal-baseline-order-or-label-mismatch: " + name)
    svg_root = (HERE / ".vendor-svg").resolve()
    if not svg_root.is_dir():
        raise RuntimeError("existing-svg-runtime-missing")
    svg_files = {str(path.relative_to(svg_root)): sha(path) for path in sorted(svg_root.rglob("*"))
                 if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"}
    owner_command("import json,pathlib,sys,os;p=json.load(sys.stdin);assert os.getuid()==1001;pathlib.Path(p[0]).symlink_to(p[1],target_is_directory=True)",
                  [str(STAGE / ".vendor-svg"), str(svg_root)])
    contract = json.loads((STAGE / "runtime-contract.json").read_text())
    external = {str(Path("/srv/pureline-poc/source") / name): digest for name, digest in contract["classifier_files"].items()}
    external.update({str(Path("/srv/pureline-poc") / name): digest for name, digest in contract["external_files"].items()})
    model_paths = {"person": "/srv/pureline-poc/models/person_detector_official_decoded.onnx",
                   "mobileclip": "/srv/pureline-poc/models/official_mobileclip2_s2_image_encoder.onnx",
                   "nudenet": "/srv/pureline-poc/models/nudenet320n.onnx"}
    expected_models = {model_paths["person"]: "72d105dbb8e6b4b2e8f8b37127c4fa330ada5b40c08e7270de96a3eb96ed290d",
                       model_paths["mobileclip"]: "f1502d3980e31bbb99fdf1f81e23598a6f4267ca4fc451f1a889eb709444996f",
                       model_paths["nudenet"]: "c15d8273adad2d0a92f014cc69ab2d6c311a06777a55545f2c4eb46f51911f0f",
        "/srv/pureline-poc/models/official_mobileclip2_s2_prompt_embeddings.npz": "26307bbcd9b677b8f0a184882a9c9a7215a72d4f0274cc7ec9ed95faa008bf0b",
        "/srv/pureline-poc/models/runtime-manifest-fully-official.json": "afd305910f8952169e515cb18e25d9b550636eff1c8b222a2d6ed9aec355fd3b",
        "/srv/pureline-poc/models/nudenet_labels.json": "210c16b0553d0df0164b18e1da8940bdb819fb732dbe9ebae0730b631675cd72",
        "/srv/pureline-poc/official-candidate/face_yunet_2026may.onnx": "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0"}
    for path, digest in expected_models.items():
        if sha(path) != digest:
            raise RuntimeError("original-model-bytes-changed")
        external[path] = digest
    effective = json.loads((HERE / "evidence/final-remote34-20261129/effective-settings.json").read_text())
    stage_files = {str(path.relative_to(STAGE)): sha(path) for path in sorted(STAGE.rglob("*")) if path.is_file() and not path.is_symlink()}
    identity = hashlib.sha256(canonical(stage_files).encode()).hexdigest()
    plan = {"schema": 1, "prepared_for_review_only": True, "created_utc": datetime.now(timezone.utc).isoformat(),
        "candidate": "one-no-face-body-aspect-preservation-v6", "coverage_sha256": COVERAGE_SHA,
        "stage_root": str(STAGE), "review_plan_path": str(STAGE / "review-plan.json"), "output_root": OUTPUT,
        "base_runtime_identity": BASE_ID, "runtime_identity": runtime_identity, "source_manifest_identity": identity,
        "changed_product_files": changed, "stage_files": stage_files, "external_files": external,
        "svg_dependencies": {"root": str(svg_root), "files": svg_files, "renderer_process_limit": 31,
                             "renderer_model_sessions": 0, "renderer_cpu_seconds_soft_hard": [3, 4],
                             "renderer_address_space_bytes": 536870912, "renderer_wall_seconds": 5},
        "model_paths": model_paths, "yunet_model_path": "/srv/pureline-poc/official-candidate/face_yunet_2026may.onnx",
        "effective_contract": {key: effective[key] for key in ("policy", "processing", "models", "runtime")},
        "suites": suites, "frame_limits": {"person": 1, "mobileclip": 12, "nudenet": 25, "yunet": 1},
        "compute_budget": {"fresh_suite_processes": 6, "ort_sessions": 18, "yunet_loads": 6,
            "warmup_forwards": 18, "reused_static_rows": 386, "format_rows": 116,
            "format_canvas_upper_bound": 156, "all_canvas_upper_bound": 542,
            "max_ort_forwards_including_warmups": 20614, "max_yunet_forwards": 542},
        "resource": {"unit": "pureline-body-v6-replay-20261129-01", "uid": 1002, "cpu_percent": 100,
            "memory_high": 805306368, "memory_max": 1073741824, "tasks_max": 128,
            "oom_score_adj": 700, "runtime_seconds": 2880, "host_memory_floor": 1610612736},
        "acceptance": {"all_suites_reused": True, "new_independent_samples": 0, "per_class_minimum": .9,
            "no_previously_correct_row_regression": True, "no_incomplete_placeholder_counted_correct": True,
            "format_required_correct": 116, "pangea_required_frames": 38, "late_blocked_required_frames": 2,
            "no_labels_membership_policy_model_bank_precision_or_deadline_changes": True,
            "fourth05_label_ambiguity_retained": True, "native_and_remote_denominators_separate": True},
        "execution": "Only an exact copy changing prepared_for_review_only to false may execute after root grant; source stage is immutable.",
        "preparer_sha256": sha(Path(__file__)), "no_model_sessions_or_forwards_during_preparation": True,
        "production_or_testflight_activation": False}
    json_write(STAGE / "review-plan.json", plan)
    receipt = {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(), "runtime_identity": runtime_identity,
               "source_manifest_identity": identity, "review_plan_sha256": sha(STAGE / "review-plan.json"),
               "product_files": len(product), "stage_files": len(stage_files), "changed_product_files": changed,
               "corpus_rows": {name: len(suite["rows"]) for name, suite in suites.items()},
               "svg_dependency_files": len(svg_files), "reader_uid": os.getuid(), "writer_uid": 1001,
               "source_permissions_modified": False, "actual_model_sessions": 0, "actual_model_forwards": 0}
    json_write(STAGE / "preparation-receipt.json", receipt)
    owner_command("""import json,os,pathlib,sys
root=pathlib.Path(json.load(sys.stdin));assert os.getuid()==1001
for path in sorted(root.rglob('*'),reverse=True):
 if not path.is_symlink():path.chmod(0o555 if path.is_dir() else 0o444)
root.chmod(0o555)
""", str(STAGE))
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
