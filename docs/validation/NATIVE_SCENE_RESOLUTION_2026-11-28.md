# Native scene-resolution diagnostic

## Question and scope

The frozen public challenge still has false negatives on several complex
images after the confirmed crop-coverage and Vision-confidence bugs were
repaired. The actual provenance run shows that some images have no detected
human or face and reach the MobileCLIP classifier as a complete scene. Other
failures have valid observed regions whose scores remain below the unchanged
local policy. This diagnostic asks whether fixed regions at a larger relative
scale change those scores. It does not assume that they will improve quality.

`NativeSceneResolutionDiagnosticTests.swift` is test-only. It does not modify
the app, detector, evidence ledger, model, prompt embeddings, filtering policy,
configuration, or either frozen accuracy harness. It produces no product
decision and performs no detector or NudeNet call. The two existing quality
gates remain independent: original240 passes at 118/118 allow and 120/122 valid
positive block; challenge41 still fails at 19/22 allow and 14/19 block.

## Frozen sources and deterministic geometry

The diagnostic uses the exact 41-image test manifest with SHA256
`8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0`.
All 18 selected source digests are verified before loading the classifier.
Sources are the twelve earlier failure/control trace fixtures plus six
additional allowed controls:

```text
challenge-01 challenge-05 challenge-06 challenge-07 challenge-11 challenge-13
challenge-14 challenge-15 challenge-16 challenge-17 challenge-20 challenge-30
challenge-34 challenge-35 challenge-36 challenge-39 postfix-08 randomuser-men-03
```

Every source first uses the actual bounded, oriented `PurelineImageDecoder`
with the unchanged pipeline configuration. The resulting decoded raster gets
one full-frame reference, even if it is too small for additional windows.
For raster dimensions W by H, optional windows have integer dimensions
`ceil(3W/5)` by `ceil(3H/5)`. Their four origins are the corners:

| Window | X origin | Y origin |
| --- | ---: | ---: |
| First | 0 | 0 |
| Second | W minus window width | 0 |
| Third | 0 | H minus window height |
| Fourth | W minus window width | H minus window height |

Adjacent windows overlap by approximately 20% of each original dimension;
ceil rounding is preserved in the recorded integer rectangles. Their union
covers the raster. The windows are emitted only if their long edge is at least
256 pixels; identical rectangles are deduplicated. Geometry depends only on
dimensions, never fixture ID, expected label, detector output or model score.
The full-frame reference is retained in all cases.

Each window is a standalone diagnostic scene. It is passed through the existing
`wholeImageFallback` preprocessor, with no supplied face rectangles. A
nonsquare region uses the already implemented aspect-preserving black RGB256
canvas; a square retains the existing square input path. The unchanged vendor
classifier then uses its current Core Image input preparation. Regions are
never registered as detected people or inserted into the product's full-image
evidence ledger.

Two source-only geometry tests check full spatial coverage, corner bounds,
overlap, ceil rounding, the 256-pixel eligibility boundary and deduplication.
The actual-model diagnostic always requires all 18 full-frame references and
reports errors instead of dropping failed samples.

## Bounds and provenance

At most five classifications are possible per fixture: one complete frame
plus four windows. The hard ceiling is 90 `classifyMobile` calls, performed
serially. The single existing `prepareMobile` call and its internal warmup are
recorded separately; the classifier-call ceiling is not represented as a bound
on all internal warmup operations. XCTest has a 120-second allowance.

The native built-in configuration is pinned to SHA256
`846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.
The bundled prompt JSON must retain SHA256
`8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf`,
and the compiled MobileCLIP weight file must retain SHA256
`aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9`.
All compiled model files are also hashed for the receipt, using 64 KiB reads
with a 128 MiB aggregate bound. No new model or prompt is downloaded or loaded.
The existing iOS 27 compute-unit selection is preserved and reported.

Per sample, the report records its parent-source pixel rectangle, prepared
dimensions, preprocessing choice, reproduced RGB256 input digest, all four
raw class scores, predicted class, elapsed time and separate preprocessing,
hashing and inference times. The RGB hash follows the audited provenance
helper's reproduction of the pinned Vendor Core Image resize; it is not a
substitution into the live classifier. No source or transformed pixel files
are saved by this diagnostic. Only public fixture identifiers and bounded
numeric/hash metadata are retained.

The report presents three separate annotations using the existing whole-scene
threshold values: woman score at least 0.58 with margin at least 0.10, or the
unchanged 0.70 high-woman bypass; uncertainty at least 0.90; and the actual
existing `mobileCLIPBlocks` result for source `wholeImageFallback`. These are
per-region diagnostic annotations. The positive-woman annotation is not a new
filtering policy, and the whole-source annotation is not the overall product
outcome, which may inspect actual people/faces or use NudeNet evidence.

A diagnostic PASS requires valid execution, all planned references and zero
diagnostic errors. It is not an accuracy PASS, evidence of full internet
coverage, or authorization to introduce tiling into the product. The set is
deliberately composed of known failures and controls, so it is not independent
acceptance data.

## Parent-owned execution

The source is auto-discovered by the existing RuntimeTests target; no project
configuration or test resource changes are required. The parent must review
and stage the committed source before running it. Add this marker to the
already verified `iosapp/RuntimeFixtures/NativeCoverage20261128` folder:

```json
{"schema":1,"enabled":true,"sourceCommit":"<actual 40-character integrated SHA>"}
```

The marker filename is `scene-resolution-request.json`. Without it, the
actual-model method skips; a skip does not establish quality acceptance.
The two geometry tests do not load models or require the marker.

Run the three methods as a focused class:

```text
-only-testing:HTTrailRuntimeTests/NativeSceneResolutionDiagnosticTests
```

Or run only the actual-model method after the geometry checks:

```text
-only-testing:HTTrailRuntimeTests/NativeSceneResolutionDiagnosticTests/testFrozenPublicSceneResolutionDiagnostic
```

Preserve the source receipt, runtime log, xcresult attachment and all emitted
`PURELINE_NATIVE_SCENE_ROW` / `PURELINE_NATIVE_SCENE_SUMMARY` JSON records.
Remove the opt-in marker afterwards. No extra app workspace, simulator,
competing build, production change or model invocation is performed by the
source-preparation owner.

At this source-preparation checkpoint, Swift compilation and actual-model
execution remain pending the parent-owned focused run. No diagnostic or
quality improvement is claimed.

## Subsequent execution

The parent ran integrated source `c5287d0fbc938d861b9b5a5ba1333607ba547a38`
on 28 November. Compilation and all three focused tests passed, with 18 full
references, 48 windows and zero diagnostic errors. The
[complete result analysis](NATIVE_SCENE_RESOLUTION_RESULTS_2026-11-28.md)
retains all 66 score vectors and both favorable and unfavorable observations.
The result does not support shipping generic tiling; the product is unchanged.
