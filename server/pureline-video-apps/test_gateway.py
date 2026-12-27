"""The service against a local origin: whole files, ranges, late index, playlists and errors."""
import asyncio
import io
import json
import re
import subprocess

import av
import pytest
from aiohttp import ClientSession, web

import gateway
import mp4_index
from test_cleaner import FILES, RED, SOURCE, classify, look

FFMPEG = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", SOURCE, "-f", "lavfi", "-i", "sine=d=10", "-c:v", "libx264",
          "-pix_fmt", "yuv420p", "-c:a", "aac", "-g", "50", "-sc_threshold", "0"]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("site")
    subprocess.run([*FFMPEG, "-movflags", "+faststart", d / "a.mp4"], check=True)
    subprocess.run([*FFMPEG, d / "late.mp4"], check=True)
    subprocess.run([*FFMPEG, "-movflags", "+frag_keyframe+empty_moov+default_base_moof+global_sidx", d / "parts.mp4"], check=True)
    subprocess.run([*FFMPEG, "-hls_time", "2", "-hls_list_size", "0", d / "ts.m3u8"], check=True)
    subprocess.run([*FFMPEG, "-hls_time", "2", "-hls_list_size", "0", "-hls_segment_type", "fmp4", d / "f.m3u8"],
                   check=True, cwd=d)
    subprocess.run([*FFMPEG, "-c:v", "libx265", "-x265-params", "log-level=none:keyint=50", "-hls_time", "2",
                    "-hls_list_size", "0", d / "ts265.m3u8"], check=True)
    for n, extra in ("d", ["-use_template", "1"]), ("l", ["-use_template", "0"]):
        subprocess.run([*FFMPEG, "-f", "dash", "-seg_duration", "2", *extra, "-init_seg_name", n + "init$RepresentationID$.m4s",
                        "-media_seg_name", n + "seg$RepresentationID$-$Number%05d$.m4s", d / (n + ".mpd")], check=True)
    # Segments that start in the middle of a group need the one before them.
    subprocess.run([*FFMPEG, "-hls_time", "1.3", "-hls_flags", "split_by_time", "-hls_list_size", "0", d / "mid.m3u8"], check=True)
    (d / "x.txt").write_text("hello")
    return d


def drive(site, work, judge=classify, serve=None):
    async def main():
        gateway.ALLOW_PRIVATE = True

        async def origin(request):
            path = site / request.path.lstrip("/")
            if serve and (answer := await serve(request, path)) is not None:
                return answer
            return web.FileResponse(path) if path.is_file() else web.Response(status=404, text="gone")
        app = web.Application()
        app.router.add_get("/{p:.*}", origin)
        runners = []
        for a in (app, gateway.application(judge, "t")):
            runner = web.AppRunner(a, handler_cancellation=True)
            await runner.setup()
            s = web.TCPSite(runner, "127.0.0.1", 0)
            await s.start()
            runners.append((runner, s._server.sockets[0].getsockname()[1]))
        async with ClientSession() as client:
            async def get(path, **headers):
                fields = {"X-Pureline-Token": "t", "X-Pureline-Origin": f"http://127.0.0.1:{runners[0][1]}", **headers}
                async with client.get(f"http://127.0.0.1:{runners[1][1]}{path}",
                                      headers={k: v for k, v in fields.items() if v is not None}) as r:
                    return r.status, r.headers, await r.read()
            try:
                return await work(get)
            finally:
                for runner, _ in runners:
                    await runner.cleanup()
    return asyncio.run(main())


