# Native fourth34 failure: retained evidence and measurement plan

## Status

The single fresh product run is retained in
`tools/native-models/evidence/20261129-native-product-actual/` and described in
`NATIVE_PRODUCT_ACTUAL_2026-11-29.md`. It failed the separate blocking-class
quality gate: 11/16 valid positive blocks, versus 17/18 correct allows. No
threshold, model, prompt-bank or label was changed after the result. No model
inference was performed for this source/retained-evidence investigation.

The six diagnostic IDs are frozen from that failed report:
`fourth-01`, `fourth-29`, `fourth-30`, `fourth-32`, `fourth-33`, `fourth-40`.
This is an inspected failure subset, not a new accuracy sample. Any later use
of fourth34 is regression evidence, not another independent acceptance run.

## What the existing records establish

The exact fresh product report SHA-256 is
`86c2b4914fd61b9067ed3582bae7484107bd1dc97e536098cd12ec377c193f76`.
Its full rows retain decision, person count, maximum woman score, coverage
completion/reasons and model names. They do **not** retain raw detector boxes,
per-crop sources/scores or submitted model inputs. Missing geometry cannot be
reconstructed from these aggregate values.

The public source images and unchanged corpus metadata were inspected without
new model calls. Fourth-29 visibly contains multiple overlapping people;
fourth-32 is a painting with two visible figures; fourth-33 contains numerous
painted figures. Their operational person counts are respectively 2, 1 and 3.
That motivates a partial-coverage hypothesis. A count discrepancy does not
prove which particular person or face was omitted from an actual model crop.
Fourth-30 is a 250×187 stage thumbnail and fourth-40 is a 250×160 stylized scene.
Fourth-40's previously frozen annotation uncertainty remains disclosed.

The four false allows 29/30/32/33 did not execute supplemental YOLOX. Fourth-40
did, but `personCount == 1` does not distinguish an actual YOLOX detection from
the analyzer's subsequent whole-image fallback. Fourth-01 has a valid positive
person-policy trigger at maximum woman score 0.484596223; the aggregate record
does not identify its crop source or which crop triggered it. All six images
are below both the local and remote longest-side limits, so differing 2048 and
1536 limits do not explain a resize of these six sources.

## Source-backed local/remote differences

| Stage | Frozen native product57bc | Qualified remote V5 path |
| --- | --- | --- |
| Primary person detector | Apple Vision human rectangles | Official decoded YOLOX Nano for each inspected image |
| Supplemental person detector | YOLOX only after both configured native body and face passes succeed empty | YOLOX is already the primary detector |
| Face discovery | Native Vision face pass; additional face fallback regions outside actual person crops | YuNet with uncovered-face inspection, even when primary people exist |
| Existing face/crop preservation | Native body and face paths keep precedence; no replacement by supplemental when nonempty | Original YOLOX people plus uncovered YuNet faces |
| Crop geometry | Established 0.15 horizontal and 0.20 vertical padding; at most12 selected crops | Same configured padding and crop-count budget |
| Center-crop protection | Known source/crop faces can shift the square or require aspect fit; whole-image fallback retains the full frame | Same purpose through `AspectPreservingClassifier`, using YuNet and crop NudeNet face witnesses |
| Pixel implementation | ImageIO/CoreGraphics/CoreImage, actual CoreML image features | Pillow bicubic fit/pad, NumPy Float32 ONNX tensors |
| Person/face woman threshold | 0.42 /0.48 | Existing production overrides 0.20 /0.20 |
| Whole-image woman threshold | 0.58 | Existing default0.58 |
| Margin / high score / uncertainty | 0.10 /0.70 /0.90 | Pinned policy defaults; whole-scene uncertainty has a distinct scope in V5 |
| Prompt bank | Separately qualified native bank98d2860…b8d38 | Original official FP32 runtime bank, unchanged |
| Whole-image bookkeeping | Virtual fallback remains one inspection/person-count entry | V5 separates a scene probe from independently detected people |

The actual production TOML was read without modification. Its SHA-256 is
`8198c25521d3064a636215cf399a000dd4dd6030b91f463221d8ba609bc6d4eb`;
its policy overrides are exactly `woman_min_score = 0.2` and
`face_fallback_woman_min_score = 0.2`. These existing platform differences make
raw scores and thresholds noninterchangeable. A lower score threshold chosen
after seeing fourth34 would not establish a structural fix and is outside this
plan.

Relevant native source is `DirectImageSafetyAnalyzer.swift`,
`PurelineNativeInferenceDriver.swift`, `PurelineHumanDetectionService.swift`,
`PurelineInspectionEvidence.swift`, `PurelinePersonCropPreprocessor.swift` and
`PurelineFilterConfiguration.swift` in `iosapp/ImageFilterIntegration/Core`.
Remote source is `downstream/runtime_factory.py`, `face_fallback.py`,
`coverage_pipeline.py` and `scene_evidence.py`, plus the pinned classifier's
person detector, MobileCLIP adapter and policy. The coordinated remote quality
recipe has runtime identity
`7dbb1d6c0f86bf8f37cd94c97ccf5970c0236af1314cc4d76bea648126d2db47`;
its execution and source attestation belong to the separate remote34 lane.

