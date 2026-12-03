#!/usr/bin/env python3
"""No-model renderer qualification against prospectively frozen WebKit pixels."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
from PIL import Image


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    worker = here / "downstream/svg_worker.py"
    plan_raw = (args.fixtures / "plan.json").read_bytes()
    plan = json.loads(plan_raw)
    reference = json.loads((args.references / "receipt.json").read_text())
    if not reference.get("complete") or not reference.get("passed") or reference.get("model_calls") != 0:
        raise RuntimeError("independent-reference-incomplete")
    args.output.mkdir(parents=True, exist_ok=False)
    rows = []

    def render(content):
        return subprocess.run([sys.executable, str(worker)], input=content,
                              capture_output=True, timeout=6)

    for fixture in plan["rows"]:
        content = (args.fixtures / fixture["file"]).read_bytes()
        assert digest(content) == fixture["sha256"]
        selected = [row for row in reference["rows"] if row["label"] == fixture["label"]]
        assert len(selected) == 2 and all(row["encoded_sha256"] == fixture["sha256"] for row in selected)
        assert len({row["pixel_sha256"] for row in selected}) == 1
        original = (args.references / selected[0]["rgba_file"]).read_bytes()
        assert digest(original) == selected[0]["pixel_sha256"]
        result = render(content)
        row = {"label": fixture["label"], "kind": "independent-pixels", "exit": result.returncode,
               "input_sha256": fixture["sha256"], "passed": False}
        if result.returncode == 0:
            with Image.open(io.BytesIO(result.stdout)) as image:
                rgba = np.asarray(image.convert("RGBA"))
            expected = np.frombuffer(original, dtype=np.uint8).reshape(fixture["height"], fixture["width"], 4)
            difference = np.abs(rgba[:, :, :3].astype(np.int16) - expected[:, :, :3].astype(np.int16))
            mean = float(difference.mean())
            fraction = float(np.mean(np.any(difference > 32, axis=2)))
            marker = b"PURELINE_RASTERIZED_ALLOW" in result.stderr
            row.update(mean_absolute_rgb_error=mean, fraction_pixels_channel_error_over32=fraction,
                       rasterized_marker=marker, output_sha256=digest(result.stdout),
                       passed=marker and mean <= plan["mean_absolute_rgb_error_max"]
                       and fraction <= plan["fraction_pixels_channel_error_over32_max"])
            (args.output / (fixture["label"] + ".png")).write_bytes(result.stdout)
        rows.append(row)

    base = (args.fixtures / "white-rectangle.svg").read_bytes()
    negatives = {
        "black-luminance": base.replace(b'fill="#fff"', b'fill="#000"'),
        "gray-luminance": base.replace(b'fill="#fff"', b'fill="#808080"'),
        "gradient-paint": base.replace(b'fill="#fff"', b'fill="url(#gradient)"'),
        "inherited-stroke": base.replace(b'viewBox="0 0 96 64"', b'viewBox="0 0 96 64" stroke="red"'),
        "inherited-opacity": base.replace(b'viewBox="0 0 96 64"', b'viewBox="0 0 96 64" opacity="0.5"'),
        "inherited-css": base.replace(b'viewBox="0 0 96 64"', b'viewBox="0 0 96 64" style="fill:white"'),
        "child-opacity": base.replace(b'fill="#fff"', b'fill="#fff" opacity="0.5"'),
        "child-css": base.replace(b'fill="#fff"', b'fill="#fff" style="fill:black"'),
        "child-stroke": base.replace(b'fill="#fff"', b'fill="#fff" stroke="black"'),
        "mask-style-override": base.replace(b'id="m" maskUnits=', b'id="m" style="opacity:0.5" maskUnits='),
        "global-css": base.replace(b'<defs>', b'<style>rect { fill:black }</style><defs>'),
        "object-bounding-units": base.replace(b'maskUnits="userSpaceOnUse"', b'maskUnits="objectBoundingBox"'),
        "object-content-units": base.replace(b'maskUnits="userSpaceOnUse"', b'maskUnits="userSpaceOnUse" maskContentUnits="objectBoundingBox"'),
        "percentage-region": base.replace(b'width="96" height="64" >', b'width="100%" height="64" >'),
        "missing-region": base.replace(b'width="96" height="64" >', b'height="64" >'),
        "unsupported-type": base.replace(b'id="m" maskUnits=', b'id="m" mask-type="auto" maskUnits='),
        "unknown-reference": base.replace(b'mask="url(#m)"', b'mask="url(#unknown)"'),
        "external-reference": base.replace(b'mask="url(#m)"', b'mask="url(https://example.invalid/mask.svg#m)"'),
        "foreign-mask-namespace": base.replace(b'<mask id="m"', b'<mask xmlns="http://creativecommons.org/ns#" id="m"'),
        "foreign-child-namespace": base.replace(b'fill="#fff"', b'xmlns="http://creativecommons.org/ns#" fill="#fff"'),
        "foreign-mask-attribute": base.replace(b'mask="url(#m)"', b'xmlns:p="urn:not-svg" p:mask="url(#m)"'),
        "duplicate-id": base.replace(b'</defs>', b'<rect id="m" width="1" height="1"/></defs>'),
        "nested-mask": base.replace(b'<rect x="8"', b'<mask id="nested"><rect x="8"').replace(b'</mask>', b'</mask></mask>', 1),
        "mask-image": base.replace(b'<rect x="8" y="8" width="64" height="48" fill="#fff"/>', b'<image href="https://example.invalid/image.png"/>'),
        "mask-use": base.replace(b'<rect x="8" y="8" width="64" height="48" fill="#fff"/>', b'<use href="#m"/>'),
        "script": base.replace(b'</svg>', b'<script>alert(1)</script></svg>'),
    }
    for label, content in negatives.items():
        assert content != base, label
        result = render(content)
        rows.append({"label": label, "kind": "rejection", "exit": result.returncode,
                     "passed": result.returncode != 0 and not result.stdout})

    # Exercise the actual adapter's output contract, with a recording classifier.
    # This is a pixel-delivery test: it deliberately does not assert model quality.
    sys.path.insert(0, str(here))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    from local_image_filter.domain.models import FilterAction
    from downstream.svg_pipeline import SVGInspectingPipeline

    @dataclass
    class Decision:
        action: object
        reasons: tuple = ()

        def to_dict(self):
            return {"action": self.action.value, "reasons": list(self.reasons)}

    class Recorder:
        def __init__(self, action):
            self.action = action
            self.calls = []

        def filter_bytes(self, content, mime_type, source_url=None):
            self.calls.append((content, mime_type))
            return SimpleNamespace(decision=Decision(self.action), response={},
                                   replacement_bytes=None if self.action == FilterAction.ALLOW else b"owned-block-result",
                                   replacement_mime_type=None if self.action == FilterAction.ALLOW else "image/png")

    public = (args.fixtures / "wikimedia-white-mask.svg").read_bytes()
    allow = Recorder(FilterAction.ALLOW)
    outcome = SVGInspectingPipeline(allow).filter_bytes(public, "image/svg+xml")
    rows.append({"label": "allowed-mask-delivers-exact-inspected-png", "kind": "delivery-contract",
                 "passed": len(allow.calls) == 1 and allow.calls[0][1] == "image/png"
                 and outcome.replacement_bytes == allow.calls[0][0]
                 and outcome.replacement_mime_type == "image/png"
                 and outcome.response.get("pipeline", {}).get("svgPresentation") == "rasterized_allow"})
    deny = Recorder(FilterAction.BLUR)
    outcome = SVGInspectingPipeline(deny).filter_bytes(public, "image/svg+xml")
    rows.append({"label": "mask-does-not-override-classifier-block", "kind": "delivery-contract",
                 "passed": len(deny.calls) == 1 and outcome.decision.action == FilterAction.BLUR
                 and outcome.replacement_bytes == b"owned-block-result"})
    ordinary = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="red"/></svg>'
    plain = Recorder(FilterAction.ALLOW)
    outcome = SVGInspectingPipeline(plain).filter_bytes(ordinary, "image/svg+xml")
    rows.append({"label": "ordinary-svg-preserves-existing-presentation", "kind": "delivery-contract",
                 "passed": len(plain.calls) == 1 and outcome.replacement_bytes is None})
    report = {"schema": 1, "passed": all(row["passed"] for row in rows), "count": len(rows),
              "model_calls": 0, "network_requests": 0, "plan_sha256": digest(plan_raw),
              "worker_sha256": digest(worker.read_bytes()),
              "helper_sha256": digest(worker.with_name("svg_masks.py").read_bytes()),
              "reference_receipt_sha256": digest((args.references / "receipt.json").read_bytes()),
              "rows": rows}
    (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed": report["passed"], "count": len(rows),
                      "failures": [row for row in rows if not row["passed"]]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
