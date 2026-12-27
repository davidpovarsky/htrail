"""Build the calibrated SigLIP 2 pipeline with complementary person/face detection and policy."""
from functools import partial

from runtime_contract import RUNTIME, prepare_runtime

prepare_runtime()

from local_image_filter.runtime import container
from downstream import exact_inputs
from downstream.animation_pipeline import AnimationInspectingPipeline
from downstream.siglip2_model import (
    CalibratedSigLIP2Policy,
    ComplementaryPersonAndFaceDetector,
    NudityOnBodiesOnly,
    SigLIP2Classifier,
)
from downstream.strong_blur import StrongBlurPipeline
from downstream.svg_pipeline import SVGInspectingPipeline

SOURCE = "google/siglip2-base-patch16-224"


def build_verified_runtime(settings):
    # The pinned container names one classifier class; its source stays untouched.
    container.MobileCLIPClassifier = SigLIP2Classifier
    runtime = container.build_runtime(settings)
    if runtime.manifest is None or runtime.manifest.model("mobileCLIP2").get("source") != SOURCE:
        raise RuntimeError("Official SigLIP 2 provenance not verified")
    if "official_decoded" not in str(runtime.manifest.model("personDetector").get("runtimeFile")):
        raise RuntimeError("Correct decoded YOLOX model not selected")
    if settings.section("proxy").get("fail_action") != "replace":
        raise RuntimeError("Bounded format inspection requires fail-closed replacement")

    runtime.pipeline.person_detector = ComplementaryPersonAndFaceDetector(
        runtime.pipeline.person_detector,
        RUNTIME / "official-candidate/face_yunet_2026may.onnx",
        face_score_threshold=0.58,
    )
    runtime.pipeline.nudenet = NudityOnBodiesOnly(runtime.pipeline.nudenet)
    mc_cfg = settings.section("models").get("mobileclip", {})
    runtime.pipeline.policy = CalibratedSigLIP2Policy(
        runtime.pipeline.policy,
        settings.section("policy"),
        base_margin=float(mc_cfg.get("minimum_margin", 0.002)),
        temperature=float(mc_cfg.get("temperature", 100.0)),
    )
    exact_inputs.install(runtime.pipeline)
    batch = runtime.manifest.model("mobileCLIP2").get("batchCrops", False)
    processing = settings.section("processing")
    runtime.pipeline = SVGInspectingPipeline(
        AnimationInspectingPipeline(
            StrongBlurPipeline(
                runtime.pipeline, processing.get("blur_radius", 32.0),
                analyze_with_image=partial(exact_inputs.analyze_with_image, batch=batch),
            ),
            maximum_bytes=int(settings.section("proxy").get("max_body_bytes", 4_194_304)),
            maximum_seconds=float(settings.section("proxy").get("request_timeout_seconds", 18)),
        )
    )
    return runtime
