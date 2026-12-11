"""Bounded parent-only observation; never changes a worker request or decision.

Explicit isolated-lab use only. Original methods receive the original arguments
and their exact result/exception is returned. No URLs, image bytes or scores are
written. The pipeline worker command and model execution are untouched.
"""
from __future__ import annotations

import asyncio
from collections import Counter, deque
import hashlib
import json
import os
from pathlib import Path
import re
import time

METRICS = frozenset({"active", "retained_request_bytes", "cancelled", "cancel_requests",
    "cancel_terminal_acks", "cancel_hard_fallbacks", "cancel_drain_ms_total", "completed",
    "failed", "timed_out", "coalesced", "parent_cache_hits", "parent_cache_evictions",
    "recovery_attempts", "recovery_failures", "recovering", "unavailable_workers",
    "capacity_rejections", "subscriber_timeouts", "queue_timed_out", "execution_timed_out",
    "subscriber_dispatch_timeouts", "subscriber_service_timeouts", "pool_wait_ms_total",
    "worker_ms_total"})


def pool_snapshot(candidate) -> dict | None:
    pool = candidate.pool
    if pool is None:
        return None
    workers = []
    for worker in pool.workers:
        ready = worker.ready_info or {}
        process = worker.process
        workers.append({"slot": worker.slot, "pid": process.pid if process else None,
                        "returncode": process.returncode if process else None,
                        "generation": worker.generation, "ready": bool(worker.ready_info),
                        "protocol": ready.get("protocol"), "cancel_ack": ready.get("cancel_ack"),
                        "poisoned": worker.poisoned, "spawn_count": worker.spawn_count})
    return {"closed": pool.closed, "workers": workers, "admitted": pool.admitted,
            "inflight": len(pool.inflight), "drain_leases": len(pool._drain_leases),
            "owned_inspections": len(pool._owned_inspections),
            "exchanges": len(pool._exchanges), "inspection_tasks": len(pool._inspection_tasks),
            "warming_tasks": len(pool._warming_tasks), "recoveries": len(pool._recoveries),
            "cache_bytes": pool.cache_bytes,
            "metrics": {name: pool.metrics[name] for name in sorted(METRICS)}}


def ownership_counts(candidate) -> dict:
    """Bounded counts at a validated IPC boundary; no flow or payload identity."""
    pool = candidate.pool
    return {"header_active": len(candidate.admission.active),
            "header_pending": len(candidate.admission.pending),
            "pool_admitted": pool.admitted,
            "owned_inspections": len(pool._owned_inspections),
            "drain_leases": len(pool._drain_leases),
            "inspection_releases": len(candidate.inspection_releases),
            "release_requested": len(candidate.release_requested)}


class Ledger:
    def __init__(self, directory: Path, manifest: str, candidate):
        self.directory = directory
        self.manifest = manifest
        self.candidate = candidate
        self.events = deque(maxlen=128)
        self.counts = Counter()
        self.cancel_requests = []
        self.cancelled_acks = []
        self.ready_generations = []
        self.observation_errors = 0

    def record(self, kind: str, worker=None):
        try:
            if kind == "worker-ready" and any(row["generation"] == worker.generation for row in self.ready_generations):
                return
            event = {"kind": kind, "monotonic": time.monotonic()}
            if worker is not None:
                ready = worker.ready_info or {}
                event.update(slot=worker.slot, pid=worker.process.pid if worker.process else None,
                             generation=worker.generation, id=worker.request_sequence)
                if kind == "worker-ready":
                    event.update(protocol=ready.get("protocol"), cancel_ack=ready.get("cancel_ack"))
                    if not any(row["generation"] == worker.generation for row in self.ready_generations):
                        if len(self.ready_generations) >= 16:
                            raise ValueError("observer-ready-history-bound")
                        self.ready_generations.append(event)
                elif kind in {"cancel-request", "cancelled-ack"}:
                    if (not re.fullmatch(r"[a-f0-9]{32}", worker.generation or "") or
                            type(worker.request_sequence) is not int or worker.request_sequence <= 0):
                        raise ValueError("observer-request-identity")
                    event["ownership"] = ownership_counts(self.candidate)
                    rows = self.cancel_requests if kind == "cancel-request" else self.cancelled_acks
                    # Counters keep complete totals. The retained proof sample
                    # is bounded; controls need at most two cancellations.
                    if len(rows) < 32:
                        rows.append(event)
            self.events.append(event)
            self.counts[kind] += 1
            self.save(kind)
        except Exception:
            self.observation_errors += 1

    def save(self, stage: str):
        try:
            admission = self.candidate.admission
            record = {"schema": 1, "pid": os.getpid(), "stage": stage,
                      "monotonic": time.monotonic(), "runtime_manifest": self.manifest,
                      "observer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "image_service_limits": self.candidate.effective_service_limits(),
                      "pool": pool_snapshot(self.candidate),
                      "admission": {"closed": admission.closed, "active": len(admission.active),
                                    "pending": len(admission.pending),
                                    "reserved_images": len(self.candidate.reserved_images),
                                    "request_waiters": len(self.candidate.request_waiters),
                                    "active_inspections": len(self.candidate.active_inspections),
                                    "inspection_releases": len(self.candidate.inspection_releases),
                                    "release_requested": len(self.candidate.release_requested)},
                      "counts": dict(self.counts), "events": list(self.events),
                      "cancel_requests": self.cancel_requests, "cancelled_acks": self.cancelled_acks,
                      "ready_generations": self.ready_generations,
                      "observation_errors": self.observation_errors}
            temporary = self.directory / "cancellation-observer.tmp"
            with temporary.open("w") as stream:
                json.dump(record, stream, sort_keys=True, allow_nan=False)
                stream.write("\n")
            temporary.replace(self.directory / "cancellation-observer.json")
        except Exception:
            self.observation_errors += 1


