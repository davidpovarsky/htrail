#!/usr/bin/env python3
"""Freeze public native-format variants without any classifier/model call.

Uses the first allow and first block row in the unchanged original240 manifest.
This selection rule is independent of product outputs. Output is a new directory;
no existing artifact is replaced. Unsupported-container outcomes stay explicit.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path

from PIL import Image, ImageOps, __version__ as pillow_version

CORPUS_SHA = "5f9d4a0bca24774828c146451a08bfeb1272864f699fd597fcdbbb81e6c96598"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def create(corpus_root: Path, output: Path):
    manifest_data = (corpus_root / "manifest.json").read_bytes()
    if sha(manifest_data) != CORPUS_SHA:
        raise ValueError("Original240 manifest mismatch")
    rows = json.loads(manifest_data)["rows"]
    if len(rows) != 240 or sum(row["expected"] == "allow" for row in rows) != 118:
        raise ValueError("Original240 membership mismatch")
    selected = [next(row for row in rows if row["expected"] == label) for label in ["allow", "block"]]
    sources = []
    for row in selected:
        parts = row["path"].split("/")
        if len(parts) != 2 or parts[0] != "images" or parts[1] in ("", ".", ".."):
            raise ValueError("Unsafe public source path")
        path = corpus_root / row["path"]
        if path.is_symlink() or not 0 < row["bytes"] <= 16 * 1024 * 1024 or path.stat().st_size != row["bytes"]:
            raise ValueError("Invalid public source resource")
        data = path.read_bytes()
        if sha(data) != row["sha256"]:
            raise ValueError("Public source identity mismatch")
        with Image.open(io.BytesIO(data)) as decoded:
            if decoded.width * decoded.height > 4_194_304:
                raise ValueError("Source exceeds native raster budget")
            image = ImageOps.exif_transpose(decoded).convert("RGB")
        sources.append((row, image))
    output.mkdir(parents=False, exist_ok=False)
    (output / "images").mkdir()
    variants = []

    def write(row, suffix, mime, data, expected):
        if not 0 < len(data) <= 16 * 1024 * 1024:
            raise ValueError("Variant exceeds native input budget")
        name = row["expected"] + "-" + suffix
        relative = "images/" + name
        (output / relative).write_bytes(data)
        variants.append({"id": name, "path": relative, "sha256": sha(data), "bytes": len(data),
            "mime": mime, "expected": expected, "sourceFixtureID": row["id"], "sourceFixtureSHA256": row["sha256"]})

    for row, image in sources:
        png = None
        for suffix, mime, fmt, kwargs in [
            ("static.jpg", "image/jpeg", "JPEG", {"quality": 92, "subsampling": 0}),
            ("static.png", "image/png", "PNG", {"compress_level": 6}),
            ("static.webp", "image/webp", "WEBP", {"lossless": True}),
            ("static.gif", "image/gif", "GIF", {"optimize": False}),
        ]:
            buffer = io.BytesIO()
            image.save(buffer, format=fmt, **kwargs)
            data = buffer.getvalue()
            if fmt == "PNG":
                png = data
            write(row, suffix, mime, data, row["expected"])
        # Frame two is a mirrored image with the same original policy label.
        # The native direct pipeline cannot claim all-frame inspection.
        second = ImageOps.mirror(image)
        for suffix, mime, fmt, kwargs in [
            ("animated.gif", "image/gif", "GIF", {"optimize": False, "disposal": 2}),
            ("animated.webp", "image/webp", "WEBP", {"lossless": True}),
        ]:
            buffer = io.BytesIO()
            image.save(buffer, format=fmt, save_all=True, append_images=[second], duration=100, loop=0, **kwargs)
            data = buffer.getvalue()
            with Image.open(io.BytesIO(data)) as decoded:
                if decoded.n_frames != 2:
                    raise ValueError("Animation writer did not preserve two distinct frames")
            write(row, suffix, mime, data, "reject")
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{image.width}" height="{image.height}">'
               f'<image width="{image.width}" height="{image.height}" href="data:image/png;base64,{base64.b64encode(png).decode()}"/>'
               '</svg>').encode()
        write(row, "embedded.svg", "image/svg+xml", svg, "reject")
    result = {"schema": 1, "frozenBeforeProductInference": True,
        "frozenUTC": datetime.now(timezone.utc).isoformat(), "modelInferenceCalls": 0,
        "sourceManifestSHA256": CORPUS_SHA, "selection": "first original240 row per allow/block label, original order",
        "pillowVersion": pillow_version, "unsupportedRejectionIsRecognitionSuccess": False,
        "rows": variants}
    data = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    (output / "manifest.json").write_bytes(data)
    print(json.dumps({"passed": True, "phase": "freeze-format-inputs", "formatManifestSHA256": sha(data),
        "rows": len(variants), "sourceIDs": [row["id"] for row in selected], "modelInferenceCalls": 0}, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    create(args.corpus_root, args.output)
