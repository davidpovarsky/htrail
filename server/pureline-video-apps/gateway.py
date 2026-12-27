"""Loopback service that fetches media for the filter proxy and returns only allowed pictures.

It runs apart from the proxy, so decoding video can never slow down browsing. The proxy
sends it whole requests with the original address in X-Pureline-Origin. Nothing about
addresses or pictures is written to disk or to the log.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
import time
from collections import Counter, OrderedDict, deque
from contextlib import contextmanager, suppress
from dataclasses import replace
from pathlib import Path
from urllib.parse import urljoin

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar, TCPConnector, abc, web
from yarl import URL

import mp4_index
import dash
from policy import WholeVideo
from cleaner import COUNTS, GAP, Mp4Cleaner
from h264_blank import Unsupported
from ts_cleaner import clean_ts, tail
from ump import Formats, UmpCleaner

STARTED = time.monotonic()
HOP = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade", "host",
       "content-length", "proxy-authorization", "proxy-authenticate"}
OWN = {"x-pureline-origin", "x-pureline-token"}
PIECE = 64 << 10
UMP = "application/vnd.yt-ump"
VAGUE = ("application/octet-stream", "binary/octet-stream", "application/x-octet-stream", "application/x-binary")
SEGMENT = 24 << 20          # largest transport-stream segment judged whole
INDEX = 32 << 20
MP4_BOXES = {b"ftyp", b"styp", b"moov", b"moof", b"sidx", b"mdat", b"free", b"skip", b"wide",
             b"emsg", b"prft", b"mfra"}
PARALLEL = 4 if os.environ.get("PURELINE_VIDEO_PLACES", "4") == "4" else 3
FRAME_SECONDS = 50.0
TOKEN_HEADER = "X-Pureline-Token"


class PublicOnly(abc.AbstractResolver):
    """The service must never become a way into the server's own network."""

    async def resolve(self, host, port=0, family=socket.AF_INET):
        rows = await asyncio.get_running_loop().getaddrinfo(host, port, family=socket.AF_INET, type=socket.SOCK_STREAM)
        good = [r[4][0] for r in rows if ALLOW_PRIVATE or ipaddress.ip_address(r[4][0]).is_global]
        if not good:
            raise OSError("no public address")
        return [{"hostname": host, "host": ip, "port": port, "family": socket.AF_INET, "proto": 0,
                 "flags": socket.AI_NUMERICHOST} for ip in good]

    async def close(self):
        pass


ALLOW_PRIVATE = False       # tests only


class Refused(Exception):
    pass


def span(value):
    """(first byte, last byte or None) of a simple range; None for no range."""
    if not value:
        return None
    m = re.fullmatch(r"\s*bytes\s*=\s*(\d+)\s*-\s*(\d*)\s*", value)
    if not m:
        raise Refused("range form")
    first, last = int(m[1]), int(m[2]) if m[2] else None
    if last is not None and last < first:
        raise Refused("range form")
    return first, last


def kind_of(head):
    if len(head) >= 8 and head[4:8] in MP4_BOXES:
        return "mp4"
    if len(head) > 376 and head[0] == head[188] == head[376] == 0x47:
        return "ts"
    if head.lstrip(b"\xef\xbb\xbf").startswith(b"#EXTM3U"):
        return "hls"
    if re.search(rb"<(?:\w+:)?MPD[\s>]", head[:PIECE]):
        return "dash"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return ""


class PieceTiming:
    """One media response. Concurrent picture times can add up to more than wall time."""

    def __init__(self):
        self.start = time.monotonic()
        self.seconds = Counter(download=0, decode=0, wait=0, judge=0, rebuild=0)
        self.pending = {}
        self.video = self.quality = self.media_ms = None
        self.pictures = self.judged = self.reused = 0

    @contextmanager
    def measure(self, stage):
        start = time.monotonic()
        try:
            yield
        finally:
            self.seconds[stage] += time.monotonic() - start

    def row(self, left):
        now = time.monotonic()
        seconds = self.seconds.copy()
        seconds["total"] = now - self.start
        for stage, start in self.pending.values():
            seconds[stage] += now - start
        return dict(video=self.video, quality=self.quality, client_left=left,
                    at_s=round(self.start - STARTED, 6), media_ms=round(self.media_ms, 3) if self.media_ms else None,
                    pictures=self.pictures, judged=self.judged, reused=self.reused,
                    **{k + "_ms": round(v * 1000, 2) for k, v in seconds.items()})


