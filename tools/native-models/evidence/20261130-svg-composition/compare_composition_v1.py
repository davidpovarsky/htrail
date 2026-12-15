#!/usr/bin/env python3
"""Hash-bound no-model comparison against independent repeated WK references."""
from pathlib import Path
import hashlib
import json
from PIL import Image

ROOT = Path(__file__).resolve().parent
SOURCE = "06d8c5da3a892e803312c0a3d045d3111d51a3c0"
REFERENCE_SHA = "c7f3598978353ac3bc08423e8382ad677ddead15105cbd91af107f4b26ae8b61"
INPUT_SHA = "b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003"
CANDIDATE = ROOT / "candidate-attempt05"
REFERENCE = ROOT / "independent-reference"
VIEWPORT_REFERENCE = ROOT / "independent-viewport-reference"
PRIOR = ROOT.parent / "20261130-native-boundaries-and-lifecycle"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def compare(a, b):
    assert len(a) == len(b) and a
    total = over = 0
    for left, right in zip(a, b):
        errors = [abs(x-y) for x, y in zip(left, right)]
        total += sum(errors)
        over += max(errors) > 32
    mean = total / (len(a) * 3)
    fraction = over / len(a)
    return {"meanAbsoluteRGBError": mean, "fractionPixelsOver32": fraction,
            "passedUnchangedTolerance": mean <= 3.0 and fraction <= 0.02}

