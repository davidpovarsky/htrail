# Test-only native YOLOX adapter and qualification contract

No product loader or bundled product asset is changed. These Swift files belong only to the RuntimeTests target. They evaluate whether the existing official server detector can supplement a successful empty Vision result under the unchanged native filtering policy.

## Frozen model and runtime contracts

- YOLOX Nano checkpoint SHA256: `cd28f55fbbc1829f99d9ac9b38a16d259a22889739c8728ea877610201feff7b`.
- Official YOLOX source: `419778480ab6ec0590e5d3831b3afb3b46ab2aa3`.
- CoreML CPU-only, FP32; input `images` `[1,3,416,416]`, BGR bytes represented as Float32 in0…255; output `output` `[1,3549,85]`, already decoded center-x/center-y/width/height/objectness/80 probabilities.
- Root converterv2 uses the same weights, a functional non-mutating equivalent of official decoding, and exact Torch equality before CoreML comparison. Its first converter attempt failed on CoreML's unsupported in-place tensor-copy op; that failure remains preserved.
- Frozen reference NPZ SHA256: `160caa4dee4b3772bc3c95e71ee7dfe3159309b3a9896dc59e24f2dfedf182bd`.
- Compiled-model loader validates every relative file path/size/hash, rejects symlinks/extra files, and validates exact model input/output names, shapes and Float32 types before prediction.

`NativeYOLOXCore` uses the existing server person detector's confidence0.30 and class-aware NMS0.50. This is detector postprocessing, not a new native block threshold. Native Vision exposes no configurable numeric person-confidence threshold in the inspected native configuration. All native Mobile/Nude decision thresholds, crop padding/cap, face fallback and incomplete-evidence policy remain unchanged.

The pinned server `yolox_decoder.py` clips each box to the original image bounds before `detection_utils.non_maximum_suppression`. Same-class IoU **>=0.50** suppresses a box, including equality. Other classes cannot suppress a person. Person-only preselection is therefore equivalent. Stable confidence and area ordering are retained. Coordinates are converted from top-left normalized server geometry to `HumanDetection` bottom-left geometry using `1 - y - height`.

The RGB preprocessor implements the pinned Pillow11.2.1 separable bilinear contract with22-bit coefficient rounding, top-left letterboxing, floor-sized dimensions and114 padding. CGImage extraction is separately sRGB and upright. Do not claim that Apple's JPEG/PNG decoding, color management, alpha handling, or prior pipeline downscaling produce the same pixels as Pillow. Those boundaries require the full native quality replay.

## Empty-Vision-only integration

`NativeYOLOXExperiment.driver(base:model:trace:)` copies the supplied inference driver and replaces **only** `detectPeople`. The original Vision call executes first. A nonempty successful result returns unchanged. A thrown Vision error is rethrown without supplemental inference. Only successful empty results invoke the supplemental model; model/preprocessing/cancellation errors propagate. The existing analyzer still owns face fallback, whole-scene fallback, crop generation, MobileCLIP, NudeNet, evidence and policy.

The existing vendor enum has no YOLOX source case. Test support reuses `.humanRectangle` strictly as the established person-policy category, with an explicit mandatory experimental trace identifying `backend=experimentalYOLOXNano`, row indices, scores, boxes and tensor hash. No receipt may describe those observations as actual Vision detections. Trace overflow is an acceptance failure.

The known native gaps targeted by this mechanism are rows34/39 (successful empty Vision). Row35 already has Vision/face detections and is not an empty-Vision target. A promising detector output alone is not a successful quality result.

## Source layout

RuntimeTests-only files:

- `iosapp/RuntimeTests/NativeYOLOXCore.swift`
- `iosapp/RuntimeTests/NativeYOLOXExperimentSupport.swift`
- `iosapp/RuntimeTests/NativeYOLOXReferenceParity.swift`
- `iosapp/RuntimeTests/NativeYOLOXContractTests.swift`
- `iosapp/RuntimeTests/NativeYOLOXCandidateReplayTests.swift`

Tools:

- `tools/native-models/export_yolox_swift_reference.py`
- `tools/native-models/swift/yolox_parity_main.swift`
- `tools/native-models/swift/core_controls_main.swift`

No app project source or product model resources are edited by this preparation. The integration owner stages the test source/resources and runs the actual iOS tests.

## Validation already observed

The isolated Mac compile/zero-inference controls completed23:03:59–23:04:06UTC. Both the core-control executable and prepared-parity executable compiled. Eight controls passed: NMS equality, other-class isolation, bottom-left geometry, BGR layout, top-left padding, actual CGImage row orientation, input tensor shape and nonfinite rejection. The later source adds only locked prediction-call accounting to that compiled core; the integration owner must compile the final hash before full replay.

Root then exported the frozen already-computed inputs/outputs (zero inference), and ran the compiled Swift parity executable23:07:08.055–23:07:09.697UTC. Root reported10/10 exact prepared input predictions bit-identical to the Python CoreML outputs (maximum coordinate/probability difference0), and10/10 synthetic Pillow RGB resize tensor hashes identical. This separates inference/decoder parity from Apple image decoding and native filtering quality.

