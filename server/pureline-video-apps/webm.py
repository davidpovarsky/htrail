"""The same filter for WebM bytes (VP9 and AV1), as YouTube sends them."""
from __future__ import annotations

from collections import deque

from cleaner import Gate, Picture, still
from h264_blank import Unsupported

INSIDE = {0x18538067, 0x1F43B675, 0xA0, 0x1654AE6B, 0xAE, 0x1549A966}  # segment, cluster, group, tracks, track, info
CLUSTER, GROUP = 0x1F43B675, 0xA0
CODECS = {b"V_VP9": "vp9", b"V_AV1": "av1"}
LARGE = 64 << 20


def vint(data, at, keep):
    """(value, next position); None when bytes are missing. keep: leave the length mark in, as in names."""
    if at >= len(data):
        return None
    width = 9 - data[at].bit_length()
    if width > 8:
        raise Unsupported("bad element")
    if at + width > len(data):
        return None
    value = int.from_bytes(data[at:at + width], "big")
    if not keep:
        value &= (1 << 7 * width) - 1
        if value == (1 << 7 * width) - 1:
            value = None  # unknown length
    return value, at + width


class WebmCleaner:
    """Bytes in, the same number of bytes out. `start` is what an earlier header part told."""

    def __init__(self, classify, start=None):
        self.classify = classify
        self.about = dict(start or {"scale": 1_000_000, "codec": None, "track": None, "kind": None, "number": None})
        self.data, self.base, self.next = bytearray(), 0, 0
        self.time, self.gate, self.waiting = 0, None, deque()
        self.group = None  # (end, block) of an open block group

    def open(self):
        codec = self.about["codec"]
        if codec not in CODECS:
            raise Unsupported("webm " + (codec or b"unknown").decode("latin1"))
        self.gate = Gate(CODECS[codec], b"", None, self.classify)
        still(self.gate)

    async def block(self, at, end, key):
        """at..end: the content of a block, positions in self.data."""
        number, at = vint(self.data, at, False)
        if number != self.about["track"]:
            return
        time, flags = int.from_bytes(self.data[at:at + 2], "big", signed=True), self.data[at + 2]
        if flags & 6:
            raise Unsupported("laced pictures")
        if self.gate is None:
            self.open()
        at += 3
        self.waiting.append(self.base + at)
        await self.gate.push(Picture(bytes(self.data[at:end]), (self.time + time) * self.about["scale"] / 1e9,
                                     bool(flags & 128) if key is None else key, self.base + at))

    async def close_group(self):
        if self.group:
            _, block, referenced = self.group
            self.group = None
            if block:
                await self.block(*block, not referenced)

    async def feed(self, chunk):
        self.data += chunk
        while True:
            at = self.next - self.base
            if self.group and self.next >= self.group[0]:
                await self.close_group()
            name = vint(self.data, at, True)
            size = name and vint(self.data, name[1], False)
            if not size:
                break
            name, (size, body) = name[0], size
            if name in INSIDE:
                if name == GROUP:
                    if size is None or size > LARGE:
                        raise Unsupported("large group")
                    if body + size > len(self.data):
                        break  # its parts are only understood together
                    self.group = [self.base + body + size, None, False]
                self.next = self.base + body
                continue
            if size is None or size > LARGE:
                raise Unsupported("large element")
            end = body + size
            if end > len(self.data):
                break
            if name == 0xE7:
                self.time = int.from_bytes(self.data[body:end], "big")
            elif name == 0x2AD7B1:
                self.about["scale"] = int.from_bytes(self.data[body:end], "big")
            elif name == 0xD7:
                self.about["number"] = int.from_bytes(self.data[body:end], "big")
            elif name == 0x83 and self.data[body] == 1:
                if self.about["track"] is not None:
                    raise Unsupported("several video tracks")
                self.about["track"] = self.about["number"]
            elif name == 0x86 and bytes(self.data[body:body + 2]) == b"V_":
                self.about["codec"] = bytes(self.data[body:end]).rstrip(b"\0")
            elif name == 0x6D80:
                raise Unsupported("copy protected")
            elif name == 0xA3:
                await self.block(body, end, None)
            elif name == 0xA1 and self.group:
                self.group[1] = body, end
            elif name == 0xFB and self.group:
                self.group[2] = True
            self.next = self.base + end
        return self.take()

    def take(self):
        limit = min(self.next, self.base + len(self.data))
        if self.gate:
            for p in self.gate.ready():
                if len(p.result) != len(p.data):
                    raise Unsupported("size changed")
                self.data[p.at - self.base:p.at - self.base + len(p.data)] = p.result
                self.waiting.popleft()
            if self.waiting:
                limit = min(limit, self.waiting[0])
        if self.group:
            limit = min(limit, self.next)
        out = bytes(self.data[:limit - self.base])
        del self.data[:len(out)]
        self.base += len(out)
        return out

    async def end(self):
        await self.close_group()
        if self.gate:
            await self.gate.finish()
        out = self.take()
        if self.data:
            raise Unsupported("cut element")
        return out

    def cancel(self):
        if self.gate:
            self.gate.cancel()
