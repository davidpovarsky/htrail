"""Local gateway and real bounded relay, with only the remote engine replaced."""
import asyncio
from collections import Counter
import hashlib
from pathlib import Path
import threading
import time

import pytest

import gateway


def test_cancel_only_last_waiter_and_keep_sent_places():
    async def run():
        sent = []
        hold = asyncio.Event()

        async def judge(body):
            sent.append(body)
            await hold.wait()
            if body == b"gone":
                raise ConnectionError
            return "allow"

        gate = gateway.Gateway(judge, "test")
        gate.places = asyncio.Semaphore(1)
        first, left, shared, kept = [asyncio.create_task(gate.classify(b))
                                     for b in (b"gone", b"unused", b"same", b"same")]
        while not sent:
            await asyncio.sleep(0)
        for t in (first, left, shared):
            t.cancel()
        await asyncio.gather(first, left, shared, return_exceptions=True)
        assert sent == [b"gone"] and gate.places.locked()
        hold.set()
        assert await kept == "allow"
        assert await gate.classify(b"same") == "allow"
        assert sent == [b"gone", b"same"] and not gate.waiters and not gate.sent
        assert await gate.classify(b"unused") == "allow"

    asyncio.run(run())


def test_waiting_on_slow_engine_has_one_bounded_retry(monkeypatch):
    monkeypatch.setattr(gateway, "FRAME_SECONDS", .02)

    async def run():
        attempts = []

        async def judge(body):
            attempts.append(time.monotonic())
            await asyncio.Event().wait()

        gate = gateway.Gateway(judge, "test")
        with pytest.raises(TimeoutError):
            await gate.classify(b"late")
        assert len(attempts) == 2 and attempts[1] - attempts[0] >= .49
        assert not gate.places.locked()

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["slow", "failed", "partial", "incomplete", "restart"])
def test_gateway_and_relay_limits(monkeypatch, mode):
    root = Path(__file__).resolve().parents[2]
    for path in ("server/pureline-relay-recovery", "server/pureline-image-speed", "tools/filter-quality"):
        monkeypatch.syspath_prepend(str(root / path))
    from test_cold_start import relay
    from downstream.relay_pool import RelaySlot

    attempts, events = Counter(), Counter()
    hold = threading.Event()
    sizes = []
    lock = threading.Lock()

    def remote(items):
        # One outage ends before any retry, independent of how the relay pairs pictures.
        with lock:
            restarting = mode == "restart" and not attempts
            sizes.append(len(items))
            attempts.update(body for body, _, _ in items)
        if mode == "failed" or restarting:
            raise ConnectionError
        rows = []
        for body, _, _ in items:
            decision = dict(action="allow", modelEvidenceComplete=mode != "incomplete")
            rows.append(dict(ok=True, backend=relay.BACKEND, model_ms=1,
                             outcome=dict(content_hash=hashlib.sha256(body).hexdigest(), decision=decision)))
        if mode == "partial":
            rows.pop()
        return dict(backend=relay.BACKEND, rows=rows)

    def record(event, **fields):
        events[event, fields.get("reason")] += 1

    monkeypatch.setattr(relay, "emit", record)
    batch = relay.Batcher(remote, ready=lambda: hold.wait(15))
    batch.last_ok = float("-inf")
    monkeypatch.setattr(relay, "BATCHER", batch, raising=False)
    server = relay.BoundedHTTP(("127.0.0.1", 0), relay.Handler)
    monkeypatch.setenv("PURELINE_RELAY_PORT", str(server.server_port))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    async def run():
        gate = gateway.Gateway(gateway.relay_classifier(relay.TOKEN), "test")
        count = gateway.PARALLEL
        assert count in (3, 4)
        pages = 30 if mode == "slow" else 0  # 28 stills and two web frames
        tasks = [asyncio.create_task(gate.classify(bytes([i]))) for i in range(2 * count)]
        page = [asyncio.create_task(RelaySlot(relay.TOKEN).exchange(bytes([100+i]), "image/jpeg", 1))
                for i in range(pages)]
        async with asyncio.timeout(10):
            while len(batch.waiting) < count + pages:
                await asyncio.sleep(.01)
        assert len(batch.waiting) == count + pages < relay.MAX_WAITING
        assert batch.healthy() and relay.watchdog_status(batch, 0) is None
        assert relay.SLOTS.acquire(blocking=False)
        relay.SLOTS.release()
        hold.set()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*page)
        if mode in ("slow", "restart"):
            assert results == ["allow"] * len(tasks)
        else:
            assert all(isinstance(x, Exception) for x in results)
        assert len(attempts) == len(tasks) + pages and max(attempts.values()) <= 2
        if mode == "restart":
            assert max(attempts.values()) == 2
        assert max(sizes) == 2 and not batch.waiting
        assert not any(reason in ("Full", "TimeoutError", "RemoteDeadlineExceeded") for _, reason in events)
        assert batch.healthy() and relay.watchdog_status(batch, 0) is None

    try:
        asyncio.run(run())
    finally:
        hold.set()
        server.shutdown()
        server.server_close()


