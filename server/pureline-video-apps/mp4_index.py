"""Where the pictures are inside MP4 files: whole files, fragments and separate segments."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field

from h264_blank import Unsupported

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"moof", b"traf", b"mvex"}
WITHOUT_PICTURES = {b"soun", b"text", b"sbtl", b"subt", b"clcp", b"meta", b"tmcd", b"hint", b"odsm", b"sdsm"}
PICTURES = {b"avc1", b"avc2", b"avc3", b"avc4", b"hvc1", b"hev1", b"dvh1", b"dvhe", b"dva1", b"dvav", b"vvc1", b"vvi1",
            b"vp08", b"vp09", b"av01", b"mp4v", b"encv", b"s263", b"h263", b"jpeg", b"mjpa", b"mjpb", b"png ",
            b"ap4h", b"ap4x", b"apch", b"apcn", b"apcs", b"apco", b"mjp2", b"rle "}
MAXIMUM_SAMPLES = 2_000_000


@dataclass
class Sample:
    at: int        # position in the file
    size: int
    dts: float     # seconds
    pts: float
    key: bool
    ticks: int = 0  # duration in the video track clock


@dataclass
class Track:
    id: int = 0
    kind: bytes = b""
    doubt: bool = False
    quicktime: bool = False
    codec: bytes = b""
    scale: int = 1
    prefix: int = 4
    units: list = field(default_factory=list)   # parameter sets
    extra: bytes = b""
    defaults: tuple = (0, 0, 0)                 # duration, size, flags
    samples: list = field(default_factory=list)
    has_clock: bool = False


def box(data, at, end):
    """(type, body start, box end) or None when the header itself is incomplete."""
    if at + 8 > end:
        return None
    size, kind, body = int.from_bytes(data[at:at + 4], "big"), bytes(data[at + 4:at + 8]), at + 8
    if size == 1:
        if at + 16 > end:
            return None
        size, body = int.from_bytes(data[at + 8:at + 16], "big"), at + 16
    if size and size < body - at:
        raise Unsupported("bad box")
    return kind, body, at + size if size else None


def children(data, at, end):
    while at < end:
        found = box(data, at, end)
        if found is None:
            return
        kind, body, stop = found
        stop = end if stop is None else stop
        if stop > end:
            raise Unsupported("box crosses its parent")
        yield kind, body, stop
        at = stop


def number(data, at, size=4):
    return int.from_bytes(data[at:at + size], "big")


def signed(value):
    return value - (1 << 32) if value >> 31 else value


def table(data, at, end, width):
    count = number(data, at + 4)
    if count > MAXIMUM_SAMPLES or at + 8 + count * width > end:
        raise Unsupported("bad table")
    return count, at + 8


def avc_config(track, body):
    track.extra, track.prefix = bytes(body), (body[4] & 3) + 1
    at = 5
    for mask in (31, 255):
        count, at = body[at] & mask, at + 1
        for _ in range(count):
            size = number(body, at, 2)
            track.units.append(bytes(body[at + 2:at + 2 + size]))
            at += 2 + size


def hevc_config(track, body):
    track.extra, track.prefix = bytes(body), (body[21] & 3) + 1
    at = 23
    for _ in range(body[22]):
        count, at = number(body, at + 1, 2), at + 3
        for _ in range(count):
            size = number(body, at, 2)
            track.units.append(bytes(body[at + 2:at + 2 + size]))
            at += 2 + size


def read_track(data, at, end):
    track, tables = Track(), {}

    def walk(at, end, parent):
        for kind, body, stop in children(data, at, end):
            if kind in CONTAINERS:
                walk(body, stop, kind)
            elif kind == b"hdlr" and parent != b"mdia":
                track.quicktime = True  # a second one, in minf, names the data source and not the media
            else:
                tables[kind] = (body, stop)
    walk(at, end, b"trak")
    if b"tkhd" in tables:
        at = tables[b"tkhd"][0]
        track.id = number(data, at + (20 if data[at] else 12))
    if b"mdhd" in tables:
        at, stop = tables[b"mdhd"]
        clock = at + (20 if data[at] else 12)
        scale = number(data, clock)
        track.scale = scale or 1
        track.has_clock = bool(scale and data[at] in (0, 1) and clock + 4 <= stop)
    if b"hdlr" in tables:
        track.kind = bytes(data[tables[b"hdlr"][0] + 8:tables[b"hdlr"][0] + 12])
    if track.kind != b"vide":
        code = bytes(data[tables[b"stsd"][0] + 12:tables[b"stsd"][0] + 16]) if b"stsd" in tables else b""
        # Pictures under another label. The second one is the header of video media.
        track.doubt = track.kind not in WITHOUT_PICTURES or code in PICTURES or b"vmhd" in tables
    if track.kind != b"vide" or b"stsd" not in tables:
        return track
    at, end = tables[b"stsd"]
    entries = list(children(data, at + 8, end))
    if len(entries) != 1:
        raise Unsupported("several picture formats")
    track.codec, body, stop = entries[0]
    for kind, inner, inner_stop in children(data, body + 78, stop):
        if kind == b"avcC":
            avc_config(track, data[inner:inner_stop])
        elif kind == b"hvcC":
            hevc_config(track, data[inner:inner_stop])
        elif kind in (b"vpcC", b"av1C"):
            track.extra = bytes(data[inner:inner_stop])
        elif kind == b"sinf":
            raise Unsupported("copy protected")
    if b"stsz" in tables:
        track.samples = read_samples(data, track, tables)
    return track


def read_samples(data, track, tables):
    at, end = tables[b"stsz"]
    fixed, count = number(data, at + 4), number(data, at + 8)
    if count > MAXIMUM_SAMPLES or (not fixed and at + 12 + count * 4 > end):
        raise Unsupported("bad table")
    if not count:
        return []
    sizes = [fixed] * count if fixed else [number(data, at + 12 + i * 4) for i in range(count)]
    wide = b"co64" in tables
    chunks, at = table(data, *tables[b"co64" if wide else b"stco"], 8 if wide else 4)
    starts = [number(data, at + i * (8 if wide else 4), 8 if wide else 4) for i in range(chunks)]
    runs, at = table(data, *tables[b"stsc"], 12)
    firsts = [number(data, at + i * 12) for i in range(runs)]
    per = [number(data, at + i * 12 + 4) for i in range(runs)]
    places, n = [], 0
    for chunk, place in enumerate(starts, 1):
        for _ in range(per[bisect_right(firsts, chunk) - 1]):
            if n >= count:
                break
            places.append(place)
            place += sizes[n]
            n += 1
    if n != count:
        raise Unsupported("samples without a place")
    times, now = [], 0
    runs, at = table(data, *tables[b"stts"], 8)
    for i in range(runs):
        repeat, step = number(data, at + i * 8), number(data, at + i * 8 + 4)
        if len(times) + repeat > count:
            raise Unsupported("bad times")
        for _ in range(repeat):
            times.append(now)
            now += step
    shifts = []
    if b"ctts" in tables:
        runs, at = table(data, *tables[b"ctts"], 8)
        for i in range(runs):
            repeat = number(data, at + i * 8)
            if len(shifts) + repeat > count:
                raise Unsupported("bad times")
            shifts += [signed(number(data, at + i * 8 + 4))] * repeat
    keys = None
    if b"stss" in tables:
        runs, at = table(data, *tables[b"stss"], 4)
        keys = {number(data, at + i * 4) - 1 for i in range(runs)}
    if len(times) != count or shifts and len(shifts) != count:
        raise Unsupported("bad times")
    scale = track.scale
    times.append(now)
    return [Sample(places[i], sizes[i], times[i] / scale, (times[i] + (shifts[i] if shifts else 0)) / scale,
                   keys is None or i in keys, times[i + 1] - times[i]) for i in range(count)]


def read_moov(data, at, end):
    """All tracks of a movie header, by track id."""
    tracks, defaults = {}, {}
    for kind, body, stop in children(data, at, end):
        if kind == b"trak":
            track = read_track(data, body, stop)
            tracks[track.id] = track
        elif kind == b"mvex":
            for inner, b, _ in children(data, body, stop):
                if inner == b"trex":
                    defaults[number(data, b + 4)] = tuple(number(data, b + n) for n in (12, 16, 20))
        elif kind == b"pssh":
            raise Unsupported("copy protected")
    for key, value in defaults.items():
        if key in tracks:
            tracks[key].defaults = value
    # Finding no video must mean that there is none, never that a label was not understood.
    # Beside a video track such a track is not what plays: the depth picture of an iPhone, for one.
    if not any(t.kind == b"vide" for t in tracks.values()) and any(t.doubt for t in tracks.values()):
        raise Unsupported("unknown track")
    return tracks


def read_sidx(data, at, end, after):
    """[(first byte, last byte)] of every fragment run. `after` is where the box ends in the file."""
    if at >= end or data[at] not in (0, 1):
        raise Unsupported("bad fragment list")
    wide = data[at]
    p = at + 12
    place = after + number(data, p + (8 if wide else 4), 8 if wide else 4)
    p += 16 if wide else 8
    count, p, out = number(data, p + 2, 2), p + 4, []
    if not count or p + count * 12 != end:
        raise Unsupported("bad table")
    for i in range(count):
        size = number(data, p + i * 12)
        if size >> 31:
            raise Unsupported("nested index")
        if size < 8:
            raise Unsupported("bad fragment size")
        out.append((place, place + size - 1))
        place += size
    return out


def read_moof(data, start, at, end, tracks):
    """Picture samples of one fragment. `start` is the file position of the fragment."""
    result = {}
    for kind, body, stop in children(data, at, end):
        if kind != b"traf":
            continue
        track, base, now, place = None, start, 0, None
        for inner, b, e in children(data, body, stop):
            if inner == b"tfhd":
                flags, key, p = number(data, b) & 0xFFFFFF, number(data, b + 4), b + 8
                track = tracks.get(key)
                if track is None:
                    raise Unsupported("fragment without a header")
                values = list(track.defaults)
                if flags & 1:
                    base, p = number(data, p, 8), p + 8
                if flags & 2:
                    p += 4
                for bit, slot in ((8, 0), (16, 1), (32, 2)):
                    if flags & bit:
                        values[slot], p = number(data, p), p + 4
            elif inner == b"tfdt":
                now = number(data, b + 4, 8 if data[b] else 4)
            elif inner in (b"senc", b"saiz") and track is not None and track.kind == b"vide":
                raise Unsupported("copy protected")
            elif inner == b"trun" and track is not None and track.kind == b"vide":
                flags, count, p = number(data, b) & 0xFFFFFF, number(data, b + 4), b + 8
                if count > MAXIMUM_SAMPLES:
                    raise Unsupported("bad table")
                if flags & 1:
                    place, p = base + signed(number(data, p)), p + 4
                elif place is None:
                    place = base
                first, p = (number(data, p), p + 4) if flags & 4 else (None, p)
                for i in range(count):
                    step, size, marks = values
                    if i == 0 and first is not None:
                        marks = first
                    shift = 0
                    if flags & 0x100:
                        step, p = number(data, p), p + 4
                    if flags & 0x200:
                        size, p = number(data, p), p + 4
                    if flags & 0x400:
                        marks, p = number(data, p), p + 4
                    if flags & 0x800:
                        shift, p = signed(number(data, p)), p + 4
                    if p > e:
                        raise Unsupported("bad fragment")
                    result.setdefault(track.id, []).append(Sample(
                        place, size, now / track.scale, (now + shift) / track.scale, not marks & 0x10000, step))
                    now += step
                    place += size
    return result
