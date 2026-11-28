#!/usr/bin/env python3
"""Predeclared raw whole-image/NudeNet diagnosis; no product decision override."""
from __future__ import annotations
import argparse, copy, hashlib, json, signal, sys, time
from datetime import datetime, timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--plan",type=Path,required=True);ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args();assert not args.output.exists()
    plan=json.loads(args.plan.read_text());assert plan["frozen_before_inference"]
    assert len(plan["cases"])==30 and plan["maximum_clip_calls"]==30
    signal.signal(signal.SIGALRM,lambda *_: (_ for _ in ()).throw(TimeoutError("diagnostic budget")))
    signal.alarm(115);started=time.perf_counter()
    sys.path.insert(0,str(HERE))
    from runtime_contract import prepare_runtime
    prepare_runtime()
    import numpy as np
    from local_image_filter.config import load_settings
    from local_image_filter.image.decode import decode_image
    from downstream.runtime_factory import build_verified_runtime
    settings=load_settings(HERE/"candidate.toml")
    official=json.loads((HERE/"evidence/official-holdout-frozen-v1/receipt.json").read_text())
    assert settings.section("policy")==official["effective_policy"]
    assert settings.section("processing")==official["effective_processing"]
    runtime=build_verified_runtime(settings);base=runtime.pipeline
    while hasattr(base,"inner"):base=base.inner
    clip=base.mobileclip.inner;processing=settings.section("processing")
    report={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),"plan_sha256":sha(args.plan),
        "scope":"Known-case diagnostic; counterfactual existing policy only, not product/accuracy acceptance",
        "actual_models":True,"original_policy_unchanged":True,"new_independent_samples":0,
        "product_modified":False,"labels_modified":False,"release_gate_changed":False,
        "clip_calls":0,"nudenet_raw_calls":0,"complete":False,"rows":[]}
    try:
        for case in plan["cases"]:
            image_path=Path(case["asset_path"]);assert sha(image_path)==case["sha256"]
            record_path=Path(case["record_path"]);assert sha(record_path)==case["record_sha256"]
            if record_path.suffix==".jsonl":
                old=next(z for z in map(json.loads,record_path.read_text().splitlines()) if z["id"]==case["id"])
                semantic={k:old[k] for k in ["people","nudity","summary"]}
            else:
                old=next(z for z in json.loads(record_path.read_text())["rows"] if z["id"]==case["id"])
                semantic=old["semantic"]
            decoded=decode_image(image_path.read_bytes(),maximum_dimension=int(processing["maximum_dimension"]),
                maximum_total_pixels=int(processing["maximum_total_pixels"]),animated_image_mode=str(processing["animated_image_mode"]))
            assert report["clip_calls"]<30
            began=time.perf_counter()
            classification=clip.classify(decoded.image,"whole-image-diagnostic","whole-image-diagnostic-crop")
            report["clip_calls"]+=1
            elapsed=(time.perf_counter()-began)*1000
            person={"personId":"whole-image-diagnostic","detection":{"source":"wholeImageFallback"},
                    "mobileCLIP2":classification.to_dict()}
            # Diagnostic policy evaluation reuses previously observed model stage
            # receipts. It is never delivered as a newly completed filter result.
            isolated={"people":[person],"nudity":{"mergedDetections":[]},
                      "summary":copy.deepcopy(semantic["summary"])}
            isolated["summary"]["moduleStatuses"]["mobileCLIP2"]="success"
            isolated_decision=base.policy.evaluate(isolated)
            eligible=len(semantic["people"])==0
            combined=copy.deepcopy(semantic)
            if eligible:
                combined["people"].append(person)
                combined["summary"]["moduleStatuses"]["mobileCLIP2"]="success"
            combined_decision=base.policy.evaluate(combined)
            report["rows"].append({"id":case["id"],"expected_frozen":case["expected"],"category":case["category"],
                "source_sha256":case["sha256"],"recorded_action":old["action"],"recorded_reasons":old["reasons"],
                "recorded_person_count":len(semantic["people"]),"fallback_eligible_existing_native_rule":eligible,
                "decoded_size":[decoded.processing_width,decoded.processing_height],
                "classification":classification.to_dict(),"ms":round(elapsed,3),
                "whole_person_rule_counterfactual":{"action":isolated_decision.action.value,"reasons":isolated_decision.reasons},
                "combined_only_if_eligible_counterfactual":{"action":combined_decision.action.value,"reasons":combined_decision.reasons},
                "input_tensor_sha256":hashlib.sha256(np.ascontiguousarray(clip._tensor(decoded.image)).tobytes()).hexdigest()})
            args.output.write_text(json.dumps(report,indent=2)+"\n")
            if report["clip_calls"]%10==0:print(json.dumps({"whole_image_calls":report["clip_calls"]}),flush=True)
        raw_spec=plan["nudenet_reference"];p=Path(raw_spec["input_tensor_path"])
        assert sha(p)==raw_spec["input_tensor_sha256"]
        tensor=np.frombuffer(p.read_bytes(),dtype="<f4").copy().reshape(1,3,320,320)
        decoder=base.nudenet.detector
        began=time.perf_counter();output=np.asarray(decoder.session.run({decoder.input_name:tensor})[0])
        report["nudenet_raw_calls"]+=1
        assert output.ndim==3 and output.shape[0]==1 and output.shape[1]==22 and np.isfinite(output).all()
        raw_path=args.output.with_name("nudenet-bird-raw-output-20261128-f32.bin");assert not raw_path.exists()
        raw_bytes=output.astype("<f4").tobytes();raw_path.write_bytes(raw_bytes)
        scores=output[0,4:,:].T;winner=np.argmax(scores,axis=1)
        labels=json.loads(Path("/srv/pureline-poc/models/nudenet_labels.json").read_text())
        if isinstance(labels,dict):labels=labels["labels"]
        maxima=[]
        for index,label in enumerate(labels):
            anchor=int(np.argmax(scores[:,index]));selected=scores[winner==index,index]
            maxima.append({"index":index,"label":label,"raw_max":float(scores[anchor,index]),"anchor_index":anchor,
                "winning_class_at_raw_max":int(winner[anchor]),"max_where_label_is_argmax":float(np.max(selected)) if len(selected) else None,
                "box_cxcywh320":output[0,:4,anchor].tolist()})
        report["nudenet_reference"]={"input_tensor_sha256":sha(p),"raw_output_path":str(raw_path),
            "raw_output_sha256":hashlib.sha256(raw_bytes).hexdigest(),"shape":list(output.shape),
            "ms":round((time.perf_counter()-began)*1000,3),"class_maxima":maxima}
        report["complete"]=True
    except Exception as error:
        report["error"]=type(error).__name__
        raise
    finally:
        signal.alarm(0);report["elapsed_ms"]=round((time.perf_counter()-started)*1000,3)
        args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"complete":report["complete"],"clip_calls":report["clip_calls"],
        "nudenet_raw_calls":report["nudenet_raw_calls"],"elapsed_ms":report["elapsed_ms"]}),flush=True)
    return 0
if __name__=="__main__":raise SystemExit(main())
