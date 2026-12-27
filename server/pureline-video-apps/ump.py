"""YouTube's own stream format: parts of several files, mixed in one answer.

Each video segment inside is an ordinary piece of MP4 or WebM, so it goes through the same
cleaners and comes back with the same length. All other parts pass, in their order.
Format as documented by the open source googlevideo project (LuanRT, MIT).
"""
from __future__ import annotations

from collections import OrderedDict, deque

from cleaner import COUNTS, Mp4Cleaner
from h264_blank import Unsupported
from webm import WebmCleaner

ENCRYPTED, HEADER, MEDIA, END, FORMAT = 12, 20, 21, 22, 42
MAXIMUM_PART = 64 << 20


def number(data, at):
    """(value, next position), or None when bytes are missing. Not the protobuf kind."""
    if at >= len(data):
        return None
    first = data[at]
    width = 1 if first < 128 else 2 if first < 192 else 3 if first < 224 else 4 if first < 240 else 5
    if at + width > len(data):
        return None
    if width == 5:
        return int.from_bytes(data[at + 1:at + 5], "little"), at + 5
    value = first & (127 if width == 1 else 255 >> width)
    for i in range(1, width):
        value |= data[at + i] << (8 * i - width)
    return value, at + width


def fields(data):
    """The top fields of a protobuf message; the last of each number."""
    out, at = {}, 0

    def plain():
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            value, shift, at = value | (byte & 127) << shift, shift + 7, at + 1
            if byte < 128:
                return value
    try:
        while at < len(data):
            tag = plain()
            if tag & 7 == 0:
                out[tag >> 3] = plain()
            elif tag & 7 == 2:
                size = plain()
                out[tag >> 3], at = bytes(data[at:at + size]), at + size
            elif tag & 7 in (1, 5):
                at += 8 if tag & 7 == 1 else 4
            else:
                raise Unsupported("bad message")
    except IndexError:
        raise Unsupported("bad message") from None
    return out


class Formats:
    """What headers and descriptions told about each file, kept between answers."""

    def __init__(self):
        self.kinds, self.starts = OrderedDict(), OrderedDict()

    @staticmethod
    def put(store, key, value):
        store.pop(key, None)
        store[key] = value
        while len(store) > 2000:
            store.popitem(last=False)


class Segment:
    def __init__(self, key, first, cleaner):
        self.key, self.first, self.cleaner = key, first, cleaner
        self.clean = bytearray()


class UmpCleaner:
    def __init__(self, judge_for, formats):
        self.judge_for, self.formats = judge_for, formats
        self.media_ms = 0
        self.data, self.open, self.queue = bytearray(), {}, deque()  # queue: bytes or [head, segment, size]

    def header(self, body):
        about = fields(body)
        video = about.get(2, b"").decode("latin1")
        key = video, about.get(13) or (about.get(3), about.get(4), about.get(5))
        kind, first = self.formats.kinds.get(key, b""), bool(about.get(8))
        if kind.startswith(b"audio/"):
            return None
        if about.get(7):
            raise Unsupported("packed media")
        if about.get(17) or not first and key not in self.formats.starts:
            raise Unsupported("segment without a start")
        classify, start = self.judge_for("youtube:" + video), self.formats.starts.get(key)
        if first:
            start = None
        if kind.startswith(b"video/webm"):
            return Segment(key, first, WebmCleaner(classify, start))
        if kind.startswith(b"video/mp4"):
            return Segment(key, first, Mp4Cleaner(classify, 0, start))
        raise Unsupported("unknown media")

    async def part(self, kind, head, body):
        if kind == ENCRYPTED:
            raise Unsupported("encrypted media")
        if kind == FORMAT:
            about = fields(body)
            if 5 in about:
                self.formats.put(self.formats.kinds, (about.get(1, b"").decode("latin1"), about.get(2)), about[5])
        elif kind == HEADER:
            self.open[fields(body).get(1, 0)] = self.header(body)
        elif kind in (MEDIA, END) and body:
            if body[0] not in self.open:
                raise Unsupported("media without a header")
            segment = self.open[body[0]]
            if segment:
                if kind == MEDIA:
                    self.queue.append([head + body[:1], segment, len(body) - 1])
                    segment.clean += await segment.cleaner.feed(body[1:])
                    return
                segment.clean += await segment.cleaner.end()
                # An answer can carry several video segments, interleaved with audio.
                try:
                    if self.media_ms is not None and (not segment.first or getattr(segment.cleaner, "known", False)):
                        duration = getattr(segment.cleaner, "media_ms", None)
                        self.media_ms = self.media_ms + duration if duration else None
                except Exception:
                    self.media_ms = None
                if segment.first:
                    known = segment.cleaner.tracks if isinstance(segment.cleaner, Mp4Cleaner) else segment.cleaner.about
                    self.formats.put(self.formats.starts, segment.key, known)
                    COUNTS["youtube_files"] += 1
                else:
                    COUNTS["youtube_segments"] += 1
            if kind == END:
                self.open.pop(body[0])
        self.queue.append(head + body)

    async def feed(self, chunk):
        self.data += chunk
        while (kind := number(self.data, 0)) and (size := number(self.data, kind[1])):
            (kind, _), (size, at) = kind, size
            if size > MAXIMUM_PART:
                raise Unsupported("large part")
            if at + size > len(self.data):
                break
            head, body = bytes(self.data[:at]), bytes(self.data[at:at + size])
            del self.data[:at + size]
            await self.part(kind, head, body)
        return self.take()

    def take(self):
        # Verdicts that arrived meanwhile may have released more.
        for segment in self.open.values():
            if segment:
                segment.clean += segment.cleaner.take()
        out = bytearray()
        while self.queue:
            item = self.queue[0]
            if isinstance(item, list):
                head, segment, size = item
                if len(segment.clean) < size:
                    break
                item = head + bytes(segment.clean[:size])
                del segment.clean[:size]
            out += item
            self.queue.popleft()
        return bytes(out)

    async def end(self):
        if self.data or any(self.open.values()):
            self.media_ms = None
            COUNTS["youtube_cut"] += 1  # what was not finished is not passed on
        return self.take()

    def cancel(self):
        for segment in self.open.values():
            if segment:
                segment.cleaner.cancel()