- Reference folder: `/Users/m1/builds/pureline-yolox-coreml-20261128/swift-reference-v2`.
- Manifest SHA256: `2f470d5898853e47ba7c45b958c05c2e45084368179e542ff64cf2eb23ae94a5`.
- Compiled model: `/Users/m1/builds/pureline-yolox-coreml-20261128/compiled-v2/PurelineYOLOXNanoDecoded416.mlmodelc`.
- Prepared parity report: `/Users/m1/builds/pureline-yolox-coreml-20261128/swift-parity-v2.json`, SHA256 `ceb7bc099a3cda7a5f63940582d7747c7018068db206f855cff56fee02871671`.
- Isolated executable: `/Users/m1/builds/pureline-network-protocols-20261128/yolox-adapter/prepared-parity`.
- Compiler/control receipt: same isolated directory, `compiler-controls-receipt.json`.

Actual server ONNX outputs have not yet been compared to this fixture batch. The source decoder comparison and Torch/CoreML/Swift equivalence are established separately; do not combine them into an unexecuted server parity claim. The full native41/240 quality gate is also pending.

## Explicit full281 replay resource contract

The test target retains existing `NativePromptExperiment20261128`, `NativeCoverage20261128` and `NativeOriginal24020261128` folders unchanged. It adds a **test-only** `NativeYOLOXExperiment20261128` folder containing:

- `PurelineYOLOXNanoDecoded416.mlmodelc`: exactly the compiled files covered by the accepted parity manifest.
- `manifest.json`: the exporter manifest with compiled-file identities and the accepted reference archive identity. Raw `.f32`/RGB reference fixtures are unnecessary in the full-replay bundle.
- `parity-pass.json`: accepted prepared Swift report above.
- `request.json`: explicit reviewed opt-in marker, as below.

```json
{
  "schema": 1,
  "enabled": true,
  "phase": "candidate-yolox-replay",
  "sourceCommit": "EXACT_COMMITTED_SOURCE_SHA40",
  "sourceState": "committed",
  "parityReportSHA256": "EXISTING_ACCEPTED_ORIGINAL_PROMPT_BASELINE_REPORT_SHA256",
  "yoloxParityReportSHA256": "ceb7bc099a3cda7a5f63940582d7747c7018068db206f855cff56fee02871671",
  "yoloxManifestSHA256": "2f470d5898853e47ba7c45b958c05c2e45084368179e542ff64cf2eb23ae94a5"
}
```

The prompt parity hash refers to the existing `NativePromptExperiment20261128/parity-pass.json`. Its original bank,12fixture/14sample proof, environment/resource identities and configuration checks remain enforced exactly as in the prior candidate replay. The full replay uses the already prepared experimental balanced-domain prompt bank plus the isolated YOLOX supplement; the original policy configuration SHA remains `846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.

The request requires a truthful40-hex source identity. The root owner may run a verified test-only local-source fallback during the Oracle outage by setting `sourceState=verified-local-experiment`, using the actual base commit, and supplying `sourceAttestationSHA256` plus the matching bounded `source-attestation.json` containing the exact staged file hashes. The report preserves that state and hash, so the experiment is not presented as committed or released. The final release still needs the committed, integrated source identity. No commit is invented and no test-only success enables product activation.

Run the focused contract tests first, then `NativeYOLOXCandidateReplayTests.testSupplementalYOLOXWithExperimentalBankOnAllFrozen41AndOriginal240` in a fresh isolated process. It verifies every original input hash before model preparation, preserves41 and240 membership/order, checks original240's11,272,063 total bytes and frozen ID hash, and reports both sets independently. The native input decoder/crops/Mobile/Nude/evidence policy actually run.

Each set independently requires at least90% valid ALLOW and90% valid positive BLOCK. Incomplete denials do not count as recognition successes. Errors, incomplete-evidence results, trace overflow, unexpected vendor Mobile loading and call-budget/accounting failures remain explicit. No rows are dropped; no policy/label/threshold is adjusted. The two sets overlap and are not pooled into a single accuracy claim.

The report emits `PURELINE_NATIVE_YOLOX_CANDIDATE_ROW` and `PURELINE_NATIVE_YOLOX_CANDIDATE_SUMMARY`, plus a retained JSON XCTest attachment. Supplemental provenance is recorded for every row. Prediction latency includes test resizing/hashing and must not be presented as end-user page latency. These gates do not establish universal internet coverage or physical iPad performance.

## Primary implementation sources

- Existing installed server: `CrossPlatformImageFilter/src/local_image_filter/inference/yolox_decoder.py`, `person_detector.py`, and `detection_utils.py` (last source SHA256 `f5f5c8c0c9270e28c9e0ee08f39c4016ea0ac07a44a0bda0dfdc89edb2639aad`).
- [Pillow11.2.1 Resample.c](https://github.com/python-pillow/Pillow/blob/11.2.1/src/libImaging/Resample.c), Git blob `f5e386dc2ba97363a93dcfb951d535446b969dee`: pinned RGB resampling arithmetic. The Swift implementation is independent code using those mathematical semantics.
- Root's converter and preserved v1/v2 conversion receipts: official YOLOX source/checkpoint and functional decoding qualification.