@pytest.mark.parametrize("name", ["a.mp4", "late.mp4", "parts.mp4"])
def test_whole_and_ranges_agree(site, name):
    data = (site / name).read_bytes()

    async def work(get):
        whole = (await get("/" + name))[2]
        parts, at, step = [], 0, len(data) // 7 + 1
        order = list(range(0, len(data), step))
        got = {}
        for at in [order[4], order[0], *order[5:], *order[1:4]]:
            status, headers, body = await get("/" + name, Range=f"bytes={at}-{at + step - 1}")
            assert status == 206
            assert headers["Content-Range"] == f"bytes {at}-{min(len(data), at + step) - 1}/{len(data)}"
            got[at] = body
        tail = await get("/" + name, Range=f"bytes={order[3]}-")
        return whole, b"".join(got[a] for a in order), tail[2], order[3]
    whole, joined, tail, at = drive(site, work)
    assert len(whole) == len(joined) == len(data)
    for out in (whole, joined, whole[:at] + tail):
        red, green, count = look(out)
        assert not red and count == 250 and [t for t in green if t < 2] and [t for t in green if t > 8.5]


async def timings(get):
    status, _, data = await get("/health?pieces=1", **{"X-Pureline-Origin": None})
    assert status == 200
    return json.loads(data)["pieces"]


@pytest.mark.parametrize("name", ["a.mp4", "late.mp4", "parts.mp4"])
def test_only_whole_pictures_inside_the_reply_count(site, name):
    with av.open(str(site / name)) as movie:
        packets = [p for p in movie.demux(video=0) if p.size]
    first, last = packets[62].pos + 1, packets[83].pos
    expected = sum(p.duration * p.time_base for p in packets[63:83]) * 1000

    async def work(get):
        assert (await get("/" + name))[0] == 200
        assert (await get("/" + name, Range=f"bytes={first}-{last}"))[0] == 206
        assert (await get("/" + name, Range=f"bytes={first}-{first + 1}"))[0] == 206
        rows = await timings(get)
        assert [row["media_ms"] for row in rows] == [10000, expected, None]
    drive(site, work)


def test_first_range_can_end_inside_movie_header(site):
    data = (site / "a.mp4").read_bytes()
    assert any(kind == b"moov" and at < 1024 < end for kind, at, end in mp4_index.children(data, 0, len(data)))
    status, _, body = drive(site, lambda get: get("/a.mp4", Range="bytes=0-1023"))
    assert status == 206 and body == data[:1024]


@pytest.fixture(scope="module")
def fragments(tmp_path_factory):
    path = tmp_path_factory.mktemp("ranges") / "parts.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=3",
                    "-c:v", "libx264", "-g", "24", "-sc_threshold", "0", "-movflags",
                    "+frag_keyframe+empty_moov+default_base_moof+global_sidx", path], check=True)
    data = path.read_bytes()
    boxes = list(mp4_index.children(data, 0, len(data)))
    _, body, end = next(box for box in boxes if box[0] == b"sidx")
    return data[:body - 8], data[body - 8:end], data[end:]


