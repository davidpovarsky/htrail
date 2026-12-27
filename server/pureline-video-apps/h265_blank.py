"""The same as h264_blank for H.265: hidden slices keep their header and their size.

Differences: the loop-filter side data and weights are switched off in the header, and
streams coded in rows (the usual x265 output) get new row positions.
"""
from __future__ import annotations

from h264_blank import Bits, Cabac, Unsupported, escape, unescape

I = 2
# Start values by table number (0 for I slices). Names follow the standard.
CONTEXTS = {
    "split": ([139, 141, 157], [107, 139, 126], [107, 139, 126]),
    "skip": (None, [197, 185, 201], [197, 185, 201]),
    "bypass": ([154], [154], [154]),
    "part": ([184], None, None),
    "luma": ([184], None, None),
    "chroma": ([63], None, None),
    "merge": (None, [122], [137]),
    "tree": ([153, 138, 138], None, None),
    "cbf": ([111, 141], None, None),
    "cbfc": ([94, 138, 182, 154], None, None),
}


def start_states(table, qp):
    out = {}
    for name, rows in CONTEXTS.items():
        for i, v in enumerate(rows[table] or ()):
            m, n = (v >> 4) * 5 - 45, ((v & 15) << 3) - 16
            out[name, i] = m, n
    return out


def log2up(n):
    return (n - 1).bit_length()


def scaling(r):
    for size in range(4):
        for _ in range(0, 6, 3 if size == 3 else 1):
            if not r.u(1):
                r.ue()
            else:
                if size > 1:
                    r.se()
                for _ in range(min(64, 1 << (4 + (size << 1)))):
                    r.se()


def reference_set(r, index, sets, in_slice):
    """[(distance, used)] of one short-term set."""
    if index and r.u(1):
        source = sets[index - 1 - (r.ue() if in_slice else 0)]
        sign = r.u(1)
        shift = (1 - 2 * sign) * (r.ue() + 1)
        out = []
        for j in range(len(source) + 1):
            used = r.u(1)
            keep = 1 if used else r.u(1)
            if keep:
                distance = shift + (source[j][0] if j < len(source) else 0)
                if distance:
                    out.append((distance, used))
        # Order matters for sets predicted from this one: near to far, past first.
        return sorted([d for d in out if d[0] < 0], reverse=True) + sorted(d for d in out if d[0] > 0)
    counts, out = (r.ue(), r.ue()), []
    if max(counts) > 16:
        raise Unsupported("bad reference set")
    for sign, count in zip((-1, 1), counts):
        distance = 0
        for _ in range(count):
            distance += sign * (r.ue() + 1)
            out.append((distance, r.u(1)))
    return out


def parse_sps(nal):
    r = Bits(unescape(nal[2:]))
    r.u(4)
    layers = r.u(3)
    r.u(1), r.u(88), r.u(8)
    flags = [(r.u(1), r.u(1)) for _ in range(layers)]
    if layers:
        r.u(2 * (8 - layers))
    for profile, level in flags:
        r.u(88 * profile + 8 * level)
    s = {"id": r.ue(), "chroma": r.ue()}
    if s["chroma"] == 3:
        r.u(1)
    s["w"], s["h"] = r.ue(), r.ue()
    if r.u(1):
        r.ue(), r.ue(), r.ue(), r.ue()
    r.ue(), r.ue()
    s["poc_bits"] = r.ue() + 4
    for _ in range(layers + 1 if r.u(1) else 1):
        r.ue(), r.ue(), r.ue()
    s["min_cb"] = r.ue() + 3
    s["ctb"] = s["min_cb"] + r.ue()
    s["min_tb"] = r.ue() + 2
    s["max_tb"] = s["min_tb"] + r.ue()
    r.ue()
    s["depth"] = r.ue()
    if r.u(1) and r.u(1):
        scaling(r)
    r.u(1)
    s["sao"] = r.u(1)
    s["pcm"] = None
    if r.u(1):
        r.u(8)
        low = r.ue() + 3
        s["pcm"] = low, low + r.ue()
        r.u(1)
    s["sets"] = []
    for i in range(r.ue()):
        s["sets"].append(reference_set(r, i, s["sets"], False))
    s["long"], s["long_used"] = r.u(1), []
    if s["long"]:
        for _ in range(r.ue()):
            r.u(s["poc_bits"])
            s["long_used"].append(r.u(1))
    s["mvp"] = r.u(1)
    side = (1 << s["ctb"]) - 1
    s["cols"], s["rows"] = (s["w"] + side) >> s["ctb"], (s["h"] + side) >> s["ctb"]
    return s


