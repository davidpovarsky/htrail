#!/usr/bin/env python3
"""No-model controls: a successful forward must not hide failed shutdown."""
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace

from qualify_real_ort_cancellation import finish_report


class Pool:
    def __init__(self, mode):
        self.mode = mode
        self.metrics = Counter()
        self.admitted = 0
        self.workers = [SimpleNamespace(process=None)]
        self._draining = {}
        self._drain_leases = {}
        self._exchanges = set()
        self._inspection_tasks = set()
        self._recoveries = {}
        self._warming_tasks = set()
        self.emergency_calls = 0
    async def close(self):
        if self.mode == "retained-process":
            self.workers[0].process = object()
        elif self.mode == "owned-charge":
            self.admitted = 1
            self.metrics["retained_request_bytes"] = 534
        elif self.mode == "unobserved-reader":
            self._exchanges.add(object())
        elif self.mode == "close-and-emergency-error":
            raise RuntimeError("fixture-close-failure")
    def close_now(self):
        self.emergency_calls += 1
        if self.mode == "close-and-emergency-error":
            raise RuntimeError("fixture-emergency-failure")


async def main():
    rows = []
    for mode in ["clean", "retained-process", "owned-charge", "unobserved-reader", "close-and-emergency-error"]:
        with tempfile.TemporaryDirectory(prefix="pureline-cancel-receipt-") as directory:
            root = Path(directory)
            pool, report = Pool(mode), {"passed": True, "actual_models": False}
            await finish_report(pool, report, root)
            saved = json.loads((root / "receipt.json").read_text())
            pending = json.loads((root / "receipt-incomplete.json").read_text())
            assert pending["passed"] is False and pending["shutdown_pending"] is True
            assert saved["passed"] is (mode == "clean")
            if mode != "clean":
                assert saved["shutdown_failure"] and pool.emergency_calls > 0
            if mode == "close-and-emergency-error":
                assert saved["emergency_close_failure_category"] == "RuntimeError"
            rows.append({"id": mode, "passed": True, "inference_success_cannot_hide_cleanup_failure": mode != "clean"})
    path = Path(__file__).with_name("qualify_real_ort_cancellation.py")
    print(json.dumps({"schema": 1, "passed": True, "actual_models": False, "cases": len(rows),
        "harness_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "rows": rows}))


if __name__ == "__main__":
    asyncio.run(main())