@pytest.mark.parametrize("mode", ["nested", "padding", "between", "unlisted", "direct"])
def test_fragment_range_never_returns_unjudged_pictures(tmp_path, fragments, mode):
    init, index, media = fragments
    if mode == "nested":
        index = index[:-36] + b"\x80" + index[-35:]  # first of three references points to another list
    if mode == "unlisted":
        index = b""
    padding = {"padding": 65536, "between": 52}.get(mode, 0)
    free = padding.to_bytes(4, "big") + b"free" + bytes(padding - 8) if padding else b""
    prefix = init + free + index
    data = prefix + media
    (tmp_path / "parts.mp4").write_bytes(data)
    boxes = list(mp4_index.children(media, 0, len(media)))
    starts = [body - 8 for kind, body, _ in boxes if kind == b"moof"]
    with av.open(io.BytesIO(init + media)) as movie:
        packets = [(p.pos - len(init), p.size) for p in movie.demux(video=0) if p.size]
    # Ordinary compressed bytes can look like a very long box with an alphanumeric type.
    first = next(i for at, size in packets[:24] for i in range(at + 1, at + size - 8)
                 if media[i + 4:i + 8].isalnum() and int.from_bytes(media[i:i + 4], "big") > len(media))
    last = packets[48][0] + packets[48][1] // 2
    middle = media[starts[1]:starts[2]]
    calls = []

    async def judge(body):
        calls.append(1)
        return "blur"

    async def serve(request, path):
        if mode == "between" and request.headers.get("Range") == f"bytes={len(init)}-{len(init) + 65535}":
            return web.Response(status=206, body=free, content_type="video/mp4",
                                headers={"Content-Range": f"bytes {len(init)}-{len(init) + padding - 1}/{len(data)}"})

    def decode(fragment):
        with av.open(io.BytesIO(init + fragment)) as movie:
            return [frame.to_ndarray(format="gray").tobytes() for frame in movie.decode(video=0)]

    async def work(get):
        assert (await get("/parts.mp4", Range=f"bytes=0-{len(init) - 1}"))[2] == init
        for begin, end in [(first, last), (first, last), (0, last), (starts[1], starts[2] - 1)]:
            status, _, body = await get("/parts.mp4", Range=f"bytes={len(prefix) + begin}-{len(prefix) + end}")
            if status == 206:
                frames = decode(body[starts[1] - begin:starts[2] - begin])
                assert len(frames) == 24 and all(len(set(frame)) <= 2 for frame in frames)
                assert calls
            if mode in ("nested", "unlisted") and begin == first:
                assert (status, body) == (502, b"")
            else:
                assert status == 206 and len(body) == end - begin + 1
        if mode in ("nested", "unlisted"):
            for begin, end in [(first, first + 5), (first, len(media) - 1)]:
                status, _, body = await get("/parts.mp4", Range=f"bytes={len(prefix) + begin}-{len(prefix) + end}")
                assert (status, body) == (502, b"")
            # A real start with any end plays, and a picture cut by the end arrives as zeros, never as itself.
            edge = [packets[i][0] + d for i in (0, 1, 24, 48) for d in (0, 1, 7, packets[i][1] - 2, packets[i][1] - 1)]
            for begin in (0, starts[1]):
                for end in sorted({begin + 30, *edge, *range(starts[1], len(media), len(media) // 40)}):
                    if end < begin + 8:
                        continue
                    status, _, body = await get("/parts.mp4", Range=f"bytes={len(prefix) + begin}-{len(prefix) + end}")
                    assert status == 206 and len(body) == end - begin + 1
                    for at, size in packets:
                        if begin <= at <= end:
                            got = body[at - begin:at - begin + size]
                            if len(got) < size:
                                assert not any(got)
                            else:
                                assert got != media[at:at + size]
            # The first request of many players asks for two bytes only.
            assert (await get("/parts.mp4", Range="bytes=0-1"))[2] == data[:2]

    assert all(len(set(frame)) > 2 for frame in decode(middle))
    drive(tmp_path, work, judge, serve)


@pytest.mark.parametrize("name", ["ts.m3u8", "f.m3u8", "ts265.m3u8", "mid.m3u8"])
def test_playlists(site, name):
    async def work(get):
        text = (await get("/" + name))[2].decode()
        out = b""
        m = re.search('URI="([^"]+)"', text)
        if m:
            out = (await get("/" + m[1]))[2]
        for line in text.splitlines():
            if line and not line.startswith("#"):
                status, _, body = await get("/" + line)
                assert status == 200 and len(body) == (site / line).stat().st_size
                out += body
        rows = await timings(get)
        declared = [float(v) * 1000 for v in re.findall(r"#EXTINF:([0-9.]+)", text)]
        assert [row["media_ms"] for row in rows] == ([None] if m else []) + declared
        return out
    red, green, count = look(drive(site, work))
    assert not red and count == 250 and [t for t in green if t < 3] and [t for t in green if t > 8.5]


def test_ambiguous_playlist_times_are_unknown():
    gate = gateway.Gateway(classify, "test")
    gate.read_playlist("list", """#EXTM3U
#EXTINF:2.375,
one.ts
#EXTINF:1.5,
two.ts
#EXTINF:2,
two.ts
#EXTINF:3,
#EXT-X-BYTERANGE:188@0
three.ts
#EXTINF:NaN,
four.ts
five.ts""")
    assert list(gate.videos.values()) == [("list", 2375)] + [("list", None)] * 4
    assert all(gate.video_of(part) == "list" for part in gate.videos)


def test_unknown_ts_time_and_failed_measurement_leave_answers_alone(site, monkeypatch):
    async def allow(body):
        return "allow"

    def fail(*args):
        raise RuntimeError

    async def work(get):
        segment = (site / "ts0.ts").read_bytes()
        assert (await get("/ts0.ts"))[2] == segment
        assert (await timings(get))[-1]["media_ms"] is None
        assert (await get("/ts.m3u8"))[0] == 200
        assert (await get("/ts0.ts", Range=f"bytes=0-{len(segment) - 1}"))[0] == 206
        assert (await timings(get))[-1]["media_ms"] is None
        monkeypatch.setattr(gateway.Gateway, "playlist_time", fail)
        monkeypatch.setattr(gateway.Mp4Cleaner, "media_ms", property(fail))
        assert (await get("/ts.m3u8"))[2] == (site / "ts.m3u8").read_bytes()
        assert (await get("/a.mp4"))[2] == (site / "a.mp4").read_bytes()
        assert (await timings(get))[-1]["media_ms"] is None
        monkeypatch.setattr(gateway.PieceTiming, "row", fail)
        assert (await get("/ts0.ts"))[2] == segment
    drive(site, work, allow)


@pytest.mark.parametrize("name,manifest", [("d", True), ("l", True), ("d", False)])
def test_dash(site, name, manifest):
    async def work(get):
        if manifest:
            assert (await get(f"/{name}.mpd"))[0] == 200
        out = (await get(f"/{name}init0.m4s"))[2]
        for path in sorted(site.glob(name + "seg0-*.m4s")):
            status, _, body = await get("/" + path.name)
            assert status == 200 and len(body) == path.stat().st_size
            out += body
        return out
    red, green, count = look(drive(site, work))
    assert not red and count == 250 and [t for t in green if t < 3] and [t for t in green if t > 8.5]


def test_a_quicktime_movie_does_not_disturb_the_stream_beside_it(site):
    """Its header was taken for that of the next segment, so an allowed stream stopped."""
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=1", "-c:v", "libx265",
                    "-x265-params", "log-level=none", "-pix_fmt", "yuv420p", "-movflags", "+frag_keyframe+empty_moov", "-f",
                    "mov", site / "beside.mov"], check=True)

    async def allow(body):
        return "allow"

    async def work(get):
        assert (await get("/dinit0.m4s"))[0] == 200
        for path in sorted(site.glob("dseg0-*.m4s")):
            assert (await get("/beside.mov"))[0] == 200
            assert (await get("/" + path.name))[::2] == (200, path.read_bytes())
    drive(site, work, allow)


def test_header_arriving_in_pieces_still_hides(site):
    """A header cut by the network once left a segment without a video track, so it went out unchecked."""
    calls = []

    async def serve(request, path):
        wanted = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers.get("Range", ""))
        if path.name != "init.mp4" or not wanted:
            return None
        data = path.read_bytes()
        first, last = int(wanted[1]), min(int(wanted[2]), len(data) - 1)
        if first >= len(data):
            return web.Response(status=416)
        answer = web.StreamResponse(status=206, headers={"Content-Range": f"bytes {first}-{last}/{len(data)}"})
        answer.content_length = last - first + 1
        await answer.prepare(request)
        await answer.write(data[first:first + 210])
        await asyncio.sleep(.05)
        await answer.write(data[first + 210:last + 1])
        return answer

    async def judge(body):
        calls.append(body)
        return "blur"

    async def work(get):
        await get("/f.m3u8")
        for path in sorted(site.glob("f*.m4s"))[:2]:
            before = len(calls)
            status, _, body = await get("/" + path.name)
            assert status == 200 and len(calls) > before
            assert body != path.read_bytes()
    drive(site, work, judge, serve)


