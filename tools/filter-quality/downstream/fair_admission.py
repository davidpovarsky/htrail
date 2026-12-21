"""Payload-free, round-robin admission before image downloads begin.

All methods run on one event loop. A slot is owned by a flow ID, so timeout,
disconnect and completion can release it idempotently even when they race.
Only ephemeral connection IDs are used for fairness; none are logged.
"""
from __future__ import annotations

import asyncio
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass
import math
import time

BODYLESS_KEY = "pureline_bodyless_request"
TERMINAL_KEY = "pureline_safe_terminal"


class AdmissionFailure(RuntimeError):
    reason = "image-admission-unavailable"


class AdmissionFull(AdmissionFailure):
    reason = "image-admission-full"


class AdmissionTimeout(AdmissionFailure):
    reason = "image-admission-timeout"


class AdmissionCancelled(AdmissionFailure):
    reason = "image-admission-cancelled"


@dataclass
class _Waiter:
    flow_id: str
    owner: str
    future: asyncio.Future
    enqueued: float
    deadline: float


class FairAdmission:
    def __init__(self, capacity: int, *, maximum_waiters: int = 256):
        if not 1 <= capacity <= 64 or not 1 <= maximum_waiters <= 1024:
            raise ValueError("invalid-admission-bounds")
        self.capacity = capacity
        self.maximum_waiters = maximum_waiters
        self.active = {}
        self.pending = {}
        self.owners = OrderedDict()
        self.metrics = Counter()
        self.closed = False

    def _record_active(self):
        self.metrics["active"] = len(self.active)
        self.metrics["waiting"] = len(self.pending)
        self.metrics["peak_active"] = max(self.metrics["peak_active"], len(self.active))
        self.metrics["peak_waiting"] = max(self.metrics["peak_waiting"], len(self.pending))

    def _drain(self):
        while not self.closed and self.owners and len(self.active) < self.capacity:
            owner, queue = self.owners.popitem(last=False)
            waiter = queue.popleft()
            if queue:
                self.owners[owner] = queue
            self.pending.pop(waiter.flow_id, None)
            if waiter.future.done():
                continue
            if time.monotonic() >= waiter.deadline:
                self.metrics["timed_out"] += 1
                waiter.future.set_exception(AdmissionTimeout())
                continue
            self.active[waiter.flow_id] = owner
            waited = max(0, round((time.monotonic() - waiter.enqueued) * 1000))
            self.metrics["admitted"] += 1
            self.metrics["wait_ms_total"] += waited
            self.metrics["wait_ms_max"] = max(self.metrics["wait_ms_max"], waited)
            waiter.future.set_result(waited)
        self._record_active()

    def try_acquire(self, flow_id: str, owner: str) -> bool:
        if flow_id in self.active:
            return True
        if self.closed or self.pending or len(self.active) >= self.capacity:
            return False
        self.active[flow_id] = owner
        self.metrics["admitted"] += 1
        self._record_active()
        return True

    async def acquire(self, flow_id: str, owner: str, *, timeout: float, deadline: float | None = None) -> int:
        if self.closed:
            raise AdmissionCancelled()
        if flow_id in self.active:
            return 0
        if flow_id in self.pending:
            raise ValueError("duplicate-admission-flow")
        if len(self.pending) >= self.maximum_waiters:
            self.metrics["full"] += 1
            raise AdmissionFull()
        now = time.monotonic()
        if type(timeout) not in (int, float) or not math.isfinite(timeout):
            raise ValueError("invalid-admission-timeout")
        if deadline is not None and (type(deadline) not in (int, float) or not math.isfinite(deadline)):
            raise ValueError("invalid-admission-deadline")
        expires = min(now + timeout, deadline) if deadline is not None else now + timeout
        if expires <= now:
            raise AdmissionTimeout()
        future = asyncio.get_running_loop().create_future()
        waiter = _Waiter(flow_id, owner, future, now, expires)
        self.pending[flow_id] = waiter
        self.owners.setdefault(owner, deque()).append(waiter)
        self._record_active()
        self._drain()
        try:
            async with asyncio.timeout_at(expires):
                waited = await asyncio.shield(future)
            # A reset may release a granted slot before its coroutine resumes.
            # Never resurrect that lease or begin an unowned origin download.
            if self.active.get(flow_id) != owner:
                raise AdmissionCancelled()
            # A grant scheduled before expiry must not revive the request if
            # this coroutine resumes after its immutable dispatch boundary.
            if time.monotonic() >= expires:
                self.metrics["timed_out"] += 1
                raise AdmissionTimeout()
            return waited
        except asyncio.TimeoutError as error:
            self.metrics["timed_out"] += 1
            self.cancel(flow_id, notify=False)
            raise AdmissionTimeout() from error
        except BaseException:
            self.cancel(flow_id, notify=False)
            raise

    def release(self, flow_id: str):
        if self.active.pop(flow_id, None) is not None:
            self.metrics["released"] += 1
        self._drain()

    def cancel(self, flow_id: str, *, notify: bool = True):
        waiter = self.pending.pop(flow_id, None)
        if waiter is not None:
            queue = self.owners.get(waiter.owner)
            if queue is not None:
                queue.remove(waiter)
                if not queue:
                    self.owners.pop(waiter.owner, None)
            if not waiter.future.done():
                if notify:
                    waiter.future.set_exception(AdmissionCancelled())
                else:
                    waiter.future.cancel()
            self.metrics["cancelled"] += 1
        self.release(flow_id)

    def cancel_owner(self, owner: str):
        flow_ids = [key for key, value in self.active.items() if value == owner]
        flow_ids += [key for key, value in self.pending.items() if value.owner == owner]
        for key in flow_ids:
            self.cancel(key)

    def close(self):
        self.closed = True
        for key in tuple(self.pending):
            self.cancel(key)
        for key in tuple(self.active):
            self.release(key)
