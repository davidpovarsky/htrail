#!/usr/bin/env python3
"""Origin and privacy controls: actual private worker protocol, no real models/network."""
import asyncio
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from downstream import process_pool as pool_module
from downstream import pureline_http_addon as http_module
from downstream.process_pool import (
    BoundedProcessPool, InspectionFailure, InspectionRejected,
    _CancellationAcknowledged, _Worker, WORKER_FAILURE_CATEGORIES,
)
from downstream.pureline_addon_v2 import PurelineRemoteFilter, IMAGE_INSPECTION_TIMEOUT_PHASES
from downstream.service_budget import ServicePolicy
from downstream.worker_protocol import encode_message, read_message, PROTOCOL_VERSION
from downstream.worker_service import serve_worker
from downstream.cancellation import WorkerControlFault
from check_failure_origin_responses import ORIGINS, configured
from check_image_destination import flow, SAFE
from check_cancellation import fixture, trace, running

CASES = Counter()
CHILD_PIDS = set()
CANARY = "https://private.invalid/not-real-sensitive-content"
GENERATION = "a" * 32


def private_service_failure(error):
    class Pipeline:
        def filter_bytes(self, *args):
            raise error
    runtime = SimpleNamespace(pipeline=Pipeline(), selected_providers={"fixture": ["none"]})
    request = {"type": "inspect", "generation": GENERATION, "id": 1,
               "body": base64.b64encode(SAFE).decode(), "mime": "image/png"}
    source, sink = io.BytesIO(encode_message(request)), io.BytesIO()
    read_fd, write_fd = os.pipe()
    before = set(threading.enumerate())
    try:
        with patch.dict(os.environ, {"PURELINE_WORKER_GENERATION": GENERATION,
                                     "PURELINE_CANCEL_FD": str(read_fd)}):
            serve_worker(runtime, source, sink)
    finally:
        os.close(write_fd)
        for thread in set(threading.enumerate()) - before:
            if thread.name == "pureline-worker-cancel-control":
                thread.join(timeout=1)
                assert not thread.is_alive(), "owned control reader survived"
        try:
            os.close(read_fd)
        except OSError:
            pass  # The production control reader owns and closes this descriptor.
    raw = sink.getvalue()
    assert CANARY.encode() not in raw
    sink.seek(0)
    ready, terminal, extra = read_message(sink), read_message(sink), read_message(sink)
    assert ready["ready"] is True and extra is None
    return terminal


async def exchange_result(result, *, overlap=False):
    worker = _Worker([], 0)
    worker.start = AsyncMock()
    worker.process = SimpleNamespace(
        stdin=SimpleNamespace(write=lambda value: None, drain=AsyncMock()), stdout=object())
    worker.supports_cancel = True
    worker.generation = GENERATION
    if overlap:
        worker.active_identity = {"generation": GENERATION, "id": 99}
    try:
        with patch.object(pool_module, "read_async_message", new=AsyncMock(return_value=result)):
            return await worker.exchange({"body": "eA==", "mime": "image/png"})
    finally:
        if not overlap:
            assert worker.active_identity is None


