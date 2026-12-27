"""Decide which parts of a video may be seen, and hide the rest while the bytes flow.

Pictures are decoded in order, samples of them are judged, and bytes are released only
up to the last picture that was allowed. After a blocked picture everything stays hidden
until a key picture that was itself allowed. Any failure hides; nothing is guessed.
"""
from __future__ import annotations

import asyncio
import io
import logging
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor

import av
import numpy as np

import mp4_index
from h264_blank import Blanker, Unsupported, hide_sample, split
from h265_blank import Blanker265
from still_blank import StillBlanker

av.logging.set_level(None)
logging.getLogger("libav").setLevel(logging.CRITICAL)

GAP = .45           # seconds between judged pictures
CLOSE = .12         # flashing pictures are judged at most this often
CUT = 14            # mean brightness change that counts as a new scene
EDGE = 960          # smaller pictures missed small figures
PAD = .5            # seconds kept hidden after a blocked picture
LOOK_AHEAD = 12     # judged pictures in flight for one video
CODECS = {b"avc1": "h264", b"avc3": "h264", b"hvc1": "hevc", b"hev1": "hevc",
          b"vp09": "vp9", b"av01": "av1"}
DECODERS = {"av1": "libdav1d"}
BLANKERS = {"h264": Blanker, "hevc": Blanker265}
WORKERS = ThreadPoolExecutor(2, thread_name_prefix="decode")
COUNTS = Counter()


def jpeg(frame):
    scale = min(1, EDGE / max(frame.width, frame.height))
    image = frame.to_image(width=max(2, int(frame.width * scale) & ~1), height=max(2, int(frame.height * scale) & ~1))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=82)
    return out.getvalue()


