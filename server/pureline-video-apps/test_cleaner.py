"""Files with a red part that must never be visible, cleaned in small pieces and decoded again."""
import asyncio
import io
import random
import subprocess

import av
import pytest
from PIL import Image

import cleaner

RED = (3.4, 5.6)
SOURCE = ("color=green:s=426x240:r=25:d=10,drawbox=x='mod(t*60,400)':w=40:h=40:c=blue:t=fill,"
          f"drawbox=c=red:t=fill:enable='between(t,{RED[0]},{RED[1]})'")
FILES = {
    "vp9": "-c:v libvpx-vp9 -g 50 -b:v 300k -deadline realtime -cpu-used 5 -movflags +faststart",
    "vp9-hidden-refs": "-c:v libvpx-vp9 -g 50 -b:v 300k -auto-alt-ref 1 -lag-in-frames 20 -cpu-used 5 -movflags +faststart",
    "vp9-fragments": "-c:v libvpx-vp9 -g 50 -b:v 300k -cpu-used 5 -movflags +frag_keyframe+empty_moov+default_base_moof",
    "vp9-10bit": "-c:v libvpx-vp9 -g 50 -b:v 300k -cpu-used 5 -pix_fmt yuv420p10le -profile:v 2 -movflags +faststart",
    "av1": "-c:v libsvtav1 -g 50 -preset 10 -crf 40 -movflags +faststart",
    "av1-10bit": "-c:v libsvtav1 -g 50 -preset 10 -crf 40 -pix_fmt yuv420p10le -movflags +faststart",
    "h265": "-c:v libx265 -tag:v hvc1 -x265-params log-level=none:keyint=50 -movflags +faststart",
    "h265-inside": "-c:v libx265 -tag:v hev1 -x265-params log-level=none:keyint=50 -movflags +faststart",
    "start": "-g 50 -movflags +faststart",
    "one-key": "-g 9999 -sc_threshold 0 -movflags +faststart",
    "fragments": "-g 25 -movflags +frag_keyframe+empty_moov+default_base_moof",
    "open-gop": "-g 40 -bf 3 -x264-params open-gop=1 -movflags +faststart",
}


def test_grey_stays_grey():
    """Repeating a frame that adapts to earlier ones once turned grey into noise."""
    for codec in ("vp9", "av1"):
        b = cleaner.StillBlanker(codec)
        b.shape = 640, 360, "yuv420p"
        context = av.CodecContext.create(cleaner.DECODERS.get(codec, codec), "r")
        shown = []
        for i in range(40):
            body = b.hide(bytes(900 if i < 2 else 3 + i), i == 0)
            assert len(body) == (900 if i < 2 else 3 + i)
            shown += context.decode(av.Packet(body))
        shown += context.decode(None)
        assert len(shown) == 40
        for f in shown:
            low, high = f.to_image().convert("L").getextrema()
            assert high - low < 6


def is_red(image):
    r, g, b = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
    return r > g + 40 and r > b + 40


async def classify(body):
    await asyncio.sleep(random.random() * .01)
    return "blur" if is_red(Image.open(io.BytesIO(body))) else "allow"


def make(name, tmp_path):
    path = tmp_path / "x.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", SOURCE, "-f", "lavfi", "-i", "sine=d=10", "-c:v",
                    "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", *FILES[name].split(), str(path)], check=True)
    return path.read_bytes()


def look(data):
    red, green, count = [], [], 0
    with av.open(io.BytesIO(data)) as c:
        for f in c.decode(video=0):
            count += 1
            r, g, b = f.to_image().resize((1, 1)).getpixel((0, 0))
            if r > g + 25 and r > b + 25:
                red.append(f.time)
            elif g > r + 25:
                green.append(f.time)
    return red, green, count


async def run(clean, data, size):
    out = []
    for i in range(0, len(data), size):
        out.append(await clean.feed(data[i:i + size]))
    return b"".join(out) + await clean.end()


@pytest.mark.parametrize("name", FILES)
def test_red_never_shows(name, tmp_path):
    data = make(name, tmp_path)
    out = asyncio.run(run(cleaner.Mp4Cleaner(classify), data, 7001))
    assert len(out) == len(data)
    red, green, count = look(out)
    # AV1 samples too small for a picture show nothing new, so a few may be missing.
    assert not red and (count == 250 or name.startswith("av1") and count > 240)
    assert len([t for t in green if t < RED[0] - .6]) >= 65
    if name != "one-key":
        assert [t for t in green if t > 8.5]