def test_other_content_is_untouched(site):
    async def work(get):
        return await get("/x.txt"), await get("/none.mp4")
    a, b = drive(site, work)
    assert (a[0], a[2], b[0], b[2]) == (200, b"hello", 404, b"gone")


def test_no_verdict_means_hidden(site):
    async def broken(body):
        raise RuntimeError
    red, green, count = look(drive(site, lambda get: get("/a.mp4"), broken)[2])
    assert not red and not green and count == 250


def test_short_movie_sends_only_decided_prefix_while_last_answer_waits(tmp_path, monkeypatch):
    """A small file can reach EOF before even the first verdict."""
    path = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=lime:s=160x96:r=20:d=2,drawbox=color=red:t=fill:enable='gte(t,1.2)'",
                    "-c:v", "libx264", "-movflags", "+faststart", "-bf", "0", "-sc_threshold", "0",
                    "-g", "20", str(path)], check=True)
    header, prefix, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    original = gateway.Gateway.stream

    async def stream(self, *args):
        out = await original(self, *args)
        write = out.write

        async def record(data):
            await write(data)
            if not release.is_set():
                sent.extend(data)
                (prefix if header.is_set() else header).set()

        out.write = record
        return out

    monkeypatch.setattr(gateway.Gateway, "stream", stream)
    sent = bytearray()

    async def judge(body):
        if await classify(body) != "allow":
            await release.wait()
            return "blur"
        await header.wait()
        return "allow"

    async def work(get):
        task = asyncio.create_task(get("/short.mp4"))
        try:
            await asyncio.wait_for(prefix.wait(), timeout=3)
            assert len(sent) < path.stat().st_size
        finally:
            release.set()
            response = await task
        return response[2]

    data = drive(tmp_path, work, judge)
    red, green, count = look(data)
    assert len(data) == path.stat().st_size and not red and green and count == 40