def main():
    frozen = ROOT / "reference-inputs-v1/manifest.json"
    reference_path = REFERENCE / "reference-complete-v1.json"
    assert sha(frozen) == INPUT_SHA and sha(reference_path) == REFERENCE_SHA
    inputs = json.loads(frozen.read_text())
    proof = json.loads(reference_path.read_text())
    controls = json.loads((CANDIDATE / "composition/controls.json").read_text())
    runtime = json.loads((CANDIDATE / "runtime-receipt.json").read_text())
    build = json.loads((CANDIDATE / "receipt.json").read_text())
    assert runtime["sourceCommit"] == build["source_commit"] == SOURCE
    assert runtime["binarySHA256"] == build["binary_sha256"]
    assert runtime["models"] == runtime["publicRequests"] == 0
    assert runtime["referenceFrozenBeforeCandidateRuntime"]
    assert proof["frozen_utc"] < runtime["startedUTC"]
    assert proof["reference_complete"] and proof["cases"] == 15 and proof["successful_renders"] == 30
    assert proof["model_calls"] == proof["public_requests"] == proof["candidate_outputs_inspected"] == 0
    assert proof["maximumMeanAbsoluteRGBError"] == 3.0 and proof["maximumFractionPixelsOver32"] == 0.02
    assert proof["source_manifest_sha256"] == INPUT_SHA
    assert controls["manifestSHA256"] == INPUT_SHA and len(controls["tests"]) == 32
    expected = {row["id"]: row for row in inputs["cases"]}
    expected["known-svg-00"] = inputs["knownSource"]
    assert set(expected) == {row["id"] for row in proof["rows"]}
    rows = []
    for row in proof["rows"]:
        name = row["id"]
        wanted = expected[name]
        assert row["input_sha256"] == wanted["sha256"]
        size = (wanted["width"], wanted["height"])
        assert size == (row["width"], row["height"])
        source = ROOT / "reference-inputs-v1" / wanted["path"] if name != "known-svg-00" else VIEWPORT_REFERENCE / "known-svg-00.svg"
        assert sha(source) == wanted["sha256"]
        base = REFERENCE if name != "known-svg-00" else VIEWPORT_REFERENCE
        directory = base / Path(row["output_directory"]).name
        assert directory.is_dir()
        renderer = base / "CalibrateOfflinePixels.swift"
        assert sha(renderer) == row["renderer_source_sha256"]
        receipts = [p for p in base.glob("*.json") if sha(p) == row["process_receipt_sha256"]]
        assert len(receipts) == 1
        render_receipt_path = directory / "receipt.json"
        render_receipt = json.loads(render_receipt_path.read_text())
        actual_rows = [r for r in render_receipt["rows"] if r["label"] == name]
        assert len(actual_rows) == 2 and {r["repeat"] for r in actual_rows} == {1, 2}
        repeated = []
        for number, raw_name in enumerate(row["rgba_files"], 1):
            raw = directory / raw_name
            png = directory / row["png_files"][number - 1]
            receipt_row = next(r for r in actual_rows if r["repeat"] == number)
            assert receipt_row["passed"] and receipt_row["encoded_sha256"] == row["input_sha256"]
            assert receipt_row["background"] == "white" and receipt_row["resource_entries"] == 0
            assert receipt_row["width"] == size[0] and receipt_row["height"] == size[1]
            assert sha(raw) == receipt_row["pixel_sha256"] == row["pixel_sha256"]
            assert sha(png) == receipt_row["png_sha256"]
            data = raw.read_bytes()
            assert len(data) == size[0] * size[1] * 4 and all(alpha == 255 for alpha in data[3::4])
            repeated.append(data)
        assert repeated[0] == repeated[1]
        candidate_row = next(r for r in controls["tests"] if r["name"] == "composition-render-" + name)
        assert candidate_row["passed"] and candidate_row["inputSHA256"] == row["input_sha256"]
        candidate = CANDIDATE / "composition" / (name + ".png")
        assert sha(candidate) == candidate_row["outputSHA256"]
        with Image.open(candidate) as image:
            assert image.size == size and image.format == "PNG"
            actual = list(image.convert("RGB").getdata())
        expected_pixels = list(Image.frombytes("RGBA", size, repeated[0]).convert("RGB").getdata())
        rows.append({"id": name, "inputSHA256": row["input_sha256"], "width": size[0], "height": size[1],
            "independentWKPixelSHA256": row["pixel_sha256"], "candidatePNG_SHA256": sha(candidate),
            "repeatPixelsIdentical": True, "renderReceiptSHA256": sha(render_receipt_path),
            "rendererSourceSHA256": row["renderer_source_sha256"],
            "nativeComparedWithWK": compare(actual, expected_pixels)})
    legacy = json.loads((CANDIDATE / "controls.json").read_text())
    legacy_failures = [r["name"] for r in legacy["tests"] if not r["passed"]]
    assert len(legacy["tests"]) == 64 and set(legacy_failures) == {
        "svg-independent-reference-nested-clips", "svg-independent-reference-embedded-png"}
    # Reuse the previously reviewed corrected oracle only by exact PNG identity.
    reused = []
    for name in ["nested-clips", "embedded-png"]:
        old = PRIOR / "representation/attempt04-20261130/synthetic-svg-renders" / (name + ".png")
        new = CANDIDATE / "synthetic-svg-renders" / (name + ".png")
        assert sha(old) == sha(new)
        reused.append({"id": name, "unchangedPNG_SHA256": sha(new)})
    prior_oracle = PRIOR / "svg-browser-reference-qualification-v1.json"
    assert json.loads(prior_oracle.read_text())["synthetic64PassedUnderVersionedBrowserOracle"]
    result = {"schema": 1, "sourceCommit": SOURCE, "modelCalls": 0, "publicRequests": 0,
        "sourceManifestSHA256": INPUT_SHA, "referenceCompleteSHA256": REFERENCE_SHA,
        "candidateBinarySHA256": runtime["binarySHA256"], "candidateControlsSHA256": sha(CANDIDATE / "composition/controls.json"),
        "maximumMeanAbsoluteRGBError": 3.0, "maximumFractionPixelsOver32": 0.02,
        "newControlCount": 32, "newControlPassCount": sum(r["passed"] for r in controls["tests"]),
        "independentPixelCases": 15, "independentPixelPassCount": sum(r["nativeComparedWithWK"]["passedUnchangedTolerance"] for r in rows),
        "legacyRawPassCount": 62, "legacyTotal": 64, "legacyCairoFailuresRetained": legacy_failures,
        "legacyApprovedOracleReusedByExactPNGIdentity": reused, "legacyApprovedOracleSHA256": sha(prior_oracle),
        "knownSVGRasterized": sum(r["rasterized"] for r in legacy["knownSVGInventory"]),
        "knownSVGInventoryCount": len(legacy["knownSVGInventory"]), "classifierAccuracyClaim": False,
        "rows": rows, "passed": controls["passed"] and all(r["nativeComparedWithWK"]["passedUnchangedTolerance"] for r in rows)}
    output = ROOT / "comparison-v1.json"
    assert not output.exists()
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k:v for k,v in result.items() if k != "rows"}, sort_keys=True))
    print(json.dumps([{"id":r["id"],**r["nativeComparedWithWK"]} for r in rows],sort_keys=True))
if __name__ == "__main__":
    main()
