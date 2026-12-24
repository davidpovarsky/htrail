"""Admit the images the reader is looking at now before the ones scrolled past.

The proxy cannot see the scroll position. Browsers ask for a screen of images in
one burst, so requests are grouped into waves and the newest wave goes first.
Inside a wave the page order is kept, because browsers ask from the top down.
"""
from __future__ import annotations

import time

from downstream.fair_admission import FairAdmission

WAVE_GAP_SECONDS = 0.3
WAVE_SPAN_SECONDS = 1.0
# One grant in this many goes to the oldest waiter. Without it, an endless scroll
# would leave the first images waiting until they time out into placeholders.
OLDEST_EVERY = 4


class Waves:
    """Number bursts by their start time, so numbers stay ordered across restarts."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.current = 0
        self.started = self.last = float("-inf")

    def next(self):
        now = self.clock()
        if now - self.last > WAVE_GAP_SECONDS or now - self.started > WAVE_SPAN_SECONDS:
            self.started = now
            self.current = max(self.current + 1, int(now * 1000))
        self.last = now
        return self.current

    def page_opened(self):
        """Images of a newly opened page never join the wave of the previous page."""
        self.last = float("-inf")


class ScrollAdmission(FairAdmission):
    def __init__(self, capacity, *, maximum_waiters=256, waves=None):
        super().__init__(capacity, maximum_waiters=maximum_waiters)
        self.waves = waves or Waves()
        self.wave_of = {}
        self.grants = 0

    def wave(self, flow_id):
        return self.wave_of.get(flow_id, self.waves.current)

    async def acquire(self, flow_id, owner, *, timeout):
        self.wave_of[flow_id] = self.waves.next()
        try:
            return await super().acquire(flow_id, owner, timeout=timeout)
        except BaseException:
            self.wave_of.pop(flow_id, None)
            raise

    def release(self, flow_id):
        self.wave_of.pop(flow_id, None)
        super().release(flow_id)

    def _choose(self):
        # `pending` keeps arrival order, and max() returns the first of equals.
        self.grants += 1
        if self.grants % OLDEST_EVERY == 0:
            return next(iter(self.pending.values()))
        return max(self.pending.values(), key=lambda w: self.wave_of.get(w.flow_id, 0))

    def _drain(self):
        while not self.closed and self.pending and len(self.active) < self.capacity:
            waiter = self._choose()
            del self.pending[waiter.flow_id]
            queue = self.owners[waiter.owner]
            queue.remove(waiter)
            if not queue:
                del self.owners[waiter.owner]
            if waiter.future.done():
                continue
            self.active[waiter.flow_id] = waiter.owner
            waited = max(0, round((time.monotonic() - waiter.enqueued) * 1000))
            self.metrics["admitted"] += 1
            self.metrics["wait_ms_total"] += waited
            self.metrics["wait_ms_max"] = max(self.metrics["wait_ms_max"], waited)
            waiter.future.set_result(waited)
        self._record_active()