@pytest.fixture(scope="module")
def moving(tmp_path_factory):
    # The concealment fixture has repeated solid frames that share one pending verdict.
    directory = tmp_path_factory.mktemp("moving")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=20:d=5",
                    "-c:v", "libx264", "-movflags", "+faststart", directory / "a.mp4"], check=True)
    return directory


def test_piece_timings_are_private_bounded_and_count_reuse(moving):
    async def allow(body):
        await asyncio.sleep(.01)
        return "allow"

    async def work(get):
        assert (await get("/health?pieces=1", **{"X-Pureline-Token": "bad"}))[0] == 403
        local = {"X-Pureline-Origin": None}
        for _ in range(2):
            assert (await get("/a.mp4?private=123"))[0] == 200
        assert (await get("/health?pieces=1"))[0] == 404  # origin path
        status, headers, data = await get("/health?pieces=1", **local)
        assert status == 200 and headers["Cache-Control"] == "no-store"
        rows = json.loads(data)["pieces"]
        assert len(rows) == 2 and rows[0]["video"] == rows[1]["video"]
        assert re.fullmatch("[a-f0-9]{16}", rows[0]["video"])
        assert 0 <= rows[0]["at_s"] < rows[1]["at_s"]
        assert rows[0]["media_ms"] == rows[1]["media_ms"] == 5000
        assert set(rows[0]) == {"at_s", "media_ms", "video", "quality", "pictures", "reused", "judged", "client_left",
                                "download_ms", "decode_ms", "wait_ms", "judge_ms", "rebuild_ms", "total_ms"}
        assert rows[0]["quality"] == "160x96" and not rows[0]["client_left"]
        assert all(rows[0][k] > 0 for k in ("download_ms", "decode_ms", "judge_ms", "rebuild_ms", "total_ms"))
        assert rows[0]["judged"] > 0 and rows[1]["judged"] == 0
        assert rows[1]["reused"] == rows[1]["pictures"] == rows[0]["pictures"]
        return rows[0]["video"]

    assert drive(moving, work, allow) != drive(moving, work, allow)
    gate = gateway.Gateway(classify, "test")
    assert gate.pieces.maxlen == 256