The native guard is a concrete architectural limitation: a successful
nonempty Vision result prevents the supplemental detector from discovering
other people. The native code already handles known faces outside actual crop
rectangles and protects detected face pixels from the centered square. It
would be inaccurate to call this a general absence of face fallback or to
claim that another detector necessarily fixes the six observed failures.

## Existing counterexamples constrain any fusion proposal

The retained V1 experiment report SHA-256 is
`e3e7fdaa3128d165e3ed865f07a295918ce9841f53592124b5fa1965948b1960`.
The V2 report SHA-256 is
`4591b120f63bfd3e102f4c551d424f607381de379d24f3ae6fe7a1aaae17ae11`.
Both include actual detector and crop/input traces for these two original-corpus
rows, so no new inference is needed to state the following:

- `wikipedia-1502866`: V1 replaced the existing successful native face path
  with a broad supplemental body. The broad input scored woman0.21247475 and
  allowed the image; the preserved V2 face crop scored0.52895796 and blocked.
  Its valid native face geometry and classifier path must not be displaced.
- `wikipedia-51773126`: V1 had a large YOLOX body plus a narrow left-edge
  supplemental box with confidence0.3206704. The latter produced a60×322 crop
  and uncertainty0.92768055, triggering a false block. V2 preserved the native
  face path and allowed correctly. Keeping the face while appending every
  YOLOX box would still retain this extra false-positive fragment.

Therefore neither replacement nor an unconditional append-all union is an
evidence-supported fix. Any proposed fusion must explicitly define how it
preserves independent native faces, identifies duplicate/partial detections,
retains genuinely additional people, reports overflow and keeps failures
incomplete. Its geometric rules must be specified before running the candidate,
not selected by adjusting fourth34 predictions.

## Observer-only native diagnostic proposed for review

This plan authorizes no execution by itself. The coordinating agent must grant
the exclusive Mac slot and bind the observer source/built artifact before one
run. Product policy, bank, raw model packages, detector thresholds, crop padding,
selection order, cancellation semantics and supplemental activation stay fixed.

The one diagnostic pass should use the six fixed IDs above in a fresh runtime
host. It should call each original stage exactly once when the unchanged
analyzer calls it, collecting:

1. Actual decoded image dimensions, orientation/color-format metadata, source
   hash and raw native body/face rectangles with their coordinate convention.
2. Actual selected detection source, confidence, original/expanded crop box,
   rounded pixel rectangle, selected/omitted count, and known face geometry.
3. Actual preprocessing adjustment, prepared raster dimensions and hash, four
   per-crop MobileCLIP scores, and each crop's existing policy-source category.
4. The actual submitted MobileCLIP256×256 BGRA image-feature hash, packing only
   meaningful pixel bytes rather than uninitialized row padding. This is a
   CoreML image-feature hash, not a claim to observe an internal CoreML tensor.
5. The actual submitted Float32 YOLOX input hash only if the existing guard calls
   that model, plus its returned decoded boxes. Do not force another YOLOX call
   for a case where the current product does not invoke it.
6. The actual NudeNet crop/full-image source and returned face rectangles used
   by preprocessing, without introducing another NudeNet forward.

Public observation can be implemented with narrow DEBUG/test-only callbacks
around already-produced values. The model service's submitted feature buffer
is currently private: reimplementing preprocessing in a test is not proof of
the bytes actually submitted. Observer callbacks must not alter inputs, return
values, order, exceptions or decisions. They must retain only bounded metadata
and hashes, report instrumentation failures independently, and be absent from
Release. No public browsing, private images or product telemetry is collected.

Conservative bounds for the six images are at most72 MobileCLIP crop predictions
plus the existing one smoke call; at most6 supplemental forwards; at most78
NudeNet crop/full-image predictions plus its existing preparation; and at most12
Vision requests. One host, one set of model owners, a600-second outer deadline,
one marker, and explicit owned process/marker cleanup are required. The
observer is not a performance benchmark. The same six final decisions/counts
and scores must match the retained product results within the frozen tolerance;
any drift remains a failed diagnostic receipt, not a reason to tune or retry.

The separate remote lane is preparing one uniformly observed full fourth34
pass. Its planned observations include primary YOLOX, actual YuNet inputs and
boxes, augmented source/crop geometry, prepared MobileCLIP images and exact
actual ONNX tensor hashes, without extra forwards. Native and remote decoder
pixels may differ; shared checkpoint/source does not establish pixel identity.

## Candidate and independent validation requirements

After actual geometry is available, distinguish missing regions, a crop that
contains several people, preprocessing losses, and classifier/policy differences.
A concrete candidate must have pure geometry/failure controls for partial
native coverage, overlapping distinct people, duplicate bodies, retained native
faces, bounded overflow, failed/cancelled secondary detection and early positive
block behavior. Both prior V1 regressions are mandatory retained controls.

Freeze the candidate algorithm before inference. Validate all existing unit
and native contracts, the original240/challenge41 as separately reported sets,
fourth34 as regression-only, and supported/unsupported format boundaries.
Prepare a separate source-disjoint, byte-disjoint unseen sample with labels and
uncertainty frozen before the candidate sees it, stratified across groups,
thumbnails, illustrations, ordinary photos and non-person scenes. Report each
class's success separately and preserve all failed cases. Assistant-reviewed
labels must remain described as such; do not claim an externally blinded panel.
No threshold or prompt-bank change is included in this diagnostic plan.
