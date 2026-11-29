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
                         "downstream/animation_pipeline.py", "downstream/pureline_addon_candidate.py",
                         "downstream/service_budget.py", "downstream/fair_admission.py",
                         "downstream/http_body_bounds.py")

# These are the explicit, newly reviewed service envelopes. Older receipts
# retain their old source and 54-second/combined-18-second interpretation.
IMAGE_SERVICE_LIMITS = {"schema": 1, "dispatch_seconds": 100, "finish_seconds": 120,
                        "acquisition_seconds": 18, "execution_seconds": 18,
                        "aggregate_queue_seconds": 72}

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

OWNERSHIP_PROTOCOL = {
    "schema": 1, "active_fixture_indices": [16, 24],
    "queued_fixture_indices": list(range(8)), "waiting_fixture_indices": [8, 9],
    "shared_fixture_index": 239, "header_capacity": 10, "observed_waiters": 2,
    "race_image_request_limit": 14, "active_stop_image_request_limit": 10,
    "total_image_request_limit": 24, "request_deadline_ms": 30000,
    "matching_cancelled_ack_limit_ms": 2000,
}


def explicit_zero(row, names):
    return all(type(row.get(name)) is int and row[name] == 0 for name in names)


def finite_duration(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def verified_service_limits(value):
    return (isinstance(value, dict) and set(value) == set(IMAGE_SERVICE_LIMITS)
            and type(value.get("schema")) is int and value["schema"] == 1
            and all(finite_duration(value[name]) and value[name] == expected
                    for name, expected in IMAGE_SERVICE_LIMITS.items() if name != "schema"))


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
    return (snapshot.get("runtime_manifest") == expected_manifest
            and verified_service_limits(snapshot.get("image_service_limits"))
            and not pool.get("closed", True)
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
    if not explicit_zero(new, ("admitted", "drain_leases", "exchanges", "inspection_tasks", "inflight", "owned_inspections")):
        problems.append("retained-inspection-ownership")
    if not explicit_zero(after.get("admission", {}), ("active", "pending", "reserved_images",
            "request_waiters", "active_inspections", "inspection_releases", "release_requested")):
        problems.append("retained-header-inspection-release")
    if any(type(metrics.get(name)) is not int or metrics[name] != 0
           for name in ("active", "retained_request_bytes")):
        problems.append("retained-inspection-charge")
    if observer.get("observation_errors", 0):
        problems.append("observer-error")
    return {"passed": not problems, "problems": problems, "matching_cancelled_acks": acknowledgements}


def assess_ownership(detail: dict) -> dict:
    """Prove the full-capacity last-subscriber race, not merely eventual idle."""
    before, after = detail.get("before", {}), detail.get("after", {})
    observed = detail.get("observer", {})
    ack = assess_cancel(before, after, observed)
    problems = list(ack["problems"])
    if (detail.get("mode") != "lease-race" or type(detail.get("requests_scheduled")) is not int or
            detail["requests_scheduled"] != 14 or
            detail.get("protocol") != OWNERSHIP_PROTOCOL):
        problems.append("frozen-ownership-workload-required")
    full = detail.get("full_before_cancel", {})
    pool, admission = full.get("pool", {}), full.get("admission", {})
    exact = [(pool, "admitted", 10), (pool, "owned_inspections", 10), (pool, "exchanges", 2),
             (pool.get("metrics", {}), "active", 2), (admission, "active", 10),
             (admission, "pending", 2), (admission, "inspection_releases", 10),
             (admission, "reserved_images", 10), (admission, "request_waiters", 2)]
    if (any(type(row.get(name)) is not int or row[name] != expected for row, name, expected in exact) or
            not finite_duration(full.get("monotonic")) or
            full.get("monotonic", -1) <= before.get("monotonic", float("inf"))):
        problems.append("full-ten-plus-two-waiters-not-observed")
    keys = lambda s: {(w.get("slot"), w.get("pid"), w.get("generation")) for w in s.get("pool", {}).get("workers", [])}
    if keys(full) != keys(before):
        problems.append("worker-changed-before-full-capacity")
    if (not protocol_ready(full, expected_manifest=before.get("runtime_manifest", "")) or
            full.get("observation_errors") != 0 or
            pool.get("metrics", {}).get("completed") != 0):
        problems.append("fresh-full-capacity-runtime-not-proven")
    start = full.get("monotonic", float("inf"))
    requests = [e for e in observed.get("cancel_requests", []) if e.get("monotonic", -1) >= start]
    terminals = [e for e in observed.get("cancelled_acks", []) if e.get("monotonic", -1) >= start]
    if (len(requests) != 2 or len(terminals) != 2 or len(ack["matching_cancelled_acks"]) != 2 or
            {e.get("slot") for e in terminals} != {0, 1}):
        problems.append("two-active-owned-terminal-acks-required")
    fields = ("header_active", "header_pending", "pool_admitted", "owned_inspections",
              "drain_leases", "inspection_releases", "release_requested")
    for event in requests + terminals:
        counts = event.get("ownership", {})
        if (not all(type(counts.get(name)) is int and counts[name] >= 0 for name in fields) or
                not (1 <= counts.get("pool_admitted", -1) <= counts.get("header_active", -1) <= 10) or
                counts.get("owned_inspections", -1) < counts.get("pool_admitted", 0) or
                not (1 <= counts.get("drain_leases", -1) <= 2) or
                counts.get("inspection_releases", -1) < counts.get("drain_leases", 0) or
                counts.get("release_requested", 0) < 1):
            problems.append("header-permit-not-owned-through-terminal")
            break
    old_metrics = before.get("pool", {}).get("metrics", {})
    metrics = after.get("pool", {}).get("metrics", {})
    if old_metrics.get("completed") != 0 or metrics.get("completed") != 10:
        problems.append("ten-distinct-inspections-not-proven")
    for name in ("capacity_rejections", "failed", "timed_out", "subscriber_timeouts", "recovery_attempts"):
        if (type(old_metrics.get(name)) is not int or type(metrics.get(name)) is not int or
                metrics[name] != old_metrics[name]):
            problems.append("unexpected-race-" + name)
    rows = detail.get("remaining_rows", [])
    if (len(rows) != 10 or {r.get("fixture") for r in rows} != set(range(10)) or
            any(r.get("correct") is not True or r.get("requested_cancel") is not False or
                r.get("unverified_bytes") != 0 or r.get("unsafe_original") is not False for r in rows)):
        problems.append("ten-surviving-requests-not-correct")
    cancelled = detail.get("cancelled_requests", [])
    if (len(cancelled) != 2 or {r.get("fixture") for r in cancelled} != {16, 24} or
            any(r.get("requested_cancel") is not True or r.get("unverified_bytes") != 0 or
                r.get("unsafe_original") is not False or r.get("error") == "deadline" for r in cancelled)):
        problems.append("two-intentional-cancellations-not-proven")
    shared_before, shared_after = detail.get("shared_before", {}), detail.get("shared_after", {})
    shared_old = shared_before.get("pool", {}).get("metrics", {})
    shared_new = shared_after.get("pool", {}).get("metrics", {})
    shared = detail.get("shared_rows", [])
    if (len(shared) != 2 or any(r.get("fixture") != 239 for r in shared) or
            shared[0].get("requested_cancel") is not True or shared[1].get("requested_cancel") is not False or
            shared[1].get("correct") is not True or
            any(r.get("unsafe_original") is not False or r.get("unverified_bytes") != 0 for r in shared) or
            type(shared_new.get("completed")) is not int or type(shared_old.get("completed")) is not int or
            shared_new["completed"] - shared_old["completed"] != 1 or keys(shared_before) != keys(shared_after) or
            type(shared_new.get("coalesced")) is not int or type(shared_old.get("coalesced")) is not int or
            shared_new["coalesced"] - shared_old["coalesced"] != 1 or
            any(type(shared_new.get(n)) is not int or shared_new.get(n) != shared_old.get(n)
                for n in ("cancel_requests", "cancel_hard_fallbacks", "capacity_rejections", "recovery_attempts")) or
            not explicit_zero(shared_after.get("pool", {}),
                ("admitted", "owned_inspections", "inflight", "exchanges", "inspection_tasks", "drain_leases")) or
            not explicit_zero(shared_after.get("admission", {}), ("active", "pending", "reserved_images",
                "request_waiters", "active_inspections", "inspection_releases", "release_requested"))):
        problems.append("duplicate-survivor-ownership-not-proven")
    return {"passed": not problems, "problems": problems, "cancel_ack_assessment": ack,
            "interpretation": "Two real terminal ACKs retain header permits; ten survivors and one shared result must match the qualified V5 byte oracle."}


def assess_shutdown(snapshot: dict, lifecycle: dict, unit: dict, exit_proof: dict | None = None) -> dict:
    problems = []
    pool = snapshot.get("pool") or {}
    if not verified_service_limits(snapshot.get("image_service_limits")):
        problems.append("effective-image-service-limits-not-proven")
    if snapshot.get("stage") != "addon-done" or not pool.get("closed"):
        problems.append("async-addon-shutdown-not-observed")
    workers = pool.get("workers", [])
    if len(workers) != 2 or {row.get("slot") for row in workers} != {0, 1}:
        problems.append("worker-slots-not-observed")
    for key in ("admitted", "drain_leases", "exchanges", "inspection_tasks", "warming_tasks", "recoveries", "inflight", "cache_bytes", "owned_inspections"):
        if not explicit_zero(pool, (key,)):
            problems.append("retained-pool-" + key)
    if any(row.get("pid") is not None for row in workers):
        problems.append("worker-not-reaped")
    if any(type(pool.get("metrics", {}).get(name)) is not int or pool["metrics"][name] != 0
           for name in ("active", "retained_request_bytes")):
        problems.append("retained-pool-charge")
    admission = snapshot.get("admission", {})
    if not admission.get("closed") or not explicit_zero(admission,
            ("active", "pending", "reserved_images", "request_waiters", "active_inspections", "inspection_releases", "release_requested")):
        problems.append("retained-addon-admission")
    if snapshot.get("observation_errors", 0):
        problems.append("observer-error")
    if (lifecycle.get("phase") != "stopped" or lifecycle.get("success") is not True or
            lifecycle.get("loop_running") is not True or lifecycle.get("pending_tasks") != 0 or
            lifecycle.get("connections_end") != 0 or lifecycle.get("close_errors") != 0 or
            lifecycle.get("wait_errors") != 0 or lifecycle.get("native_waits_requested", 0) < 1 or
            lifecycle.get("native_waits_requested") != lifecycle.get("native_waits_completed")):
        problems.append("native-wireguard-close-not-proven")
    counts = ("native_servers", "native_streams", "native_server_joins_requested", "native_server_joins_completed",
              "native_stream_api_waits_requested", "native_stream_api_waits_completed", "close_exception_count",
              "known_server_closed_streams", "state_observation_errors")
    if (not all(type(lifecycle.get(key)) is int and lifecycle[key] >= 0 for key in counts) or
            lifecycle.get("native_server_joins_requested", 0) < 1 or
            lifecycle.get("native_server_joins_requested") != lifecycle.get("native_servers") or
            lifecycle.get("native_server_joins_completed") != lifecycle.get("native_server_joins_requested") or
            lifecycle.get("native_stream_api_waits_requested") != lifecycle.get("native_streams") or
            lifecycle.get("native_stream_api_waits_completed") != lifecycle.get("native_stream_api_waits_requested") or
            lifecycle.get("native_stream_api_wait_is_noop") is not True or
            lifecycle.get("state_observation_errors") != 0 or
            lifecycle.get("close_exception_count") != lifecycle.get("known_server_closed_streams") or
            lifecycle.get("native_waits_completed") !=
                lifecycle.get("native_server_joins_completed", -1000) + lifecycle.get("native_stream_api_waits_completed", -1000)):
        problems.append("real-native-server-join-not-proven")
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