def test_disconnect_releases_queued_pictures(moving, monkeypatch):
    started, release = asyncio.Event(), asyncio.Event()
    sent, gates = [], []
    original = gateway.Gateway.start

    async def capture(gate, app):
        gates.append(gate)
        await original(gate, app)

    monkeypatch.setattr(gateway.Gateway, "start", capture)

    async def judge(body):
        sent.append(body)
        if len(sent) == gateway.PARALLEL:
            started.set()
        await release.wait()
        return "allow"

    async def work(get):
        task = asyncio.create_task(get("/a.mp4"))
        try:
            async with asyncio.timeout(10):
                await started.wait()
                gate = gates[0]
                while len(gate.waiters) <= gateway.PARALLEL:
                    await asyncio.sleep(.01)
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                while gate.waiters or not gate.pieces:
                    await asyncio.sleep(.01)
                assert gate.pieces[-1]["client_left"]
                assert len(gate.sent) == gateway.PARALLEL
        finally:
            release.set()
        await asyncio.gather(*gate.verdicts.values())
        assert len(sent) == gateway.PARALLEL

    drive(moving, work, judge)


@pytest.mark.parametrize("ending", ["before_headers", "write", "origin_reset", "mp4_cleaner", "ts_cleaner", "ump_cleaner"])
def test_sent_refusal_closes_the_next_piece(site, monkeypatch, ending):
    from test_ump import build, take_apart
    from cleaner import Gate

    ts, mixed = ending == "ts_cleaner", ending == "ump_cleaner"
    sent, release, finished, preparing = (asyncio.Event() for _ in range(4))
    original_serve = gateway.Gateway.serve
    original_stream = gateway.Gateway.stream
    original_wait = Gate.wait_one
    gates = []

    async def serve(gate, request):
        gate.limit.current = lambda: dict(enabled=True, share=.3, at_least=1)
        gates.append(gate)
        try:
            return await original_serve(gate, request)
        finally:
            finished.set()

    async def judge(body):
        if release.is_set():
            return "allow"
        sent.set()
        await release.wait()
        return "blur"

    async def stream(gate, request, *args):
        if not release.is_set() and ending == "before_headers":
            await sent.wait()
            preparing.set()
            while request.transport and not request.transport.is_closing():
                await asyncio.sleep(.01)
        out = await original_stream(gate, request, *args)
        if not release.is_set() and ending == "write":
            async def failed_write(data):
                await sent.wait()
                raise ConnectionResetError
            out.write = failed_write
        return out

    async def wait_one(gate):
        if not release.is_set() and ending.endswith("_cleaner"):
            await sent.wait()
            raise gateway.Unsupported("interrupted cleaner")
        await original_wait(gate)

    async def origin(request, path):
        if mixed and path.suffix == ".ump":
            segment = site / f"dseg0-0000{path.stem}.m4s"
            data = build(b"video/mp4", (site / "dinit0.m4s").read_bytes(), [segment.read_bytes()], b"sound")
            return web.Response(body=data, content_type=gateway.UMP)
        if ending == "origin_reset" and path.name == "f0.m4s":
            out = web.StreamResponse()
            out.content_length = path.stat().st_size + 1
            await out.prepare(request)
            await out.write(path.read_bytes())
            await sent.wait()
            request.transport.abort()
            return out

    monkeypatch.setattr(gateway.Gateway, "serve", serve)
    monkeypatch.setattr(gateway.Gateway, "stream", stream)
    monkeypatch.setattr(Gate, "wait_one", wait_one)

    async def work(get):
        async with asyncio.timeout(20):
            if not mixed:
                await get("/ts.m3u8" if ts else "/f.m3u8")
            finished.clear()
            first = asyncio.create_task(get("/1.ump" if mixed else "/ts0.ts" if ts else "/f0.m4s"))
            try:
                await sent.wait()
                if ending == "before_headers":
                    await preparing.wait()
                    first.cancel()
                await finished.wait()
                first.cancel()
                await asyncio.gather(first, return_exceptions=True)
            finally:
                release.set()
            gate = gates[0]
            await asyncio.gather(*gate.verdicts.values())
            status, _, data = await get("/4.ump" if mixed else "/ts3.ts" if ts else "/f3.m4s")
            assert status == 200
            if mixed:
                data = take_apart(data)[0]
            elif not ts:
                data = (site / "init.mp4").read_bytes() + data
            red, green, count = look(data)
            assert count and not red and not green
            assert any(gate.limit.closed(name) for name in gate.limit.videos)

    drive(site, work, judge, origin)