def parse_pps(nal):
    r = Bits(unescape(nal[2:]))
    p = {"id": r.ue(), "sps": r.ue(), "dependent": r.u(1), "output": r.u(1), "extra": r.u(3)}
    r.u(1)
    p["init_flag"] = r.u(1)
    p["refs"] = r.ue() + 1, r.ue() + 1
    p["qp"] = 26 + r.se()
    r.u(2)
    if r.u(1):
        r.ue()
    r.se(), r.se()
    p["chroma_qp"], p["weighted"], p["bipred"], p["bypass"] = r.u(1), r.u(1), r.u(1), r.u(1)
    p["tiles"], p["rows"] = r.u(1), r.u(1)
    if p["tiles"]:
        raise Unsupported("tiles")
    p["across"] = r.u(1)
    p["override"] = p["no_deblock"] = 0
    if r.u(1):
        p["override"], p["no_deblock"] = r.u(1), r.u(1)
        if not p["no_deblock"]:
            r.se(), r.se()
    if r.u(1):
        scaling(r)
    p["lists"] = r.u(1)
    r.ue()
    p["extension"] = r.u(1)
    return p


def ue_text(n):
    text = bin(n + 1)[2:]
    return "0" * (len(text) - 1) + text


class Blanker265:
    header_size, filler = 2, b"\x4c\x01"

    def __init__(self):
        self.sps, self.pps, self.cache = {}, {}, {}

    def learn(self, nal):
        kind = nal[0] >> 1 & 63
        if kind == 33:
            s = parse_sps(nal)
            self.sps[s["id"]] = s
        elif kind == 34:
            p = parse_pps(nal)
            self.pps[p["id"]] = p
        else:
            return
        self.cache.clear()

    def header(self, nal):
        """(first block, header text up to the row positions, text after them, facts)."""
        kind = nal[0] >> 1 & 63
        raw = unescape(nal[2:3000])
        text = bin(int.from_bytes(b"\1" + raw, "big"))[3:]
        r = Bits(raw)
        cuts = []    # (from, to, replacement)
        first = r.u(1)
        if 16 <= kind <= 23:
            r.u(1)
        try:
            p = self.pps[r.ue()]
            s = self.sps[p["sps"]]
        except KeyError:
            raise Unsupported("unknown parameter set") from None
        if s["chroma"] != 1:
            raise Unsupported("picture format")
        address = 0
        if not first:
            if p["dependent"] and r.u(1):
                raise Unsupported("dependent slices")
            address = r.u(log2up(s["cols"] * s["rows"]))
        r.u(p["extra"])
        slice_type = r.ue()
        if p["output"]:
            r.u(1)
        current = mvp = 0
        if kind not in (19, 20):
            r.u(s["poc_bits"])
            if not r.u(1):
                refs = reference_set(r, len(s["sets"]), s["sets"], True)
            else:
                refs = s["sets"][r.u(log2up(len(s["sets"]))) if len(s["sets"]) > 1 else 0]
            current = sum(used for _, used in refs)
            if s["long"]:
                known = len(s["long_used"])
                listed = r.ue() if known else 0
                for i in range(listed + r.ue()):
                    if i < listed:
                        current += s["long_used"][r.u(log2up(known)) if known > 1 else 0]
                    else:
                        r.u(s["poc_bits"])
                        current += r.u(1)
                    if r.u(1):
                        r.ue()
            if s["mvp"]:
                mvp = r.u(1)
                # A hidden skip block must not inherit motion from the last visible frame.
                # Remove the associated collocated reference fields below as well.
                cuts.append((r.at - 1, r.at, "0"))
        sao = 0
        if s["sao"]:
            sao = r.u(2)
            cuts.append((r.at - 2, r.at, "00"))
        init, merge = 0, 0
        if slice_type != I:
            both = slice_type == 0
            refs = list(p["refs"])
            if r.u(1):
                refs[0] = r.ue() + 1
                if both:
                    refs[1] = r.ue() + 1
            if p["lists"] and current > 1:
                for count in refs[:1 + both]:
                    if r.u(1):
                        r.u(count * log2up(current))
            if both:
                r.u(1)
            if p["init_flag"]:
                init = r.u(1)
            if mvp:
                at = r.at
                near = r.u(1) if both else 1
                if refs[0 if near else 1] > 1:
                    r.ue()
                cuts.append((at, r.at, ""))
            if p["weighted"] and not both or p["bipred"] and both:
                at = r.at
                r.ue(), r.se()
                for count in refs[:1 + both]:
                    luma, chroma = [r.u(1) for _ in range(count)], [r.u(1) for _ in range(count)]
                    for a, b in zip(luma, chroma):
                        for _ in range(2 * a + 4 * b):
                            r.se()
                cuts.append((at, r.at, "11" + "0" * 2 * sum(refs[:1 + both])))
            merge = 5 - r.ue()
        qp = p["qp"] + r.se()
        if p["chroma_qp"]:
            r.se(), r.se()
        off = p["no_deblock"]
        if p["override"] and r.u(1):
            off = r.u(1)
            if not off:
                r.se(), r.se()
        if p["across"] and (sao or not off):
            r.u(1)
            if off:  # present only because of the side data that was just switched off
                cuts.append((r.at - 1, r.at, ""))
        out, at = "", 0
        for a, b, new in cuts:
            out += text[at:a] + new
            at = b
        out += text[at:r.at]
        if p["rows"]:
            points = r.ue()
            if points:
                r.u(points * (r.ue() + 1))
        at = r.at
        if p["extension"]:
            r.u(8 * r.ue())
        table = 0 if slice_type == I else (1 if slice_type == 1 else 2) if not init else (2 if slice_type == 1 else 1)
        return address, out, text[at:r.at], (slice_type == I, table, qp, merge, p["id"])

    def rows(self, first, count, facts):
        """Coded data of the hidden blocks: one byte string per row, or a single one."""
        key = first, count, facts
        if key in self.cache:
            return self.cache[key]
        intra, table, qp, merge, pps = facts
        p = self.pps[pps]
        s = self.sps[p["sps"]]
        cols, size, low = s["cols"], s["ctb"], s["min_cb"]
        start = start_states(table, qp)
        depth, parts, saved = {}, [], None
        bits = []
        c = Cabac(bits, qp, start)

        def block(x, y, log, level):
            side = 1 << log
            if x >= s["w"] or y >= s["h"]:
                return
            left, up = depth.get((x - 1 >> low, y >> low)), depth.get((x >> low, y - 1 >> low))
            split = False
            if x + side <= s["w"] and y + side <= s["h"]:
                if log > low:
                    c.code(("split", (left is not None and left > level) + (up is not None and up > level)), 0)
            else:
                split = log > low
            if split:
                half = side >> 1
                for dy in (0, half):
                    for dx in (0, half):
                        block(x + dx, y + dy, log - 1, level + 1)
                return
            if p["bypass"]:
                c.code(("bypass", 0), 0)
            if not intra:
                c.code(("skip", (left is not None) + (up is not None)), 1)
                if merge > 1:
                    c.code(("merge", 0), 0)
            else:
                if log == low:
                    c.code(("part", 0), 1)
                if s["pcm"] and s["pcm"][0] <= log <= s["pcm"][1]:
                    c.end(False)
                c.code(("luma", 0), 1)
                c.bypass(0)
                c.code(("chroma", 0), 0)
                tree(log, 0)
            for j in range(y >> low, y + side >> low):
                for i in range(x >> low, x + side >> low):
                    depth[i, j] = level

        def tree(log, level):
            if log > s["max_tb"]:
                split = True
            else:
                split = False
                if log > s["min_tb"] and level < s["depth"]:
                    c.code(("tree", 5 - log), 0)
            if level == 0:
                c.code(("cbfc", 0), 0)
                c.code(("cbfc", 0), 0)
            if split:
                for _ in range(4):
                    tree(log - 1, level + 1)
            else:
                c.code(("cbf", 1 if level == 0 else 0), 0)

        for n in range(first, first + count):
            col, row = n % cols, n // cols
            block(col << size, row << size, size, 0)
            if p["rows"] and (col == 1 or cols == 1):
                saved = {k: list(v) for k, v in c.state.items()}
            last = n == first + count - 1
            c.end(last)
            if last or p["rows"] and col == cols - 1:
                if not last:
                    c.end(True)
                bits += [0] * (-len(bits) % 8)
                parts.append(int("".join(map(str, bits)), 2).to_bytes(len(bits) // 8, "big"))
                bits.clear()
                c = Cabac(bits, qp, start)
                # A new row continues from what the row above knew after two blocks,
                # if that block belongs to this slice.
                if saved is not None and n + 1 - cols + (cols > 1) >= first:
                    c.state = {k: list(v) for k, v in saved.items()}
        if len(self.cache) > 64:
            self.cache.clear()
        self.cache[key] = parts
        return parts

    def hide(self, nals):
        kinds = [n[0] >> 1 & 63 if len(n) > 2 else 63 for n in nals]
        heads = {n: self.header(nals[n]) for n, k in enumerate(kinds) if k < 32 and k <= 21}
        out = []
        for n, nal in enumerate(nals):
            if n not in heads:
                if 22 <= kinds[n] <= 31:
                    raise Unsupported("extended stream")
                out.append(nal)
                continue
            if (nal[0] & 1) << 5 | nal[1] >> 3:
                raise Unsupported("layers")
            first, before, after, facts = heads[n]
            p = self.pps[facts[4]]
            s = self.sps[p["sps"]]
            later = [h[0] for m, h in heads.items() if m > n and h[0] > first]
            count = (min(later) if later else s["cols"] * s["rows"]) - first
            if count <= 0:
                raise Unsupported("slice order")
            parts = self.rows(first, count, facts)
            text = before
            if p["rows"]:
                # Positions count escape bytes too. The header ends in a byte that is not
                # zero, so the rows can be escaped without knowing it.
                ends, joined = [0], b""
                for part in parts:
                    joined += part
                    ends.append(len(escape(joined)))
                sizes = [b - a for a, b in zip(ends, ends[1:])]
                text += ue_text(len(parts) - 1)
                if len(parts) > 1:
                    width = max(sizes).bit_length()
                    text += ue_text(width - 1) + "".join(f"{x - 1:0{width}b}" for x in sizes[:-1])
            text += after + "1"
            text += "0" * (-len(text) % 8)
            head = int(text, 2).to_bytes(len(text) // 8, "big")
            new = nal[:2] + escape(head + b"".join(parts))
            if len(new) > len(nal):
                raise Unsupported("hidden slice too large")
            out.append(new)
        return out
