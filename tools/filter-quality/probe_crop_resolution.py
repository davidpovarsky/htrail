#!/usr/bin/env python3
"""Frozen diagnostic only: no live policy or product routing is changed."""
from __future__ import annotations
import argparse, hashlib, json, math, signal, sys, time
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def contains(a, b):
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]

def pixels(box, size):
    w, h = size
    return (math.floor(box["x"]*w), math.floor(box["y"]*h),
            math.ceil((box["x"]+box["width"])*w), math.ceil((box["y"]+box["height"])*h))

def minimum_shift(image, faces, size=256):
    width, height = image.size
    crop = (0, 0, width, height)
    faces = [f for f in faces if contains(crop, f) and f[2] > f[0] and f[3] > f[1]]
    side = min(width, height)
    default_x, default_y = (width-side)/2, (height-side)/2
    default = (default_x, default_y, default_x+side, default_y+side)
    if width == height or not faces or all(contains(default, f) for f in faces):
        return image, "unchanged-center", default
    low_x = max(0, max(f[2] for f in faces)-side)
    high_x = min(width-side, min(f[0] for f in faces))
    low_y = max(0, max(f[3] for f in faces)-side)
    high_y = min(height-side, min(f[1] for f in faces))
    if low_x <= high_x and low_y <= high_y:
        x, y = min(max(default_x, low_x), high_x), min(max(default_y, low_y), high_y)
        square = (x, y, x+side, y+side)
        assert all(contains(square, face) for face in faces)
        center = (x/(width-side) if width > side else 0.5,
                  y/(height-side) if height > side else 0.5)
        result = ImageOps.fit(image.convert("RGB"), (size,size),
                             method=Image.Resampling.BICUBIC, centering=center)
        return result, "minimum-shift-square", square
    return ImageOps.pad(image.convert("RGB"), (size,size),
                        method=Image.Resampling.BICUBIC, color=(0,0,0),
                        centering=(0.5,0.5)), "pad-no-feasible-face-preserving-square", None

