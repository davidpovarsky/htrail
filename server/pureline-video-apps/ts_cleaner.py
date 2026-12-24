"""The same filter for MPEG-TS segments of HTTP live streaming.

A segment is short and self-contained, so it is judged whole. Hidden pictures keep their
exact place: new bytes are written back into the same positions of the same packets.
"""
from __future__ import annotations

import re

from cleaner import BLANKERS, Gate, Picture
from h264_blank import Unsupported

START = re.compile(b"\0\0\1")
KINDS = {0x1B: "h264", 0x24: "hevc"}
# Unit types of (parameter sets, pictures that start afresh).
TYPES = {"h264": ({7, 8}, {5}), "hevc": ({32, 33, 34}, set(range(16, 24)))}
VIDEO = {0x01, 0x02, 0x10, 0x1B, 0x24, 0x33, 0x42, 0xD1, 0xDB}


def packets(data):
    for at in range(0, len(data), 188):
        if data[at] != 0x47:
            raise Unsupported("lost sync")
        flags = data[at + 3]
        if flags >> 6:
            raise Unsupported("copy protected")
        body = at + 4 + (1 + data[at + 4] if flags & 32 else 0)
        yield (data[at + 1] & 31) << 8 | data[at + 2], data[at + 1] >> 6 & 1, body if flags & 16 else at + 188, at + 188


def section(data, at):
    at += 1 + data[at]
    return at, at + 3 + ((data[at + 1] & 15) << 8 | data[at + 2]) - 4


def stamp(b):
    return ((b[0] >> 1 & 7) << 30 | b[1] << 22 | (b[2] >> 1) << 15 | b[3] << 7 | b[4] >> 1) / 90000


def find_video(data):
    maps, video = set(), None
    for pid, start, body, _ in packets(data):
        if pid == 0 and start:
            at, end = section(data, body)
            maps |= {(data[i + 2] & 31) << 8 | data[i + 3] for i in range(at + 8, end, 4) if data[i] or data[i + 1]}
        elif pid in maps and start:
            at, end = section(data, body)
            i = at + 12 + ((data[at + 10] & 15) << 8 | data[at + 11])
            while i < end:
                kind, key = data[i], (data[i + 1] & 31) << 8 | data[i + 2]
                if kind in VIDEO:
                    if video not in (None, (kind, key)):
                        raise Unsupported("several video tracks")
                    video = kind, key
                i += 5 + ((data[i + 3] & 15) << 8 | data[i + 4])
            return video
    raise Unsupported("no program")


def begins(kind, first, second):
    """(is a slice, may only stand at the start of a picture, slice starts a picture)"""
    if kind == "h264":
        unit = first & 31
        return 1 <= unit <= 5, unit in (6, 7, 8, 9, 14, 15, 16, 17, 18), bool(second & 128)
    unit = first >> 1 & 63
    return unit < 32, unit in (32, 33, 34, 35, 39, 41, 42, 43, 44) or 48 <= unit <= 55, None


def pictures(data, pid, kind="h264"):
    """[(pts, payload, [(position in file, length)])], one entry per picture.

    Muxers may start a packet group in the middle of a picture, so pictures are found in
    the joined stream. A time belongs to the first picture that starts in its group.
    """
    stream, runs, times = bytearray(), [], []
    for key, start, body, end in packets(data):
        if key != pid or body >= end:
            continue
        if start:
            if data[body:body + 3] != b"\0\0\1":
                raise Unsupported("bad picture packet")
            if data[body + 7] & 128:
                times.append((len(stream), stamp(data[body + 9:body + 14])))
            body += 9 + data[body + 8]
        if body < end:
            runs.append((len(stream), body, end - body))
            stream += data[body:end]
    if not times:
        raise Unsupported("picture without a time")
    cuts, seen = [0], False
    for m in START.finditer(stream):
        a = m.start()
        if a + 5 >= len(stream):
            break
        piece, opener, fresh = begins(kind, stream[a + 3], stream[a + 4])
        if fresh is None:
            fresh = bool(stream[a + 5] & 128)
        if seen and (opener or piece and fresh):
            cuts.append(a)
            seen = False
        seen = seen or piece
    found, t, r, pts = [], 0, 0, times[0][1] - .04
    for a, b in zip(cuts, [*cuts[1:], len(stream)]):
        due = None
        while t < len(times) and times[t][0] <= a + 3:
            due, t = times[t][1], t + 1
        pts = pts + .001 if due is None else due
        places, at = [], a
        while at < b:
            while runs[r][0] + runs[r][2] <= at:
                r += 1
            offset = at - runs[r][0]
            size = min(b - at, runs[r][2] - offset)
            places.append((runs[r][1] + offset, size))
            at += size
        found.append((pts, bytes(stream[a:b]), places))
    return found


