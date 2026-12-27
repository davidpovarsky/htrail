"""Talk to the local Modal relay from the proxy's event loop, without helper processes.

The helper processes only copied bytes, limited the page to four images at a time,
and had to be restarted (about half a second) for every image the browser cancelled.
Closing a socket cancels the same work at once.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from contextvars import ContextVar
from pathlib import Path
from types import SimpleNamespace

from downstream.process_pool import BoundedProcessPool, InspectionRejected

BACKEND = "modal-t4-v6-opt"
MAX_RESPONSE = 32 * 1024 * 1024
RETRY_SECONDS = .5
MAX_DROPPED_CALLS = 3
WAVE = ContextVar("pureline_wave", default=0)


async def relay_request(path, token, body=b"", mime=None, wave=0, method="POST"):
    port = int(os.environ.get("PURELINE_RELAY_PORT", "18220"))
    reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=1024 * 1024)
    try:
        head = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1", f"X-Pureline-Token: {token}",
                f"Content-Length: {len(body)}", f"X-Pureline-Wave: {int(wave)}", "Connection: close"]
        if mime is not None:
            # The origin controls this value; a line break would forge relay headers.
            if not mime.isascii() or not mime.isprintable():
                raise ValueError("invalid image type")
            head.append(f"X-Image-Mime: {mime}")
        writer.write("\r\n".join(head).encode("ascii") + b"\r\n\r\n")
        writer.write(body)
        await writer.drain()
        raw = await reader.readuntil(b"\r\n\r\n")
        lines = raw.decode("latin1").split("\r\n")
        headers = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
        length = int(headers.get("content-length", "-1"))
        if lines[0].split(" ")[1] != "200" or not 0 < length <= MAX_RESPONSE:
            raise ValueError("relay response invalid")
        return json.loads(await reader.readexactly(length))
    finally:
        # abort, not close: the relay must see at once that nobody is waiting.
        writer.transport.abort()


class RelayAway(InspectionRejected):
    """The relay is restarting; it has not judged the image."""

    def __init__(self, dropped):
        super().__init__("worker-pipeline-failure")
        self.dropped = dropped


class RelaySlot:
    """The worker interface of BoundedProcessPool, with a connection per image."""

    def __init__(self, token):
        self.token = token
        self.poisoned = False
        self.ready_info = None
        self.process = None
        self.engine = None
        self.app = None

    async def start(self):
        if self.ready_info is not None:
            return
        health = await relay_request("/health", self.token, method="GET")
        if health.get("ready") is not True or health.get("backend") != BACKEND:
            raise RuntimeError("backend not ready")
        self.ready_info = {"ready": True, "providers": {"execution": ["CUDAExecutionProvider"]}}
        self.process = SimpleNamespace(pid=os.getpid(), returncode=None)

    async def exchange(self, content, mime, wave):
        try:
            value = await relay_request("/filter", self.token, content, mime, wave)
            out = value["outcome"]
            if (value.get("ok") is not True or value.get("backend") != BACKEND
                    or out["content_hash"] != hashlib.sha256(content).hexdigest()):
                raise ValueError("unverified result")
            self.engine = value.get("engine")
            self.app = value.get("app")
        except (ConnectionError, EOFError) as error:
            raise RelayAway(not isinstance(error, ConnectionRefusedError)) from error
        except (OSError, ValueError, KeyError, IndexError, TypeError,
                asyncio.LimitOverrunError) as error:
            raise InspectionRejected("worker-pipeline-failure") from error
        out["remote_timings"] = {k: value[k] for k in ("model_ms", "rpc_ms", "relay_queue_ms", "batch_size")
                                 if k in value}
        return out

    async def stop(self):
        pass

    def kill_now(self):
        self.process = None


class RelayPool(BoundedProcessPool):
    def __init__(self, token_path, *, slots, timeout, store=None, expected_app=None, expected_engine=None, **cache):
        super().__init__(("relay",), workers=1, queued=0, timeout=timeout, **cache)
        token = Path(token_path).read_text().strip()
        self.workers = [RelaySlot(token) for _ in range(slots)]
        self.available = asyncio.Queue(maxsize=slots)
        for worker in self.workers:
            self.available.put_nowait(worker)
        self.capacity = slots
        self.expected_app = expected_app
        self.expected_engine = expected_engine
        self.store = store
        self._engine = None
        self.cache_generation = None

    @property
    def engine(self):
        return self._engine

    @engine.setter
    def engine(self, value):
        if value != self._engine:
            self.cache.clear()
            self.cache_bytes = self.metrics["parent_cache_bytes"] = 0
            self._engine = value
            self.cache_generation = object() if value else None

    async def stored(self, content, mime_type):
        """An earlier answer of the current engine, or None."""
        generation = self.cache_generation
        known = self.store and await self.store.get(self.engine, content, mime_type)
        if not known or generation is not self.cache_generation:
            return None
        self.metrics["store_hits"] += 1
        known["cache_hit"] = True
        known["pureline_timings"] = {"pool_wait_ms": 0, "worker_ms": 0}
        return known

    def observe(self, app, engine, generation):
        if ((self.expected_app and (app != self.expected_app or not engine))
                or (self.expected_engine and engine != self.expected_engine)):
            self.engine = None
            raise InspectionRejected("unexpected-engine")
        # A late reply must neither restore the previous engine nor release an old allow.
        if generation is not self.cache_generation and engine != self.engine:
            raise InspectionRejected("obsolete-engine")
        self.engine = engine

    async def inspect(self, content, mime_type, *, timeout=None):
        result = await super().inspect(content, mime_type, timeout=timeout)
        # A coalesced subscriber can wake after another task has seen a switch.
        if result.pop("_engine", None) != self.engine:
            raise InspectionRejected("obsolete-engine")
        return result

    async def inspect_frame(self, content, mime_type, wave, *, remember=False):
        """Judge one video frame outside the image places and the answer cache.

        Frames never repeat, so caching them would push the page's images out, and
        taking image places would turn images into placeholders on a full page.
        The caller limits how many frames run at once. Pictures written into a page
        do repeat: `remember` uses the store on disk for them.
        """
        result = await self.stored(content, mime_type) if remember else None
        if result is None:
            # Its own slot: calls overlap, and each must report its own engine.
            slot = RelaySlot(self.workers[0].token)
            generation = self.cache_generation
            result = await slot.exchange(content, mime_type, wave)
            self.observe(slot.app, slot.engine, generation)
            if remember and self.store is not None:
                self.store.put(slot.engine, content, mime_type, result)
        return result

    async def warm_up(self, timeout=60.0):
        async with asyncio.timeout(timeout):
            for worker in self.workers:
                await worker.start()
            try:
                value = await relay_request("/engine", self.workers[0].token, method="GET")
                self.observe(value.get("app"), value.get("engine"), self.cache_generation)
            except (OSError, ValueError, EOFError, AttributeError):
                self.engine = None  # Learned from the first answer instead.

    async def _exchange_after_restart(self, worker, content, mime_type):
        """Wait for a restarting relay, with the image still withheld.

        Every restart takes the relay away for several seconds. Failing at once
        turned all images of an open page black. The caller's timeout ends this.
        """
        dropped = 0
        while True:
            try:
                return await worker.exchange(content, mime_type, WAVE.get())
            except RelayAway as away:
                # An image that breaks the relay itself must not do so forever.
                dropped += away.dropped
                if dropped >= MAX_DROPPED_CALLS:
                    raise
                self.metrics["relay_retries"] += 1
                await asyncio.sleep(RETRY_SECONDS)

    async def _inspect_once(self, content, mime_type, *, timeout=None):
        # A slot per admitted image, so ordering happens only in the relay queue.
        # A slot has no state to repair after a failure or a cancellation.
        worker = await self.available.get()
        self.metrics["active"] += 1
        started = asyncio.get_running_loop().time()
        try:
            known = await self.stored(content, mime_type)
            if known is not None:
                return dict(known, _engine=self.engine)
            generation = self.cache_generation
            async with asyncio.timeout(self.timeout):
                result = await self._exchange_after_restart(worker, content, mime_type)
            self.observe(worker.app, worker.engine, generation)
            if self.store is not None:
                self.store.put(worker.engine, content, mime_type, result)
            result["_engine"] = worker.engine
            result["pureline_timings"] = {
                "pool_wait_ms": 0,
                "worker_ms": round((asyncio.get_running_loop().time() - started) * 1000, 3)}
            self.metrics["completed"] += 1
            return result
        except asyncio.CancelledError:
            self.metrics["cancelled"] += 1
            raise
        finally:
            self.metrics["active"] -= 1
            if not self.closed:
                self.available.put_nowait(worker)

    def close_now(self):
        super().close_now()
        if self.store is not None:
            self.store.close()
