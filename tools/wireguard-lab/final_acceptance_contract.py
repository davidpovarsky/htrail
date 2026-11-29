"""No-inference release identity and observation gates for final lab acceptance."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re

COPY_ROOTS = ("downstream", "runtime-contract.json", "runtime_contract.py",
              "approved-ui-rasters.json", "requirements-svg.lock")
NETWORK_FILES = ("network_policy.py", "pureline_quic_fallback.py", "transport_diagnostics_v3.py",
                 "pureline_health.py", "wireguard_lifecycle.py")
REQUIRED_PROTOCOL_FILES = ("downstream/cancellation.py", "downstream/worker_service.py",
                         "downstream/worker_protocol.py", "downstream/process_pool.py",
                         "downstream/pipeline_worker.py", "downstream/runtime_factory.py",
                         "downstream/animation_pipeline.py", "downstream/pureline_addon_candidate.py")

# Declared by the integration owner before the final measurements. These are
# acceptance targets, not retrospective descriptions of earlier partial runs.
PERFORMANCE_GATES = {
    "cold_complete_ms": {"10": 5500, "25": 12000, "50": 25000, "100": 50000, "200": 100000},
    "fully_primed_repeat_ms": 3000,
    "critical_p95_ms": 250,
    "critical_max_ms": 1000,
    "critical_p95_scope": "all 60 HTML/CSS/JavaScript requests across the five four-burst matrix phases",
    "gallery_placeholders_allowed": 0,
    "gallery_transport_errors_allowed": 0,
}


def finite_duration(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def assess_matrix(detail: dict, count: int) -> dict:
    """Separate safe replacement from complete, fast gallery acceptance."""
    fatal, completion, latency, critical = [], [], [], []
    bursts = detail.get("bursts", [])
    expected = ["distinct-cold", "distinct-first-repeat", "distinct-second-repeat", "duplicate"]
    if [b.get("kind") for b in bursts] != expected or detail.get("runner_error"):
        fatal.append("four-predeclared-bursts-required")
    for burst in bursts:
        kind = str(burst.get("kind"))
        rows = burst.get("rows", [])
        if (burst.get("count") != count or len(rows) != count or
                any(row.get("original_before_verdict") or row.get("error") or
                    row.get("status") != 200 or
                    not (row.get("output_matches_baseline") is True or row.get("placeholder") is True)
                    for row in rows)):
            fatal.append(kind + ":delivery-or-safety")
        if any(row.get("output_matches_baseline") is not True for row in rows):
            completion.append(kind + ":gallery-incomplete")
        controls = burst.get("controls", [])
        if len(controls) != 3 or any(row.get("status") != 200 or row.get("error") or
                                    not finite_duration(row.get("elapsed_ms")) for row in controls):
            fatal.append(kind + ":critical-resource-delivery")
        else:
            critical.extend(row["elapsed_ms"] for row in controls)
            if max(row["elapsed_ms"] for row in controls) > PERFORMANCE_GATES["critical_max_ms"]:
                latency.append(kind + ":critical-resource-maximum")
        if not finite_duration(burst.get("elapsed_ms")):
            fatal.append(kind + ":missing-duration")
        elif kind == "distinct-cold" and burst["elapsed_ms"] > PERFORMANCE_GATES["cold_complete_ms"][str(count)]:
            latency.append(kind + ":cold-target")
        elif kind == "distinct-second-repeat" and burst["elapsed_ms"] > PERFORMANCE_GATES["fully_primed_repeat_ms"]:
            latency.append(kind + ":primed-repeat-target")
        if kind == "distinct-second-repeat":
            if (burst.get("fully_primed_parent_cache_repeat") is not True or
                    any(row.get("cache") != "parent-hit" for row in rows) or
                    burst.get("actual_inspections_delta") != 0):
                completion.append("fully-primed-parent-cache-repeat-not-proven")
        if kind == "duplicate" and (burst.get("actual_inspections_delta") != 1 or
                                      burst.get("observer_workers_unchanged") is not True):
            fatal.append("one-actual-inspection-per-unique-content-not-proven")
    problems = fatal + completion + latency
    return {"passed": not problems, "fatal_problems": fatal, "completion_problems": completion,
            "latency_problems": latency, "problems": problems, "critical_samples_ms": critical,
            "continuation_safe": not fatal,
            "interpretation": "Safe placeholders remain failures of gallery completion. Only an explicitly primed all-parent-hit repeat is a warm-cache speed result."}


def assess_matrix_critical_samples(assessments: list[dict]) -> dict:
    values = [value for row in assessments for value in row.get("critical_samples_ms", [])]
    p95 = sorted(values)[math.ceil(.95 * len(values)) - 1] if values else None
    maximum = max(values) if values else None
    passed = (len(assessments) == 5 and len(values) == 60 and p95 is not None and
              p95 <= PERFORMANCE_GATES["critical_p95_ms"] and maximum <= PERFORMANCE_GATES["critical_max_ms"])
    return {"passed": passed, "count": len(values), "p95_ms": p95, "maximum_ms": maximum,
            "scope": PERFORMANCE_GATES["critical_p95_scope"]}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(files: dict) -> str:
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def staged_recipe(source_root: Path) -> dict:
    """Mirror the reviewed lab_phase copy policy without writing or starting it."""
    source = source_root / "tools/filter-quality"
    files = {}
    for relative in COPY_ROOTS:
        path = source / relative
        if not path.exists():
            raise ValueError("missing-runtime-source")
        selected = path.rglob("*") if path.is_dir() else [path]
        for entry in selected:
            name = entry.relative_to(source)
            if "__pycache__" in name.parts or entry.suffix == ".pyc":
                continue
            if entry.is_symlink():
                raise ValueError("unexpected-runtime-source-symlink")
            if entry.is_file():
                files[name.as_posix()] = sha(entry)
    for name in NETWORK_FILES:
        path = source_root / "deploy/pureline-wireguard-20261128" / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing-network-runtime-source")
        files[name] = sha(path)
    if not set(REQUIRED_PROTOCOL_FILES).issubset(files):
        raise ValueError("missing-cancellation-runtime-source")
    return {"schema": 1, "files": files, "identity": identity(files)}


def verify_staged_runtime(runtime: Path, expected: dict) -> dict:
    """Detect changed, missing or additional source files before model traffic."""
    manifest = json.loads((runtime / "runtime-manifest.json").read_text())
    for entry in runtime.rglob("*"):
        if entry.is_symlink() and (entry != runtime / ".vendor-svg" or entry.resolve() !=
                Path("/srv/pureline-poc/releases/20261127-wireguard-header-bounded-v6/.vendor-svg")):
            raise ValueError("unexpected-staged-runtime-symlink")
    files = {entry.relative_to(runtime).as_posix(): sha(entry)
             for entry in runtime.rglob("*") if entry.is_file() and not entry.is_symlink()
             and entry != runtime / "runtime-manifest.json"}
    if (manifest.get("schema") != 1 or files != expected.get("files") or
            manifest.get("files") != files or manifest.get("identity") != expected.get("identity") or
            identity(files) != expected.get("identity")):
        raise ValueError("staged-runtime-identity-mismatch")
    return {"runtime_manifest": manifest["identity"], "files_verified": len(files),
            "manifest_file_sha256": sha(runtime / "runtime-manifest.json")}


def protocol_ready(snapshot: dict, *, expected_manifest: str, workers: int = 2) -> bool:
    pool = snapshot.get("pool") or {}
    rows = pool.get("workers", [])
    return (snapshot.get("runtime_manifest") == expected_manifest and not pool.get("closed", True)
            and len(rows) == workers and {r.get("slot") for r in rows} == set(range(workers))
            and all(type(r.get("pid")) is int and r["pid"] > 0 and r.get("returncode") is None
                    and not r.get("poisoned", True) and r.get("ready") is True
                    and type(r.get("protocol")) is int and r["protocol"] == 2
                    and r.get("cancel_ack") is True
                    and re.fullmatch(r"[a-f0-9]{32}", r.get("generation", "")) for r in rows))


def assess_cancel(before: dict, after: dict, observer: dict) -> dict:
    """Require an accepted cancelled terminal, not only a client stream reset."""
    problems = []
    old = before.get("pool") or {}
    new = after.get("pool") or {}
    expected_manifest = before.get("runtime_manifest", "")
    if (not re.fullmatch(r"[a-f0-9]{64}", expected_manifest) or
            not protocol_ready(before, expected_manifest=expected_manifest) or
            not protocol_ready(after, expected_manifest=expected_manifest)):
        problems.append("protocol2-ready-contract")
    old_workers = {(r.get("slot"), r.get("pid"), r.get("generation")) for r in old.get("workers", [])}
    new_workers = {(r.get("slot"), r.get("pid"), r.get("generation")) for r in new.get("workers", [])}
    if not old_workers or old_workers != new_workers:
        problems.append("worker-restarted-during-ack-control")
    start = before.get("monotonic", float("inf"))
    requests = {(e.get("generation"), e.get("id")): e for e in observer.get("cancel_requests", [])
                if e.get("monotonic", -1) >= start}
    acknowledgements = []
    seen = set()
    for ack in observer.get("cancelled_acks", []):
        if ack.get("monotonic", -1) < start:
            continue
        key = (ack.get("generation"), ack.get("id"))
        request = requests.get(key)
        if (request is None or ack.get("pid") != request.get("pid") or
                not re.fullmatch(r"[a-f0-9]{32}", key[0] or "") or
                type(key[1]) is not int or key[1] <= 0 or key in seen):
            problems.append("unmatched-cancelled-ack")
            continue
        seen.add(key)
        elapsed = ack["monotonic"] - request["monotonic"]
        if not math.isfinite(elapsed) or not 0 <= elapsed < 2.0:
            problems.append("cancelled-ack-outside-bound")
        acknowledgements.append({"slot": ack.get("slot"), "generation": key[0],
                                 "id": key[1], "elapsed_ms": round(elapsed * 1000, 3)})
    if not acknowledgements:
        problems.append("no-actual-cancelled-terminal")
    metrics = new.get("metrics", {})
    old_metrics = old.get("metrics", {})
    if metrics.get("cancel_hard_fallbacks", 0) != old_metrics.get("cancel_hard_fallbacks", 0):
        problems.append("hard-fallback-in-ack-control")
    if metrics.get("cancel_terminal_acks", 0) - old_metrics.get("cancel_terminal_acks", 0) < len(acknowledgements):
        problems.append("terminal-not-accepted-by-pool")
    if any(new.get(key, -1) != 0 for key in ("admitted", "drain_leases", "exchanges", "inspection_tasks", "inflight")):
        problems.append("retained-inspection-ownership")
    if any(type(metrics.get(name)) is not int or metrics[name] != 0
           for name in ("active", "retained_request_bytes")):
        problems.append("retained-inspection-charge")
    if observer.get("observation_errors", 0):
        problems.append("observer-error")
    return {"passed": not problems, "problems": problems, "matching_cancelled_acks": acknowledgements}


def assess_shutdown(snapshot: dict, lifecycle: dict, unit: dict, exit_proof: dict | None = None) -> dict:
    problems = []
    pool = snapshot.get("pool") or {}
    if snapshot.get("stage") != "addon-done" or not pool.get("closed"):
        problems.append("async-addon-shutdown-not-observed")
    workers = pool.get("workers", [])
    if len(workers) != 2 or {row.get("slot") for row in workers} != {0, 1}:
        problems.append("worker-slots-not-observed")
    for key in ("admitted", "drain_leases", "exchanges", "inspection_tasks", "warming_tasks", "recoveries", "inflight", "cache_bytes"):
        if pool.get(key, -1) != 0:
            problems.append("retained-pool-" + key)
    if any(row.get("pid") is not None for row in workers):
        problems.append("worker-not-reaped")
    if any(type(pool.get("metrics", {}).get(name)) is not int or pool["metrics"][name] != 0
           for name in ("active", "retained_request_bytes")):
        problems.append("retained-pool-charge")
    admission = snapshot.get("admission", {})
    if not admission.get("closed") or any(admission.get(name, -1) != 0 for name in
            ("active", "pending", "reserved_images", "request_waiters", "active_inspections")):
        problems.append("retained-addon-admission")
    if snapshot.get("observation_errors", 0):
        problems.append("observer-error")
    if (lifecycle.get("phase") != "stopped" or lifecycle.get("success") is not True or
            lifecycle.get("loop_running") is not True or lifecycle.get("pending_tasks") != 0 or
            lifecycle.get("connections_end") != 0 or lifecycle.get("close_errors") != 0 or
            lifecycle.get("wait_errors") != 0 or lifecycle.get("native_waits_requested", 0) < 1 or
            lifecycle.get("native_waits_requested") != lifecycle.get("native_waits_completed")):
        problems.append("native-wireguard-close-not-proven")
    proof = exit_proof or {}
    if (unit.get("ActiveState") != "inactive" or str(unit.get("MainPID")) != "0" or
            type(snapshot.get('pid')) is not int or snapshot['pid'] <= 0 or
            type(proof.get('observed_parent_pid')) is not int or proof['observed_parent_pid'] <= 0 or
            proof.get('schema') != 1 or proof.get('runtime_manifest') != snapshot.get('runtime_manifest') or
            proof.get('observed_parent_pid') != snapshot.get('pid') or
            proof.get('service_result') != 'success' or proof.get('exit_code') != 'exited' or
            proof.get('exit_status') != '0'):
        problems.append("normal-unit-exit-not-proven")
    return {"passed": not problems, "problems": problems}