TIMING = web.RequestKey("timing", PieceTiming)


class Gateway:
    def __init__(self, classify, token):
        self.judge, self.token = classify, token
        self.places = asyncio.Semaphore(PARALLEL)
        self.waiters = Counter()
        self.sent = set()
        self.moments = {}  # pending check -> distinct (video, moment) subscribers
        self.pieces = deque(maxlen=256)
        self.label_key = os.urandom(32)
        self.index = OrderedDict()   # address -> tracks of its movie header
        self.parts = OrderedDict()   # address -> places of its fragments, when listed
        self.maps = OrderedDict()    # segment address -> address of its header
        self.manifests = OrderedDict()  # DASH address -> [(segment expression, header address)]
        self.starts = OrderedDict()  # folder -> header files that passed by
        self.earlier = OrderedDict()  # segment address -> address of the one before it
        self.tails = OrderedDict()  # segment address -> its last pictures, for the next one
        self.verdicts = OrderedDict()
        self.videos = OrderedDict()  # part -> (playlist, declared duration in ms)
        self.limit = WholeVideo()
        self.formats = Formats()
        self.counts, self.session = COUNTS, None

    async def start(self, app):
        self.session = ClientSession(
            connector=TCPConnector(limit=64, resolver=PublicOnly(), ttl_dns_cache=60), cookie_jar=DummyCookieJar(),
            timeout=ClientTimeout(total=None, sock_connect=10, sock_read=30), auto_decompress=False)

    async def stop(self, app):
        await self.session.close()

    def record(self, video, moment, action):
        if self.limit.add(video, moment, action != "allow"):
            self.counts["whole_video_blocked"] += 1

    def discard_failed(self, task):
        if task.cancelled() or task.exception() is not None:
            self.moments.pop(task, None)

    async def classify(self, body, timing=None, moment=None):
        """Share even a pending verdict until its last subscriber goes away."""
        key = hashlib.sha256(body).digest()
        task = self.verdicts.get(key)
        if task is None or task.done() and (task.cancelled() or task.exception()):
            task = asyncio.create_task(self.look(body, timing))
            task.add_done_callback(self.discard_failed)
            self.remember(self.verdicts, key, task, 4000)
        elif timing:
            timing.reused += 1
        # Register before awaiting. A cleaner may go away while the shared check is still running.
        if moment is not None:
            if task.done():
                self.record(*moment, task.result())
            else:
                self.moments.setdefault(task, set()).add(moment)
        self.waiters[task] += 1
        try:
            return await asyncio.shield(task)
        finally:
            self.waiters[task] -= 1
            if not self.waiters[task]:
                del self.waiters[task]
                # A sent RPC still occupies the relay. Keep its place until it finishes.
                if not task.done() and task not in self.sent:
                    if self.verdicts.get(key) is task:
                        del self.verdicts[key]
                    task.cancel()

    async def look(self, body, timing=None):
        task = asyncio.current_task()
        timing = timing or PieceTiming()
        start = time.monotonic()
        timing.pending[task] = "wait", start
        try:
            async with self.places:
                timing.seconds["wait"] += time.monotonic() - start
                timing.judged += 1
                for attempt in (0, 1):
                    self.sent.add(task)
                    start = time.monotonic()
                    timing.pending[task] = "judge", start
                    try:
                        async with asyncio.timeout(FRAME_SECONDS):
                            action = await self.judge(body)
                        break
                    except Exception:
                        self.counts["verdict_retry"] += 1
                        if attempt or not self.waiters[task]:
                            raise
                    finally:
                        self.sent.discard(task)
                        timing.seconds["judge"] += time.monotonic() - start
                        del timing.pending[task]
                    # Hold this place through backoff so a restart cannot build a retry queue.
                    await asyncio.sleep(.5)
        finally:
            timing.pending.pop(task, None)
        # Apply the rule before publishing the result, even when all subscribers left.
        for video, moment in self.moments.pop(task, ()):
            self.record(video, moment, action)
        self.counts["frame_" + action] += 1
        return action

    def video_of(self, address):
        """One name for all parts and qualities of a video, as far as playlists tell."""
        for _ in range(4):
            part = self.videos.get(address)
            if not part or part[0] == address:
                break
            address = part[0]
        else:
            return address
        for manifest, rows in self.manifests.items():
            if any(expression.fullmatch(address) or header == address for expression, header in rows):
                address = manifest
                break
        return address.split("?", 1)[0]

    def judge_for(self, address, timing=None):
        video = self.video_of(address)
        if timing:
            # A fresh process key makes labels unlinkable across restarts.
            label = hashlib.blake2s(video.encode(), key=self.label_key, digest_size=8).hexdigest()
            timing.video = label if timing.video in (None, label) else "mixed"

        async def classify(body, pts):
            if timing:
                timing.pictures += 1
            if self.limit.closed(video):
                return "blur"
            moment = (video, int(pts / GAP)) if self.limit.current()["enabled"] else None
            action = await self.classify(body, timing, moment)
            return "blur" if self.limit.closed(video) else action
        # The share is only right if hidden stretches are judged as well.
        classify.timing = timing
        classify.thorough = self.limit.current()["enabled"]
        return classify

    @staticmethod
    def remember(store, key, value, limit):
        store.pop(key, None)
        store[key] = value
        while len(store) > limit:
            store.popitem(last=False)

    def ask(self, address, headers, extra=(), body=None):
        headers = {**headers, **dict(extra)}
        url = URL(address, encoded=True)
        if not ALLOW_PRIVATE and re.fullmatch(r"[\d.]+|\[.*\]", url.raw_host or ""):
            if not ipaddress.ip_address(url.host).is_global:
                raise Refused("private address")
        return self.session.request("GET" if body is None else "POST", url, data=body, headers=headers, allow_redirects=False)

    async def part(self, address, headers, first, last, *, eof_ok=False):
        async with self.ask(address, headers, {"Range": f"bytes={first}-{last}", "Accept-Encoding": "identity"}.items()) as r:
            if eof_ok and r.status == 416 and r.headers.get("Content-Range") == f"bytes */{first}":
                return b""  # Standalone init file ending exactly at moov.
            if r.status != 206:
                raise Unsupported("origin without ranges")
            end, _ = self.bounds(r, first)
            # One read returns only what has arrived so far, which cuts a header that comes in pieces.
            out = bytearray()
            while len(out) <= last - first and (piece := await r.content.read(last - first + 1 - len(out))):
                out += piece
            if len(out) != end - first + 1:
                raise Unsupported("cut range")
            return bytes(out)

    @staticmethod
    async def whole(r, limit):
        out = bytearray()
        async for piece in r.content.iter_chunked(PIECE):
            out += piece
            if len(out) > limit:
                raise Unsupported("too large")
        return bytes(out)

    async def header(self, address, headers):
        """Tracks of a file whose movie header has not passed by, fetched separately."""
        if self.indexed(address):
            self.index.move_to_end(address)
            return self.index[address]
        at = 0
        for _ in range(12):
            head = await self.part(address, headers, at, at + 4095)
            inner = 0
            while (found := mp4_index.box(head, inner, len(head))):
                kind, body, stop = found
                if kind == b"moov":
                    if stop is None or stop - inner > INDEX:
                        raise Unsupported("large index")
                    data = await self.part(address, headers, at + inner, at + stop - 1)
                    if len(data) != stop - inner:
                        raise Unsupported("incomplete index")
                    tracks = mp4_index.read_moov(data, body - inner, stop - inner)
                    if not any(t.samples for t in tracks.values()):
                        await self.fragments(address, headers, at + stop)
                    self.keep(address, tracks)
                    return tracks
                if stop is None:
                    raise Unsupported("no index")
                inner = stop
                if inner >= len(head):
                    break
            at += inner
        raise Unsupported("no index")

    def indexed(self, address):
        """A header seen passing by does not say where the fragments are."""
        tracks = self.index.get(address)
        return bool(tracks) and (bool(self.parts.get(address)) or any(t.samples for t in tracks.values()))

    async def fragments(self, address, headers, at):
        """Players may ask for any part of a fragmented file; its own list says where parts start."""
        try:
            parts = await self.listed(address, headers, at)
        except Unsupported:
            return
        if parts:
            self.remember(self.parts, address, parts, 200)

    async def listed(self, address, headers, at):
        """A direct list, () at media or confirmed EOF, None for an inconclusive probe."""
        for _ in range(12):
            head, inner = await self.part(address, headers, at, at + 65535, eof_ok=True), 0
            if not head:
                return ()
            while (found := mp4_index.box(head, inner, len(head))):
                kind, body, stop = found
                if kind in (b"moof", b"mdat"):
                    return ()
                if stop is None:
                    return None
                if kind == b"sidx":
                    if stop - inner > INDEX:
                        return None
                    data = head[inner:stop]
                    if stop > len(head):  # hours of video: the list itself is longer than one probe
                        data = await self.part(address, headers, at + inner, at + stop - 1)
                    if len(data) != stop - inner or not data.startswith(head[inner:body]):
                        return None
                    return mp4_index.read_sidx(data, body - inner, stop - inner, at + stop)
                inner = stop
            if inner < len(head):
                return None  # a truncated box header is retried
            at += inner  # The next box may start exactly at the probe boundary.
        return None

    def start_of(self, address):
        """The header file of a segment, when a playlist or manifest named it."""
        if address in self.maps:
            return self.maps[address]
        for rows in reversed(self.manifests.values()):
            for expression, header in rows:
                if expression.fullmatch(address):
                    return header
        return None

    def keep(self, address, tracks):
        if tracks:
            # A QuickTime movie is a file of its own, never the header of a stream beside it.
            if any(t.kind == b"vide" and not t.quicktime for t in tracks.values()) \
                    and not any(t.samples for t in tracks.values()):
                self.remember(self.starts, urljoin(address, "."), address, 500)
            # The table of a QuickTime movie is read again for every jump. Another file may be here by then, and
            # a kept table would let its pictures through.
            tracks = {k: replace(t, samples=[]) if t.quicktime else t for k, t in tracks.items()}
            self.remember(self.index, address, tracks, 24)
            # Long films have large tables; the newest always stays.
            while len(self.index) > 1 and sum(len(t.samples) for x in self.index.values() for t in x.values()) > 400_000:
                self.index.popitem(last=False)

    def playlist_time(self, part, duration):
        # A reused URL with different timings cannot identify a single segment.
        if part not in self.videos or self.videos[part][1] == duration:
            return duration

    def read_playlist(self, address, text):
        """Which header belongs to which segment, straight from the playlist."""
        base, current, before = address, None, None
        for name in re.findall(r'^#EXT-X-(?:MEDIA|I-FRAME-STREAM-INF|MAP):.*?URI="([^"]+)"', text, re.M):
            self.remember(self.videos, urljoin(base, name), (address, None), 20000)
        duration, ranged = None, False
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("#EXT-X-MAP"):
                m = re.search(r'URI="([^"]+)"', line)
                current = urljoin(base, m[1]) if m else None
            elif line.startswith("#EXT-X-DISCONTINUITY"):
                before = None
            elif line.startswith("#EXTINF:"):
                duration = None
                with suppress(Exception):
                    match = re.match(r"#EXTINF:([0-9]{1,10}(?:[.][0-9]{1,12})?)(?:,|$)", line)
                    if match:
                        duration = float(match[1]) * 1000
            elif line.startswith("#EXT-X-BYTERANGE:"):
                ranged = True
            elif line and not line.startswith("#"):
                part = urljoin(base, line)
                ms = None
                with suppress(Exception):
                    ms = self.playlist_time(part, None if ranged else duration)
                self.remember(self.videos, part, (address, ms), 20000)
                duration, ranged = None, False
                if before:
                    self.remember(self.earlier, urljoin(base, line), before, 20000)
                before = urljoin(base, line)
                if current:
                    self.remember(self.maps, urljoin(base, line), current, 5000)

    async def serve(self, request):
        if request.headers.get(TOKEN_HEADER) != self.token:
            return web.Response(status=403)
        if request.path == "/health" and "X-Pureline-Origin" not in request.headers:
            if request.query.get("pieces") == "1":
                return web.json_response({"places": PARALLEL, "pieces": list(self.pieces)},
                                         headers={"Cache-Control": "no-store"})
            return web.json_response({"ready": True, "counts": dict(self.counts)})
        address = request.headers.get("X-Pureline-Origin", "") + request.raw_path
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP | OWN | {"range"}}
        if "Range" in request.headers:
            headers["Range"] = request.headers["Range"]
        timing = PieceTiming()
        request[TIMING] = timing
        try:
            if request.method == "POST" and request.content_length is not None and request.content_length <= 4 << 20 \
                    and (URL(address).host or "").endswith(".googlevideo.com" if not ALLOW_PRIVATE else ""):
                return await self.youtube(request, address, headers, await request.read())
            if request.method != "GET":
                raise Refused("method")
            return await self.media(request, address, headers)
        except Refused as error:
            self.counts["refused_" + str(error).replace(" ", "_")] += 1
            return web.Response(status=502)
        except Unsupported as error:
            self.counts["unsupported_" + str(error).replace(" ", "_")[:40]] += 1
            return web.Response(status=502)
        except (OSError, asyncio.TimeoutError, EOFError) as error:
            self.counts["origin_" + type(error).__name__] += 1
            return web.Response(status=502)
        finally:
            with suppress(Exception):
                if timing.video:
                    transport = request.transport
                    self.pieces.append(timing.row(transport is None or transport.is_closing()))

    async def media(self, request, address, headers, tracks=None, length=None):
        try:
            wanted = span(headers.get("Range"))
        except Refused:
            headers.pop("Range")  # a whole answer is always allowed
            wanted = None
        first, last = wanted or (0, None)
        start, stop = first, last
        if wanted and tracks is None and self.indexed(address):
            tracks = self.index[address]
        if wanted and tracks is not None:
            start, stop = self.widen(tracks, first, last, self.parts.get(address, ()))
        extra = {"Accept-Encoding": "identity"}
        if wanted:
            extra["Range"] = f"bytes={start}-{'' if stop is None else stop}"
        async with self.ask(address, headers, extra.items()) as origin:
            if origin.status not in (200, 206):
                return await self.plain(request, origin, b"", None)
            if origin.status == 200:
                start, wanted = 0, None
            elif not wanted:
                raise Unsupported("unexpected range")
            if origin.headers.get("Content-Type", "").lower().startswith(UMP):
                return await self.mixed(request, origin)
            now = origin.headers.get("Content-Range", "").rpartition("/")[2]
            if length and now.isdigit() and length != now:
                raise Unsupported("file changed")  # between reading its header and its pictures
            head = await self.peek(origin)
            timing = request[TIMING]
            timing.seconds["download"] = time.monotonic() - timing.start
            kind = kind_of(head)
            if wanted and (address in self.index or self.start_of(address) or
                           not kind and start and self.looks_like_video(origin)):
                kind = "mp4"  # the middle of a file has no signature
            if kind == "hls":
                data = head + await self.whole(origin, 8 << 20)
                self.read_playlist(address, data.decode("utf-8", "replace"))
                return web.Response(status=origin.status, body=data, headers=self.reply(origin))
            if kind == "dash":
                data = head + await self.whole(origin, 8 << 20)
                self.remember(self.manifests, address, dash.headers(address, data), 50)
                return web.Response(status=origin.status, body=data, headers=self.reply(origin))
            if kind == "ts":
                return await self.segment(request, origin, head, address, headers)
            if kind != "mp4":
                if kind or self.looks_like_video(origin):
                    self.counts["passed_" + (kind or "unknown_video")] += 1
                return await self.plain(request, origin, head, None)
            if tracks is None and wanted and self.start_of(address) in (None, address):
                # A short initialization can stand alone. Media may need widening at either edge.
                if start or last is not None and (last >= len(head) or b"mdat" in head):
                    origin.close()
                    tracks = await self.header(address, headers)
                    if not tracks:
                        raise Unsupported("no tracks")
                    return await self.media(request, address, headers, tracks, now if now.isdigit() else None)
            return await self.movie(request, origin, address, headers, head, wanted, start, first, last, tracks)

    async def youtube(self, request, address, headers, body):
        async with self.ask(address, headers, {"Accept-Encoding": "identity"}.items(), body) as origin:
            if origin.status == 200 and origin.headers.get("Content-Type", "").lower().startswith(UMP):
                return await self.mixed(request, origin)
            if origin.status == 200 and self.looks_like_video(origin):
                raise Unsupported("unknown youtube answer")
            return await self.plain(request, origin, b"", None)

    @staticmethod
    async def chunks(origin, timing):
        while True:
            with timing.measure("download"):
                data = await origin.content.read(PIECE)
            if not data:
                return
            yield data

    async def mixed(self, request, origin):
        """YouTube's format: several files in one answer, passed on part by part."""
        timing = request[TIMING]
        timing.seconds["download"] = time.monotonic() - timing.start
        cleaner, out = UmpCleaner(lambda name: self.judge_for(name, timing), self.formats), None
        try:
            async for piece in self.chunks(origin, request[TIMING]):
                ready = await cleaner.feed(piece)
                if ready and out is None:
                    out = await self.stream(request, origin, origin.status, self.reply(origin), None)
                if ready:
                    await out.write(ready)
            ready = await cleaner.end()
            if out is None:
                out = await self.stream(request, origin, origin.status, self.reply(origin), None)
            await out.write(ready)
            await out.write_eof()
            self.counts["youtube_answers"] += 1
            with suppress(Exception):
                if timing.video != "mixed":
                    timing.media_ms = cleaner.media_ms
        except Unsupported as error:
            if out is None:
                raise
            self.counts["stopped_" + str(error).replace(" ", "_")[:40]] += 1
            if request.transport:
                request.transport.abort()
        finally:
            cleaner.cancel()
        return out

    @staticmethod
    def widen(tracks, first, last, parts=()):
        """Start at the key picture before the range and end after its last picture."""
        samples = [s for t in tracks.values() if t.kind == b"vide" for s in t.samples]
        start, stop, key = first, last, None
        for a, b in parts:
            if a <= first <= b:
                start = a
            if last is not None and a <= last <= b:
                stop = b
        for s in samples:
            if s.key:
                key = s.at
            if s.at + s.size > first:
                start = min(first, key if key is not None else s.at)
                break
        if last is not None:
            for s in samples:
                if s.at <= last < s.at + s.size - 1:
                    stop = s.at + s.size - 1
                    break
        return start, stop

    @staticmethod
    def looks_like_video(origin):
        kind = origin.headers.get("Content-Type", "").lower()
        return kind.startswith(("video/", "application/mp4", "application/octet-stream", "binary/"))

    @staticmethod
    def bounds(origin, start):
        match = re.fullmatch(rf"bytes {start}-(\d+)/(\d+|\*)", origin.headers.get("Content-Range", ""))
        if not match:
            raise Unsupported("unexpected range")
        end, total = int(match[1]), None if match[2] == "*" else int(match[2])
        if end < start or total is not None and end >= total:
            raise Unsupported("bad range")
        if origin.content_length is not None and origin.content_length != end - start + 1:
            raise Unsupported("wrong range length")
        return end, total

    @staticmethod
    async def peek(origin):
        head = b""
        while len(head) < 400 and not origin.content.at_eof():
            head += await origin.content.read(PIECE)
        return head

    @staticmethod
    def reply(origin, kind=None):
        gone = HOP | {"content-md5", "digest", "content-digest", "repr-digest", "alt-svc"}
        rows = [(k, v) for k, v in origin.headers.items() if k.lower() not in gone]
        given = origin.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if kind and not given.startswith(("video/", "audio/", "application/")) or given.startswith(VAGUE):
            # The image filter takes unnamed data for pictures and would replace it.
            rows = [(k, v) for k, v in rows if k.lower() != "content-type"]
            rows.append(("Content-Type", {"mp4": "video/mp4", "ts": "video/mp2t"}.get(kind, given or VAGUE[0])))
        return rows

    async def stream(self, request, origin, status, headers, length):
        out = web.StreamResponse(status=status, headers=None)
        for k, v in headers:
            out.headers.add(k, v)
        if length is not None:
            out.content_length = length
        await out.prepare(request)
        return out

    async def plain(self, request, origin, head, _):
        length = origin.headers.get("Content-Length")
        out = await self.stream(request, origin, origin.status, self.reply(origin), int(length) if length else None)
        if head:
            await out.write(head)
        async for piece in origin.content.iter_chunked(PIECE):
            await out.write(piece)
        await out.write_eof()
        return out

    async def segment(self, request, origin, head, address, headers):
        with request[TIMING].measure("download"):
            data = head + await self.whole(origin, SEGMENT)

        async def before():
            """A segment may start with pictures that depend on the previous one."""
            place = self.earlier.get(address)
            if place is None:
                return []
            if place not in self.tails:
                async with self.ask(place, {k: v for k, v in headers.items() if k.lower() != "range"},
                                    {"Accept-Encoding": "identity"}.items()) as r:
                    if r.status != 200:
                        return []
                    self.remember(self.tails, place, tail(await self.whole(r, SEGMENT)), 40)
            return self.tails[place]
        try:
            if "Range" not in headers:
                self.remember(self.tails, address, tail(data), 40)
            data = await clean_ts(data, self.judge_for(address, request[TIMING]), before)
            self.counts["ts_segments"] += 1
            with suppress(Exception):
                if origin.status == 200 and request[TIMING].quality:
                    request[TIMING].media_ms = self.videos[address][1]
        except Unsupported as error:
            if "protected" in str(error) or "stream type" in str(error):
                self.counts["passed_ts_" + str(error).replace(" ", "_")] += 1
            else:
                raise
        return web.Response(status=origin.status, body=data, headers=self.reply(origin, "ts"))

    async def proven_start(self, address, headers, head, start, end, total):
        """Never start the box parser on arbitrary picture bytes: walk the headers up to a real fragment.

        Only the start matters. From a real start the cleaner knows every picture, and hides one cut by the end."""
        at, probes = start, 0
        while start and at <= end:  # a file always starts with a box
            need = min(24, end - at + 1)
            data = head[at - start:at - start + 24]
            if len(data) < need:
                if probes == 8:
                    raise Unsupported("unverified fragment start")
                data = await self.part(address, headers, at, at + need - 1)
                probes += 1
            box = mp4_index.box(data, 0, len(data))
            if not box:
                raise Unsupported("cut fragment header")
            kind, body, size = box
            if kind not in MP4_BOXES or kind == b"mdat" or size is None or total is not None and at + size > total:
                raise Unsupported("unmapped fragment range")
            if kind == b"moof":
                # Four letters can appear inside a picture. A fragment always opens with its own 16-byte header.
                if data[body:body + 8] != b"\0\0\0\x10mfhd" or size < body + 16:
                    raise Unsupported("unmapped fragment range")
                return
            at += size
        if start and at != end + 1:
            raise Unsupported("cut fragment box")

    async def movie(self, request, origin, address, headers, head, wanted, start, first, last, tracks):
        reply = self.reply(origin, "mp4")
        size = origin.content_length
        if wanted:
            end, total = self.bounds(origin, start)
            final = end if last is None else min(last, end)
            if final < first:
                raise Unsupported("short range")
            size = final - first + 1
            reply = [(k, v) for k, v in reply if k.lower() != "content-range"]
            reply.append(("Content-Range", f"bytes {first}-{final}/{total if total is not None else '*'}"))
        plain = {k: v for k, v in headers.items() if k.lower() != "range"}
        classify = self.judge_for(address, request[TIMING])
        if tracks is None and (known := self.start_of(address)) and known != address:
            with request[TIMING].measure("download"):
                tracks = self.index.get(known) or await self.header(known, plain)

        if wanted and not any(t.samples for t in (tracks or {}).values()):
            await self.proven_start(address, plain, head, start, end, total)

        async def begin(tracks):
            cleaner = Mp4Cleaner(classify, start, tracks, first=first if wanted else 0, last=final if wanted else None)
            try:
                return cleaner, await cleaner.feed(head)
            except BaseException:
                cleaner.cancel()
                raise

        try:
            cleaner, ready = await begin(tracks)
        except Unsupported as error:
            if str(error) == "pictures before the index":
                cleaner, ready = await begin(await self.header(address, headers))
            elif str(error) == "fragment without a header":
                # No playlist told which header it needs: the newest from the same place.
                # A wrong one cannot be decoded, and what is not decoded is hidden.
                near = self.starts.get(urljoin(address, "."))
                if not near:
                    raise
                tracks = self.index.get(near) or await self.header(near, plain)
                cleaner, ready = await begin(tracks)
            elif self.can_pass(error) and start == first:
                self.counts["passed_" + str(error).replace(" ", "_")] += 1
                return await self.plain(request, origin, head, None)
            else:
                raise
        self.counts["mp4_answers"] += 1
        if address not in self.index and cleaner.tracks and tracks is None:
            self.keep(address, cleaner.tracks)  # a small file has fully arrived by now
        place, left = start, size
        try:
            out = await self.stream(request, origin, origin.status, reply, size)

            async def send(data):
                nonlocal place, left
                skip = max(0, first - place) if wanted else 0
                place += len(data)
                data = data[skip:]
                if left is not None:
                    data = data[:left]
                    left -= len(data)
                if data:
                    await out.write(data)
            await send(ready)
            async for piece in self.chunks(origin, request[TIMING]):
                await send(await cleaner.feed(piece))
                if address not in self.index and cleaner.tracks and tracks is None:
                    self.keep(address, cleaner.tracks)
            await send(await cleaner.end(None if classify.thorough else send))
            await out.write_eof()
            with suppress(Exception):
                request[TIMING].media_ms = cleaner.media_ms
        except Unsupported as error:
            # The answer has begun, so it can only be cut short. Nothing unjudged was sent.
            self.counts["stopped_" + str(error).replace(" ", "_")[:40]] += 1
            if request.transport:
                request.transport.abort()
        finally:
            cleaner.cancel()
        return out

    @staticmethod
    def can_pass(error):
        """Formats that cannot be filtered yet behave as they did before this service."""
        return str(error) in {"copy protected", "dvh1", "dvhe", "encv", "mp4v",
                              "ap4h", "apcn", "vp08", "dvav", "dva1"}


