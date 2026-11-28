"""Bounded Linux model workers with queue-inclusive deadlines and hard cancel."""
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
from collections import Counter, OrderedDict
from dataclasses import dataclass

from downstream.worker_protocol import encode_message, read_async_message


class InspectionFailure(RuntimeError):
    reason = "worker-failure"


class InspectionTimeout(InspectionFailure):
    reason = "inspection-timeout"


class QueueCapacityExceeded(InspectionFailure):
    reason = "inspection-queue-full"


@dataclass
class _SharedInspection:
    task: asyncio.Task
    subscribers: int = 0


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
        environment = os.environ.copy()
        environment.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
                           PYTHONDONTWRITEBYTECODE="1", PURELINE_WORKER_SLOT=str(self.slot))
        spawning = asyncio.create_task(asyncio.create_subprocess_exec(
            *self.command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True, env=environment,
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
        if self.closed:
            self.kill_now()
            raise InspectionFailure("worker-slot-closed")
        self.poisoned = False
        self.spawn_count += 1
        message = await read_async_message(self.process.stdout)
        if not message.get("ready"):
            raise InspectionFailure("worker-not-ready")
        self.ready_info = message

    async def exchange(self, request):
        await self.start()
        self.process.stdin.write(encode_message(request))
        await self.process.stdin.drain()
        result = await read_async_message(self.process.stdout)
        if not result.get("ok"):
            raise InspectionFailure("worker-pipeline-failure")
        return result["outcome"]

    def kill_now(self):
        self.ready_info = None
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
                 recovery_backoff=1.0, recovery_cooldown=30.0):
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
        self._warming_tasks = set()
        if not 0 <= result_cache_bytes <= 64 * 1024 * 1024:
            raise ValueError("invalid-result-cache-bound")
        if not 0 <= result_cache_entries <= 1024 or not 0 <= result_cache_seconds <= 3600:
            raise ValueError("invalid-result-cache-bound")
        self.coalesce = coalesce
        self.inflight = {}
        self.cache = OrderedDict()
        self.cache_bytes = 0
        self.cache_limit = result_cache_bytes
        self.cache_entries = result_cache_entries
        self.cache_seconds = result_cache_seconds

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

    async def inspect(self, content, mime_type, *, timeout=None):
        if self.closed:
            raise InspectionFailure("worker-pool-closed")
        deadline_seconds = self.timeout if timeout is None else min(self.timeout, timeout)
        if deadline_seconds <= 0:
            self.metrics["timed_out"] += 1
            raise InspectionTimeout()
        self._retry_unavailable()
        if not self.coalesce:
            return await self._inspect_once(content, mime_type, timeout=timeout)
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
                return result
            self.cache_bytes -= size
            self.metrics["parent_cache_bytes"] = self.cache_bytes
        shared = self.inflight.get(key)
        coalesced = shared is not None
        if shared is None:
            if len(self.inflight) >= self.capacity:
                self.metrics["capacity_rejections"] += 1
                raise QueueCapacityExceeded()
            # One owned task holds the input bytes. Individual clients have
            # their own deadlines and cannot cancel another client's verdict.
            task = asyncio.create_task(self._inspect_once(content, mime_type))
            shared = _SharedInspection(task)
            self.inflight[key] = shared
            task.add_done_callback(lambda done, k=key, s=shared: self._finished(k, s))
        else:
            self.metrics["coalesced"] += 1
        shared.subscribers += 1
        try:
            async with asyncio.timeout(deadline_seconds):
                result = copy.deepcopy(await asyncio.shield(shared.task))
                result.setdefault("pureline_timings", {})["cache_state"] = (
                    "coalesced" if coalesced else "worker-hit" if result.get("cache_hit") else "miss")
                return result
        except asyncio.TimeoutError as error:
            self.metrics["subscriber_timeouts"] += 1
            raise InspectionTimeout() from error
        finally:
            shared.subscribers -= 1
            if shared.subscribers == 0 and not shared.task.done():
                # No surviving flow owns this work. Reap its worker/descendants
                # before considering the process slot reusable.
                shared.task.cancel()
                await asyncio.gather(shared.task, return_exceptions=True)

    def _finished(self, key, shared):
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
        while self.cache and (self.cache_bytes + size > self.cache_limit
                              or len(self.cache) >= self.cache_entries):
            _, (_, removed, _) = self.cache.popitem(last=False)
            self.cache_bytes -= removed
            self.metrics["parent_cache_evictions"] += 1
        self.cache[key] = (time.monotonic() + self.cache_seconds, size, encoded)
        self.cache_bytes += size
        self.metrics["parent_cache_bytes"] = self.cache_bytes
        self.metrics["peak_parent_cache_bytes"] = max(
            self.metrics["peak_parent_cache_bytes"], self.cache_bytes)

    async def _inspect_once(self, content, mime_type, *, timeout=None):
        if self.closed:
            raise InspectionFailure("worker-pool-closed")
        deadline_seconds = self.timeout if timeout is None else min(self.timeout, timeout)
        if deadline_seconds <= 0:
            self.metrics["timed_out"] += 1
            raise InspectionTimeout()
        if self.admitted >= self.capacity:
            self.metrics["capacity_rejections"] += 1
            raise QueueCapacityExceeded()
        # Admission is atomic on the event loop: do not await before incrementing.
        self.admitted += 1
        inspection_task = asyncio.current_task()
        self._inspection_tasks.add(inspection_task)
        self.metrics["admitted"] += 1
        self.metrics["peak_admitted"] = max(self.metrics["peak_admitted"], self.admitted)
        worker = None
        started = asyncio.get_running_loop().time()
        try:
            async with asyncio.timeout(deadline_seconds):
                worker = await self.available.get()
                acquired = asyncio.get_running_loop().time()
                queue_ms = round((acquired - started) * 1000, 3)
                self.metrics["active"] += 1
                self.metrics["peak_active"] = max(self.metrics["peak_active"], self.metrics["active"])
                result = await worker.exchange({
                    "body": base64.b64encode(content).decode("ascii"), "mime": mime_type,
                })
                worker_ms = round((asyncio.get_running_loop().time() - acquired) * 1000, 3)
                result["pureline_timings"] = {"pool_wait_ms": queue_ms, "worker_ms": worker_ms}
                self.metrics["pool_wait_ms_total"] += queue_ms
                self.metrics["worker_ms_total"] += worker_ms
            self.metrics["completed"] += 1
            return result
        except asyncio.TimeoutError as error:
            self.metrics["timed_out"] += 1
            if worker is not None:
                await worker.stop()
            raise InspectionTimeout() from error
        except asyncio.CancelledError:
            self.metrics["cancelled"] += 1
            if worker is not None:
                await worker.stop()
            raise
        except Exception as error:
            self.metrics["failed"] += 1
            if worker is not None:
                await worker.stop()
            if isinstance(error, InspectionFailure):
                raise
            raise InspectionFailure("worker-transport-failure") from error
        finally:
            if worker is not None:
                self.metrics["active"] -= 1
                if not self.closed:
                    if worker.process is not None and worker.process.returncode is None and not worker.poisoned and worker.ready_info:
                        self.available.put_nowait(worker)
                    else:
                        self._schedule_recovery(worker)
            self.admitted -= 1
            self._inspection_tasks.discard(inspection_task)
            self.metrics["last_elapsed_ms"] = round(
                (asyncio.get_running_loop().time() - started) * 1000
            )

    async def close(self):
        self.closed = True
        for worker in self.workers:
            worker.closed = True
        tasks = (set(self._recoveries.values()) | self._inspection_tasks | self._warming_tasks
                 | {shared.task for shared in tuple(self.inflight.values())})
        tasks.discard(asyncio.current_task())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._recoveries.clear()
        self._unavailable.clear()
        self._retry_after.clear()
        self.metrics["recovering"] = 0
        self.metrics["unavailable_workers"] = 0
        self.cache.clear()
        self.cache_bytes = 0
        self.metrics["parent_cache_bytes"] = 0
        await asyncio.gather(*(worker.stop() for worker in self.workers))

    def close_now(self):
        # mitmproxy calls done() after its event loop has terminated.
        self.closed = True
        for task in (set(self._recoveries.values()) | self._inspection_tasks | self._warming_tasks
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