@pytest.mark.parametrize("codec", ["libx264", "libx265"])
@pytest.mark.parametrize("flags", ["", "+faststart", "+frag_keyframe+empty_moov+default_base_moof"])
@pytest.mark.parametrize("name", ["a.mov", "a.mp4"])
def test_quicktime_movies_are_judged(tmp_path, codec, flags, name):
    """QuickTime labels a track twice. The wrong label hid the pictures from the judge, and all of them played."""
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=3", "-f", "lavfi", "-i",
                    "sine=d=3", "-c:v", codec, "-pix_fmt", "yuv420p", "-g", "24", "-c:a", "aac", "-timecode", "01:00:00:00",
                    *(["-x265-params", "log-level=none", "-tag:v", "hvc1"] if codec == "libx265" else []),
                    *(["-movflags", flags] if flags else []), "-f", "mov", tmp_path / "flat"], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", tmp_path / "flat", "-map", "0:v", "-map", "0:a",
                    "-c", "copy", *(["-movflags", flags] if flags else []), "-f", "mov", tmp_path / name], check=True)
    data = (tmp_path / name).read_bytes()
    calls = []

    def judge(action):
        async def answer(body):
            calls.append(action)
            return action
        return answer

    async def work(get):
        half = len(data) // 2
        return [(await get("/" + name))[::2], (await get("/" + name, Range="bytes=0-"))[::2],
                (await get("/" + name, Range=f"bytes={half}-"))[::2]]

    def shown(body):
        with av.open(io.BytesIO(body)) as movie:
            return [frame.to_ndarray(format="gray").std() > 5 for frame in movie.decode(video=0)]
    whole, opened, tail = drive(tmp_path, work, judge("blur"))
    assert calls and (whole[0], opened[0]) == (200, 206)
    for body in (whole[1], opened[1]):
        assert len(body) == len(data) and len(shown(body)) == 72 and not any(shown(body))
    if not flags.startswith("+frag"):
        assert tail == (206, whole[1][len(data) // 2:])
    assert drive(tmp_path, work, judge("allow"))[0] == (200, data)


@pytest.mark.parametrize("change, status", [
    ("none", 200), ("handler", 502), ("empty handler", 502), ("sound handler", 502), ("other codec", 502),
    ("sound only", 200)])
def test_no_video_found_is_not_a_pass(tmp_path, change, status):
    """A track that is not understood must not make a movie count as one without pictures."""
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=1", "-f", "lavfi", "-i",
                    "sine=d=1", *(["-map", "1"] if change == "sound only" else []), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-movflags", "+faststart", tmp_path / "x.mp4"], check=True)
    data = (tmp_path / "x.mp4").read_bytes()
    label = {"handler": b"abcd", "empty handler": bytes(4), "sound handler": b"soun"}.get(change)
    if label:
        assert data.count(b"\0\0\0\0vide") == 1
        data = data.replace(b"\0\0\0\0vide", b"\0\0\0\0" + label)
    if change == "other codec":
        assert data.count(b"avc1") == 2  # one of them in the list of compatible brands
        data = data.replace(b"\0\0\0\0vide", b"\0\0\0\0meta").replace(b"avc1", b"rle ")
    (tmp_path / "x.mp4").write_bytes(data)

    async def allow(body):
        return "allow"

    async def work(get):
        return [(await get("/x.mp4"))[::2], (await get("/x.mp4", Range=f"bytes={len(data) // 2}-"))[::2]]
    async def serve(request, path):
        answer = web.FileResponse(path)
        answer.content_type = "audio/mp4" if status == 200 else "video/mp4"
        return answer
    whole, tail = drive(tmp_path, work, allow, serve)
    assert whole == ((200, data) if status == 200 else (502, b""))
    assert status == 200 or tail == (502, b"")


def test_a_depth_picture_beside_the_video_does_not_stop_it(tmp_path):
    """Some iPhone movies carry a second picture track that players don't show."""
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=1", "-map", "0", "-map", "0",
                    "-pix_fmt", "yuv420p", "-f", "mov", "-movflags", "+faststart", tmp_path / "x.mov"], check=True)
    data = (tmp_path / "x.mov").read_bytes()
    at = data.rindex(b"mhlrvide")
    data = data[:at] + b"mhlrauxv" + data[at + 8:]
    (tmp_path / "x.mov").write_bytes(data)
    calls = []

    async def judge(body):
        calls.append(1)
        return "allow"

    async def work(get):
        return await get("/x.mov")
    status, _, body = drive(tmp_path, work, judge)
    assert (status, body) == (200, data) and calls


