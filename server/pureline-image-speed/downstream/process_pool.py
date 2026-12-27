"""Bounded Linux model workers with queue-inclusive deadlines and hard cancel."""
from __future__ import annotations
import asyncio
import base64
import copy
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


class InspectionRejected(InspectionFailure):
    """A complete framed failure is a fail-closed verdict, not a broken pipe."""
    reason = "worker-pipeline-failure"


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

    async def start(self):
        if self.process is not None:
            if self.poisoned:
                # Never exceed the slot's process limit while an old process is
                # still awaiting termination (for example, uninterruptible I/O).
                await self.process.wait()
                self.process = None
            elif self.process.returncode is None:
                return
        environment = os.environ.copy()
        environment.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
                           PYTHONDONTWRITEBYTECODE="1", PURELINE_WORKER_SLOT=str(self.slot))
        spawning = asyncio.create_task(asyncio.create_subprocess_exec(
            *self.command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True, env=environment,
        ))
        try:
            self.process = await asyncio.shield(spawning)
        except asyncio.CancelledError:
            # Retain ownership even if cancellation races process creation.
            self.process = await spawning
            self.kill_now()
            raise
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
        if not isinstance(result, dict):
            raise InspectionFailure("worker-protocol-invalid")
        if result.get("ok") is False and isinstance(result.get("error"), str):
            raise InspectionRejected("worker-pipeline-failure")
        if result.get("ok") is not True or not isinstance(result.get("outcome"), dict):
            raise InspectionFailure("worker-protocol-invalid")
        return result["outcome"]

    def kill_now(self):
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


class BoundedProcessPool:
    def __init__(self, command, *, workers=2, queued=8, timeout=18.0,
                 coalesce=True, result_cache_bytes=16 * 1024 * 1024,
                 result_cache_entries=128, result_cache_seconds=300.0):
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
        starts = [asyncio.create_task(worker.start()) for worker in self.workers]
        try:
            async with asyncio.timeout(timeout):
                await asyncio.gather(*starts)
        except BaseException:
            for task in starts:
                task.cancel()
            await asyncio.gather(*starts, return_exceptions=True)
            await self.close()
            raise

    def _pop_cached(self, key):
        entry = self.cache.pop(key)
        if (isinstance(entry, tuple) and len(entry) == 4
                and type(entry[0]) in (int, float) and type(entry[1]) is int
                and isinstance(entry[2], bytes) and len(entry[2]) == entry[1]
                and isinstance(entry[3], tuple) and entry[3][:2] == (key, entry[0])):
            self.cache_bytes -= entry[1]
        else:
            # A damaged size cannot tell us how many bytes were originally charged.
            self.cache_bytes = sum(len(row[2]) for row in self.cache.values()
                                   if isinstance(row, tuple) and len(row) >= 3 and isinstance(row[2], bytes))
            entry = None
        self.metrics["parent_cache_bytes"] = self.cache_bytes
        return entry

    async def inspect(self, content, mime_type, *, timeout=None):
        if not self.coalesce:
            return await self._inspect_once(content, mime_type, timeout=timeout)
        if self.closed:
            raise InspectionFailure("worker-pool-closed")
        deadline_seconds = self.timeout if timeout is None else min(self.timeout, timeout)
        if deadline_seconds <= 0:
            self.metrics["timed_out"] += 1
            raise InspectionTimeout()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + deadline_seconds

        def check_deadline():
            # The timeout callback cannot run during hashing, decoding or copying.
            if loop.time() >= deadline:
                self.metrics["subscriber_timeouts"] += 1
                raise InspectionTimeout()

        # Content identity, MIME and this immutable pool/runtime instance form
        # the key. URLs, validators and client-supplied hashes are never trusted.
        key = (hashlib.sha256(content).digest(), mime_type.lower().strip())
        cached = self._pop_cached(key) if key in self.cache else None
        if cached is not None:
            expires, size, value, integrity = cached
            # Valid JSON can still be a damaged verdict or belong to another cache key.
            result = None
            if (expires > time.monotonic()
                    and integrity == (key, expires, hashlib.sha256(value).digest())):
                result = json.loads(value)
            if result is not None and expires > time.monotonic():
                self.cache[key] = cached
                self.cache_bytes += size
                self.metrics["parent_cache_bytes"] = self.cache_bytes
                check_deadline()
                self.metrics["parent_cache_hits"] += 1
                result["cache_hit"] = True
                result["pureline_timings"] = {"pool_wait_ms": 0, "worker_ms": 0,
                                               "cache_state": "parent-hit"}
                return result
        check_deadline()
        shared = self.inflight.get(key)
        while shared is not None and shared.subscribers == 0:
            # The last subscriber is reaping this worker. Wait without inheriting
            # its cancellation or spending a second slot on the same image.
            await asyncio.wait((shared.task,), timeout=deadline - loop.time())
            check_deadline()
            if self.closed:
                raise InspectionFailure("worker-pool-closed")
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
            async with asyncio.timeout_at(deadline):
                result = copy.deepcopy(await asyncio.shield(shared.task))
                check_deadline()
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
            self._pop_cached(next(iter(self.cache)))
            self.metrics["parent_cache_evictions"] += 1
        expires = time.monotonic() + self.cache_seconds
        integrity = (key, expires, hashlib.sha256(encoded).digest())
        self.cache[key] = (expires, size, encoded, integrity)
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
        except InspectionRejected:
            # Preserve the healthy framed worker; caller still receives a safe
            # replacement and no failure is inserted into the cache.
            self.metrics["failed"] += 1
            self.metrics["pipeline_rejected"] += 1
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
                    self.available.put_nowait(worker)
            self.admitted -= 1
            self.metrics["last_elapsed_ms"] = round(
                (asyncio.get_running_loop().time() - started) * 1000
            )

    async def close(self):
        self.closed = True
        for shared in tuple(self.inflight.values()):
            shared.task.cancel()
        await asyncio.gather(*(shared.task for shared in tuple(self.inflight.values())),
                             return_exceptions=True)
        self.cache.clear()
        self.cache_bytes = 0
        self.metrics["parent_cache_bytes"] = 0
        await asyncio.gather(*(worker.stop() for worker in self.workers))

    def close_now(self):
        # mitmproxy calls done() after its event loop has terminated.
        self.closed = True
        self.cache.clear()
        self.cache_bytes = 0
        self.metrics["parent_cache_bytes"] = 0
        for worker in self.workers:
            worker.kill_now()
