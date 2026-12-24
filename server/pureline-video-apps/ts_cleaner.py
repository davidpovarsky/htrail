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


def pictures(data, pid):
    """[(pts, payload, [(position in file, length)])], one entry per picture packet group."""
    found = []
    for key, start, body, end in packets(data):
        if key != pid or body >= end:
            continue
        if start:
            if data[body:body + 3] != b"\0\0\1":
                raise Unsupported("bad picture packet")
            if not data[body + 7] & 128:
                raise Unsupported("picture without a time")
            pts = stamp(data[body + 9:body + 14])
            body += 9 + data[body + 8]
            found.append((pts, bytearray(), []))
        elif not found:
            raise Unsupported("segment starts inside a picture")
        found[-1][1].extend(data[body:end])
        found[-1][2].append((body, end - body))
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


async def clean_ts(data, classify):
    if len(data) % 188:
        raise Unsupported("cut packet")
    video = find_video(data)
    if video is None:
        return data
    kind, pid = video
    if kind not in KINDS:
        raise Unsupported(f"stream type {kind}")
    blanker, out = BLANKERS[KINDS[kind]](), bytearray(data)
    tables, fresh = TYPES[KINDS[kind]]
    shift, mask = (0, 31) if kind == 0x1B else (1, 63)
    gate, items, last = Gate(KINDS[kind], b"", lambda payload: hide(blanker, payload), classify), pictures(data, pid), None

    def store():
        for p in gate.ready():
            if len(p.result) != len(p.data):
                raise Unsupported("size changed")
            at = 0
            for place, size in items[p.at][2]:
                out[place:place + size] = p.result[at:at + size]
                at += size
    try:
        for n, (pts, payload, _) in enumerate(items):
            if last is not None and pts < last - 90000:
                pts += (1 << 33) / 90000  # the clock wraps after 26 hours
            last = pts
            places = split(payload)
            kinds = {payload[a] >> shift & mask for a, b in places if b > a}
            if kinds & tables:
                # Known even when this picture is shown: a later one may have to be hidden.
                for a, b in places:
                    blanker.learn(bytes(payload[a:b]).rstrip(b"\0") or b"\0")
            await gate.push(Picture(bytes(payload), pts, bool(kinds & fresh or 7 in kinds and kind == 0x1B), n))
            store()
        await gate.finish()
        store()
    finally:
        gate.cancel()
    if gate.waiting:
        raise Unsupported("undecided pictures")
    return bytes(out)
