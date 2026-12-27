"""The service against a local origin: whole files, ranges, late index, playlists and errors."""
import asyncio
import re
import subprocess

import pytest
from aiohttp import ClientSession, web

import gateway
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
            runner = web.AppRunner(a)
            await runner.setup()
            s = web.TCPSite(runner, "127.0.0.1", 0)
            await s.start()
            runners.append((runner, s._server.sockets[0].getsockname()[1]))
        async with ClientSession() as client:
            async def get(path, **headers):
                async with client.get(f"http://127.0.0.1:{runners[1][1]}{path}", headers={
                        "X-Pureline-Token": "t", "X-Pureline-Origin": f"http://127.0.0.1:{runners[0][1]}", **headers}) as r:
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
        return out
    red, green, count = look(drive(site, work))
    assert not red and count == 250 and [t for t in green if t < 3] and [t for t in green if t > 8.5]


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
