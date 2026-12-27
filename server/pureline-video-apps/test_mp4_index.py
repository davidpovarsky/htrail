"""The index must agree with FFmpeg for whole and fragmented files."""
import subprocess

import av
import pytest

import mp4_index as m

FLAGS = {"plain": "", "start": "-movflags +faststart",
         "fragments": "-movflags +frag_keyframe+empty_moov+default_base_moof", "old-fragments": "-movflags +frag_keyframe"}


@pytest.mark.parametrize("codec", ["libx264", "libx265 -tag:v hvc1 -x265-params log-level=none"])
@pytest.mark.parametrize("name", FLAGS)
def test_samples_match(name, codec, tmp_path):
    path = tmp_path / "x.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=3", "-f", "lavfi",
                    "-i", "sine=d=3", "-c:v", *codec.split(), "-g", "25", "-c:a", "aac", *FLAGS[name].split(), str(path)], check=True)
    data, tracks, found, at = path.read_bytes(), {}, [], 0
    while at < len(data):
        kind, body, end = m.box(data, at, len(data))
        if kind == b"moov":
            tracks = m.read_moov(data, body, end)
        elif kind == b"moof":
            for samples in m.read_moof(data, at, body, end, tracks).values():
                found += samples
        at = end
    video = next(t for t in tracks.values() if t.kind == b"vide")
    found = video.samples + found
    with av.open(str(path)) as c:
        packets = [p for p in c.demux(c.streams.video[0]) if p.size]
        assert video.units and len(found) == len(packets) == 75
        shift = float(packets[0].dts * packets[0].time_base) - found[0].dts
        for s, p in zip(found, packets):
            assert (s.size, s.key) == (p.size, p.is_keyframe)
            assert video.has_clock and s.ticks / video.scale == float(p.duration * p.time_base)
            assert data[s.at:s.at + s.size] == bytes(p)
            assert abs(s.pts + shift - float(p.pts * p.time_base)) < .002
