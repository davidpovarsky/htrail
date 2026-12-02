"""Build the pinned real-model pipeline in the process that will execute it."""
import hashlib

from runtime_contract import RUNTIME, prepare_runtime

prepare_runtime()

from local_image_filter.runtime.container import build_runtime
from downstream.ort_cpu_options import configured_cpu_sessions
from downstream.qualified_prompt_bank import read_qualified_bank, bind_qualified_bank
from downstream.animation_pipeline import AnimationInspectingPipeline
from downstream.face_fallback import FaceFallbackPersonDetector
from downstream.strong_blur import StrongBlurPipeline
from downstream.scene_evidence import SceneEvidencePolicy
from downstream.svg_pipeline import SVGInspectingPipeline
from downstream.inference_memo import RequestInferenceMemo, RequestMemoPipeline
from downstream.cancellation import (install_ort_cancellation, CancellationCheckedPipeline,
                                     CancellationCheckedDetector)
from downstream.coverage_pipeline import (
    AspectPreservingClassifier, CoverageCheckedPipeline, FrameGeometry, COVERAGE_REVISION,
)


def build_verified_runtime(settings):
    bank = read_qualified_bank(settings)
    with configured_cpu_sessions(settings):
        runtime = build_runtime(settings)
    if runtime.manifest is None:
        raise RuntimeError("Expected real model runtime and manifest")
    clip = runtime.manifest.model("mobileCLIP2")
    person = runtime.manifest.model("personDetector")
    if clip.get("source") != "apple/MobileCLIP2-S2":
        raise RuntimeError("Official Apple S2 provenance not verified")
    if "official_decoded" not in str(person.get("runtimeFile")):
        raise RuntimeError("Correct decoded YOLOX model not selected")
    if settings.section("proxy").get("fail_action") != "replace":
        raise RuntimeError("Bounded format inspection requires fail-closed replacement")
    install_ort_cancellation(runtime.pipeline)
    runtime.pipeline.policy = SceneEvidencePolicy(runtime.pipeline.policy)
    processing = settings.section("processing")
    geometry = FrameGeometry()
    runtime.pipeline.person_detector = CancellationCheckedDetector(FaceFallbackPersonDetector(
        runtime.pipeline.person_detector,
        RUNTIME / "official-candidate/face_yunet_2026may.onnx",
        score_threshold=0.65,
        inspect_uncovered_faces=True,
        whole_image_fallback=True,
        maximum_person_crops=int(processing["maximum_person_crops"]),
        horizontal_crop_padding=float(processing["horizontal_crop_padding"]),
        vertical_crop_padding=float(processing["vertical_crop_padding"]),
        geometry=geometry,
    ))
    runtime.pipeline.mobileclip = AspectPreservingClassifier(
        runtime.pipeline.mobileclip, geometry=geometry, nudenet=runtime.pipeline.nudenet
    )
    runtime.pipeline.cache.namespace = hashlib.sha256(
        (runtime.pipeline.cache.namespace + ":" + COVERAGE_REVISION).encode()
    ).hexdigest()[:24]
    runtime.pipeline.runtime_info["inputCoverageRevision"] = COVERAGE_REVISION
    bind_qualified_bank(runtime.pipeline, bank)
    # The same full image often reappears as an expanded person crop. Reuse
    # only byte-identical ONNX inputs inside this one request; decoding, IDs,
    # score thresholds and policy evaluation still run unchanged for each crop.
    memo = RequestInferenceMemo()
    runtime.pipeline.nudenet.detector.session = memo.wrap(
        "nudenet", runtime.pipeline.nudenet.detector.session
    )
    runtime.pipeline = CoverageCheckedPipeline(
        runtime.pipeline, maximum_person_crops=int(processing["maximum_person_crops"]), geometry=geometry,
        require_scene_for_empty=True,
    )
    runtime.pipeline = SVGInspectingPipeline(AnimationInspectingPipeline(
        StrongBlurPipeline(runtime.pipeline, processing.get("blur_radius", 32.0)),
        maximum_bytes=int(settings.section("proxy").get("max_body_bytes", 4_194_304)),
        maximum_seconds=float(settings.section("proxy").get("request_timeout_seconds", 18)),
    ))
    runtime.pipeline = RequestMemoPipeline(runtime.pipeline, memo)
    runtime.pipeline = CancellationCheckedPipeline(runtime.pipeline)
    return runtime