def application(classify, token):
    gate = Gateway(classify, token)
    app = web.Application(client_max_size=1 << 20)
    app.router.add_route("*", "/{path:.*}", gate.serve)
    app.on_startup.append(gate.start)
    app.on_cleanup.append(gate.stop)
    return app


def relay_classifier(token):
    from downstream.relay_pool import RelaySlot
    slot = RelaySlot(token)

    async def classify(body):
        # Slightly older than the newest screen, so page images go first.
        value = await slot.exchange(body, "image/jpeg", max(0, int(time.monotonic() * 1000) - 1500))
        decision = value["decision"]
        if decision["action"] == "allow" and decision.get("modelEvidenceComplete") is not True:
            raise RuntimeError("incomplete evidence")
        return decision["action"]
    return classify


if __name__ == "__main__":
    release = Path(__file__).resolve().parent
    sys.path.insert(0, str(release))
    secret = Path(os.environ.get("PURELINE_TOKEN_FILE", "/srv/pureline-poc/modal-client/relay.token")).read_text().strip()
    web.run_app(application(relay_classifier(secret), secret), host="127.0.0.1",
                port=int(os.environ.get("PURELINE_VIDEO_PORT", "18240")), access_log=None, print=None,
                handler_cancellation=True, shutdown_timeout=2)  # open videos must not hold up a restart
