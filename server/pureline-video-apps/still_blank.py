"""Hide VP9 and AV1 samples without changing their size.

A hidden stretch starts with a small grey key frame, so nothing decoded before it can
show again. A tiny second frame follows it once, and is then shown again and again. The rest of each sample is
padding that decoders skip: zeros in VP9, padding units in AV1.
"""
from __future__ import annotations

import os
from fractions import Fraction
from functools import lru_cache

import av
import numpy as np

from h264_blank import Bits, Unsupported

os.environ.setdefault("SVT_LOG", "1")  # errors only
ENCODERS = {"vp9": ("libvpx-vp9", {"crf": "63", "b": "0", "lag-in-frames": "0", "auto-alt-ref": "0", "error-resilient": "1", "deadline": "good",
                                   "cpu-used": "2", "tile-columns": "0"}),
            "av1": ("libsvtav1", {"preset": "10", "crf": "63", "svtav1-params": "pred-struct=1:lookahead=0:tile-columns=0"})}


@lru_cache(64)
def grey(codec, width, height, layout):
    """Two encoded frames of plain grey: one that stands alone and one that repeats it."""
    name, options = ENCODERS[codec]
    context = av.CodecContext.create(name, "w")
    context.width, context.height, context.pix_fmt = width, height, layout
    context.time_base, context.framerate, context.gop_size = Fraction(1, 25), Fraction(25), 1000
    context.options = options
    out = []
    for i in range(6):
        frame = av.VideoFrame(width, height, layout)
        value = 128 << 2 if layout.endswith("10le") else 128
        for plane in frame.planes:
            plane.update(np.full(plane.buffer_size // (2 if layout.endswith("10le") else 1), value,
                                 "<u2" if layout.endswith("10le") else np.uint8).tobytes())
        frame.pts = i
        out += context.encode(frame)
    out += context.encode(None)
    if len(out) != 6 or not out[0].is_keyframe:
        raise Unsupported("no grey picture")
    first, second = bytes(out[0]), bytes(out[1])
    if codec == "vp9":
        return first, second, next(i for i in range(8) if stores(second)[2] >> i & 1)
    reader = AV1()
    reader.read(first)
    # Frames before it that fill no store leave nothing behind and can be left out.
    for frame in out[1:]:
        (visible, _, slot, *_), = reader.read(bytes(frame))
        if visible and slot is not None:
            return first, bytes(frame), slot
    raise Unsupported("no grey picture")


def units(sample):
    """[(type, start, end)] of the AV1 units in a sample."""
    out, at = [], 0
    while at < len(sample):
        start, head = at, sample[at]
        at += 2 if head & 4 else 1
        size = len(sample) - at
        if head & 2:
            size = shift = 0
            while True:
                byte = sample[at]
                size, shift, at = size | (byte & 127) << shift, shift + 7, at + 1
                if not byte & 128:
                    break
        if head & 128 or at + size > len(sample):
            raise Unsupported("bad unit")
        out.append((head >> 3 & 15, start, at + size))
        at += size
    return out


def padding(size):
    """One AV1 padding unit of exactly this many bytes."""
    if not size:
        return b""
    for width in range(1, 9):
        body = size - 1 - width
        if body >= 0 and body < 1 << 7 * width:
            length = bytes((body >> 7 * i & 127) | (128 if i < width - 1 else 0) for i in range(width))
            # The last byte that is not zero ends the unit.
            return b"\x7a" + length + (b"\0" * (body - 1) + b"\x80" if body else b"")
    raise Unsupported("no room for padding")


def frames(sample):
    """The VP9 frames packed in one sample."""
    mark = sample[-1]
    count, width = (mark & 7) + 1, (mark >> 3 & 3) + 1
    start = len(sample) - 2 - count * width
    if mark & 0xE0 != 0xC0 or start < 0 or sample[start] != mark:
        return [sample]
    out, at = [], 0
    for i in range(count):
        size = int.from_bytes(sample[start + 1 + i * width:start + 1 + (i + 1) * width], "little")
        out.append(sample[at:at + size])
        at += size
    return [x for x in out if x]


def stores(frame):
    """(visible, store it repeats or None, stores it fills) of a VP9 frame."""
    b = Bits(frame[:24])
    if b.u(2) != 2:
        raise Unsupported("not a frame")
    profile = b.u(1) | b.u(1) << 1
    if profile == 3:
        b.u(1)
    if b.u(1):
        return True, b.u(3), 0
    inter, visible, resilient = b.u(1), b.u(1), b.u(1)
    if not inter:
        return bool(visible), None, 255
    alone = 0 if visible else b.u(1)
    if not resilient:
        b.u(2)
    if alone:
        b.u(24)
        if profile:
            if profile >= 2:
                b.u(1)
            if b.u(3) != 7:
                b.u(1)
                if profile in (1, 3):
                    b.u(3)
            elif profile in (1, 3):
                b.u(1)
    return bool(visible), None, b.u(8)


