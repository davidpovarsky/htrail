"""Bounded workers with deadline-preserving cancel ACKs and hard-kill fallback."""
from __future__ import annotations
import asyncio
import base64
import copy
import contextvars
import hashlib
import json
import os
import signal
import time
import uuid
from collections import Counter, OrderedDict
from dataclasses import dataclass

from downstream.worker_protocol import (encode_message, read_async_message, PROTOCOL_VERSION,
                                        MAX_INPUT_BYTES, REJECTION_CATEGORIES)
from downstream.service_budget import ServiceBudget


# Fixed origins only: diagnostic categories never use exception text or class names.
WORKER_FAILURE_CATEGORIES = frozenset({
    "lifecycle-closed", "readiness", "protocol-handshake", "protocol-overlap",
    "protocol-response", "protocol-identity", "pipeline", "control-protocol",
    "dispatch-state", "drain-ownership", "cancel-control", "service-budget",
    "exchange-error",
})
_WORKER_FAILURE_ORIGINS = {
    "worker-slot-closed": "lifecycle-closed",
    "worker-pool-closed": "lifecycle-closed",
    "worker-not-ready": "readiness",
    "worker-protocol-mismatch": "protocol-handshake",
    "worker-overlapping-request": "protocol-overlap",
    "worker-invalid-response": "protocol-response",
    "worker-stale-response": "protocol-identity",
    "worker-dispatch-not-observed": "dispatch-state",
    "worker-drain-ownership": "drain-ownership",
    "worker-cancel-control-unavailable": "cancel-control",
    "image-service-budget-missing": "service-budget",
    # This catch includes uncategorized exchange/framing errors. Do not infer a model cause.
    "worker-transport-failure": "exchange-error",
}


class InspectionFailure(RuntimeError):
    reason = "worker-failure"

    def __init__(self, *args, diagnostic_category=None):
        super().__init__(*args)  # Preserve all existing exception arguments.
        if diagnostic_category is None:
            diagnostic_category = (_WORKER_FAILURE_ORIGINS.get(args[0], "unknown")
                                   if len(args) == 1 and type(args[0]) is str else "unknown")
        self.diagnostic_category = (diagnostic_category if type(diagnostic_category) is str
                                    and diagnostic_category in WORKER_FAILURE_CATEGORIES else "unknown")


class InspectionTimeout(InspectionFailure):
    reason = "inspection-timeout"

    def __init__(self, phase="execution"):
        super().__init__(self.reason)
        self.phase = phase


class QueueCapacityExceeded(InspectionFailure):
    reason = "inspection-queue-full"


class InspectionRejected(InspectionFailure):
    reason = "inspection-input-rejected"


class _CancellationAcknowledged(InspectionFailure):
    pass


@dataclass
class _SharedInspection:
    task: asyncio.Task
    ownership: object
    dispatched: asyncio.Future
    budgets: dict
    subscribers: int = 0


@dataclass(eq=False)
class _InspectionOwnership:
    released: asyncio.Future
    charged: bool = False


@dataclass
class _DrainLease:
    worker: object
    exchange: asyncio.Task
    retained_charge: int
    ownership: _InspectionOwnership
    released: bool = False