def split(payload):
    """[(start of unit, end of unit)] of start-code separated units."""
    marks = [m.start() for m in START.finditer(payload)]
    return [(a + 3, b) for a, b in zip(marks, [*marks[1:], len(payload)])]


def hide(blanker, payload):
    places = split(payload)
    nals = [bytes(payload[a:b]) for a, b in places]
    trimmed = [n.rstrip(b"\0") for n in nals]
    out = bytearray(payload)
    for (a, b), old, new in zip(places, trimmed, blanker.hide(trimmed)):
        if new == old:
            continue
        spare = b - a - len(new)
        # A filler unit of its own needs a start code, a type and an end byte.
        fill = b"\0\0\1" + blanker.filler
        out[a:b] = new + (fill + b"\xff" * (spare - len(fill) - 1) + b"\x80" if spare > len(fill) else b"\0" * spare)
    return bytes(out)


def units(payload, kind):
    shift, mask = (0, 31) if kind == "h264" else (1, 63)
    return {payload[a] >> shift & mask for a, b in split(payload) if b > a}


def fresh(payload, kind):
    """A picture that can be decoded without earlier ones."""
    kinds = units(payload, kind)
    return bool(kinds & TYPES[kind][1] or kind == "h264" and 7 in kinds)


def read(data):
    """(codec, pictures) of the video in a segment, or None."""
    if len(data) % 188:
        raise Unsupported("cut packet")
    video = find_video(data)
    if video is None:
        return None
    if video[0] not in KINDS:
        raise Unsupported(f"stream type {video[0]}")
    return KINDS[video[0]], pictures(data, video[1], KINDS[video[0]])


def tail(data):
    """The last group of a segment: what the start of the next one may depend on."""
    codec, items = read(data) or (None, [])
    for n in range(len(items) - 1, -1, -1):
        if fresh(items[n][1], codec):
            return [(pts, payload) for pts, payload, _ in items[n:]]
    return []


async def clean_ts(data, classify, before=None):
    """before: async function giving the tail of the previous segment, asked only if needed."""
    found = read(data)
    if found is None:
        return data
    codec, items = found
    blanker, out = BLANKERS[codec](), bytearray(data)
    gate, last = Gate(codec, b"", lambda p: hide(blanker, p.data), classify), None

    def learn(payload):
        for a, b in split(payload):
            blanker.learn(bytes(payload[a:b]).rstrip(b"\0") or b"\0")

    def store():
        for p in gate.ready():
            if len(p.result) != len(p.data):
                raise Unsupported("size changed")
            at = 0
            for place, size in items[p.at][2] if p.at >= 0 else ():
                out[place:place + size] = p.result[at:at + size]
                at += size
    queue = [(pts, payload, n) for n, (pts, payload, _) in enumerate(items)]
    if items and not fresh(items[0][1], codec):
        earlier = await before() if before else []
        queue = [(pts, payload, -1) for pts, payload in earlier] + queue
        for payload in [x[1] for x in reversed(items)] if not earlier else ():
            if units(payload, codec) & TYPES[codec][0]:
                learn(payload)  # without them the first pictures could not even be hidden
    try:
        for pts, payload, n in queue:
            if last is not None and pts < last - 90000:
                pts += (1 << 33) / 90000  # the clock wraps after 26 hours
            last = pts
            if units(payload, codec) & TYPES[codec][0]:
                # Known even when this picture is shown: a later one may have to be hidden.
                learn(payload)
            await gate.push(Picture(payload, pts, fresh(payload, codec), n))
            store()
        await gate.finish()
        store()
    finally:
        gate.cancel()
    return bytes(out)
