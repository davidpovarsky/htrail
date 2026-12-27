"""YouTube's mixed format, built here from ordinary files."""
import asyncio
import subprocess

import pytest

import gateway
import ump
from test_cleaner import FILES, SOURCE, classify, look


def num(n):
    if n < 128:
        return bytes([n])
    if n < 1 << 14:
        return bytes([128 | n & 63, n >> 6])
    return b"\xf0" + n.to_bytes(4, "little")


def part(kind, body):
    return num(kind) + num(len(body)) + body


def var(n):
    out = b""
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


def message(**f):
    out = b""
    for k, v in f.items():
        k = int(k[1:])
        out += var(k << 3 | 2) + var(len(v)) + v if isinstance(v, bytes) else var(k << 3) + var(v)
    return out


def build(kind, start, segments, sound):
    """Video segments with sound parts mixed in between, each split into media parts."""
    out = part(47, b"x") + part(42, message(_1=b"vid", _2=b"F", _5=kind))
    out += part(42, message(_1=b"vid", _2=b"A", _5=b"audio/webm"))
    for n, body in enumerate([start, *segments]):
        out += part(20, message(_1=2 * n, _2=b"vid", _13=b"F", _8=int(n == 0)))
        out += part(20, message(_1=2 * n + 1, _2=b"vid", _13=b"A", _8=0))
        for at in range(0, len(body), 9000):
            out += part(21, bytes([2 * n]) + body[at:at + 9000])
            out += part(21, bytes([2 * n + 1]) + sound)
        out += part(22, bytes([2 * n + 1])) + part(22, bytes([2 * n]))
    return out


def take_apart(data):
    at, video, other = 0, b"", []
    while at < len(data):
        kind, at = ump.number(data, at)
        size, at = ump.number(data, at)
        body, at = data[at:at + size], at + size
        if kind == 21 and body[0] % 2 == 0:
            video += body[1:]
            other.append((21, size))
        else:
            other.append((kind, body))
    return video, other


@pytest.mark.parametrize("name", ["start", "av1", "vp9", "webm"])
def test_red_never_shows(name, tmp_path):
    path = tmp_path / "s.mpd"
    codec = "-c:v libvpx-vp9 -g 50 -b:v 300k -cpu-used 5" if name == "webm" else FILES[name].split("-movflags")[0]
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", SOURCE, "-c:v", "libx264", "-pix_fmt", "yuv420p", *codec.split(),
                    "-f", "dash", "-seg_duration", "2", "-dash_segment_type", "webm" if name == "webm" else "mp4",
                    "-init_seg_name", "i", "-media_seg_name", "s$Number%05d$", str(path)], check=True, cwd=tmp_path)
    segments = [p.read_bytes() for p in sorted(tmp_path.glob("s0*"))]
    kind = b"video/webm; codecs=vp9" if name == "webm" else b"video/mp4; codecs=x"
    data = build(kind, (tmp_path / "i").read_bytes(), segments, b"sound" * 50)

    async def main():
        c, out = ump.UmpCleaner(lambda video: classify, ump.Formats()), b""
        for i in range(0, len(data), 7001):
            out += await c.feed(data[i:i + 7001])
        out += await c.end()
        if name == "webm":
            assert c.media_ms is None
        else:
            assert c.media_ms == pytest.approx(10000)
        return out
    out = asyncio.run(main())
    assert len(out) == len(data)
    (before, others), (after, others_after) = take_apart(data), take_apart(out)
    assert others == others_after and len(before) == len(after) and len(look(before)[0]) > 30
    red, green, count = look(after)
    assert not red and count > 240 and [t for t in green if t < 2] and [t for t in green if t > 8.5]


def test_what_cannot_be_read_is_not_passed():
    async def run(data):
        return await ump.UmpCleaner(lambda video: classify, ump.Formats()).feed(data)
    unknown = part(20, message(_1=0, _2=b"vid", _13=b"F", _8=1)) + part(21, b"\0secret")
    for data in (part(12, b"locked"), unknown, part(21, b"\5secret")):
        with pytest.raises(ump.Unsupported):
            asyncio.run(run(data))


def test_through_the_service(tmp_path):
    from aiohttp import ClientSession, web
    path = tmp_path / "s.mpd"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", SOURCE, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "50", "-f",
                    "dash", "-seg_duration", "2", "-init_seg_name", "i", "-media_seg_name", "s$Number%05d$", str(path)],
                   check=True, cwd=tmp_path)
    data = build(b"video/mp4", (tmp_path / "i").read_bytes(), [p.read_bytes() for p in sorted(tmp_path.glob("s0*"))], b"s" * 99)

    async def main():
        gateway.ALLOW_PRIVATE = True

        async def origin(request):
            assert await request.read() == b"question" and "X-Pureline-Token" not in request.headers
            return web.Response(body=data, content_type="application/vnd.yt-ump")
        app, ports, runners = web.Application(), [], []
        app.router.add_post("/videoplayback", origin)
        for a in (app, gateway.application(classify, "t")):
            runner = web.AppRunner(a)
            await runner.setup()
            s = web.TCPSite(runner, "127.0.0.1", 0)
            await s.start()
            runners.append(runner)
            ports.append(s._server.sockets[0].getsockname()[1])
        async with ClientSession() as client:
            async with client.post(f"http://127.0.0.1:{ports[1]}/videoplayback?sabr=1", data=b"question", headers={
                    "X-Pureline-Token": "t", "X-Pureline-Origin": f"http://127.0.0.1:{ports[0]}"}) as r:
                out = r.status, r.content_type, await r.read()
            async with client.get(f"http://127.0.0.1:{ports[1]}/health?pieces=1",
                                  headers={"X-Pureline-Token": "t"}) as r:
                row, = (await r.json())["pieces"]
                assert row["media_ms"] == 10000 and row["at_s"] >= 0
        for runner in runners:
            await runner.cleanup()
        return out
    status, kind, body = asyncio.run(main())
    assert (status, kind, len(body)) == (200, "application/vnd.yt-ump", len(data))
    red, green, _ = look(take_apart(body)[0])
    assert not red and green
