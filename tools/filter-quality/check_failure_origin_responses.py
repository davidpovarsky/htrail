#!/usr/bin/env python3
"""Exact failure response snapshots with real addon/pool hooks and injected failures.

The clock is fixed only inside the two modules under test. No subprocess,
socket, model runtime or production setting is used in this snapshot mode.
"""
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from downstream import pureline_http_addon as http_addon_module
from downstream import process_pool as pool_module
from downstream import pureline_addon_candidate as candidate_module
from downstream.pureline_addon_candidate import PurelineVerifiedFilter
from downstream.process_pool import BoundedProcessPool, InspectionFailure, InspectionTimeout, QueueCapacityExceeded
from downstream.service_budget import ServiceBudget, BODY_COMPLETE_KEY
from downstream.http_input import DEADLINE_KEY
from local_image_filter.proxy.filters import ResponseEligibility
from check_image_destination import flow, SAFE

PHASES = ("acquisition", "dispatch", "service", "pool-queue", "execution")
ORIGINS = (
    ("worker-slot-closed", "lifecycle-closed"),
    ("worker-pool-closed", "lifecycle-closed"),
    ("worker-not-ready", "readiness"),
    ("worker-protocol-mismatch", "protocol-handshake"),
    ("worker-overlapping-request", "protocol-overlap"),
    ("worker-invalid-response", "protocol-response"),
    ("worker-stale-response", "protocol-identity"),
    ("worker-dispatch-not-observed", "dispatch-state"),
    ("worker-drain-ownership", "drain-ownership"),
    ("worker-cancel-control-unavailable", "cancel-control"),
    ("image-service-budget-missing", "service-budget"),
    ("worker-transport-failure", "exchange-error"),
)

def configured(pool):
    addon = PurelineVerifiedFilter()
    addon.pool = pool
    addon.bounds = SimpleNamespace()
    addon.runtime = SimpleNamespace(settings=SimpleNamespace(
        section=lambda name: {"max_body_bytes": 4194304, "fail_action": "replace"}))
    addon.eligibility = ResponseEligibility({
        "allowed_content_types": ["image/png"], "ignore_hosts": []})
    addon.semaphore = asyncio.Semaphore(1)
    return addon

async def response_snapshots(*, diagnostics=False):
    rows, counts = [], Counter()
    cases = [(phase, "timeout", phase) for phase in PHASES]
    cases += [(code, "worker", category) for code, category in ORIGINS]
    cases += [("private-pipeline", "private", "pipeline"),
              ("private-control", "private", "control-protocol"),
              ("unknown-origin", "worker", "unknown"),
              ("queue-capacity", "queue", None)]
    clock = SimpleNamespace(monotonic=lambda: 10000.0)
    with patch.object(candidate_module, "time", clock), patch.object(pool_module, "time", clock), patch.object(
            http_addon_module, "ctx", SimpleNamespace(log=SimpleNamespace(error=lambda message: None))):
        for label, kind, detail in cases:
            if kind == "timeout":
                error = InspectionTimeout(detail)
            elif kind == "queue":
                error = QueueCapacityExceeded()
            elif kind == "private":
                kwargs = {"diagnostic_category": detail} if diagnostics else {}
                error = InspectionFailure("worker-pipeline-failure", **kwargs)
            else:
                error = InspectionFailure(label)
            pool = BoundedProcessPool(["/unreachable-no-worker-command"], workers=1, queued=0)
            addon = configured(pool)
            item = flow(mime="image/png", body=SAFE)
            ServiceBudget(10000.0, 10020.0, 10030.0).store(item.metadata)
            item.metadata[DEADLINE_KEY] = 9999.0 if label == "acquisition" else 10018.0
            item.metadata[BODY_COMPLETE_KEY] = 10000.0
            async def inject(*args, error=error, **kwargs):
                raise error
            pool._inspect_subscriber = inject
            try:
                with patch.object(pool_module.asyncio, "create_subprocess_exec",
                                  new=AsyncMock(side_effect=AssertionError("unexpected worker"))) as spawn:
                    await addon.response(item)
                    spawn.assert_not_awaited()
                current = dict(addon._counts)
                expected_reason = ("inspection-timeout" if kind == "timeout" else
                                   "inspection-queue-full" if kind == "queue" else "worker-failure")
                assert item.response.headers["x-local-image-filter-reason"] == expected_reason
                assert current["image_pipeline_failure"] == current[
                    "image_pipeline_failure_reason_" + expected_reason.replace("-", "_")] == 1
                if diagnostics and kind == "timeout":
                    assert current["image_pipeline_failure_timeout_phase_" + detail.replace("-", "_")] == 1
                if diagnostics and kind in {"worker", "private"}:
                    assert current["image_pipeline_failure_worker_category_" + detail.replace("-", "_")] == 1
                # Cancellation and repeated normal cleanup cannot recount a terminal response.
                addon._cancel_flow(item.id)
                addon._cancel_flow(item.id)
                await addon.done()
                await addon.done()
                assert dict(addon._counts) == current
                assert not addon.active_inspections and not addon.reserved_images
                assert not addon.inspection_releases and not addon.release_requested
                assert not pool._owned_inspections and not pool._exchanges and not pool.admitted
                rows.append({"id": label, "status": item.response.status_code,
                             "body_bytes": len(item.response.raw_content),
                             "body_sha256": hashlib.sha256(item.response.raw_content).hexdigest(),
                             "headers": sorted([list(pair) for pair in item.response.headers.items(multi=True)])})
                counts[kind] += 1
            finally:
                await addon.done()
    return {"schema": 1, "rows": rows, "cases": len(rows), "case_groups": dict(counts),
            "model_calls": 0, "network_requests": 0, "child_processes": 0,
            "terminal_response_counts_once": True, "cleanup_passed": True}

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--baseline")
    args = parser.parse_args()
    out = Path(args.output)
    assert not out.exists(), "preserve earlier receipt"
    receipt = asyncio.run(response_snapshots(diagnostics=bool(args.baseline)))
    if args.baseline:
        raw = Path(args.baseline).read_bytes()
        baseline = json.loads(raw)
        assert receipt["rows"] == baseline["rows"], "policy response bytes or headers changed"
        receipt["baseline_sha256"] = hashlib.sha256(raw).hexdigest()
        receipt["all_response_bytes_and_headers_equal"] = True
    receipt["source_sha256"] = {name: hashlib.sha256((Path(__file__).resolve().parent / name).read_bytes()).hexdigest()
        for name in ["check_failure_origin_responses.py", "downstream/process_pool.py",
                     "downstream/pureline_addon_candidate.py", "downstream/pureline_addon_v2.py",
                     "downstream/pureline_http_addon.py"]}
    out.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: value for key, value in receipt.items() if key != "rows"}))
