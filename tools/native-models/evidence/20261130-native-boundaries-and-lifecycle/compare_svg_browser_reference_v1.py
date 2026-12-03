#!/usr/bin/env python3
"""Reconcile exactly two frozen SVG controls with independent repeated WK pixels.
No model, network, fixture or renderer changes. Original Cairo results stay intact.
Run with the existing Pillow environment; this file imports no classifier runtime.
"""
from pathlib import Path
import hashlib
import json
from PIL import Image

ROOT = Path(__file__).resolve().parent
REF = ROOT / "browser-reference-v1"
CURRENT = ROOT / "representation/attempt04-20261130"
SOURCE = "5b9fd56f5d7ff2e558a10bf4774b8d5b873a461b"
PIXELS = {
    "nested-clips": (
        "8fc8fb279e1b6dbecfccae44acd40b653533ad5abc9a3899f361f94808dfd6be",
        "dca9121ecf8cede97fe63a65e715a4f567c58f9f387cf2a79d0c5187b54b172c"),
    "embedded-png": (
        "d8adf4bf6d86c768e06126da4b9eecdb33df71d2495d9a035f70beb62c9d0eba",
        "57de228897f3ee486beb2b6512fe3adb2b5c1f24ab1358e8eb1e9b4736c5c089"),
}
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def pixels(path):
    with Image.open(path) as image:
        assert image.size == (128, 128)
        return list(image.convert("RGB").getdata())

def compare(left, right):
    assert len(left) == len(right) == 128 * 128
    differences = [[abs(a-b) for a,b in zip(x,y)] for x,y in zip(left,right)]
    mean = sum(sum(row) for row in differences) / (3 * len(differences))
    fraction = sum(max(row) > 32 for row in differences) / len(differences)
    return {"meanAbsoluteRGBError": mean, "fractionPixelsOver32": fraction,
            "passedUnchangedTolerance": mean <= 3.0 and fraction <= 0.02}

def main():
    control = json.loads((CURRENT / "controls.json").read_text())
    receipt = json.loads((CURRENT / "receipt.json").read_text())
    reference = json.loads((REF / "render-attempt-01/receipt.json").read_text())
    plan = json.loads((REF / "plan.json").read_text())
    assert receipt["source_commit"] == SOURCE
    assert receipt["controls_sha256"] == sha(CURRENT / "controls.json")
    assert reference["passed"] and reference["complete"] and reference["model_calls"] == 0
    assert reference["pixel_format"] == "RGBA8-sRGB" and not reference["remote_requests_permitted"]
    assert reference["plan_sha256"] == sha(REF / "plan.json")
    assert sha(REF / "CalibrateOfflinePixels.swift") == "4edae5cb448a23e441b6dd5680b15acfcfa897425e6b579aabb42df0217f72e5"
    failed = [x["name"] for x in control["tests"] if not x["passed"]]
    assert len(control["tests"]) == 64 and set(failed) == {
        "svg-independent-reference-nested-clips", "svg-independent-reference-embedded-png"}
    rows = []
    for name, (source_hash, pixel_hash) in PIXELS.items():
        source = REF / "original-controls" / ("control-" + name + ".svg")
        native = CURRENT / "synthetic-svg-renders" / (name + ".png")
        cairo = REF / "original-controls" / ("control-" + name + "-cairo.png")
        assert sha(source) == source_hash
        declarations = [x for x in plan["fixtures"] if x["label"] == "control-" + name]
        assert len(declarations) == 1 and declarations[0]["sha256"] == source_hash
        browser_rows = [x for x in reference["rows"] if x["label"] == "control-" + name]
        assert len(browser_rows) == 2 and {x["repeat"] for x in browser_rows} == {1, 2}
        repeated = []
        for row in browser_rows:
            raw = REF / "render-attempt-01" / row["rgba_file"]
            png = REF / "render-attempt-01" / row["png_file"]
            assert row["passed"] and row["encoded_sha256"] == source_hash
            assert row["width"] == row["height"] == 128 and row["background"] == "white"
            assert row["resource_entries"] == 0 and row["pixel_sha256"] == pixel_hash
            assert sha(raw) == pixel_hash and sha(png) == row["png_sha256"]
            assert raw.stat().st_size == 128 * 128 * 4
            repeated.append(raw.read_bytes())
        assert repeated[0] == repeated[1]
        browser = list(Image.frombytes("RGBA", (128, 128), repeated[0]).convert("RGB").getdata())
        native_pixels, cairo_pixels = pixels(native), pixels(cairo)
        rows.append({
            "name": name, "unchangedInputSHA256": source_hash,
            "nativeOutputSHA256": sha(native), "originalCairoReferenceSHA256": sha(cairo),
            "independentWKPixelSHA256": pixel_hash, "repeatPixelExactMatch": True,
            "width": 128, "height": 128, "background": "white", "pixelFormat": "RGBA8-sRGB",
            "nativeComparedWithWK": compare(native_pixels, browser),
            "originalCairoComparedWithWK": compare(cairo_pixels, browser),
            "nativeComparedWithOriginalCairo": compare(native_pixels, cairo_pixels),
        })
    passed = all(x["nativeComparedWithWK"]["passedUnchangedTolerance"] for x in rows)
    assert passed
    assert all(not x["originalCairoComparedWithWK"]["passedUnchangedTolerance"] for x in rows)
    result = {
        "schema": 1, "oracleVersion": "independent-wk-two-svg-controls-v1",
        "sourceCommit": SOURCE, "modelCalls": 0, "publicRequests": 0,
        "originalFixtureManifestSHA256": control["manifestSHA256"],
        "originalControlResultSHA256": sha(CURRENT / "controls.json"),
        "originalControlPassed": control["passed"], "originalPassCount": 62, "originalTotal": 64,
        "originalCairoFailuresRetained": failed,
        "currentCandidateBinarySHA256": receipt["binary_sha256"],
        "wkRendererSourceSHA256": sha(REF / "CalibrateOfflinePixels.swift"),
        "wkPlanSHA256": sha(REF / "plan.json"),
        "wkReceiptSHA256": sha(REF / "render-attempt-01/receipt.json"),
        "tolerancesUnchanged": {"meanAbsoluteRGBErrorMaximum": 3.0, "fractionPixelsOver32Maximum": 0.02},
        "rows": rows, "separatelyQualifiedSyntheticControlCount": 64,
        "synthetic64PassedUnderVersionedBrowserOracle": passed,
        "knownSVGRecognitionClaim": False,
        "knownSVGFormats": {"rasterized": 30, "total": 31, "unsupported": 1,
            "unsupportedFeature": "CSS mix-blend-mode:multiply plus isolation:isolate",
            "excludedFromDenominator": False},
        "scope": "Synthetic decoder/render fidelity and containment only; no classifier accuracy, physical device or universal SVG support claim",
    }
    output = ROOT / "svg-browser-reference-qualification-v1.json"
    if output.exists():
        raise RuntimeError("Refusing to replace the retained qualification receipt")
    output.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
    print(json.dumps(result, sort_keys=True))
if __name__ == "__main__":
    main()