def attach_observers(module, ledger):
    original_start = module._Worker.start
    original_cancel = module._Worker.request_cancel
    original_exchange = module._Worker.exchange

    async def observed_start(worker, *args, **kwargs):
        answer = await original_start(worker, *args, **kwargs)
        ledger.record("worker-ready", worker)
        return answer

    def observed_cancel(worker, *args, **kwargs):
        answer = original_cancel(worker, *args, **kwargs)
        if answer:
            ledger.record("cancel-request", worker)
        return answer

    async def observed_exchange(worker, *args, **kwargs):
        try:
            answer = await original_exchange(worker, *args, **kwargs)
        except module._CancellationAcknowledged:
            # The original exchange already matched generation/id and terminal
            # type. The pool still owns the exception and its ACK/drain logic.
            ledger.record("cancelled-ack", worker)
            raise
        else:
            return answer

    module._Worker.start = observed_start
    module._Worker.request_cancel = observed_cancel
    module._Worker.exchange = observed_exchange


def validate_attachment(candidate, module):
    """Script.loadscript configures each prior addon before loading the next.

    A warming pool may therefore already exist. Its original methods and
    validated ready_info remain authoritative; attachment requires zero image
    work so no already-running exchange escapes observation.
    """
    if candidate is None or getattr(candidate, '_cancellation_observed', False):
        raise RuntimeError('one-owned-observer-required')
    if (candidate.admission.closed or candidate.admission.active or candidate.admission.pending or
            candidate.request_waiters or candidate.reserved_images or candidate.active_inspections or
            candidate.inspection_releases or candidate.release_requested):
        raise RuntimeError('observer-requires-quiescent-admission')
    pool = candidate.pool
    if pool is not None and (not isinstance(pool, module.BoundedProcessPool) or pool.closed or
            pool.admitted or pool.inflight or pool._drain_leases or pool._exchanges or
            pool._inspection_tasks or pool._owned_inspections or pool.metrics['active'] or pool.metrics['retained_request_bytes'] or
            any(not isinstance(worker, module._Worker) for worker in pool.workers)):
        raise RuntimeError('observer-requires-owned-quiescent-pool')


def seed_ready(pool, ledger):
    if pool is not None:
        for worker in pool.workers:
            if worker.ready_info and worker.process is not None and worker.process.returncode is None and not worker.poisoned:
                # A start coroutine may already have been created before the
                # wrapper was installed. This is the original pool's validated
                # readiness, not a second warm-up or a fabricated ACK.
                ledger.record('worker-ready', worker)


class PurelineLabCancellationObserver:
    def load(self, loader):
        from mitmproxy import ctx
        from downstream import process_pool
        runtime = Path(os.environ["PURELINE_LAB_OBSERVED_RUNTIME"])
        directory = Path(os.environ["PURELINE_LAB_CANCELLATION_OBSERVER"])
        identity = os.environ["PURELINE_RUNTIME_MANIFEST_ID"]
        if (not re.fullmatch(r"[a-f0-9]{64}", identity) or runtime.name != "runtime" or
                runtime.parent.parent.name != "phases" or
                runtime.parent.parent.parent.as_posix() not in {
                    "/mnt/development/projects/pureline-acceptance-lab-20261128",
                    "/mnt/development/projects/pureline-throughput-lab-20261128"} or
                directory != runtime.parent / "diagnostics/cancellation" or directory.is_symlink()):
            raise RuntimeError("isolated-observer-paths-required")
        manifest = json.loads((runtime / "runtime-manifest.json").read_text())
        if manifest.get("identity") != identity or Path(process_pool.__file__).resolve() != runtime / "downstream/process_pool.py":
            raise RuntimeError("observer-runtime-identity-mismatch")
        info = directory.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise RuntimeError("private-owned-observer-directory-required")
        candidate = ctx.master.addons.get("purelineverifiedfilter")
        validate_attachment(candidate, process_pool)
        self.ledger = Ledger(directory, identity, candidate)
        self.task = None
        candidate._cancellation_observed = True
        attach_observers(process_pool, self.ledger)
        self.ledger.record("observer-attached")

    def running(self):
        async def periodic():
            while True:
                seed_ready(self.ledger.candidate.pool, self.ledger)
                self.ledger.save("running")
                await asyncio.sleep(0.25)
        self.task = asyncio.create_task(periodic())

    async def done(self):
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        # This observer is loaded last, after the filter and WG lifecycle addon.
        # It never closes their resources on their behalf.
        self.ledger.record("addon-done")


addons = [PurelineLabCancellationObserver()]