def test_places_override_is_bounded(monkeypatch):
    import runpy

    for value, expected in ((None, 4), ("3", 3), ("4", 4), ("12", 3), ("invalid", 3)):
        if value is None:
            monkeypatch.delenv("PURELINE_VIDEO_PLACES", raising=False)
        else:
            monkeypatch.setenv("PURELINE_VIDEO_PLACES", value)
        assert runpy.run_path(gateway.__file__)["PARALLEL"] == expected


def test_interrupted_fragment_probe_is_not_an_index():
    from types import SimpleNamespace

    async def run():
        gate = gateway.Gateway(None, "test")
        gate.index["file"] = {1: SimpleNamespace(samples=[])}
        entered = asyncio.Event()

        async def read(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

        gate.part = read
        probe = asyncio.create_task(gate.fragments("file", {}, 0))
        await entered.wait()
        while_reading = gate.indexed("file")
        probe.cancel()
        with pytest.raises(asyncio.CancelledError):
            await probe
        assert not gate.indexed("file") and not while_reading

    asyncio.run(run())


def test_disconnect_preserves_whole_video_decision():
    from aiohttp.test_utils import make_mocked_request

    async def run():
        sent, answer = asyncio.Event(), asyncio.Event()

        async def judge(body):
            sent.set()
            await answer.wait()
            return "blur"

        gate = gateway.Gateway(judge, "test")
        gate.limit.current = lambda: dict(enabled=True, share=0.5, at_least=1)

        async def media(*args):
            await gate.judge_for("clip")(b"frame", 0)

        gate.media = media
        request = make_mocked_request("GET", "/clip", headers={gateway.TOKEN_HEADER: "test"})
        handler = asyncio.create_task(gate.serve(request))
        await asyncio.wait_for(sent.wait(), 5)
        handler.cancel()
        await asyncio.sleep(0)
        answer.set()
        with pytest.raises(asyncio.CancelledError):
            await handler
        await asyncio.gather(*gate.verdicts.values())
        assert gate.limit.closed("clip")
        assert not gate.sent and not gate.waiters

    asyncio.run(run())


def test_failed_fragment_probe_is_not_an_index():
    async def run():
        gate = gateway.Gateway(None, "test")

        async def failed(*args, **kwargs):
            raise gateway.Unsupported("origin without ranges")

        gate.part = failed
        await gate.fragments("file", {}, 0)
        assert "file" not in gate.parts

    asyncio.run(run())


def test_shared_refusal_counts_each_video_and_moment_once():
    async def run():
        sent, answer = asyncio.Event(), asyncio.Event()
        calls = []

        async def judge(body):
            calls.append(body)
            sent.set()
            await answer.wait()
            return "blur"

        gate = gateway.Gateway(judge, "test")
        gate.limit.current = lambda: dict(enabled=True, share=.5, at_least=2)
        jobs = [asyncio.create_task(gate.judge_for(video)(b"same", pts))
                for video, pts in [("a", 0), ("a", 0), ("a", 1), ("b", 0)]]
        await sent.wait()
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        answer.set()
        await asyncio.gather(*gate.verdicts.values())
        assert gate.limit.closed("a") and not gate.limit.closed("b")
        assert gate.limit.videos["b"][0] == {0}
        assert await gate.judge_for("b")(b"same", 1) == "blur"
        assert gate.limit.closed("b") and calls == [b"same"]
        assert not gate.moments

    asyncio.run(run())


def test_short_fragment_header_stays_retryable():
    async def run():
        gate = gateway.Gateway(None, "test")

        async def short(*args, **kwargs):
            return b"\0\0\0\x20"

        gate.part = short
        await gate.fragments("file", {}, 0)
        assert "file" not in gate.parts

    asyncio.run(run())


def sidx(count, nested=False):
    row = ((1000 | (1 << 31 if nested else 0)).to_bytes(4, "big")) + bytes(8)
    body = bytes(12) + bytes(8) + bytes(2) + count.to_bytes(2, "big") + row * count
    return (len(body) + 8).to_bytes(4, "big") + b"sidx" + body


@pytest.mark.parametrize("before", [0, 65_536, 70_000])
@pytest.mark.parametrize("count", [3, 5458, 5459, 20_000])
def test_long_lists_are_read_in_full(count, before):
    """A list over 64 KB was taken for a cut one, so videos of an hour and a half never played."""
    free = before.to_bytes(4, "big") + b"free" + bytes(before - 8) if before else b""
    file = free + sidx(count) + bytes(64)
    first = len(free) + len(sidx(count))

    async def run():
        gate, cut = gateway.Gateway(None, "test"), [True]

        async def part(address, headers, a, b, *, eof_ok=False):
            return (file[:first - 1] if cut[0] else file)[a:b + 1]
        gate.part = part
        await gate.fragments("file", {}, 0)
        assert "file" not in gate.parts  # a cut list is never final
        cut[0] = False
        await gate.fragments("file", {}, 0)
        assert len(gate.parts["file"]) == count
        assert gate.parts["file"][0] == (first, first + 999)
        assert gate.parts["file"][-1] == (first + 1000 * (count - 1), first + 1000 * count - 1)
    asyncio.run(run())


@pytest.mark.parametrize("probe", [
    sidx(3, nested=True), sidx(0), sidx(1)[:-12] + bytes(12),
    (gateway.INDEX + 1).to_bytes(4, "big") + b"sidx", b"\0\0\0\x08free", b"\0\0\0\x10moof", b"",
])
def test_only_a_complete_direct_list_maps_the_address(probe):
    async def run():
        gate = gateway.Gateway(None, "test")
        gate.index["file"] = {1: gateway.mp4_index.Track()}

        answer = probe

        async def part(address, headers, a, b, *, eof_ok=False):
            return answer  # Repeated free boxes exhaust the probe budget.
        gate.part = part
        await gate.fragments("file", {}, 0)
        assert "file" not in gate.parts and not gate.indexed("file")
        answer = sidx(3)
        await gate.fragments("file", {}, 0)
        assert gate.indexed("file") and len(gate.parts["file"]) == 3

    asyncio.run(run())


def test_only_a_proven_start_is_served():
    async def run():
        gate = gateway.Gateway(None, "test")
        moof = b"\0\0\0\x40moof\0\0\0\x10mfhd" + bytes(8)
        for head in (b"\0\0\0\x10abcd", b"\0\0\0\x01moof", b"\0\0\0\x08moof", b"\0\0\0\x10mdat", b"\0\0\0\0free",
                     b"\0\0\x10\0free", b"\0\0\0\x40moof" + bytes(16), b"\0\0\0\x40moof\0\0\0\x11mfhd" + bytes(8)):
            with pytest.raises(gateway.Unsupported):
                await gate.proven_start("file", {}, head + bytes(24 - len(head)), 100, 123, 1000)
        await gate.proven_start("file", {}, moof, 100, 5000, 9000)  # any end
        await gate.proven_start("file", {}, b"x", 0, 1, 9000)  # a file starts with a box

        calls, free = [], b"\0\0\0\x10free" + bytes(16)

        async def part(address, headers, a, b):
            calls.append((a, b))
            return free if a < 300 else moof

        gate.part = part
        with pytest.raises(gateway.Unsupported):
            await gate.proven_start("file", {}, free, 100, 5000, 9000)
        assert calls == [(at, at + 23) for at in range(116, 244, 16)]
        calls.clear()
        await gate.proven_start("file", {}, free, 268, 5000, 9000)  # reaches a real fragment in time
        assert len(calls) == 2
    asyncio.run(run())