def self_test():
    a = Image.new("RGB",(40,120),"white")
    result, mode, rect = minimum_shift(a, [(10,5,30,25)])
    assert result.size == (256,256) and mode == "minimum-shift-square" and rect == (0,5,40,45)
    result, mode, rect = minimum_shift(a, [(10,5,30,25),(10,95,30,115)])
    assert mode == "pad-no-feasible-face-preserving-square"
    assert minimum_shift(a,[])[0] is a
    assert minimum_shift(a,[(10,50,30,70)])[0] is a
    b = Image.new("RGB",(120,40),"white")
    result,mode,rect = minimum_shift(b,[(5,10,25,30)])
    assert mode == "minimum-shift-square" and rect == (5,0,45,40)
    print(json.dumps({"geometry_controls":5,"passed":True,"actual_model_calls":0}))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan",type=Path)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--geometry-self-test",action="store_true")
    args=parser.parse_args()
    if args.geometry_self_test:
        self_test(); return 0
    assert args.plan and args.output and not args.output.exists()
    plan=json.loads(args.plan.read_text())
    assert plan["frozen_before_inference"] and len(plan["cases"]) == 10
    assert plan["maximum_clip_calls"] == 40 and plan["maximum_wall_seconds"] == 120
    self_test()
    signal.signal(signal.SIGALRM,lambda *_: (_ for _ in ()).throw(TimeoutError("diagnostic wall budget")))
    signal.alarm(115)
    started=time.perf_counter()
    sys.path.insert(0,str(HERE))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    import numpy as np
    from local_image_filter.config import load_settings
    from local_image_filter.domain.models import BoundingBox
    from local_image_filter.image.crops import crop_person
    from local_image_filter.image.decode import decode_image
    from downstream.runtime_factory import build_verified_runtime
    settings=load_settings(HERE/"candidate.toml")
    runtime=build_verified_runtime(settings)
    base=runtime.pipeline
    while hasattr(base,"inner"): base=base.inner
    clip=base.mobileclip.inner
    face=base.person_detector
    processing=settings.section("processing")
    report={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),
        "scope":"Known-case source-routing diagnosis only; not independent acceptance",
        "plan_sha256":sha(args.plan),"actual_models":True,"product_code_modified":False,
        "release_gate_changed":False,"new_independent_samples":0,"labels_modified":False,
        "clip_calls":0,"complete":False,"rows":[]}
    def classify(image,person,crop):
        assert report["clip_calls"] < plan["maximum_clip_calls"]
        began=time.perf_counter(); out=clip.classify(image,person,crop)
        report["clip_calls"]+=1
        return {"classification":out.to_dict(),"ms":round((time.perf_counter()-began)*1000,3)}
    def face_pass(image,normalized):
        ow,oh=image.size
        if ow<90 or oh<90:
            return {"mode":"existing-under90-skip","faces":[],"ms":0}
        scale=(face.max_input_dimension/max(ow,oh)) if normalized else min(1,face.max_input_dimension/max(ow,oh))
        size=(max(1,round(ow*scale)),max(1,round(oh*scale)))
        resized=image.convert("RGB")
        if size!=image.size:resized=resized.resize(size,Image.Resampling.BILINEAR)
        began=time.perf_counter()
        bgr=face._cv2.cvtColor(np.asarray(resized,dtype=np.uint8),face._cv2.COLOR_RGB2BGR)
        with face._lock:
            face._face.setInputSize(size);_,raw=face._face.detect(bgr)
        found=[]
        if raw is not None:
            assert len(raw)<=100 and np.isfinite(raw).all()
            for row in raw:
                if row[2]>0 and row[3]>0:
                    box=BoundingBox(float(row[0])/size[0],float(row[1])/size[1],
                                    float(row[2])/size[0],float(row[3])/size[1]).clamped()
                    found.append({"x":box.x,"y":box.y,"width":box.width,"height":box.height,
                                  "confidence":float(row[-1])})
        return {"input_size":list(size),"ms":round((time.perf_counter()-began)*1000,3),
                "faces":sorted(found,key=lambda f:f["width"]*f["height"],reverse=True)}
    try:
        for case in plan["cases"]:
            path=Path(case["asset_path"]);assert sha(path)==case["sha256"]
            semantic_path=Path(case["record_path"]);assert sha(semantic_path)==case["record_sha256"]
            if semantic_path.suffix==".jsonl":
                frozen=next(x for x in map(json.loads,semantic_path.read_text().splitlines()) if x["id"]==case["id"])
                semantic={k:frozen[k] for k in ["people","nudity","summary"]}
            else:
                frozen=next(x for x in json.loads(semantic_path.read_text())["rows"] if x["id"]==case["id"])
                semantic=frozen["semantic"]
            decoded=decode_image(path.read_bytes(),
                maximum_dimension=int(processing["maximum_dimension"]),
                maximum_total_pixels=int(processing["maximum_total_pixels"]),
                animated_image_mode=str(processing["animated_image_mode"]))
            image=decoded.image
            current=face_pass(image,False)
            normalized=(face_pass(image,True) if max(image.size)<768 else
                dict(current,reused_identical_current_pass=True))
            entry={"id":case["id"],"source_sha256":case["sha256"],"frozen_expected":case["expected"],
                "recorded_action":frozen["action"],"recorded_reasons":frozen["reasons"],
                "decoded_size":list(image.size),"current_yunet":current,"normalized_yunet":normalized,
                "existing_person_count":len(semantic["people"]),"person_crop_diagnostics":[],
                "face_context_diagnostics":[]}
            source_faces=[pixels(f,image.size) for f in current["faces"]]
            for person in semantic["people"][:2]:
                if not person.get("crop") or not person.get("mobileCLIP2"):continue
                box=person["detection"]["boundingBox"]
                crop=crop_person(image,person["personId"],BoundingBox(**box),
                    float(processing["horizontal_crop_padding"]),float(processing["vertical_crop_padding"]))
                x,y,w,h=crop.pixel_rect; bounds=(x,y,x+w,y+h)
                local=[(f[0]-x,f[1]-y,f[2]-x,f[3]-y) for f in source_faces if contains(bounds,f)]
                for detection in person.get("nudeNetCropDetections",[]):
                    if detection["rawLabel"] in ["FACE_MALE","FACE_FEMALE"]:
                        b=detection.get("boundingBoxInCrop")
                        if b:local.append(pixels(b,crop.image.size))
                transformed,mode,square=minimum_shift(crop.image,local,clip.input_size)
                entry["person_crop_diagnostics"].append({"person_id":person["personId"],
                    "source_crop":list(crop.pixel_rect),"fully_contained_face_boxes":local,
                    "diagnostic_mode":mode,"diagnostic_square":square,
                    "recorded_classification":person["mobileCLIP2"],
                    **classify(transformed,person["personId"],crop.crop_id)})
            for index,f in enumerate(normalized["faces"][:2]):
                fallback=BoundingBox(f["x"]-.75*f["width"],f["y"]-.5*f["height"],
                                    2.5*f["width"],5*f["height"]).clamped()
                crop=crop_person(image,f"diagnostic-face-{index+1}",fallback,
                    float(processing["horizontal_crop_padding"]),float(processing["vertical_crop_padding"]))
                x,y,w,h=crop.pixel_rect;bounds=(x,y,x+w,y+h)
                full=pixels(f,image.size);local=[(full[0]-x,full[1]-y,full[2]-x,full[3]-y)]
                # Record other faces in the crop; these diagnostic contexts are
                # not falsely claimed to prove single-person isolation.
                others=[pixels(z,image.size) for z in normalized["faces"]]
                contained=[z for z in others if contains(bounds,z)]
                transformed,mode,square=minimum_shift(crop.image,local,clip.input_size)
                entry["face_context_diagnostics"].append({"face_index":index,"source_face":f,
                    "context_source_crop":list(crop.pixel_rect),"fully_contained_source_faces":len(contained),
                    "diagnostic_mode":mode,"diagnostic_square":square,
                    **classify(transformed,f"diagnostic-face-{index+1}",crop.crop_id)})
            report["rows"].append(entry)
            report["elapsed_ms"]=round((time.perf_counter()-started)*1000,3)
            args.output.write_text(json.dumps(report,indent=2)+"\n")
            print(json.dumps({"stage":"diagnostic","complete":len(report["rows"]),
                              "clip_calls":report["clip_calls"]}),flush=True)
        report["complete"]=True
    except Exception as error:
        report["error"]=type(error).__name__
        raise
    finally:
        signal.alarm(0)
        report["elapsed_ms"]=round((time.perf_counter()-started)*1000,3)
        args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"complete":report["complete"],"clip_calls":report["clip_calls"],
                     "elapsed_ms":report["elapsed_ms"]}),flush=True)
    return 0
if __name__=="__main__":raise SystemExit(main())