class OriginControls(unittest.IsolatedAsyncioTestCase):
    def test_fixed_constructor_origins_and_unchanged_args(self):
        for code, category in ORIGINS:
            error = InspectionFailure(code)
            self.assertEqual(error.args, (code,))
            self.assertEqual(error.reason, "worker-failure")
            self.assertEqual(error.diagnostic_category, category)
            CASES["fixed_internal_origins"] += 1
        for category in WORKER_FAILURE_CATEGORIES:
            error = InspectionFailure("worker-pipeline-failure", diagnostic_category=category)
            self.assertEqual(error.args, ("worker-pipeline-failure",))
            self.assertEqual(error.diagnostic_category, category)
            CASES["fixed_explicit_categories"] += 1
        class StringSubclass(str):
            pass
        bad = [CANARY, "", None, [], {}, 7, True, StringSubclass("pipeline")]
        for value in bad:
            error = InspectionFailure(value)
            self.assertEqual(error.args, (value,))
            self.assertEqual(error.diagnostic_category, "unknown")
            error = InspectionFailure("unaltered", diagnostic_category=value)
            self.assertEqual(error.args, ("unaltered",))
            self.assertEqual(error.diagnostic_category, "unknown")
            CASES["invalid_origin_and_category_types"] += 1
        error = InspectionFailure("worker-not-ready", "extra")
        self.assertEqual(error.args, ("worker-not-ready", "extra"))
        self.assertEqual(error.diagnostic_category, "unknown")
        CASES["multiple_args_preserved"] += 1

    async def test_detail_counters_are_fixed_private_and_atomic(self):
        from tempfile import TemporaryDirectory
        addon = PurelineRemoteFilter()
        try:
            with TemporaryDirectory(prefix="pureline-fixed-failure-detail-") as directory:
                addon._health_file = Path(directory) / "summary.json"
                for phase in IMAGE_INSPECTION_TIMEOUT_PHASES:
                    addon._last_write = 0
                    addon._count_image_pipeline_failure("inspection-timeout",
                        metadata={"pureline_terminal_phase": phase})
                    CASES["known_timeout_counter"] += 1
                for category in WORKER_FAILURE_CATEGORIES:
                    addon._last_write = 0
                    addon._count_image_pipeline_failure("worker-failure",
                        metadata={"pureline_worker_failure_category": category})
                    CASES["known_worker_counter"] += 1
                class StringSubclass(str):
                    pass
                bad = [CANARY, "pipeline " + CANARY, [], {}, True, 3, None, "",
                       StringSubclass("execution")]
                for value in bad:
                    addon._last_write = 0
                    addon._count_image_pipeline_failure("inspection-timeout",
                        metadata={"pureline_terminal_phase": value})
                    addon._last_write = 0
                    addon._count_image_pipeline_failure("worker-failure",
                        metadata={"pureline_worker_failure_category": value})
                    CASES["invalid_detail_privacy_pair"] += 1
                current = dict(addon._counts)
                self.assertEqual(json.loads(addon._health_file.read_text()), current)
                self.assertEqual(current["image_pipeline_failure_timeout_phase_unknown"], len(bad))
                self.assertEqual(current["image_pipeline_failure_worker_category_unknown"], len(bad))
                self.assertEqual(sum(v for k, v in current.items()
                    if k.startswith("image_pipeline_failure_timeout_phase_")),
                    current["image_pipeline_failure_reason_inspection_timeout"])
                self.assertEqual(sum(v for k, v in current.items()
                    if k.startswith("image_pipeline_failure_worker_category_")),
                    current["image_pipeline_failure_reason_worker_failure"])
                self.assertEqual(current["image_pipeline_failure"],
                    current["image_pipeline_failure_reason_inspection_timeout"] +
                    current["image_pipeline_failure_reason_worker_failure"])
                self.assertNotIn(CANARY, json.dumps(current))
                self.assertNotIn("private.invalid", json.dumps(current))
                CASES["atomic_reason_detail_aggregate_flush"] += 1
        finally:
            await addon.done()

    async def test_readiness_and_overlap_origins(self):
        messages = [
            ({"ready": False}, "worker-not-ready", "readiness"),
            ({"ready": True, "protocol": PROTOCOL_VERSION + 1, "generation": GENERATION,
              "cancel_ack": True}, "worker-protocol-mismatch", "protocol-handshake"),
            ({"ready": True, "protocol": True, "generation": GENERATION,
              "cancel_ack": True}, "worker-protocol-mismatch", "protocol-handshake"),
        ]
        for message, code, category in messages:
            worker = _Worker([], 0)
            fake = SimpleNamespace(returncode=None, stdout=object())
            try:
                with patch.object(pool_module.asyncio, "create_subprocess_exec",
                                  new=AsyncMock(return_value=fake)), patch.object(
                                      pool_module, "read_async_message", new=AsyncMock(return_value=message)):
                    with self.assertRaises(InspectionFailure) as observed:
                        await worker.start()
                self.assertEqual(observed.exception.args, (code,))
                self.assertEqual(observed.exception.diagnostic_category, category)
                CASES["actual_readiness_branches"] += 1
            finally:
                worker._close_control()
        worker = _Worker([], 0)
        worker.closed = True
        with self.assertRaises(InspectionFailure) as observed:
            await worker.start()
        self.assertEqual(observed.exception.diagnostic_category, "lifecycle-closed")
        CASES["actual_closed_slot"] += 1
        with self.assertRaises(InspectionFailure) as observed:
            await exchange_result({}, overlap=True)
        self.assertEqual(observed.exception.args, ("worker-overlapping-request",))
        self.assertEqual(observed.exception.diagnostic_category, "protocol-overlap")
        CASES["actual_overlap"] += 1

    async def test_actual_private_service_and_parent_response_classification(self):
        for error, code, category in [
            (RuntimeError(CANARY), "pipeline-failure", "pipeline"),
            (WorkerControlFault(CANARY), "control-protocol", "control-protocol"),
        ]:
            result = private_service_failure(error)
            self.assertEqual(result["error"], code)
            with self.assertRaises(InspectionFailure) as observed:
                await exchange_result(result)
            self.assertEqual(observed.exception.args, ("worker-pipeline-failure",))
            self.assertEqual(observed.exception.diagnostic_category, category)
            CASES["actual_private_service_failure_roundtrip"] += 1

        identity = {"generation": GENERATION, "id": 1}
        entries = [
            ([], "worker-invalid-response", "protocol-response"),
            ({**identity, "id": True, "type": "result", "ok": True, "outcome": {}},
             "worker-stale-response", "protocol-identity"),
            ({**identity, "type": "unexpected", "ok": False},
             "worker-pipeline-failure", "protocol-response"),
            ({**identity, "type": "result", "ok": False, "outcome": {}},
             "worker-pipeline-failure", "protocol-response"),
            ({**identity, "type": "result", "ok": True, "outcome": []},
             "worker-pipeline-failure", "protocol-response"),
        ]
        for value in [CANARY, [], {}, None, 5, True]:
            entries.append(({**identity, "type": "failure", "ok": False, "error": value},
                            "worker-pipeline-failure", "unknown"))
        for value, code, category in entries:
            with self.assertRaises(InspectionFailure) as observed:
                await exchange_result(value)
            self.assertEqual(observed.exception.args, (code,))
            self.assertEqual(observed.exception.diagnostic_category, category)
            CASES["actual_parent_response_branch"] += 1
        self.assertEqual(await exchange_result({**identity, "type": "result", "ok": True,
                                               "outcome": {"fixed": 1}}), {"fixed": 1})
        for kind, category, expected in [
            ("rejected", "input-size", InspectionRejected),
            ("cancelled", None, _CancellationAcknowledged),
        ]:
            with self.assertRaises(expected):
                await exchange_result({**identity, "type": kind, "ok": False, "category": category})
        CASES["unchanged_success_rejection_cancel"] += 3

    async def test_uncategorized_exchange_stays_broad(self):
        pool = BoundedProcessPool(["/unreachable-no-worker-command"], workers=1, queued=0)
        pool.workers[0].exchange = AsyncMock(side_effect=ValueError(CANARY))
        try:
            with patch.object(pool, "_schedule_recovery"):
                with self.assertRaises(InspectionFailure) as observed:
                    await pool._inspect_once(b"x", "image/png")
            self.assertEqual(observed.exception.args, ("worker-transport-failure",))
            self.assertEqual(observed.exception.diagnostic_category, "exchange-error")
            self.assertEqual(pool.admitted, 0)
            CASES["actual_broad_exchange_catch"] += 1
        finally:
            await pool.close()

    async def test_actual_child_failure_recovery_does_not_recount(self):
        async with fixture(workers=1, queued=0, timeout=2) as (directory, pool):
            addon = configured(pool)
            addon.service_policy = ServicePolicy(2, 4)
            async def dispatch(label, body):
                item = flow(mime="image/png", body=body)
                item.id = label
                response, item.response = item.response, None
                await addon.requestheaders(item)
                item.response = response
                addon.responseheaders(item)
                await addon.response(item)
                return item
            try:
                with patch.object(http_module, "ctx", SimpleNamespace(log=SimpleNamespace(error=lambda message: None))):
                    failed = await dispatch("fatal-origin", b"fatal")
                    self.assertEqual(failed.response.headers["x-local-image-filter-reason"], "worker-failure")
                    self.assertEqual(addon._counts["image_pipeline_failure_worker_category_pipeline"], 1)
                    success = await dispatch("healthy-after-recovery", b"next")
                self.assertEqual(success.response.headers["x-local-image-filter"], "allow")
                self.assertEqual(addon._counts["image_pipeline_failure"], 1)
                self.assertEqual(addon._counts["image_pipeline_failure_reason_worker_failure"], 1)
                self.assertEqual(addon._counts["image_pipeline_failure_worker_category_pipeline"], 1)
                addon._cancel_flow("fatal-origin")
                addon._cancel_flow("fatal-origin")
                before = dict(addon._counts)
                await addon.done()
                await addon.done()
                self.assertEqual(dict(addon._counts), before)
                self.assertFalse(addon.active_inspections or addon.reserved_images or addon.inspection_releases)
                CASES["actual_child_failure_recovery_cleanup"] += 1
            finally:
                await addon.done()
                CHILD_PIDS.update(row["pid"] for row in trace(directory) if row["kind"] == "spawn")
        self.assertTrue(CHILD_PIDS)
        self.assertTrue(all(not running(pid) for pid in CHILD_PIDS))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output)
    assert not output.exists(), "preserve earlier receipt"
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(OriginControls))
    root = Path(__file__).resolve().parent
    report = {"schema": 1, "utc": datetime.now(timezone.utc).isoformat(),
              "passed": result.wasSuccessful(), "test_methods": result.testsRun,
              "case_groups": dict(CASES), "cases_completed": sum(CASES.values()),
              "failures": len(result.failures), "errors": len(result.errors),
              "real_model_calls": 0, "network_requests": 0,
              "actual_child_pids": sorted(CHILD_PIDS),
              "all_owned_children_absent": all(not running(pid) for pid in CHILD_PIDS),
              "source_sha256": {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                  for name in ["check_failure_origins.py", "check_failure_origin_responses.py",
                               "downstream/process_pool.py", "downstream/pureline_addon_candidate.py",
                               "downstream/pureline_addon_v2.py", "downstream/worker_service.py",
                               "downstream/worker_protocol.py", "tests/cancellable_pipeline_worker.py"]}}
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)
