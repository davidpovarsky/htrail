"""Build the pipeline with SigLIP 2. Counterpart of the MobileCLIP2 release's file."""
from runtime_contract import RUNTIME, prepare_runtime

prepare_runtime()

from local_image_filter.runtime import container
from downstream.animation_pipeline import AnimationInspectingPipeline
from downstream.face_fallback import FaceFallbackPersonDetector
from downstream.siglip2_model import SigLIP2Classifier, WholeImageWhenNobodyFound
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
    runtime.pipeline.person_detector = WholeImageWhenNobodyFound(FaceFallbackPersonDetector(
        runtime.pipeline.person_detector,
        RUNTIME / "official-candidate/face_yunet_2026may.onnx",
        score_threshold=0.65,
    ))
    processing = settings.section("processing")
    runtime.pipeline = SVGInspectingPipeline(AnimationInspectingPipeline(
        StrongBlurPipeline(runtime.pipeline, processing.get("blur_radius", 32.0)),
        maximum_bytes=int(settings.section("proxy").get("max_body_bytes", 4_194_304)),
        maximum_seconds=float(settings.section("proxy").get("request_timeout_seconds", 18)),
    ))
    return runtime
