"""Hide pictures inside an H.264 stream without re-encoding and without changing any size.

A hidden slice keeps its own header, so numbering, order and reference handling stay
valid. Only the picture data changes: "copy the previous picture" for P and B slices,
plain grey for I slices. The bytes saved are filled with a filler unit, so every offset
in the file, playlist or range request stays correct.

Anything this module does not fully understand raises Unsupported; callers fail closed.
"""
from __future__ import annotations


class Unsupported(Exception):
    pass


class Bits:
    def __init__(self, data):
        self.value, self.size, self.at = int.from_bytes(data, "big"), len(data) * 8, 0

    def u(self, n):
        if self.at + n > self.size:
            raise Unsupported("short unit")
        self.at += n
        return self.value >> (self.size - self.at) & ((1 << n) - 1)

    def ue(self):
        zeros = 0
        while not self.u(1):
            zeros += 1
            if zeros > 32:
                raise Unsupported("bad code")
        return (1 << zeros) - 1 + self.u(zeros)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k % 2 else -(k // 2)


def unescape(data):
    if b"\0\0\3" not in data:
        return bytes(data)
    out, zeros = bytearray(), 0
    for b in data:
        if zeros >= 2 and b == 3:
            zeros = 0
            continue
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


def escape(data):
    out, zeros = bytearray(), 0
    for b in data:
        if zeros >= 2 and b <= 3:
            out.append(3)
            zeros = 0
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


def scaling_list(r, size):
    last = following = 8
    for _ in range(size):
        if following:
            following = (last + r.se()) % 256
        last = following or last


def parse_sps(nal):
    r = Bits(unescape(nal[1:]))
    s = {"profile": r.u(8), "chroma": 1, "planes": 0}
    r.u(16)
    s["id"] = r.ue()
    if s["profile"] in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
        s["chroma"] = r.ue()
        if s["chroma"] == 3:
            s["planes"] = r.u(1)
        r.ue(), r.ue(), r.u(1)
        if r.u(1):
            for i in range(8 if s["chroma"] != 3 else 12):
                if r.u(1):
                    scaling_list(r, 16 if i < 6 else 64)
    s["frame_num_bits"] = r.ue() + 4
    s["poc"] = r.ue()
    s["poc_bits"] = s["delta_zero"] = 0
    if s["poc"] == 0:
        s["poc_bits"] = r.ue() + 4
    elif s["poc"] == 1:
        s["delta_zero"] = r.u(1)
        r.se(), r.se()
        for _ in range(r.ue()):
            r.se()
    r.ue(), r.u(1)
    s["mbs"] = r.ue() + 1
    rows = r.ue() + 1
    s["frame_only"] = r.u(1)
    s["mbaff"] = 0 if s["frame_only"] else r.u(1)
    s["width"] = s["mbs"]
    s["rows"] = rows * (2 - s["frame_only"])
    return s


def parse_pps(nal):
    r = Bits(unescape(nal[1:]))
    p = {"id": r.ue(), "sps": r.ue(), "cabac": r.u(1), "bottom": r.u(1)}
    if r.ue():
        raise Unsupported("slice groups")
    p["refs"] = (r.ue() + 1, r.ue() + 1)
    p["weighted"], p["bipred"] = r.u(1), r.u(2)
    p["qp"] = 26 + r.se()
    r.se(), r.se()
    p["deblock"], _, p["redundant"] = r.u(1), r.u(1), r.u(1)
    return p


# (m, n) start values of exactly the contexts used below, by cabac_init_idc.
INTRA = {3: (20, -15), 4: (2, 54), 5: (3, 74), 6: (-28, 127), 7: (-23, 104), 8: (-6, 53), 9: (-1, 54),
         10: (7, 51), 60: (0, 41), 64: (-9, 83), 85: (-17, 123), 86: (-12, 115), 87: (-16, 122), 88: (-11, 115)}
SKIP = {0: ({0: (23, 33), 1: (23, 2), 2: (21, 0)}, {0: (18, 64), 1: (9, 43), 2: (29, 0)}),
        1: ({0: (22, 25), 1: (34, 0), 2: (16, 0)}, {0: (26, 34), 1: (19, 22), 2: (40, 0)}),
        2: ({0: (29, 16), 1: (25, 0), 2: (14, 0)}, {0: (20, 40), 1: (20, 10), 2: (29, 0)})}
LPS = [int(x) for x in """128 176 208 240 128 167 197 227 128 158 187 216 123 150 178 205 116 142 169 195 111 135 160 185
105 128 152 175 100 122 144 166 95 116 137 158 90 110 130 150 85 104 123 142 81 99 117 135 77 94 111 128 73 89 105 122
69 85 100 116 66 80 95 110 62 76 90 104 59 72 86 99 56 69 81 94 53 65 77 89 51 62 73 85 48 59 69 80 46 56 66 76
43 53 63 72 41 50 59 69 39 48 56 65 37 45 54 62 35 43 51 59 33 41 48 56 32 39 46 53 30 37 43 50 29 35 41 48
27 33 39 45 26 31 37 43 24 30 35 41 23 28 33 39 22 27 32 37 21 26 30 35 20 24 29 33 19 23 27 31 18 22 26 30
17 21 25 28 16 20 23 27 15 19 22 25 14 18 21 24 14 17 20 23 13 16 19 22 12 15 18 21 12 14 17 20 11 14 16 19
11 13 15 18 10 12 15 17 10 12 14 16 9 11 13 15 9 11 12 14 8 10 12 14 8 9 11 13 7 9 11 12 7 9 10 12 7 8 10 11
6 8 9 11 6 7 9 10 6 7 8 9 2 2 2 2""".split()]
NEXT_LPS = [0, 0, 1, 2, 2, 4, 4, 5, 6, 7, 8, 9, 9, 11, 11, 12, 13, 13, 15, 15, 16, 16, 18, 18, 19, 19, 21, 21, 22, 22,
            23, 24, 24, 25, 26, 26, 27, 27, 28, 29, 29, 30, 30, 30, 31, 32, 32, 33, 33, 33, 34, 34, 35, 35, 35, 36, 36,
            36, 37, 37, 37, 38, 38, 63]


class Cabac:
    def __init__(self, bits, qp, table):
        self.bits, self.low, self.range, self.waiting, self.first = bits, 0, 510, 0, True
        self.state = {}
        for key, (m, n) in table.items():
            v = min(126, max(1, ((m * min(51, max(0, qp))) >> 4) + n))
            self.state[key] = [63 - v, 0] if v <= 63 else [v - 64, 1]

    def put(self, bit):
        if self.first:
            self.first = False
        else:
            self.bits.append(bit)
        self.bits.extend([1 - bit] * self.waiting)
        self.waiting = 0

    def renew(self):
        while self.range < 256:
            if self.low < 256:
                self.put(0)
            elif self.low >= 512:
                self.low -= 512
                self.put(1)
            else:
                self.low -= 256
                self.waiting += 1
            self.range <<= 1
            self.low <<= 1

    def code(self, key, bit):
        s = self.state[key]
        lps = LPS[s[0] * 4 + (self.range >> 6 & 3)]
        self.range -= lps
        if bit != s[1]:
            self.low += self.range
            self.range = lps
            if s[0] == 0:
                s[1] ^= 1
            s[0] = NEXT_LPS[s[0]]
        elif s[0] < 62:
            s[0] += 1
        self.renew()

    def bypass(self, bit):
        self.low <<= 1
        if bit:
            self.low += self.range
        if self.low >= 1024:
            self.low -= 1024
            self.put(1)
        elif self.low < 512:
            self.put(0)
        else:
            self.low -= 512
            self.waiting += 1

    def end(self, last):
        self.range -= 2
        if not last:
            return self.renew()
        self.low += self.range
        self.range = 2
        self.renew()
        self.put(self.low >> 9 & 1)
        self.bits.extend([self.low >> 8 & 1, 1])  # the second is the stop bit


def ue_bits(n):
    text = bin(n + 1)[2:]
    return [0] * (len(text) - 1) + [int(c) for c in text]


class Blanker:
    """Knows the parameter sets of one stream and hides its slices."""

    header_size, filler = 1, b"\x0c"

    def __init__(self):
        self.sps, self.pps, self.cache = {}, {}, {}

    def learn(self, nal):
        kind = nal[0] & 31
        if kind == 7:
            s = parse_sps(nal)
            self.sps[s["id"]] = s
        elif kind == 8:
            p = parse_pps(nal)
            self.pps[p["id"]] = p
        else:
            return
        self.cache.clear()

    def header(self, nal):
        """Return (first macroblock, (header bits, their number), slice facts)."""
        kind, ref = nal[0] & 31, nal[0] >> 5 & 3
        raw = unescape(nal[1:])
        r = Bits(raw[:400])
        first, slice_type, pps_id = r.ue(), r.ue() % 5, r.ue()
        try:
            p = self.pps[pps_id]
            s = self.sps[p["sps"]]
        except KeyError:
            raise Unsupported("unknown parameter set") from None
        if s["chroma"] != 1 or slice_type > 2:
            raise Unsupported("picture format")
        r.u(s["frame_num_bits"])
        field = 0
        if not s["frame_only"]:
            field = r.u(1)
            if field:
                r.u(1)
            elif s["mbaff"]:
                raise Unsupported("mixed interlacing")
        if kind == 5:
            r.ue()
        if s["poc"] == 0:
            r.u(s["poc_bits"])
            if p["bottom"] and not field:
                r.se()
        elif s["poc"] == 1 and not s["delta_zero"]:
            r.se()
            if p["bottom"] and not field:
                r.se()
        if p["redundant"]:
            r.ue()
        if slice_type == 1:
            r.u(1)
        refs, weights = list(p["refs"]), None
        if slice_type != 2:
            if r.u(1):
                refs[0] = r.ue() + 1
                if slice_type == 1:
                    refs[1] = r.ue() + 1
            for _ in range(1 + (slice_type == 1)):
                if r.u(1):
                    while r.ue() != 3:
                        r.ue()
        if (p["weighted"] and slice_type == 0) or (p["bipred"] == 1 and slice_type == 1):
            # The brightness table would tint a repeated picture, so the hidden slice
            # gets a neutral one: no weights for any reference.
            start, lists = r.at, refs[:1 + (slice_type == 1)]
            r.ue(), r.ue()
            for count in lists:
                for _ in range(count):
                    if r.u(1):
                        r.se(), r.se()
                    if r.u(1):
                        r.se(), r.se(), r.se(), r.se()
            weights = start, r.at, 2 + 2 * sum(lists)
        if ref:
            if kind == 5:
                r.u(2)
            elif r.u(1):
                while (op := r.ue()):
                    r.ue()
                    if op == 3:
                        r.ue()
        init = r.ue() if p["cabac"] and slice_type != 2 else 0
        qp = p["qp"] + r.se()
        if p["deblock"] and r.ue() != 1:
            r.se(), r.se()
        total = s["width"] * s["rows"] // (1 + field)
        end, r.at = r.at, 0
        if weights is None:
            head, size = r.u(end), end
        else:
            start, stop, neutral = weights
            head = (r.u(start) << 2 | 3) << (neutral - 2)  # two zero codes, then flags off
            r.at = stop
            head, size = head << (end - stop) | r.u(end - stop), start + neutral + end - stop
        return first, (head, size), (slice_type, p["cabac"], init, qp, s["width"], total)

    def data(self, first, count, facts, align):
        """Bits of `count` hidden macroblocks, stop bit included."""
        kind, cabac, init, qp, width, _ = facts
        key = (first % width, count, facts, align)
        if key in self.cache:
            return self.cache[key]
        bits = []
        if not cabac:
            if kind == 2:
                bits += ([0, 0, 1, 0, 0] + [1, 1, 1]) * count  # flat 16x16, no detail
            else:
                bits += ue_bits(count)
            bits.append(1)
        else:
            bits += [1] * align
            if init > 2:
                raise Unsupported("bad table")
            c = Cabac(bits, qp, INTRA if kind == 2 else SKIP[init][kind])
            for i in range(count):
                if kind == 2:
                    left = i > 0 and (first + i) % width > 0
                    up = i >= width
                    c.code(3 + left + up, 1)
                    c.end(False)
                    c.code(6, 0), c.code(7, 0), c.code(9, 1), c.code(10, 0)
                    c.code(64, 0), c.code(60, 0)
                    c.code(85 + (not left) + 2 * (not up), 0)
                else:
                    c.code(0, 1)  # neighbours, where present, are skipped too
                c.end(i == count - 1)
        if len(self.cache) > 64:
            self.cache.clear()
        self.cache[key] = bits
        return bits

    def hide(self, nals):
        """Hide one picture given as whole units. Returns units of the same total size."""
        slices = [n for n, u in enumerate(nals) if u and u[0] & 31 in (1, 5)]
        heads = {n: self.header(nals[n]) for n in slices}
        out = []
        for n, nal in enumerate(nals):
            kind = nal[0] & 31 if nal else 0
            if n not in heads:
                if kind in (2, 3, 4, 19, 20, 21):
                    raise Unsupported("extended stream")
                out.append(nal)
                continue
            first, (value, size), facts = heads[n]
            later = [h[0] for m, h in heads.items() if m > n and h[0] > first]
            count = (min(later) if later else facts[5]) - first
            if count <= 0:
                raise Unsupported("slice order")
            bits = self.data(first, count, facts, -size % 8)
            value = value << len(bits) | int("".join(map(str, bits)), 2)
            size += len(bits)
            body = (value << -size % 8).to_bytes((size + 7) // 8, "big")
            new = nal[:1] + escape(body)
            if len(new) > len(nal):
                # Less data than "copy everything" needs: there is no picture in it.
                out.append(nal)
                continue
            out.append(new)
        return out


def pack(nals, sizes, prefix, filler=b"\x0c"):
    """Lay units out in exactly the original space. `prefix` is the length-field size."""
    out = bytearray()
    for nal, size in zip(nals, sizes):
        spare = size - len(nal)
        if spare >= prefix + len(filler) + 1:
            fill = spare - prefix
            out += len(nal).to_bytes(prefix, "big") + nal
            out += fill.to_bytes(prefix, "big") + filler + b"\xff" * (fill - len(filler) - 1) + b"\x80"
        else:
            out += size.to_bytes(prefix, "big") + nal + b"\0" * spare
    return bytes(out)


def split(sample, prefix):
    nals, at = [], 0
    while at < len(sample):
        size = int.from_bytes(sample[at:at + prefix], "big")
        if at + prefix + size > len(sample):
            raise Unsupported("unit crosses sample")
        nals.append(sample[at + prefix:at + prefix + size])
        at += prefix + size
    return nals


def hide_sample(blanker, sample, prefix=4):
    nals = split(sample, prefix)
    for nal in nals:
        if nal:
            blanker.learn(nal)
    out = pack(blanker.hide(nals), [len(n) for n in nals], prefix, blanker.filler)
    if len(out) != len(sample):
        raise Unsupported("size changed")
    return out