class AV1:
    """Just enough of the AV1 headers to know which picture store holds what."""

    def __init__(self):
        self.sequence = None

    def read(self, sample):
        """[(visible, store it repeats or None, first store it fills or None, stores filled, key)]"""
        out = []
        for kind, start, end in units(sample):
            at = start + (2 if sample[start] & 4 else 1)
            if sample[start] & 2:
                while sample[at] & 128:
                    at += 1
                at += 1
            if kind == 1:
                self.learn(Bits(sample[at:end]))
            elif kind in (3, 6):
                out.append(self.frame(Bits(sample[at:min(end, at + 40)])))
        return out

    def learn(self, b):
        b.u(3)
        b.u(1)
        if b.u(1):
            raise Unsupported("still picture")
        if b.u(1):
            raise Unsupported("timing in sequence")
        delay = b.u(1)
        for _ in range(b.u(5) + 1):
            b.u(12)
            if b.u(5) > 7:
                b.u(1)
            if delay and b.u(1):
                b.u(4)
        w, h = b.u(4) + 1, b.u(4) + 1
        b.u(w + h)
        if b.u(1):
            raise Unsupported("frame numbers")
        b.u(3)
        b.u(4)
        order = b.u(1)
        if order:
            b.u(2)
        screen = 2 if b.u(1) else b.u(1)
        whole = (2 if b.u(1) else b.u(1)) if screen else 2
        self.sequence = screen, whole, b.u(3) + 1 if order else 0

    def frame(self, b):
        if self.sequence is None:
            raise Unsupported("no sequence")
        screen, whole, order = self.sequence
        if b.u(1):
            return True, b.u(3), None, 0, False
        kind, visible = b.u(2), b.u(1)
        if not visible:
            b.u(1)
        key = kind == 0
        resilient = 1 if kind == 3 or key and visible else b.u(1)
        b.u(1)
        content = b.u(1) if screen == 2 else screen
        if content and whole == 2:
            b.u(1)
        if kind != 3:
            b.u(1)
        b.u(order)
        if not (kind in (0, 2) or resilient):
            b.u(3)
        filled = 255 if kind == 3 or key and visible else b.u(8)
        return bool(visible), None, next((i for i in range(8) if filled >> i & 1), None), filled, key


class StillBlanker:
    """Stage 0: nothing hidden yet. 1: the grey key frame was placed. 2: its second frame too."""

    def __init__(self, codec):
        self.codec, self.shape, self.stage, self.reader = codec, None, 0, AV1()
        self.safe = [False] * 8  # picture stores whose picture was already allowed and shown

    def shown(self, sample):
        self.stage = 0
        if self.codec == "vp9":
            found = [(*stores(f), False) for f in frames(sample)]
        else:
            # A key frame may be shown only once.
            found = [(visible, again, filled, key) for visible, again, _, filled, key in self.reader.read(sample)]
        for visible, again, filled, key in found:
            if again is not None:
                self.safe[again] = True
            self.safe = [visible and not key if filled >> i & 1 else x for i, x in enumerate(self.safe)]

    def fit(self, frame, size):
        if self.codec == "vp9":
            return frame + b"\0" * (size - len(frame)) if len(frame) <= size else None
        frame = b"".join(frame[a:b] for kind, a, b in units(frame) if kind != 2)  # not stored in files
        if len(frame) == size - 1 or len(frame) > size:
            return None
        return frame + padding(size - len(frame))

    def again(self, slot, size):
        """Show a picture store once more: one byte in VP9, three in AV1."""
        if self.codec == "vp9":
            profile = 0 if self.stage else {"yuv420p": 0, "yuv420p10le": 2, "yuv420p12le": 2}.get(self.shape[2], 1)
            # The low profile bit comes first.
            return bytes([0x88 | (profile & 1) << 5 | (profile >> 1) << 4 | slot]) + b"\0" * (size - 1)
        body = 0x88 | slot << 4
        if size == 4:
            return bytes([0x1A, 0x81, 0, body])  # one byte is too little for padding
        return bytes([0x1A, 1, body]) + padding(size - 3) if size >= 3 else None

    def hide(self, sample, key):
        if self.shape is None:
            raise Unsupported("unknown picture size")
        width, height, layout = self.shape
        # The library's VP9 encoder has no 10-bit; an 8-bit key frame may follow anything.
        whole, second, slot = grey(self.codec, width, height, "yuv420p" if self.codec == "vp9" else layout)
        size, out = len(sample), None
        if self.stage == 2 and not key:
            return self.again(slot, size) or padding(size)
        if self.stage == 1 and not key and (out := self.fit(second, size)):
            self.stage = 2
            return out
        if self.codec == "av1" and self.stage == 0 and not key and True in self.safe:
            # Grey needs two samples of some size in a row, and Apple's decoder stops at a
            # sample without a picture. Repeating an allowed picture always fits.
            if out := self.again(self.safe.index(True), size):
                return out
        if out := self.fit(whole, size):
            self.stage = 1
            return out
        # Too small for the grey picture: the last allowed one stays.
        if self.stage == 0 and True in self.safe and self.codec == "vp9":
            out = self.again(self.safe.index(True), size)
        elif self.stage and self.codec == "vp9":
            out = self.again(0, size)
        if not out and self.codec == "av1" and size > 1:
            out = padding(size)
        if not out:
            raise Unsupported("small picture")
        return out