def thumb(frame):
    plane = frame.planes[0]
    luma = np.frombuffer(plane, np.uint8)
    if frame.format.name.endswith(("10le", "12le")):
        luma = luma.view("<u2").reshape(-1, plane.line_size // 2)[:frame.height, :frame.width] >> 2
    else:
        luma = luma.reshape(-1, plane.line_size)[:frame.height, :frame.width]
    return luma[::max(1, frame.height // 27), ::max(1, frame.width // 48)].astype(np.int16)


class Decoder:
    """Turns pictures in stream order into the few that need a verdict. Runs in a worker."""

    def __init__(self, codec, extra):
        self.codec, self.extra = codec, extra
        self.restart()

    def restart(self):
        self.context = av.CodecContext.create(DECODERS.get(self.codec, self.codec), "r")
        if self.extra:
            self.context.extradata = self.extra
        self.context.thread_count = 1
        if self.codec == "h264":
            # Otherwise files that do not state their reordering lose pictures, and what
            # was not seen is hidden: a few grey pictures at the end of each group.
            self.context.options = {"strict": "1"}
        self.last, self.when, self.frame = None, None, None

    shape = None  # of the newest picture

    def feed(self, items):
        """items: (data, pts) or None for the end. Returns [(pts, jpeg)] to judge."""
        picked = []
        for item in items:
            packet = None
            if item is not None:
                packet = av.Packet(item[0])
                packet.pts = round(item[1] * 90000)
            for frame in self.context.decode(packet):
                if frame.pts is None:
                    raise Unsupported("picture without a time")
                self.shape = frame.width, frame.height, frame.format.name
                now, small = frame.pts / 90000, thumb(frame)
                cut = (self.last is None or small.shape != self.last.shape
                       or np.abs(small - self.last).mean() >= CUT)
                # `last` stays as it was, so a change right after a judged picture is
                # still seen as one a moment later. Nothing past it is released before.
                if cut and self.last is not None and now - self.when < CLOSE:
                    self.frame = now, frame
                elif cut or now - self.when >= GAP:
                    # The picture before a change closes the old scene.
                    if cut and self.frame is not None and self.frame[0] - self.when >= CLOSE:
                        picked.append((self.frame[0], jpeg(self.frame[1])))
                    picked.append((now, jpeg(frame)))
                    self.last, self.when, self.frame = small, now, None
                else:
                    self.frame = now, frame
            if item is None:
                if self.frame is not None:
                    picked.append((self.frame[0], jpeg(self.frame[1])))
                self.restart()
        return picked


class Picture:
    __slots__ = ("data", "pts", "key", "at", "result", "group")

    def __init__(self, data, pts, key, at):
        self.data, self.pts, self.key, self.at, self.result, self.group = data, pts, key, at, None, 0


class Gate:
    """Pictures in, the same number of same-size pictures out, hidden where needed.

    A group runs from one key picture to the next and is decoded on its own, so a new
    group can always be judged, whatever happened before it.
    """

    def __init__(self, codec, extra, hide, classify, show=lambda p: None):
        # hide(picture) gives its hidden bytes; show(picture) is told what was released.
        self.hide, self.show, self.classify = hide, show, classify
        self.timing = getattr(classify, "timing", None)
        self.decoder = Decoder(codec, extra)
        self.waiting = deque()      # pictures without a result, in stream order
        self.verdicts = deque()     # (pts, group, task)
        self.group, self.batch = 0, []
        self.closed = {}            # group -> all its verdicts are known to be queued
        self.clear = {}             # group -> allowed up to this time
        self.blocked = set()
        self.hidden_until = float("-inf")
        self.hiding = None          # group being hidden

    async def push(self, picture):
        if picture.key and self.batch_group():
            await self.end_group()
        if picture.key or not self.group:
            self.group += 1
        picture.group = self.group
        self.waiting.append(picture)
        self.batch.append((picture.data, picture.pts))
        if len(self.batch) >= 8:
            await self.decode()

    def batch_group(self):
        return bool(self.group and self.group not in self.closed)

    async def end_group(self):
        self.batch.append(None)
        await self.decode()
        self.closed[self.group] = True

    async def decode(self):
        batch, self.batch = self.batch, []
        if not batch:
            return
        if self.group in self.blocked and not getattr(self.classify, "thorough", False):
            if batch[-1] is None:
                self.decoder.restart()
            return
        start = time.monotonic()
        try:
            picked = await asyncio.get_running_loop().run_in_executor(WORKERS, self.decoder.feed, batch)
        except Exception as error:
            COUNTS["decode_" + type(error).__name__] += 1
            self.blocked.add(self.group)
            self.decoder.restart()
            return
        finally:
            if self.timing:
                self.timing.seconds["decode"] += time.monotonic() - start
                if self.decoder.shape:
                    self.timing.quality = "%dx%d" % self.decoder.shape[:2]
        for pts, body in picked:
            self.verdicts.append((pts, self.group, asyncio.ensure_future(
                self.classify(body, pts) if hasattr(self.classify, "thorough") else self.classify(body))))
        self.settle()
        while len(self.verdicts) > LOOK_AHEAD:
            await self.wait_one()

    def settle(self):
        while self.verdicts and self.verdicts[0][2].done():
            pts, group, task = self.verdicts.popleft()
            if group in self.blocked:
                task.exception() if not task.cancelled() else None
                continue
            try:
                allowed = task.result() == "allow"
            except Exception:
                COUNTS["verdict_failed"] += 1
                allowed = False
            if allowed and pts >= self.hidden_until:
                self.clear[group] = max(pts, self.clear.get(group, pts))
            else:
                if not allowed:
                    COUNTS["blocked_moments"] += 1
                    self.hidden_until = pts + PAD
                self.blocked.add(group)

    async def wait_one(self):
        await asyncio.wait([self.verdicts[0][2]])
        self.settle()

    def ready(self):
        """Results that are final, in stream order."""
        if self.timing:
            with self.timing.measure("rebuild"):
                yield from self._ready()
        else:
            yield from self._ready()

    def _ready(self):
        open_groups = {group for _, group, _ in self.verdicts}
        while self.waiting:
            p = self.waiting[0]
            if self.hiding != p.group:
                if p.pts <= self.clear.get(p.group, float("-inf")):
                    p.result = p.data
                    self.show(p)
                elif p.group in self.blocked or (p.group in self.closed and p.group not in open_groups):
                    self.hiding = p.group
                else:
                    return
            if self.hiding == p.group:
                p.result = self.hide(p)
                COUNTS["hidden"] += 1
            self.waiting.popleft()
            yield p

    async def finish(self, flush=None):
        if self.batch_group():
            await self.end_group()
        while self.verdicts:
            if flush:
                await flush()
            await self.wait_one()

    def cancel(self):
        for _, _, task in self.verdicts:
            task.cancel()


def still(gate):
    """Hiding for VP9 and AV1, where a small grey picture replaces the sample."""
    blanker = StillBlanker(gate.decoder.codec)

    def hide(p):
        blanker.shape = gate.decoder.shape or blanker.shape
        return blanker.hide(p.data, p.key)
    gate.hide, gate.show = hide, lambda p: blanker.shown(p.data)


def open_gate(track, classify):
    codec = supported(track)
    gate = Gate(codec, track.extra, None, classify)
    if codec not in BLANKERS:
        gate.decoder = Decoder(codec, b"")  # everything needed is in the key samples
        still(gate)
        return gate
    blanker = BLANKERS[codec]()
    for unit in track.units:
        blanker.learn(unit)

    def learn(p):
        """Tables inside a shown picture may be needed to hide a later one."""
        if p.key:
            for unit in split(p.data, track.prefix):
                if unit:
                    blanker.learn(unit)
    gate.hide = lambda p: hide_sample(blanker, p.data, track.prefix)
    if track.codec in (b"avc3", b"hev1"):
        gate.show = learn
    return gate


def supported(track):
    if track.codec not in CODECS or not track.units and track.codec in (b"avc1", b"hvc1"):
        raise Unsupported(track.codec.decode("latin1"))
    return CODECS[track.codec]


class Mp4Cleaner:
    """Bytes of an MP4 from position `at` in, the same bytes with hidden pictures out.

    `tracks` is needed when the bytes do not start with the movie header. Any whole or
    fragmented file works; pictures must be stored in decoding order, as all do.
    """

    def __init__(self, classify, at=0, tracks=None, *, first=0, last=None):
        self.first, self.last, self.ticks = first, last, 0
        self.classify, self.tracks = classify, tracks or {}
        self.data, self.base, self.next = bytearray(), at, at
        self.gate, self.todo = None, deque()
        self.known = False
        self.given = any(t.samples for t in self.tracks.values())
        if tracks:
            self.prepare([s for t in self.video() for s in t.samples])
        if self.given and at:
            self.next = float("inf")  # the middle of a file: no box starts here

    def video(self):
        return [t for t in self.tracks.values() if t.kind == b"vide"]

    @property
    def media_ms(self):
        video = self.video()
        if self.ticks and video and video[0].has_clock:
            return self.ticks * 1000 / video[0].scale

    def prepare(self, samples):
        video = self.video()
        if not video:
            return
        if len(video) > 1:
            raise Unsupported("several video tracks")
        if self.gate is None:
            self.gate = open_gate(video[0], self.classify)
        last = self.todo[-1].at if self.todo else self.base - 1
        for s in samples:
            if s.at < self.base or not s.size:
                continue
            if s.at <= last:
                raise Unsupported("pictures out of order")
            last = s.at
            self.todo.append(s)
        self.known = self.known or bool(samples)

    def boxes(self):
        """Read box headers up to the bytes that have arrived."""
        end = self.base + len(self.data)
        while self.next < end:
            found = mp4_index.box(self.data, self.next - self.base, len(self.data))
            if found is None:
                return
            kind, body, stop = found
            if not kind.isalnum() and kind not in (b"free", b"\xa9too"):
                raise Unsupported("not a box")
            if kind in (b"moov", b"moof"):
                if stop is None or stop > len(self.data):
                    if stop is None or stop - body > 32 << 20:
                        raise Unsupported("large index")
                    return
                if kind == b"moov" and not self.given:
                    self.tracks = mp4_index.read_moov(self.data, body, stop)
                    self.prepare([s for t in self.video() for s in t.samples])
                elif kind == b"moof":
                    if not self.tracks:
                        raise Unsupported("fragment without a header")
                    found = mp4_index.read_moof(self.data, self.next, body, stop, self.tracks)
                    self.known = True
                    for samples in found.values():
                        self.prepare(samples)
            elif kind == b"mdat" and not self.known and not (self.tracks and not self.video()):
                raise Unsupported("pictures before the index")
            self.next = float("inf") if stop is None else self.base + stop

    async def feed(self, chunk):
        self.data += chunk
        self.boxes()
        end = self.base + len(self.data)
        while self.todo and self.todo[0].at + self.todo[0].size <= end:
            s = self.todo.popleft()
            body = bytes(self.data[s.at - self.base:s.at - self.base + s.size])
            await self.gate.push(Picture(body, s.pts, s.key, s.at))
            # Only whole pictures in the reply count. Decoding can need bytes on either side.
            try:
                if self.ticks is not None and s.at >= self.first and (self.last is None or s.at + s.size <= self.last + 1):
                    self.ticks = self.ticks + s.ticks if s.ticks else None
            except Exception:
                self.ticks = None
        return self.take()

    def take(self):
        limit = self.base + len(self.data)
        if self.gate:
            for p in self.gate.ready():
                if len(p.result) != len(p.data):
                    raise Unsupported("size changed")
                self.data[p.at - self.base:p.at - self.base + len(p.data)] = p.result
            if self.gate.waiting:
                limit = min(limit, self.gate.waiting[0].at)
        if self.todo:
            limit = min(limit, self.todo[0].at)
        if self.next < limit:
            limit = self.next  # an index that has not fully arrived
        out = bytes(self.data[:limit - self.base])
        del self.data[:len(out)]
        self.base += len(out)
        return out

    async def end(self, send=None):
        async def flush():
            # A short movie may fit in one read. Release only the same final
            # prefix as feed(), even when later judgments are still pending.
            if data := self.take():
                await send(data)

        if self.gate:
            await self.gate.finish(flush if send else None)
        out = self.take()
        if self.data and (self.todo or self.gate and self.gate.waiting):
            # Cut off inside a picture: those bytes were never judged.
            COUNTS["cut_picture"] += 1
            self.data[self.todo[0].at - self.base if self.todo else 0:] = b"\0" * len(
                self.data[self.todo[0].at - self.base if self.todo else 0:])
        out += bytes(self.data)
        self.data.clear()
        return out

    def cancel(self):
        if self.gate:
            self.gate.cancel()