class _Worker:
    def __init__(self, command, slot):
        self.command = command
        self.slot = slot
        self.process = None
        self.poisoned = False
        self.spawn_count = 0
        self.ready_info = None
        self.closed = False
        self._start_lock = asyncio.Lock()
        self._spawning = None
        self._control_write = None
        self.generation = None
        self.request_sequence = 0
        self.active_identity = None
        self.supports_cancel = False

    def _close_control(self):
        if self._control_write is not None:
            os.close(self._control_write)
            self._control_write = None

    async def start(self):
        async with self._start_lock:
            await self._start_owned()

    async def _start_owned(self):
        if self.closed:
            raise InspectionFailure("worker-slot-closed")
        if self.process is not None:
            if self.poisoned:
                # Never exceed the slot's process limit while an old process is
                # still awaiting termination (for example, uninterruptible I/O).
                await self.process.wait()
                self.process = None
            elif self.process.returncode is None:
                return
        if self.closed:
            raise InspectionFailure("worker-slot-closed")
        self.ready_info = None
        self._close_control()
        self.supports_cancel = False
        self.generation = uuid.uuid4().hex
        self.request_sequence = 0
        self.active_identity = None
        control_read, self._control_write = os.pipe2(os.O_CLOEXEC)
        os.set_blocking(self._control_write, False)
        environment = os.environ.copy()
        environment.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
                           PYTHONDONTWRITEBYTECODE="1", PURELINE_WORKER_SLOT=str(self.slot),
                           PURELINE_WORKER_GENERATION=self.generation, PURELINE_CANCEL_FD=str(control_read))
        spawning = asyncio.create_task(asyncio.create_subprocess_exec(
            *self.command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True, env=environment,
            pass_fds=(control_read,),
        ))
        self._spawning = spawning
        try:
            self.process = await asyncio.shield(spawning)
        except asyncio.CancelledError:
            # Retain ownership even if cancellation races process creation.
            self.process = await spawning
            self.kill_now()
            raise
        finally:
            self._spawning = None
            os.close(control_read)
        if self.closed:
            self.kill_now()
            raise InspectionFailure("worker-slot-closed")
        self.poisoned = False
        self.spawn_count += 1
        message = await read_async_message(self.process.stdout)
        if not isinstance(message, dict) or not message.get("ready"):
            raise InspectionFailure("worker-not-ready")
        if "protocol" in message:
            if (type(message["protocol"]) is not int or message["protocol"] != PROTOCOL_VERSION or message.get("generation") != self.generation
                    or message.get("cancel_ack") is not True):
                raise InspectionFailure("worker-protocol-mismatch")
            self.supports_cancel = True
        self.ready_info = message

    async def exchange(self, request):
        await self.start()
        if self.active_identity is not None:
            raise InspectionFailure("worker-overlapping-request")
        self.request_sequence += 1
        identity = {"generation": self.generation, "id": self.request_sequence}
        self.active_identity = identity
        if self.supports_cancel:
            request = {**request, **identity, "type": "inspect"}
        try:
            self.process.stdin.write(encode_message(request))
            await self.process.stdin.drain()
            del request
            result = await read_async_message(self.process.stdout)
            if not isinstance(result, dict):
                raise InspectionFailure("worker-invalid-response")
            if self.supports_cancel:
                if (result.get("generation") != identity["generation"] or type(result.get("id")) is not int
                        or result["id"] != identity["id"]):
                    raise InspectionFailure("worker-stale-response")
                if result.get("type") == "cancelled" and result.get("ok") is False:
                    raise _CancellationAcknowledged()
                if (result.get("type") == "rejected" and result.get("ok") is False
                        and result.get("category") in REJECTION_CATEGORIES):
                    raise InspectionRejected()
                if result.get("type") != "result":
                    category = "protocol-response"
                    if result.get("type") == "failure" and result.get("ok") is False:
                        code = result.get("error")
                        category = ({"pipeline-failure": "pipeline", "control-protocol": "control-protocol"}
                                    .get(code, "unknown") if type(code) is str else "unknown")
                    raise InspectionFailure("worker-pipeline-failure", diagnostic_category=category)
            if result.get("ok") is not True or not isinstance(result.get("outcome"), dict):
                raise InspectionFailure("worker-pipeline-failure", diagnostic_category="protocol-response")
            return result["outcome"]
        finally:
            self.active_identity = None

    def request_cancel(self):
        if not self.supports_cancel or self.active_identity is None or self._control_write is None:
            return False
        payload = encode_message({"type": "cancel", **self.active_identity})
        # A single atomic nonblocking write is bounded well below PIPE_BUF.
        # A full/broken control pipe goes directly to hard-kill fallback.
        if len(payload) > 256:
            return False
        try:
            return os.write(self._control_write, payload) == len(payload)
        except OSError:
            return False

    def kill_now(self):
        self.ready_info = None
        self._close_control()
        if self.process is not None and self.process.returncode is None:
            self.poisoned = True
            try:
                # SVG renderer subprocesses share this private process group.
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    async def stop(self):
        self.kill_now()
        if self.process is not None:
            try:
                await asyncio.wait_for(self.process.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                # Keep it attached to the slot; start() will wait before reuse.
                return
            self.process = None
            self.poisoned = False

    def close_now(self):
        self.closed = True
        if self._spawning is not None and self._spawning.done() and not self._spawning.cancelled():
            try:
                self.process = self._spawning.result()
            except Exception:
                pass
        self.kill_now()


class BoundedProcessPool:
    def __init__(self, command, *, workers=2, queued=8, timeout=18.0,
                 coalesce=True, result_cache_bytes=16 * 1024 * 1024,
                 result_cache_entries=512, result_cache_seconds=300.0,
                 recovery_timeout=60.0, recovery_attempts=2,
                 recovery_backoff=1.0, recovery_cooldown=30.0, cancel_ack_timeout=2.0):
        if workers < 1 or queued < 0 or not 0 < timeout <= 120:
            raise ValueError("invalid-worker-pool-bounds")
        self.workers = [_Worker(tuple(command), slot) for slot in range(workers)]
        self.available = asyncio.Queue(maxsize=workers)
        for worker in self.workers:
            self.available.put_nowait(worker)
        self.capacity = workers + queued
        self.timeout = timeout
        self.admitted = 0
        self.closed = False
        self.metrics = Counter()
        if (not 0 < recovery_timeout <= 120 or not isinstance(recovery_attempts, int) or not 1 <= recovery_attempts <= 3
                or not 0.01 <= recovery_backoff <= 60 or not 0.01 <= recovery_cooldown <= 300):
            raise ValueError("invalid-worker-recovery-bounds")
        self.recovery_timeout = recovery_timeout
        self.recovery_attempts = recovery_attempts
        self.recovery_backoff = recovery_backoff
        self.recovery_cooldown = recovery_cooldown
        self._recoveries = {}
        self._unavailable = {}
        self._retry_after = {}
        self._inspection_tasks = set()
        self._owned_inspections = set()
        self._warming_tasks = set()
        if not 0.01 <= cancel_ack_timeout <= 5:
            raise ValueError("invalid-cancel-ack-bound")
        self.cancel_ack_timeout = cancel_ack_timeout
        self._draining = {}
        self._drain_leases = {}
        self._exchanges = set()
        if not 0 <= result_cache_bytes <= 64 * 1024 * 1024:
            raise ValueError("invalid-result-cache-bound")
        if not 0 <= result_cache_entries <= 1024 or not 0 <= result_cache_seconds <= 3600:
            raise ValueError("invalid-result-cache-bound")
        self.coalesce = coalesce
        self.inflight = {}
        self.cache = OrderedDict()
        self._next_cache_expiry = float("inf")
        self.cache_bytes = 0
        self.cache_limit = result_cache_bytes
        self.cache_entries = result_cache_entries
        self.cache_seconds = result_cache_seconds

    @property
    def maximum_queue_seconds(self):
        # Eight retained jobs behind two workers: at most four complete
        # execution windows before dispatch. Keep one bounded window when a
        # nominally unqueued slot is temporarily recovering. No duplicate can
        # renew this aggregate clock.
        return max(1, (self.capacity - 1) // len(self.workers)) * self.timeout

    async def warm_up(self, timeout=60.0):
        if self.closed:
            raise InspectionFailure("worker-pool-closed")
        starts = [asyncio.create_task(worker.start()) for worker in self.workers]
        self._warming_tasks.update(starts)
        try:
            async with asyncio.timeout(timeout):
                await asyncio.gather(*starts)
        except BaseException:
            for task in starts:
                task.cancel()
            await asyncio.gather(*starts, return_exceptions=True)
            await self.close()
            raise
        finally:
            self._warming_tasks.difference_update(starts)

    def _schedule_recovery(self, worker):
        if self.closed or worker.slot in self._recoveries:
            return
        self._unavailable[worker.slot] = worker
        # This owned task carries only a worker slot, never an inspection body
        # or a request context. The slot is unavailable until its real ready ACK.
        task = asyncio.create_task(self._recover_worker(worker), context=contextvars.Context())
        self._recoveries[worker.slot] = task
        self.metrics["recovering"] = len(self._recoveries)
        self.metrics["peak_recovering"] = max(self.metrics["peak_recovering"], len(self._recoveries))
        self.metrics["unavailable_workers"] = len(self._unavailable)
        task.add_done_callback(lambda done, slot=worker.slot: self._recovery_finished(slot, done))

    def _recovery_finished(self, slot, task):
        if self._recoveries.get(slot) is task:
            self._recoveries.pop(slot, None)
        if not task.cancelled() and task.exception() is not None:
            self.metrics["recovery_unexpected_failures"] += 1
            self._retry_after[slot] = time.monotonic() + self.recovery_cooldown
        self.metrics["recovering"] = len(self._recoveries)

    async def _recover_worker(self, worker):
        try:
            for attempt in range(self.recovery_attempts):
                if self.closed:
                    return
                if attempt:
                    await asyncio.sleep(min(60.0, self.recovery_backoff * 2 ** (attempt - 1)))
                if self.closed:
                    return
                self.metrics["recovery_attempts"] += 1
                try:
                    async with asyncio.timeout(self.recovery_timeout):
                        await worker.start()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.metrics["recovery_failures"] += 1
                    await worker.stop()
                    continue
                if self.closed:
                    return
                if not worker.ready_info or worker.process is None or worker.process.returncode is not None or worker.poisoned:
                    self.metrics["recovery_failures"] += 1
                    await worker.stop()
                    continue
                self._unavailable.pop(worker.slot, None)
                self._retry_after.pop(worker.slot, None)
                self.available.put_nowait(worker)
                self.metrics["recovery_successes"] += 1
                self.metrics["unavailable_workers"] = len(self._unavailable)
                return
            self.metrics["recovery_exhausted"] += 1
            self._retry_after[worker.slot] = time.monotonic() + self.recovery_cooldown
        except asyncio.CancelledError:
            self.metrics["recovery_cancelled"] += 1
            await worker.stop()
            if not self.closed:
                self._retry_after[worker.slot] = time.monotonic() + self.recovery_cooldown
            raise
        finally:
            if self.closed:
                await worker.stop()

    def _retry_unavailable(self):
        # Exhaustion is truthful unavailability, not a busy retry loop. A later
        # bounded request (including a verified cache hit) may retry after cooldown.
        now = time.monotonic()
        for slot, worker in tuple(self._unavailable.items()):
            if slot not in self._recoveries and now >= self._retry_after.get(slot, 0):
                self._schedule_recovery(worker)

    def _new_ownership(self):
        ownership = _InspectionOwnership(asyncio.get_running_loop().create_future())
        self._owned_inspections.add(ownership)
        return ownership

    def _settle_ownership(self, ownership):
        if ownership is None:
            return
        ownership.charged = False
        self._owned_inspections.discard(ownership)
        if not ownership.released.done():
            ownership.released.set_result(None)

    def _settle_uncharged(self, ownership):
        # Cancelling a task before its first instruction bypasses its finally.
        # A deferred drain keeps charged=True until the actual release path.
        if not ownership.charged:
            self._settle_ownership(ownership)

    @staticmethod
    def _signal_released(signal):
        if not signal.done():
            signal.set_result(None)

    async def inspect(self, content, mime_type, *, timeout=None, budget=None, on_release=None, on_timing=None):
        started = time.monotonic()
        timing = {"pool_wait_ms": 0, "worker_ms": 0, "cache_state": "miss", "phase": "preflight"}
        try:
            if budget is not None and timeout is not None:
                raise ValueError("ambiguous-inspection-budget")
            if budget is None:
                # Preserve existing callers' total timeout. Product requests
                # pass an explicit immutable service envelope instead.
                seconds = self.timeout if timeout is None else min(self.timeout, timeout)
                if seconds <= 0:
                    self.metrics["timed_out"] += 1
                    raise InspectionTimeout("service")
                budget = ServiceBudget(started, started + seconds, started + seconds)
            if not isinstance(budget, ServiceBudget):
                raise ValueError("invalid-inspection-budget")
            if self.closed:
                raise InspectionFailure("worker-pool-closed")
            if time.monotonic() >= budget.finish_by:
                self.metrics["subscriber_timeouts"] += 1
                raise InspectionTimeout("service")
            result = await self._inspect_subscriber(content, mime_type, budget, on_release, timing, started)
            if time.monotonic() >= budget.finish_by:
                self.metrics["subscriber_timeouts"] += 1
                self.metrics["subscriber_service_timeouts"] += 1
                raise InspectionTimeout("service")
            return result
        except InspectionTimeout as error:
            timing["timeout_phase"] = error.phase
            raise
        finally:
            timing["inspection_ms"] = round((time.monotonic() - started) * 1000, 3)
            if on_timing is not None:
                try:
                    on_timing(dict(timing))
                except Exception:
                    # Diagnostics cannot replace a completed policy decision.
                    self.metrics["timing_observation_errors"] += 1

    @staticmethod
    def _subscriber_timing(timing, dispatched, began):
        assigned = dispatched.result() if dispatched.done() and not dispatched.cancelled() else None
        now = time.monotonic()
        timing["pool_wait_ms"] = round(max(0.0, (min(now, max(began, assigned)) if assigned is not None else now) - began) * 1000, 3)
        if assigned is not None:
            timing["worker_ms"] = round(max(0.0, now - max(began, assigned)) * 1000, 3)

    async def _inspect_subscriber(self, content, mime_type, budget, on_release, timing, began):
        self._retry_unavailable()
        if not self.coalesce:
            ownership = self._new_ownership()
            dispatched = asyncio.get_running_loop().create_future()
            try:
                if on_release is not None:
                    on_release(ownership.released)
                timing["phase"] = "pool-queue"
                result = await self._inspect_once(content, mime_type, ownership=ownership,
                    dispatched=dispatched, dispatch_by=budget.dispatch_by, finish_by=budget.finish_by)
                timing["phase"] = "completed"
                return result
            finally:
                self._subscriber_timing(timing, dispatched, began)
                self._settle_uncharged(ownership)
        # Content identity, MIME and this immutable pool/runtime instance form
        # the key. URLs, validators and client-supplied hashes are never trusted.
        key = (hashlib.sha256(content).digest(), mime_type.lower().strip())
        cached = self.cache.pop(key, None)
        if cached is not None:
            expires, size, value = cached
            if expires > time.monotonic():
                self.cache[key] = cached
                self.metrics["parent_cache_hits"] += 1
                result = json.loads(value)
                result["cache_hit"] = True
                result["pureline_timings"] = {"pool_wait_ms": 0, "worker_ms": 0,
                                               "cache_state": "parent-hit"}
                timing.update(phase="completed", cache_state="parent-hit")
                return result
            self.cache_bytes -= size
            self.metrics["parent_cache_expirations"] += 1
            self.metrics["parent_cache_bytes"] = self.cache_bytes
        shared = self.inflight.get(key)
        coalesced = shared is not None
        subscriber = object()
        if shared is None:
            if time.monotonic() >= budget.dispatch_by:
                self.metrics["subscriber_dispatch_timeouts"] += 1
                raise InspectionTimeout("dispatch")
            if len(self.inflight) >= self.capacity:
                self.metrics["capacity_rejections"] += 1
                raise QueueCapacityExceeded()
            # The unique job owns a fixed capacity-derived queue bound and
            # an active execution bound. Subscriber arrivals cannot renew it.
            ownership = self._new_ownership()
            dispatched = asyncio.get_running_loop().create_future()
            queue_by = time.monotonic() + self.maximum_queue_seconds
            # The pinned mitmproxy runs an eager task factory. With an idle
            # worker, create_task can reach the dispatch guard synchronously.
            # Publish the first live budget before permitting that execution.
            subscribers = {subscriber: budget}
            task = asyncio.create_task(self._inspect_once(content, mime_type,
                ownership=ownership, dispatched=dispatched,
                dispatch_by=queue_by, finish_by=queue_by + self.timeout,
                subscriber_budgets=subscribers))
            shared = _SharedInspection(task, ownership, dispatched, subscribers)
            self.inflight[key] = shared
            task.add_done_callback(lambda done, owned=ownership: self._settle_uncharged(owned),
                                   context=contextvars.Context())
            task.add_done_callback(lambda done, k=key, s=shared: self._finished(k, s))
        else:
            self.metrics["coalesced"] += 1
        shared.subscribers += 1
        shared.budgets[subscriber] = budget
        timing["cache_state"] = "coalesced" if coalesced else "miss"
        released = asyncio.get_running_loop().create_future()
        try:
            if on_release is not None:
                on_release(released)
            timing["phase"] = "pool-queue"
            async with asyncio.timeout_at(budget.finish_by):
                if shared.dispatched.done():
                    assigned = shared.dispatched.result()
                else:
                    async with asyncio.timeout_at(budget.dispatch_by):
                        assigned = await asyncio.shield(shared.dispatched)
                if assigned is None:
                    # A terminal-before-dispatch marker wakes subscribers to
                    # receive the actual error, including a pre-start cancel.
                    await asyncio.shield(shared.task)
                    raise InspectionFailure("worker-dispatch-not-observed")
                if assigned >= budget.dispatch_by:
                    raise InspectionTimeout("dispatch")
                timing["phase"] = "execution"
                result = copy.deepcopy(await asyncio.shield(shared.task))
            result.setdefault("pureline_timings", {})["cache_state"] = (
                "coalesced" if coalesced else "worker-hit" if result.get("cache_hit") else "miss")
            timing["cache_state"] = result["pureline_timings"]["cache_state"]
            timing["phase"] = "completed"
            return result
        except asyncio.TimeoutError as error:
            self.metrics["subscriber_timeouts"] += 1
            phase = "dispatch" if timing["phase"] == "pool-queue" else "service"
            self.metrics["subscriber_" + phase + "_timeouts"] += 1
            raise InspectionTimeout(phase) from error
        finally:
            self._subscriber_timing(timing, shared.dispatched, began)
            shared.budgets.pop(subscriber, None)
            shared.subscribers -= 1
            try:
                if shared.subscribers == 0 and not shared.task.done():
                    # New subscribers must not join an abandoned aggregate.
                    # Its existing header permit still represents its charge.
                    if self.inflight.get(key) is shared:
                        self.inflight.pop(key, None)
                    shared.task.cancel()
                    await asyncio.gather(shared.task, return_exceptions=True)
            finally:
                if shared.subscribers or shared.ownership.released.done():
                    self._signal_released(released)
                else:
                    shared.ownership.released.add_done_callback(
                        lambda done, signal=released: self._signal_released(signal),
                        context=contextvars.Context())

    def _finished(self, key, shared):
        if not shared.dispatched.done():
            shared.dispatched.set_result(None)
        if self.inflight.get(key) is shared:
            self.inflight.pop(key, None)
        if shared.task.cancelled():
            return
        try:
            result = shared.task.result()
        except Exception:
            return
        decision = result.get("decision", {})
        if (self.closed or not self.cache_limit or not self.cache_entries
                or decision.get("action") not in {"allow", "blur", "replace"}
                or not decision.get("modelEvidenceComplete")):
            return
        encoded = json.dumps(result, separators=(",", ":")).encode()
        size = len(encoded)
        if size > self.cache_limit:
            return
        now = time.monotonic()
        # Hits reorder the LRU without renewing TTL. Reclaim stale entries
        # before evicting a live verdict. The lower bound avoids scanning on
        # normal insertions until at least one verdict could have expired.
        if (now >= self._next_cache_expiry and
                (self.cache_bytes + size > self.cache_limit or len(self.cache) >= self.cache_entries)):
            self._next_cache_expiry = float("inf")
            stale = []
            for cache_key, (expiry, _, _) in self.cache.items():
                if expiry <= now:
                    stale.append(cache_key)
                else:
                    self._next_cache_expiry = min(self._next_cache_expiry, expiry)
            for cache_key in stale:
                self.cache_bytes -= self.cache.pop(cache_key)[1]
            self.metrics["parent_cache_expirations"] += len(stale)
        while self.cache and (self.cache_bytes + size > self.cache_limit
                              or len(self.cache) >= self.cache_entries):
            _, (_, removed, _) = self.cache.popitem(last=False)
            self.cache_bytes -= removed
            self.metrics["parent_cache_evictions"] += 1
        expires = now + self.cache_seconds
        self.cache[key] = (expires, size, encoded)
        self._next_cache_expiry = min(self._next_cache_expiry, expires)
        self.cache_bytes += size
        self.metrics["parent_cache_bytes"] = self.cache_bytes
        self.metrics["peak_parent_cache_bytes"] = max(
            self.metrics["peak_parent_cache_bytes"], self.cache_bytes)

    async def _inspect_once(self, content, mime_type, *, timeout=None, ownership=None,
                            dispatched=None, dispatch_by=None, finish_by=None, subscriber_budgets=None):
        if self.closed:
            raise InspectionFailure("worker-pool-closed")
        execution_seconds = self.timeout if timeout is None else min(self.timeout, timeout)
        if execution_seconds <= 0:
            self.metrics["timed_out"] += 1
            raise InspectionTimeout("execution")
        if not 0 < len(content) <= MAX_INPUT_BYTES:
            self.metrics["bounded_input_rejections"] += 1
            raise InspectionRejected()
        if self.admitted >= self.capacity:
            self.metrics["capacity_rejections"] += 1
            raise QueueCapacityExceeded()
        started = time.monotonic()
        queue_by = min(started + self.maximum_queue_seconds,
                       dispatch_by if dispatch_by is not None else float("inf"))
        job_finish = min(queue_by + execution_seconds,
                         finish_by if finish_by is not None else float("inf"))
        # Admission is atomic on the event loop: do not await before incrementing.
        self.admitted += 1
        if ownership is not None:
            ownership.charged = True
        retained_charge = len(content) + 8 * ((len(content) + 2) // 3) + 512
        self.metrics["retained_request_bytes"] += retained_charge
        self.metrics["peak_retained_request_bytes"] = max(
            self.metrics["peak_retained_request_bytes"], self.metrics["retained_request_bytes"])
        inspection_task = asyncio.current_task()
        self._inspection_tasks.add(inspection_task)
        self.metrics["admitted"] += 1
        self.metrics["peak_admitted"] = max(self.metrics["peak_admitted"], self.admitted)
        worker, exchange, acquired = None, None, None
        deferred = False
        phase = "pool-queue"
        try:
            async with asyncio.timeout_at(min(queue_by, job_finish)):
                worker = await self.available.get()
            acquired = time.monotonic()
            self.metrics["active"] += 1
            self.metrics["peak_active"] = max(self.metrics["peak_active"], self.metrics["active"])
            # A released Queue getter can resume after its deadline. Check the
            # actual assignment boundary, not just the scheduled timeout callback.
            if (acquired >= min(queue_by, job_finish) or
                    (subscriber_budgets is not None and not any(
                        acquired < value.dispatch_by and acquired < value.finish_by
                        for value in subscriber_budgets.values()))):
                raise InspectionTimeout("pool-queue")
            phase = "execution"
            async with asyncio.timeout_at(min(acquired + execution_seconds, job_finish)):
                exchange = asyncio.create_task(worker.exchange({
                    "body": base64.b64encode(content).decode("ascii"), "mime": mime_type,
                }), context=contextvars.Context())
                self._exchanges.add(exchange)
                exchange.add_done_callback(self._exchange_finished)
                if dispatched is not None and not dispatched.done():
                    dispatched.set_result(acquired)
                result = await asyncio.shield(exchange)
                ended = time.monotonic()
                if ended >= min(acquired + execution_seconds, job_finish):
                    raise InspectionTimeout("execution")
                result["pureline_timings"] = {
                    "pool_wait_ms": round((acquired - started) * 1000, 3),
                    "worker_ms": round((ended - acquired) * 1000, 3)}
            self.metrics["completed"] += 1
            return result
        except (asyncio.TimeoutError, InspectionTimeout) as error:
            self.metrics["timed_out"] += 1
            self.metrics["queue_timed_out" if phase == "pool-queue" else "execution_timed_out"] += 1
            if exchange is not None:
                deferred = self._defer_cancel(worker, exchange, retained_charge, ownership)
                if not deferred:
                    await self._abort_exchange(worker, exchange)
            raise InspectionTimeout(phase) from error
        except asyncio.CancelledError:
            self.metrics["cancelled"] += 1
            if exchange is not None:
                deferred = self._defer_cancel(worker, exchange, retained_charge, ownership)
                if not deferred:
                    await self._abort_exchange(worker, exchange)
            raise
        except InspectionRejected:
            self.metrics["bounded_input_rejections"] += 1
            raise
        except Exception as error:
            self.metrics["failed"] += 1
            if exchange is not None:
                await self._abort_exchange(worker, exchange)
            if isinstance(error, InspectionFailure):
                raise
            raise InspectionFailure("worker-transport-failure") from error
        finally:
            ended = time.monotonic()
            self.metrics["pool_wait_ms_total"] += round(((acquired or ended) - started) * 1000, 3)
            if acquired is not None:
                self.metrics["worker_ms_total"] += round((ended - acquired) * 1000, 3)
            if not deferred:
                self._release_inspection(worker, retained_charge, ownership)
            self._inspection_tasks.discard(inspection_task)
            self.metrics["last_elapsed_ms"] = round((ended - started) * 1000, 3)
            if dispatched is not None and not dispatched.done():
                dispatched.set_result(None)

    @staticmethod
    async def _abort_exchange(worker, exchange):
        await worker.stop()
        if exchange is not None:
            exchange.cancel()
            await asyncio.gather(exchange, return_exceptions=True)

    def _exchange_finished(self, task):
        self._exchanges.discard(task)
        if not task.cancelled():
            task.exception()  # Also observe readers whose owner was cancelled before starting.

    def _release_inspection(self, worker, retained_charge, ownership=None):
        if worker is not None:
            self.metrics["active"] -= 1
            if not self.closed:
                if worker.process is not None and worker.process.returncode is None and not worker.poisoned and worker.ready_info:
                    self.available.put_nowait(worker)
                else:
                    self._schedule_recovery(worker)
        self.admitted -= 1
        self.metrics["retained_request_bytes"] -= retained_charge
        self._settle_ownership(ownership)

    def _defer_cancel(self, worker, exchange, retained_charge, ownership=None):
        if self.closed or not worker.supports_cancel or exchange is None:
            return False
        if worker.slot in self._draining or len(self._draining) >= len(self.workers):
            raise InspectionFailure("worker-drain-ownership")
        # The aggregate task terminates immediately; this separate owner retains
        # its worker, admission and bytes. A lone subscriber never reaches here
        # while another subscriber still needs the shared inspection.
        lease = _DrainLease(worker, exchange, retained_charge, ownership)
        self._drain_leases[worker.slot] = lease
        task = asyncio.create_task(self._drain_cancel(lease),
                                   context=contextvars.Context())
        # A result that already arrived can make an eager drain finish before
        # create_task returns. Never resurrect its released ownership here.
        if not lease.released:
            self._draining[worker.slot] = task
        self.metrics["draining"] = len(self._draining)
        self.metrics["peak_draining"] = max(self.metrics["peak_draining"], len(self._draining))
        return True

    def _release_drain(self, lease):
        if lease.released:
            return
        lease.released = True
        slot = lease.worker.slot
        if self._drain_leases.get(slot) is lease:
            self._drain_leases.pop(slot, None)
            self._draining.pop(slot, None)
        self.metrics["draining"] = len(self._draining)
        self._release_inspection(lease.worker, lease.retained_charge, lease.ownership)

    async def _drain_cancel(self, lease):
        worker, exchange = lease.worker, lease.exchange
        started = time.monotonic()
        try:
            if not exchange.done():
                if not worker.request_cancel():
                    raise InspectionFailure("worker-cancel-control-unavailable")
                self.metrics["cancel_requests"] += 1
            try:
                async with asyncio.timeout(self.cancel_ack_timeout):
                    # A completed result racing cancellation is also terminal
                    # proof. It is discarded and never published to parent cache.
                    await asyncio.shield(exchange)
            except (_CancellationAcknowledged, InspectionRejected):
                pass
            self.metrics["cancel_terminal_acks"] += 1
        except asyncio.CancelledError:
            await self._abort_exchange(worker, exchange)
            raise
        except Exception:
            self.metrics["cancel_hard_fallbacks"] += 1
            await self._abort_exchange(worker, exchange)
        finally:
            self.metrics["cancel_drain_ms_total"] += round((time.monotonic() - started) * 1000, 3)
            self._release_drain(lease)

    async def close(self):
        self.closed = True
        for worker in self.workers:
            worker.closed = True
        tasks = (set(self._recoveries.values()) | set(self._draining.values()) | self._exchanges | self._inspection_tasks | self._warming_tasks
                 | {shared.task for shared in tuple(self.inflight.values())})
        tasks.discard(asyncio.current_task())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # Cancelling a Task before its first instruction skips its coroutine's
        # finally. Explicit leases outlive scheduling and close owns those too.
        for lease in tuple(self._drain_leases.values()):
            try:
                await self._abort_exchange(lease.worker, lease.exchange)
            finally:
                self._release_drain(lease)
        self._recoveries.clear()
        self._unavailable.clear()
        self._retry_after.clear()
        self.metrics["recovering"] = 0
        self.metrics["unavailable_workers"] = 0
        self.cache.clear()
        self.cache_bytes = 0
        self.metrics["parent_cache_bytes"] = 0
        await asyncio.gather(*(worker.stop() for worker in self.workers))
        for ownership in tuple(self._owned_inspections):
            self._settle_uncharged(ownership)

    def close_now(self):
        # Emergency synchronous fallback, including a caller after loop shutdown.
        # Normal async shutdown awaits close() while its event loop is still live.
        self.closed = True
        for task in (set(self._recoveries.values()) | set(self._draining.values()) | self._exchanges | self._inspection_tasks | self._warming_tasks
                     | {shared.task for shared in tuple(self.inflight.values())}):
            try:
                task.cancel()
            except RuntimeError:
                pass  # done() may run after the event loop has already closed.
        self.cache.clear()
        self.cache_bytes = 0
        self.metrics["parent_cache_bytes"] = 0
        for worker in self.workers:
            worker.close_now()