@pytest.mark.parametrize("same_length", [False, True])
@pytest.mark.parametrize("before", ["the start", "a jump", "the whole file"])
def test_a_file_that_replaces_a_quicktime_movie_is_judged(tmp_path, same_length, before):
    """A kept table of the old movie would let the new file's pictures pass, and stop an allowed file from opening."""
    for name, size, seconds in ("old", "160x90", 1), ("new", "320x180", 6):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=24:d={seconds}", "-g", "24",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mov" if name == "old" else "mp4",
                        tmp_path / name], check=True)
    old, new = (tmp_path / "old").read_bytes(), (tmp_path / "new").read_bytes()
    if same_length:
        free = len(new) - len(old)
        old += free.to_bytes(4, "big") + b"free" + bytes(free - 8)
        (tmp_path / "old").write_bytes(old)
    now, calls, action = ["old"], [], ["blur"]
    asked = {"the start": f"bytes=0-{old.index(b'mdat') - 5}", "a jump": f"bytes={old.index(b'mdat') + 900}-"}.get(before)
    middle = len(new) // 2

    async def judge(body):
        calls.append(1)
        return action[0]

    async def serve(request, path):
        return web.FileResponse(tmp_path / now[0], headers={"Content-Type": "video/mp4"})

    async def first(get, name):
        now[0] = "old"
        assert (await get(name, **({"Range": asked} if asked else {})))[0] == (206 if asked else 200)
        now[0] = "new"
        calls.clear()

    async def hidden(get):
        for name, whole in ("/a.mp4", False), ("/b.mp4", True):
            await first(get, name)
            blank = (await get(name))[2] if whole else None
            status, _, tail = await get(name, Range=f"bytes={middle}-")
            assert status == 206 and calls and tail != new[middle:]
            assert blank is None or tail == blank[middle:]

    async def allowed(get):
        action[0] = "allow"
        await first(get, "/x.mp4")
        for start, last in (0, 1), (0, None), (middle, None):
            status, _, body = await get("/x.mp4", Range=f"bytes={start}-{'' if last is None else last}")
            assert (status, body) == (206, new[start:None if last is None else last + 1])
    drive(tmp_path, hidden, judge, serve)
    drive(tmp_path, allowed, judge, serve)


def test_a_file_that_changes_during_a_jump_is_refused(tmp_path):
    """Its header came from the old movie, so its pictures would not be found."""
    for name, form, seconds in ("old", "mov", 1), ("new", "mp4", 6):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r=24:d={seconds}", "-g", "24",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", form, tmp_path / name], check=True)
    middle, seen = (tmp_path / "old").stat().st_size // 2, []

    async def serve(request, path):
        jump = request.headers["Range"].endswith("-")  # the header is read by closed ranges
        seen.append(jump)
        return web.FileResponse(tmp_path / ("new" if jump and seen.count(True) > 1 else "old"),
                                headers={"Content-Type": "video/mp4"})

    async def work(get):
        status, _, body = await get("/x.mp4", Range=f"bytes={middle}-")
        assert seen.count(True) == 2 and (status, body) == (502, b"")
    drive(tmp_path, work, serve=serve)
