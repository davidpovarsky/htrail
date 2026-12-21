#!/usr/bin/env python3
"""Freeze public/synthetic representation controls; never import a model harness.

Pillow independently decodes animation reference pixels. The existing pinned
CairoSVG installation renders only the fixed synthetic SVGs below, with an
explicit embedded-only resource fetcher and all sockets denied.
"""
import argparse
import base64
import hashlib
import io
import json
import pathlib
import shutil
import socket
import struct
import sys
import tarfile
import zlib


def sha(data):
    return hashlib.sha256(data).hexdigest()


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xffffffff)


def duplicate_apng():
    # Four full-canvas frames including repeated pixels, without Pillow's
    # deliberate duplicate-frame optimization. Standard PNG/APNG chunks.
    width = height = 16
    output = bytearray(b"\x89PNG\r\n\x1a\n")
    output += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    output += chunk(b"acTL", struct.pack(">II", 4, 0))
    sequence = 0
    for index, colour in enumerate([(255, 0, 0), (255, 0, 0), (0, 0, 255), (255, 0, 0)]):
        output += chunk(b"fcTL", struct.pack(">IIIIIHHBB", sequence, width, height, 0, 0, 80, 1000, 0, 0))
        sequence += 1
        raw = b"".join(b"\x00" + bytes(colour) * width for _ in range(height))
        compressed = zlib.compress(raw)
        if index == 0:
            output += chunk(b"IDAT", compressed)
        else:
            output += chunk(b"fdAT", struct.pack(">I", sequence) + compressed)
            sequence += 1
    output += chunk(b"IEND", b"")
    return bytes(output)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--existing-fixtures", required=True)
    parser.add_argument("--known-formats-plan", required=True)
    parser.add_argument("--svg-library", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    from PIL import Image

    existing = pathlib.Path(args.existing_fixtures)
    destination = pathlib.Path(args.out)
    if destination.exists():
        raise SystemExit("preserve old fixtures; destination must be new")
    destination.mkdir(parents=True)
    prior = (existing / "manifest.json").read_bytes()
    if sha(prior) != "3d718e296c821d997ba39796d90a5c0d8aa9acb38e430f2e76cc84771ab64ef5":
        raise SystemExit("original decoder fixture identity")
    animations = []
    for row in json.loads(prior)["rows"]:
        if row["path"].endswith(".svg"):
            continue
        data = (existing / row["path"]).read_bytes()
        if sha(data) != row["sha256"]:
            raise SystemExit("original decoder bytes changed")
        (destination / row["path"]).write_bytes(data)
        animations.append(row)
    (destination / "duplicates.png").write_bytes(duplicate_apng())
    with Image.open(destination / "duplicates.png") as image:
        assert image.n_frames == 4
        frames = []
        for index in range(image.n_frames):
            image.seek(index)
            rgb = image.convert("RGB")
            frames.append({"index": index, "width": rgb.width, "height": rgb.height, "rgbWhiteSHA256": sha(rgb.tobytes())})
    animations.append({"id": "duplicates.png", "path": "duplicates.png", "bytes": len(duplicate_apng()),
                       "sha256": sha(duplicate_apng()), "frameCount": 4, "frames": frames})

    tiny = Image.new("RGB", (8, 8), "red")
    for x in range(4, 8):
        for y in range(8):
            tiny.putpixel((x, y), (0, 0, 255))
    stream = io.BytesIO(); tiny.save(stream, format="PNG")
    embedded = "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()
    body = {
        "coordinates": '<rect x="0" y="0" width="64" height="40" fill="#ff0000"/><rect x="64" y="88" width="64" height="40" fill="#0000ff"/>',
        "fill-rules": '<path fill="#ff0000" fill-rule="evenodd" d="M8 8H120V120H8Z M40 40H88V88H40Z"/>',
        "group-opacity": '<g opacity="0.5"><rect x="8" y="8" width="80" height="80" fill="#ff0000"/><rect x="40" y="40" width="80" height="80" fill="#0000ff"/></g>',
        "transform": '<g transform="translate(64,64) rotate(30) scale(0.75)"><rect x="-40" y="-30" width="80" height="60" fill="#008000"/></g>',
        "nested-clips": '<defs><clipPath id="a"><circle cx="64" cy="64" r="48"/></clipPath><clipPath id="b" clip-path="url(#a)"><rect x="0" y="0" width="64" height="128"/></clipPath></defs><g clip-path="url(#b)"><rect width="128" height="128" fill="#ff0000"/></g>',
        "linear-gradient": '<defs><linearGradient id="a"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff"/></linearGradient></defs><rect width="128" height="128" fill="url(#a)"/>',
        "radial-gradient": '<defs><radialGradient id="a" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#000000"/></radialGradient></defs><rect width="128" height="128" fill="url(#a)"/>',
        "gradient-reference": '<defs><linearGradient id="a"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff"/></linearGradient><linearGradient id="b" href="#a" gradientTransform="rotate(90,0.5,0.5)"/></defs><rect width="128" height="128" fill="url(#b)"/>',
        "css-cascade": '<style>rect { fill: #ff0000; } .chosen { fill: #008000; } #last { fill: #0000ff; }</style><rect width="128" height="128"/><rect class="chosen" x="32" y="32" width="64" height="64"/><rect id="last" class="chosen" x="48" y="48" width="32" height="32"/>',
        "stroke-style": '<path d="M16 16H112V112H16Z" fill="none" style="stroke:#008000;stroke-width:8;stroke-dasharray:12,4;stroke-linejoin:round"/>',
        "embedded-png": '<image x="0" y="0" width="128" height="128" href="' + embedded + '"/>',
    }
    sys.path.insert(0, args.svg_library)
    import cairosvg
    from cairosvg.surface import PNGSurface
    import PIL
    def deny(*_args, **_kwargs):
        raise RuntimeError("reference renderer network denied")
    socket.socket = deny
    def fetch(url, resource_type):
        if url == embedded:
            return stream.getvalue()
        raise RuntimeError("reference renderer resource denied")
    svg_controls = []
    for identifier, content in body.items():
        data = ('<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">' + content + '</svg>').encode()
        path = "control-" + identifier + ".svg"
        reference = "control-" + identifier + "-cairo.png"
        png = PNGSurface.convert(bytestring=data, unsafe=False, output_width=128, output_height=128,
                                 background_color="#ffffff", url_fetcher=fetch)
        (destination / path).write_bytes(data)
        (destination / reference).write_bytes(png)
        svg_controls.append({"id": identifier, "path": path, "sha256": sha(data), "reference": reference,
                             "referenceSHA256": sha(png), "maximumMeanAbsoluteRGBError": 3.0,
                             "maximumFractionPixelsOver32": 0.02})
    plan_data = pathlib.Path(args.known_formats_plan).read_bytes()
    if sha(plan_data) != "81e0cfb37e1b903c1c85e8094ee42fbae554e8608db2948165e59f51c4dcc99e":
        raise SystemExit("known formats plan identity")
    known_svg = []
    for row in json.loads(plan_data)["suites"]["formats116"]["rows"]:
        if row["mime"] != "image/svg+xml":
            continue
        data = pathlib.Path(row["path"]).read_bytes()
        assert sha(data) == row["sha256"]
        path = "known-svg-" + str(len(known_svg)).zfill(2) + ".svg"
        (destination / path).write_bytes(data)
        known_svg.append({"id": row["id"], "path": path, "sha256": row["sha256"], "bytes": len(data)})
    assert len(known_svg) == 31
    manifest = {"schema": 1, "models": 0, "purpose": "representation conformance and coverage boundaries, not recognition accuracy",
                "originalDecoderManifestSHA256": sha(prior), "knownFormatsPlanSHA256": sha(plan_data),
                "independentReference": {"cairosvg": cairosvg.__version__, "pillow": PIL.__version__,
                                         "externalResolution": False, "syntheticSVGs": len(svg_controls)},
                "rasters": animations, "svgControls": svg_controls, "knownSVGs": known_svg}
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    archive = destination.with_suffix(".tar.gz")
    with tarfile.open(archive, "w:gz") as tar:
        for path in sorted(destination.iterdir()):
            assert path.is_file() and not path.is_symlink()
            tar.add(path, arcname=path.name)
    print(json.dumps({"manifestSHA256": sha((destination / "manifest.json").read_bytes()),
                      "archiveSHA256": sha(archive.read_bytes()), "archiveBytes": archive.stat().st_size,
                      "rasters": len(animations), "svgControls": len(svg_controls), "knownSVGs": len(known_svg),
                      "models": 0}))


if __name__ == "__main__":
    main()
