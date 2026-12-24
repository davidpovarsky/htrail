"""Real encoder output, hidden and decoded again by FFmpeg: no error, no picture, no size change."""
import subprocess

import av
import numpy as np
import pytest

import h264_blank as h

CASES = {
    "baseline": "-profile:v baseline",
    "main-cabac": "-profile:v main -bf 2",
    "high-pyramid": "-profile:v high -bf 3 -x264-params b-pyramid=normal:ref=4:8x8dct=1:weightp=2:weightb=1",
    "slices": "-profile:v high -bf 2 -x264-params slices=4",
    "slices-cavlc": "-profile:v high -bf 2 -x264-params slices=3:cabac=0",
    "open-gop": "-profile:v high -bf 2 -x264-params open-gop=1",
    "temporal": "-profile:v high -bf 3 -x264-params direct=temporal",
    "low-quality": "-profile:v high -crf 45",
    "high-quality": "-profile:v high -crf 5",
    "intra-refresh": "-profile:v high -x264-params intra-refresh=1:bframes=0",
    "odd-size": "-vf scale=362:202 -profile:v high",
}


def encode(options, tmp_path):
    path = tmp_path / "x.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=426x240:r=25:d=3",
                    "-c:v", "libx264", "-g", "25", *options.split(), "-pix_fmt", "yuv420p", str(path)], check=True)
    with av.open(str(path)) as c:
        stream = c.streams.video[0]
        extra = bytes(stream.codec_context.extradata)
        packets = [(bytes(p), p.is_keyframe, p.pts, p.dts) for p in c.demux(stream) if p.size]
    return extra, packets


def learn_avcc(blanker, extra):
    at = 6
    for _ in range(extra[5] & 31):
        n = int.from_bytes(extra[at:at + 2], "big")
        blanker.learn(extra[at + 2:at + 2 + n])
        at += 2 + n
    count = extra[at]
    at += 1
    for _ in range(count):
        n = int.from_bytes(extra[at:at + 2], "big")
        blanker.learn(extra[at + 2:at + 2 + n])
        at += 2 + n


def decode(extra, packets):
    ctx = av.CodecContext.create("h264", "r")
    ctx.extradata = extra
    ctx.thread_count = 1
    ctx.options = {"err_detect": "explode", "ec": "0"}
    frames = []
    for data, _, pts, dts in [*packets, (None, 0, 0, 0)]:
        p = None
        if data:
            p = av.Packet(data)
            p.pts, p.dts = pts, dts
        frames += [(f.pts, f.to_ndarray(format="yuv420p")) for f in ctx.decode(p)]
    return sorted(frames, key=lambda f: f[0])


@pytest.mark.parametrize("name", CASES)
def test_hidden_from_the_start_and_from_the_middle(name, tmp_path):
    extra, packets = encode(CASES[name], tmp_path)
    blanker = h.Blanker()
    learn_avcc(blanker, extra)
    shown = decode(extra, packets)
    for start in (0, 25, 37):
        if name == "intra-refresh" and start == 25:
            continue
        cut = [(h.hide_sample(blanker, d) if i >= start else d, k, p, t) for i, (d, k, p, t) in enumerate(packets)]
        assert [len(c[0]) for c in cut] == [len(p[0]) for p in packets]
        frames = decode(extra, cut)
        assert len(frames) == len(shown)
        limit = min(p for _, _, p, _ in packets[start:])
        kept = [(a, b) for (t, a), (_, b) in zip(frames, shown) if t < limit]
        assert all(np.array_equal(a, b) for a, b in kept)
        hidden = [a for t, a in frames if t > max([p for _, _, p, _ in packets[:start]] or [-1])]
        if start in (0, 25):
            assert all(int(a.max()) - int(a.min()) <= 3 for a in hidden[-20:]), name
        else:  # only a mix of earlier allowed pictures until the next key picture
            known = [b.astype(int) for t, b in shown if t in {p for _, _, p, _ in packets[:start]}]
            low, high = np.min(known, 0), np.max(known, 0)
            for a in hidden[:5]:
                assert (np.maximum(low - a, 0) + np.maximum(a - high, 0)).mean() < 1.5
            if name != "intra-refresh":
                assert all(int(a.max()) - int(a.min()) <= 3 for a in hidden[-20:])
