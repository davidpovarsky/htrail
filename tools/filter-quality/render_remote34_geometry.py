#!/usr/bin/env python3
"""Scientific QA of seven existing public fixtures; no model import or forward.

Reconstructs recorded source/prepared crops and the exact MobileCLIP tensor with
only Pillow/NumPy and AST-extracted, hash-pinned pure preprocessing functions.
Every raster/tensor must match the earlier single-pass observer before display.
The rendered derivatives retain source attribution in the companion manifest.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import resource
import sys
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps


SELECTED = ("fourth-01", "fourth-05", "fourth-29", "fourth-30", "fourth-32", "fourth-33", "fourth-40")
NATIVE_ACTION = {identifier: ("blur" if identifier == "fourth-01" else "allow") for identifier in SELECTED}
REPORT = Path("/srv/pureline-poc/quality-20261128/final-remote34-20261129-01/report.json")
REPORT_SHA = "b2e94a3e5e5b6e8dd05126c6e310fa967ab7f79b2e50b2bc9a3049c0bfb14e49"
CORPUS = Path("/mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/corpus/independent-challenge-fourth-20261128.json")
CORPUS_SHA = "927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c"
ASSETS = Path("/srv/pureline-poc/quality-20261128/independent-challenge-fourth")
STAGE = Path("/mnt/development/projects/pureline-throughput-lab-20261128/phases/ack-0305011-01-controls/runtime")
VENDOR = Path("/srv/pureline-poc/source/CrossPlatformImageFilter/src/local_image_filter")
HELPERS = {
    "geometry": (STAGE / "downstream/coverage_pipeline.py", "9df4ca8c204b70095facf46f5e57823a8013c2511e3c7ca868afc8775bab3f8a"),
    "tensor": (VENDOR / "inference/mobileclip.py", "e68d0a1d337e4b41cde945f2a61c349a24217fbe87c9f4565a3d82b6057398ea"),
}
PALETTE = ((202, 60, 69), (26, 123, 191), (23, 139, 100), (152, 78, 185), (203, 134, 28), (71, 107, 152))


def sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def checked_bytes(path, digest):
    value = path.read_bytes()
    if sha_bytes(value) != digest:
        raise ValueError("pinned-file-mismatch: " + str(path))
    return value


def pixel_record(image):
    return {"size": list(image.size), "mode": image.mode, "pixel_sha256": sha_bytes(image.tobytes())}


def require_pixels(image, expected, label):
    actual = pixel_record(image)
    if actual != expected:
        raise ValueError("recorded-raster-mismatch: " + label)
    return actual


def pure_functions():
    namespace = {"math": math, "Image": Image, "ImageOps": ImageOps, "np": np}
    code = checked_bytes(*HELPERS["geometry"]).decode()
    wanted = {"_contains", "_center_square", "_pixel_bounds", "_face_preserving_input"}
    functions = [n for n in ast.parse(code).body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    if {n.name for n in functions} != wanted:
        raise ValueError("exact-geometry-functions-not-found")
    source = checked_bytes(*HELPERS["tensor"]).decode()
    classes = [n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == "MobileCLIPClassifier"]
    methods = [n for n in classes[0].body if isinstance(n, ast.FunctionDef) and n.name == "_tensor"]
    if len(classes) != 1 or len(methods) != 1:
        raise ValueError("exact-tensor-method-not-found")
    # No import, model constructor, classifier, score evaluation or session code
    # is evaluated. Only these five attested pure function bodies are compiled.
    module = ast.Module(body=functions + methods, type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), "<pinned-pure-preprocessing>", "exec"), namespace)
    return namespace


def decode(content, processing):
    # Matches pinned decoder behavior for the verified single-frame JPEG/PNG
    # corpus; the result is independently checked against the actual observer.
    with Image.open(io.BytesIO(content)) as source:
        if getattr(source, "n_frames", 1) != 1 or source.format not in {"JPEG", "PNG"}:
            raise ValueError("unexpected-public-format")
        image = ImageOps.exif_transpose(source).convert("RGB")
    width, height = image.size
    factor = min(1.0, processing["maximum_dimension"] / max(width, height),
                 math.sqrt(processing["maximum_total_pixels"] / (width * height)))
    if factor < 1:
        image = image.resize((max(1, round(width * factor)), max(1, round(height * factor))), Image.Resampling.LANCZOS)
    return image


def one(values, label):
    if len(values) != 1:
        raise ValueError("expected-one-" + label)
    return values[0]


def reconstruct(image, event, prepared, events, forward, config, functions):
    rect = event["selected_pixel_rect_xyxy"]
    crop = image.crop(tuple(rect))
    require_pixels(crop, event["input"], event["person_id"] + "/source")
    faces = [tuple(face) for face in event["known_faces_in_crop_xyxy"]]
    face_sources = [{"source": "YuNet", "rect": list(face)} for face in faces]
    transform = "unchanged"
    geometry_calls = []
    if crop.width != crop.height and event["source"] == "wholeImageFallback":
        candidate = ImageOps.pad(crop.convert("RGB"), (config["input_size"], config["input_size"]),
                                 method=Image.Resampling.BICUBIC, color=(0, 0, 0), centering=(0.5, 0.5))
        transform = "whole-image-aspect-pad"
    elif crop.width != crop.height:
        bounds = (0, 0, crop.width, crop.height)
        visible = functions["_center_square"](bounds)
        preserve = any(not functions["_contains"](visible, face) for face in faces)
        if not preserve:
            geometry_calls = [e for e in events if e["kind"] == "nudenet-detections" and
                              e.get("context", {}).get("id_prefix") == "geometry" and
                              e["context"].get("person_id") == event["person_id"] and
                              e["context"].get("crop_id") == event["crop_id"]]
            entry = one(geometry_calls, "recorded-geometry-call")
            for detection in entry["detections"]:
                if detection["rawLabel"] in {"FACE_MALE", "FACE_FEMALE"}:
                    face = functions["_pixel_bounds"](SimpleNamespace(**detection["boundingBox"]), crop.width, crop.height)
                    if functions["_contains"](bounds, face):
                        faces.append(face)
                        face_sources.append({"source": "NudeNet-" + detection["rawLabel"], "rect": list(face)})
        candidate, transform = functions["_face_preserving_input"](crop, faces, config["input_size"])
    else:
        candidate = crop
    require_pixels(candidate, prepared["input"], event["person_id"] + "/prepared")
    model = SimpleNamespace(input_size=config["input_size"], image_scale=config["image_scale"],
                            mean=np.asarray(config["mean"], dtype=np.float32),
                            std=np.asarray(config["std"], dtype=np.float32))
    tensor = functions["_tensor"](model, candidate)
    tensor_record = {"shape": list(tensor.shape), "dtype": str(tensor.dtype), "bytes": tensor.nbytes,
                     "sha256_c_order": sha_bytes(np.ascontiguousarray(tensor).tobytes())}
    expected = one(list(forward["inputs"].values()), "actual-model-input")
    if tensor_record != expected or forward["returned"] is not True:
        raise ValueError("actual-model-tensor-mismatch: " + event["person_id"])
    fitted = ImageOps.fit(candidate.convert("RGB"), (config["input_size"], config["input_size"]),
                          method=Image.Resampling.BICUBIC, centering=(0.5, 0.5))
    details = {"person_id": event["person_id"], "crop_id": event["crop_id"], "source": event["source"],
               "selected_rect_xyxy": rect, "source_raster": pixel_record(crop),
               "prepared_raster": pixel_record(candidate), "actual_model_rgb": pixel_record(fitted),
               "actual_model_tensor": tensor_record, "actual_feed_hash_matched": True,
               "transform": transform, "known_faces": face_sources,
               "scores": event["classification"]["scores"], "classification": event["classification"]}
    return crop, fitted, details


def fonts():
    root = Path("/usr/share/fonts/truetype/dejavu")
    return {size: ImageFont.truetype(str(root / "DejaVuSans.ttf"), size) for size in (13, 15, 17, 20, 26, 30)}


def thumb(image, width, height):
    value = image.copy()
    value.thumbnail((width, height), Image.Resampling.LANCZOS)
    return value


def wrapped(draw, position, text, font, width, color, max_lines=4):
    x, y = position
    line = ""
    lines = []
    for word in text.split():
        candidate = (line + " " + word).strip()
        if draw.textlength(candidate, font=font) > width and line:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] += " ..."
    for line in lines:
        draw.text((x, y), line, font=font, fill=color)
        y += font.size + 4
    return y


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("output-must-be-new")
    args.output.mkdir(parents=False)
    started = datetime.now(timezone.utc).isoformat()
    corpus = json.loads(checked_bytes(CORPUS, CORPUS_SHA))
    report = json.loads(checked_bytes(REPORT, REPORT_SHA))
    settings = json.loads((REPORT.parent / "effective-settings.json").read_text())
    for key, report_key in (("models", "model_settings_sha256"), ("processing", "processing_sha256"), ("policy", "policy_sha256")):
        digest = sha_bytes(json.dumps(settings[key], sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
        if digest != report[report_key]:
            raise ValueError("effective-settings-mismatch: " + key)
    functions = pure_functions()
    font = fonts()
    width, header, row_height = 1800, 144, 410
    sheet = Image.new("RGB", (width, header + len(SELECTED) * row_height + 80), (245, 247, 250))
    draw = ImageDraw.Draw(sheet)
    draw.text((24, 17), "Pureline | recorded public-image geometry", font=font[30], fill=(24, 38, 59))
    draw.text((24, 57), "One remote pass, 29 Nov 2026. Seven display cases; frozen corpus remains 34 (18 allow / 16 block).", font=font[20], fill=(45, 57, 74))
    draw.text((24, 86), "Left: source with selected crop boxes + known faces. Right: each source crop beside the exact 256 x 256 CLIP input.", font=font[17], fill=(45, 57, 74))
    draw.text((24, 113), "All 22 crop rasters and actual input tensor hashes verified. Native crop geometry was not retained; it is not reconstructed here.", font=font[17], fill=(45, 57, 74))
    manifest_rows = []
    verified_crops = 0
    for index, identifier in enumerate(SELECTED):
        source = one([r for r in corpus["rows"] if r["id"] == identifier], "source-row")
        result = one([r for r in report["rows"] if r["id"] == identifier], "result-row")
        observations = result["observations"]
        events = observations["events"]
        person = one([e for e in events if e["kind"] == "augmented-persons"], "person-event")
        image = decode(checked_bytes(ASSETS / source["path"], source["sha256"]), settings["processing"])
        require_pixels(image, person["input"], identifier + "/decoded")
        sources = [e for e in events if e["kind"] == "source-crop-classification"]
        if not 1 <= len(sources) <= 6:
            raise ValueError("fixed-sheet-crop-budget")
        y = header + index * row_height
        draw.rectangle((12, y + 4, width - 12, y + row_height - 4), fill=(255, 255, 255))
        title = identifier + " | " + source["article_title"]
        draw.text((24, y + 12), title, font=font[20], fill=(24, 38, 59))
        native = NATIVE_ACTION[identifier]
        native_text = "native " + native + (" [correct]" if (native == "allow") == (source["expected"] == "allow") else " [failed]")
        remote_text = "remote " + result["action"] + (" [correct]" if result["correct"] else " [failed]")
        draw.text((24, y + 41), "frozen " + source["expected"] + " | " + remote_text + " | " + native_text, font=font[15], fill=(45, 57, 74))
        view = thumb(image, 448, 266)
        vx, vy = 24 + (448 - view.width) // 2, y + 72 + (266 - view.height) // 2
        sheet.paste(view, (vx, vy))
        sx, sy = view.width / image.width, view.height / image.height
        for i, event in enumerate(sources):
            rect = event["selected_pixel_rect_xyxy"]
            color = PALETTE[i]
            mapped = (vx + rect[0] * sx, vy + rect[1] * sy, vx + rect[2] * sx, vy + rect[3] * sy)
            draw.rectangle(mapped, outline=color, width=3)
            draw.rectangle((mapped[0], mapped[1], mapped[0] + 22, mapped[1] + 20), fill=color)
            draw.text((mapped[0] + 3, mapped[1] + 1), str(i + 1), font=font[15], fill="white")
        for rect in person["known_face_pixels_xyxy"]:
            draw.rectangle((vx + rect[0] * sx, vy + rect[1] * sy, vx + rect[2] * sx, vy + rect[3] * sy), outline=(255, 220, 0), width=2)
        wrapped(draw, (24, y + 345), "Recorded rule: " + "; ".join(result["decision"]["reasons"]), font[13], 448, (62, 65, 73), 3)
        details = []
        for i, event in enumerate(sources):
            prepared = one([e for e in events if e["kind"] == "prepared-classification" and e["person_id"] == event["person_id"] and e["crop_id"] == event["crop_id"]], "prepared-event")
            forward = one([f for f in observations["forwards"] if f["role"] == "mobileclip" and f.get("context", {}).get("person_id") == event["person_id"] and f["context"].get("crop_id") == event["crop_id"]], "mobile-forward")
            crop, fitted, detail = reconstruct(image, event, prepared, events, forward, settings["models"]["mobileclip"], functions)
            details.append(detail)
            verified_crops += 1
            x, cy = 496 + (i % 3) * 426, y + 12 + (i // 3) * 194
            color = PALETTE[i]
            draw.text((x, cy), str(i + 1) + ". " + event["person_id"] + " | " + detail["transform"], font=font[15], fill=color)
            a = thumb(crop, 140, 130)
            b = fitted.resize((130, 130), Image.Resampling.LANCZOS)
            sheet.paste(a, (x + (140 - a.width) // 2, cy + 27 + (130 - a.height) // 2))
            sheet.paste(b, (x + 160, cy + 27))
            draw.text((x + 297, cy + 27), "actual", font=font[13], fill=(80, 85, 96))
            draw.text((x + 297, cy + 44), "256 input", font=font[13], fill=(80, 85, 96))
            draw.text((x + 297, cy + 71), str(crop.width) + " x " + str(crop.height), font=font[13], fill=(80, 85, 96))
            draw.text((x + 297, cy + 90), "source crop", font=font[13], fill=(80, 85, 96))
            scores = detail["scores"]
            draw.text((x, cy + 163), "W %.4f  M %.4f  U %.4f  N %.4f" % (scores["woman"], scores["man"], scores["uncertain"], scores["notPerson"]), font=font[13], fill=(48, 54, 64))
            crop.close()
            fitted.close()
            a.close()
            b.close()
        manifest_rows.append({"source": source, "decoded_raster": pixel_record(image), "remote_decision": result["decision"],
                              "remote_correct": result["correct"], "native_action_from_retained_report": native,
                              "native_geometry_available": False, "person_observation": person, "crops": details})
        image.close()
        view.close()
    if verified_crops != 22:
        raise ValueError("expected-exact-22-crop-proof")
    draw.text((24, sheet.height - 61), "W/M/U/N: unchanged woman / man / uncertain / notPerson scores. Yellow: recorded YuNet face boxes. Display thumbnails only.", font=font[15], fill=(45, 57, 74))
    draw.text((24, sheet.height - 36), "Full source URLs, licenses, original labels, all crop/tensor hashes and reconstruction proof: geometry-manifest.json.", font=font[15], fill=(45, 57, 74))
    sheet.save(args.output / "contact-sheet.png")
    sheet.save(args.output / "contact-sheet.jpg", quality=92, subsampling=0)
    if any(name == "onnxruntime" or name.startswith("onnxruntime.") or name == "torch" for name in sys.modules):
        raise RuntimeError("unexpected-model-runtime-import")
    artifact_records = [{"path": path.name, "bytes": path.stat().st_size, "sha256": sha_bytes(path.read_bytes())} for path in sorted(args.output.iterdir()) if path.is_file()]
    manifest = {"schema": 1, "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
                "scope": "Exact public-fixture scientific QA; source/crop/tensor reconstruction only; no learned forward or model graph loaded",
                "script_sha256": sha_bytes(Path(__file__).read_bytes()), "report_sha256": REPORT_SHA, "corpus_sha256": CORPUS_SHA,
                "runtime_identity": report["runtime_identity"], "native_result_sha256": "86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76",
                "native_geometry_missing": True, "selected_ids": list(SELECTED), "verified_crops": verified_crops,
                "model_imports": 0, "model_sessions": 0, "model_forwards": 0, "helper_files": {k: {"path": str(v[0]), "sha256": v[1]} for k, v in HELPERS.items()},
                "policy_sha256": report["policy_sha256"], "processing_sha256": report["processing_sha256"],
                "model_settings_sha256": report["model_settings_sha256"], "source_labels_unchanged": True,
                "display_only_resize": True, "ru_maxrss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "artifacts": artifact_records, "rows": manifest_rows}
    (args.output / "geometry-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"complete": True, "verified_crops": verified_crops, "model_forwards": 0, "artifacts": artifact_records, "manifest_sha256": sha_bytes((args.output / "geometry-manifest.json").read_bytes())}))


if __name__ == "__main__":
    main()
