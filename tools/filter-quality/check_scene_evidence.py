#!/usr/bin/env python3
"""Scene/person proof controls using only synthetic classifiers and evidence."""
from __future__ import annotations
import argparse,copy,hashlib,io,json,sys
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from runtime_contract import prepare_runtime
prepare_runtime()
from local_image_filter.config import load_settings
from local_image_filter.policy.engine import PolicyEngine
from local_image_filter.domain.models import FilterAction,FilterDecision,FilterOutcome
from downstream.scene_evidence import SceneEvidencePolicy,scene_input_failures,scene_positive_proof
from downstream.coverage_pipeline import CoverageCheckedPipeline,coverage_failures,blocking_evidence_sufficient,COVERAGE_REVISION
from check_input_coverage import complete_response,fake_face_detector

FULL={"x":0,"y":0,"width":1,"height":1}
SETTINGS=load_settings(HERE/"candidate.toml")
POLICY=SETTINGS.section("policy")
def engine():
    return SceneEvidencePolicy(PolicyEngine(POLICY,"replace"))
def fixture(source="wholeImageFallback",scores=None):
    response=complete_response(1)
    person=response["people"][0]
    person["detection"]={"personId":person["personId"],"source":source,
        "confidence":0 if source=="wholeImageFallback" else .9,"boundingBox":dict(FULL)}
    person["crop"]["expandedBoundingBox"]=dict(FULL)
    person["mobileCLIP2"]["scores"]=scores or {"woman":.002,"man":.008,"uncertain":.982,"notPerson":.008}
    response["summary"]["hasPersonDetections"]=True
    response["nudity"]={"allRawDetections":[],"mergedDetections":[]}
    return response
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--output",type=Path,required=True);args=parser.parse_args()
    assert not args.output.exists()
    rows=[]
    def check(name,fn):
        fn();rows.append({"id":name,"passed":True})
    def actual_uncertain(source):
        response=fixture(source);decision=engine().evaluate(response)
        assert decision.action==FilterAction.BLUR and "uncertain=" in decision.reasons[0]
        assert "sceneEvidence" not in response and len(response["people"])==1
    check("actual-person-uncertainty-rule-is-unchanged",lambda:actual_uncertain("yoloPersonDetector"))
    check("actual-face-fallback-uncertainty-rule-is-unchanged",lambda:actual_uncertain("faceFallback"))
    def uncertain_scene():
        response=fixture();raw=copy.deepcopy(response["people"][0]["mobileCLIP2"]["scores"])
        decision=engine().evaluate(response)
        assert decision.action==FilterAction.ALLOW and decision.model_evidence_complete
        assert response["people"]==[] and response["summary"]["personCount"]==0
        assert response["summary"]["hasPersonDetections"] is False
        assert response["summary"]["mobileCLIPClassificationCount"]==0
        assert response["summary"]["sceneClassificationCount"]==1
        assert response["sceneEvidence"]["mobileCLIP2"]["scores"]==raw
        assert not coverage_failures(response,12,require_scene_for_empty=True)
    check("complete-uncertain-scene-is-not-published-as-a-detected-person",uncertain_scene)
    def positive_scene():
        response=fixture(scores={"woman":.6,"man":.15,"uncertain":.2,"notPerson":.05})
        policy=engine();decision=policy.evaluate(response)
        assert decision.action==FilterAction.BLUR
        assert scene_positive_proof(response,POLICY)[0] in decision.evidence_ids
        assert blocking_evidence_sufficient(FilterOutcome("stub",response,decision),policy)
    check("existing-positive-whole-scene-woman-threshold-proves-block",positive_scene)
    def below_whole():
        response=fixture(scores={"woman":.57,"man":.03,"uncertain":.2,"notPerson":.2})
        assert engine().evaluate(response).action==FilterAction.ALLOW
        actual=fixture("yoloPersonDetector",scores={"woman":.57,"man":.03,"uncertain":.2,"notPerson":.2})
        assert engine().evaluate(actual).action==FilterAction.BLUR
    check("whole-scene-keeps-existing-higher-threshold-than-real-person",below_whole)
    def nudenet_preserved():
        response=fixture()
        response["nudity"]["mergedDetections"]=[{"rawLabel":"MALE_GENITALIA_EXPOSED","confidence":.31,"mergedDetectionId":"nude-positive","personIds":["person-0"]}]
        response["nudity"]["allRawDetections"]=[{"detectionId":"raw","personId":"person-0","confidence":.31,"rawLabel":"MALE_GENITALIA_EXPOSED","source":"personCrop"}]
        decision=engine().evaluate(response)
        assert decision.action==FilterAction.BLUR and any("MALE_GENITALIA_EXPOSED" in x for x in decision.reasons)
        raw=response["nudity"]["allRawDetections"][0]
        assert raw["confidence"]==.31 and raw["personId"] is None and raw["sceneId"]=="person-0"
        assert response["nudity"]["mergedDetections"][0]["personIds"]==[]
    check("scene-uncertainty-scope-never-removes-nudenet-positive",nudenet_preserved)
    def invalid_model(which):
        response=fixture()
        if which=="missing":response["people"][0]["mobileCLIP2"]=None
        elif which=="nan":response["people"][0]["mobileCLIP2"]["scores"]["uncertain"]=float("nan")
        elif which=="identity":response["people"][0]["mobileCLIP2"]["personId"]="foreign"
        elif which=="crop":response["people"][0]["mobileCLIP2"]["cropId"]="foreign-crop"
        elif which=="embedding":response["people"][0]["mobileCLIP2"]["embedding"]["finite"]=False
        decision=engine().evaluate(response)
        assert decision.action==FilterAction.REPLACE and not decision.model_evidence_complete
        assert scene_input_failures(response)
    for which in ("missing","nan","identity","crop","embedding"):
        check("invalid-scene-"+which+"-cannot-allow",lambda which=which:invalid_model(which))
    def bad_source(which):
        response=fixture()
        if which=="confidence":response["people"][0]["detection"]["confidence"]=.9
        elif which=="box":response["people"][0]["detection"]["boundingBox"]["width"]=.5
        elif which=="crop":response["people"][0]["crop"]["expandedBoundingBox"]["height"]=.5
        elif which=="duplicate":response["people"].append(copy.deepcopy(response["people"][0]))
        assert engine().evaluate(response).action==FilterAction.REPLACE
    for which in ("confidence","box","crop","duplicate"):
        check("invalid-scene-source-"+which+"-cannot-allow",lambda which=which:bad_source(which))
    def repeat_safe():
        response=fixture(scores={"woman":.6,"man":.15,"uncertain":.2,"notPerson":.05})
        policy=engine();first=policy.evaluate(response)
        frozen=json.dumps(response,sort_keys=True)
        second=policy.evaluate(response)
        assert first==second and json.dumps(response,sort_keys=True)==frozen
    check("repeated-policy-and-cache-proof-checks-are-idempotent",repeat_safe)
    body_io=io.BytesIO();Image.new("RGB",(48,64),"gray").save(body_io,format="PNG");body=body_io.getvalue()
    def missing_probe():
        response=complete_response(0);response["summary"]["hasPersonDetections"]=False
        outcome=FilterOutcome("stub",response,FilterDecision(FilterAction.ALLOW,("legacy-allow",)),cache_hit=True)
        wrapper=CoverageCheckedPipeline(SimpleNamespace(filter_bytes=lambda *a:outcome),maximum_person_crops=12,require_scene_for_empty=True)
        guarded=wrapper.filter_bytes(body,"image/png")
        assert guarded.decision.action==FilterAction.REPLACE and not guarded.decision.model_evidence_complete
        assert guarded.replacement_bytes and guarded.replacement_bytes!=body
    check("missing-required-scene-probe-invalidates-cached-allow",missing_probe)
    def failed_stage(positive=False):
        scores={"woman":.8,"man":.02,"uncertain":.1,"notPerson":.08} if positive else None
        response=fixture(scores=scores);response["summary"]["moduleStatuses"]["nudeNetPersonCrops"]="failed"
        policy=engine();decision=policy.evaluate(response)
        if not positive:
            assert decision.action==FilterAction.REPLACE and not decision.model_evidence_complete
            return
        assert decision.action==FilterAction.BLUR and not decision.model_evidence_complete
        assert blocking_evidence_sufficient(FilterOutcome("stub",response,decision),policy)
        assert "scene-crop-nudenet-incomplete" in coverage_failures(response,12,require_scene_for_empty=True)
    check("failed-configured-scene-crop-model-cannot-allow",failed_stage)
    check("valid-positive-scene-proof-can-protect-with-explicit-partial-coverage",lambda:failed_stage(True))
    def absent_rewrite():
        response=fixture(scores={"woman":.8,"man":.02,"uncertain":.1,"notPerson":.08});policy=engine()
        outcome=FilterOutcome("stub",response,policy.evaluate(response))
        wrapper=CoverageCheckedPipeline(SimpleNamespace(filter_bytes=lambda *a:outcome,policy=policy),maximum_person_crops=12,require_scene_for_empty=True)
        guarded=wrapper.filter_bytes(body,"image/png")
        assert guarded.decision.action==FilterAction.REPLACE and not guarded.decision.model_evidence_complete
        assert guarded.replacement_bytes and guarded.replacement_bytes!=body
    check("positive-scene-needs-protected-output-before-cache-proof",absent_rewrite)
    def mixed_evidence():
        response=fixture();other=fixture("yoloPersonDetector")["people"][0]
        other["personId"]="actual-person";other["detection"]["personId"]="actual-person"
        other["mobileCLIP2"]["personId"]="actual-person"
        response["people"].append(other);response["summary"]["personCount"]=2;response["summary"]["mobileCLIPClassificationCount"]=2
        policy=engine();decision=policy.evaluate(response)
        assert decision.action==FilterAction.BLUR and any("actual-person: uncertain" in x for x in decision.reasons)
        assert not decision.model_evidence_complete and scene_input_failures(response)
    check("unexpected-scene-plus-real-person-retains-real-uncertainty-block",mixed_evidence)
    def original_ledger(which):
        response=fixture()
        if which=="person-count":response["summary"]["personCount"]=2
        elif which=="class-count":response["summary"]["mobileCLIPClassificationCount"]=0
        elif which=="presence":response["summary"]["hasPersonDetections"]=False
        elif which=="boolean-count":response["summary"]["personCount"]=True
        decision=engine().evaluate(response)
        assert decision.action==FilterAction.REPLACE and not decision.model_evidence_complete
        assert "original-inspection-ledger-mismatch" in response["sceneEvidence"]["migrationFailures"]
    for which in ("person-count","class-count","presence","boolean-count"):
        check("scene-migration-cannot-hide-original-"+which+"-mismatch",lambda which=which:original_ledger(which))
    def real_pipeline_integration(fail=False):
        from local_image_filter.runtime.container import build_runtime
        from local_image_filter.domain.models import PersonClassification
        from downstream.coverage_pipeline import FrameGeometry,AspectPreservingClassifier
        settings=load_settings(HERE/"candidate.toml")
        settings.data["runtime"]["mock_models"]=True
        runtime=build_runtime(settings);geometry=FrameGeometry()
        detector,_=fake_face_detector([],[],whole=True);detector.geometry=geometry
        runtime.pipeline.person_detector=detector
        calls=[]
        def classify(image,person_id,crop_id):
            calls.append(image.size)
            if fail:raise ValueError("synthetic-scene-model-failure")
            return PersonClassification(person_id,crop_id,"uncertain",.982,
                {"woman":.002,"man":.008,"uncertain":.982,"notPerson":.008},512,1.0,True)
        runtime.pipeline.mobileclip=AspectPreservingClassifier(SimpleNamespace(input_size=256,classify=classify),
            geometry=geometry,nudenet=runtime.pipeline.nudenet)
        runtime.pipeline.policy=engine()
        wrapper=CoverageCheckedPipeline(runtime.pipeline,maximum_person_crops=12,geometry=geometry,require_scene_for_empty=True)
        result=wrapper.filter_bytes(body,"image/png")
        assert calls==[(256,256)]
        assert result.response["people"]==[] and result.response["summary"]["hasPersonDetections"] is False
        assert result.response["sceneEvidence"]["independentlyDetectedPerson"] is False
        proof=result.response["pipeline"]["inputCoverage"]
        assert proof["wholeImageAspectPaddedCrops"]==1
        if fail:
            assert result.decision.action==FilterAction.REPLACE and not result.decision.model_evidence_complete
            assert result.replacement_bytes and result.replacement_bytes!=body
        else:
            assert result.decision.action==FilterAction.ALLOW and result.decision.model_evidence_complete
            assert result.replacement_bytes is None and proof["complete"]
        assert geometry._frame.get() is None
    check("actual-pipeline-mock-scene-keeps-full-aspect-and-truthful-person-ledger",real_pipeline_integration)
    check("actual-pipeline-mock-scene-model-failure-is-fail-closed",lambda:real_pipeline_integration(True))
    def boolean_schema():
        response=fixture();policy=engine()
        assert policy.evaluate(response).action==FilterAction.ALLOW
        response["sceneEvidence"]["schema"]=True
        decision=policy.evaluate(response)
        assert decision.action==FilterAction.REPLACE and not decision.model_evidence_complete
        assert "invalid-scene-provenance" in scene_input_failures(response)
    check("boolean-schema-cannot-impersonate-integer-scene-schema",boolean_schema)
    report={"schema":1,"created_utc":datetime.now(timezone.utc).isoformat(),"passed":True,"cases":len(rows),
        "actual_model_inference":False,"new_independent_accuracy_samples":0,"coverage_revision":COVERAGE_REVISION,
        "policy_and_model_settings_unchanged":True,"rows":rows,
        "source_sha256":{name:hashlib.sha256((HERE/"downstream"/name).read_bytes()).hexdigest()
                         for name in ("scene_evidence.py","coverage_pipeline.py","runtime_factory.py")}}
    args.output.write_text(json.dumps(report,indent=2)+"\n");print(json.dumps({"passed":True,"cases":len(rows)}))
if __name__=="__main__":main()
