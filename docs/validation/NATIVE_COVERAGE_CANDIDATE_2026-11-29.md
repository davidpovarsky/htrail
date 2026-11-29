# Native coverage candidate — 29 November 2026

Status at source freeze: implementation and no-model controls prepared; no new image inference, accuracy result, physical-device claim or deployment. The prior fourth34 acceptance remains failed. This is one structural candidate; known34 is now regression material.

## Evidence motivating the change

The preserved six-ID observation (`b6745a09ec76e149be67f9d5a6a0a2156aca25d9`, `NATIVE_SIX_DIAGNOSTIC_2026-11-29.md`) reproduced all six earlier decisions with unchanged scores and model calls. Its full JSON SHA256 is `89640a88c49895a5ab4e23c72caad35e34efb6faba1be5ef5b32f87b779d3f2d`. In fourth29, a padded face crop incidentally contained another known face, so only two linked inspections were performed for three known faces. Fourth30 and fourth32 had narrow/tall body crops with no known face witness; the later square preprocessing removed their upper/lower source extent. Partial native detection in fourth29/32/33 skipped the existing supplemental detector entirely. These are measured geometry/call-path facts, not proof of a future classification result.

Fourth01 remains a face-policy borderline false block and fourth40 remains a zero-person-detector case with whole-image fallback. This candidate makes no claim to fix them. The remote fourth05 contact sheet establishes a distinct background person inside an expanded foreground region: a contained small region, or absence of a detected face, is not sufficient reason to discard it.

## Fixed implementation

1. Discover native body and face geometry once. Keep existing native bodies and source-specific face fallbacks. A native body can represent a known face only when its **original** visible body box and actual crop contain that whole face, and its actual crop intersects no second known face. Otherwise plan a separately linked fallback for that face before selection. One padded face fallback never owns a different face merely by containing it.
2. After successful native body and face passes, invoke the existing supplemental YOLOX detector once even if those passes are nonempty. Preserve native bodies/faces. Remove only cross-detector body proposals at the already fixed original-box IoU boundary0.50 when they add no newly contained known face. Do not compare detector confidence scales, rerun YOLOX NMS, or remove small/nested regions by area. A failed/malformed supplemental result remains incomplete evidence.
3. For a nonsquare `.humanRectangle` crop with no fully-contained known Vision or already-computed NudeNet face, retain the entire original crop in the existing fixed256 RGB black centered aspect-fit destination. Known-face shift/pad/center, square, faceFallback and whole-image rules retain their existing behavior. NudeNet receives the original crop exactly once before Mobile preprocessing.

Original native-body area order precedes the independently required native face regions, then supplemental body proposals. Every omitted region remains counted against the existing12 crop limit; an uninspected omission cannot become ALLOW. All source-specific policy thresholds, model files, bank bytes, decoder and configuration are unchanged. A newly linked face input does not guarantee semantic isolation: its existing expanded crop can still include another person. Actual validation must retain the resulting decision, coverage and call counts and must not call geometrical ownership a recognition guarantee.

## Changed production files

- `DirectImageSafetyAnalyzer.swift`: bounded native/supplemental region planning and independent face accounting.
- `PurelinePersonRegionPlanner.swift`: additive geometry/ownership helper using original boxes and the existing YOLOX IoU constant.
- `PurelinePersonCropPreprocessor.swift`: faceless-body aspect-fit using the already existing fixed256 rendering path.
- `PurelineInspectionEvidence.swift`: aggregate body-preservation count and truthful independent-face omission reason.
- `PurelineNativeInferenceDriver.swift`: documentation of the supplemental contract only.
- `iosapp/project.yml`: explicit helper source and optional test-only candidate reference folder.

No Vendor source/model, policy configuration, product asset manifest, bank, threshold, model loading or signing changes. The PacketTunnel response bridge is owned by the integration lane; this patch does not edit it.

## No-model controls and execution gates

Seven new planner cases cover original versus padded ownership, multiple/partially intersecting faces, the inclusive existing IoU boundary, a new face protected across overlapping detectors, small nested background proposals, and native face identity. Six new injected-driver cases cover the retained fourth29 geometry, crop-budget denial for two faces in one mixed body, partial detection union, native face priority, unmodified NudeNet input under Mobile body fitting, and malformed supplemental failure. Existing face-preprocessing and coverage controls are updated only where the new explicit contract intentionally changes the result. They use synthetic geometry and injected classifier values, not real model forwards.

The new opt-in `PurelineNativeCoverageCandidateReplayTests` uses `DirectImageSafetyAnalyzer()` with its actual live services. It verifies all315 source hashes and prior result identities before preparing models. One known regression run reports original240, challenge41 and knownfourth34 separately, with at least90% valid allow and policy-positive block in each, zero runtime/incomplete failures, and no previously correct row becoming wrong. It never counts an incomplete denial as recognition. Original240/challenge41 overlap; no aggregate315 accuracy claim is permitted. Existing labels and all failures are retained.

Only after that gate passes may the unchanged14 format cases run in a fresh host using the exact same compiled asset manifest. Eight static-image classifications and six explicit unsupported-container rejections remain distinct. A new unseen, frozen sample is a later integration gate and is not armed by this harness. No retries, candidate search, label changes or threshold tuning are authorized by the plan.

The execution manifest must bind the committed Swift source, full source/Vendor attestation, compiled asset manifest, exact runner and request marker before any actual image inference. Source-only checks and compilation do not establish accuracy, iPad latency or Network Extension behavior.

## Actual compiler and synthetic control receipt

Runtime source `972c73b3b4013394a46e474b702c4959d863ca78` built successfully on the existing Scaleway Mac at02:06:36–02:08:40UTC (123.533s). The three selected synthetic suites then passed70/70 controls,0failures,0skips at02:08:40–02:08:50UTC. There were no real image-model calls and no inference request marker; all classifier operations in these suites are injected values. The actual bundle asset verifier passed. These are compiler/geometry controls, not an accuracy result.

- Full155-runtime/180-Vendor source attestation: `8b597bb21bfbe04fdc1c8b3891cc70328c148d2e3c1ef5fb78e3d026310a94fa`.
- Actual compiled asset manifest: `86bed08f301030f3b0a6973c7e9ea2273d774fa7641576c64ef8c496bd17273b`.
- Complete build/control receipt: `0a23d6d93efc57b221f3d98479d0a41738796a5e14963421405557d7b84da48f`.
- Native70-test summary: `370a5b5fe6248b383a5caba7ddcf118f330edabc9ecbfcfb9cc91745e0a1dad6`.
- The prior d581 observer binary remains in its existing derived-data products directory; its full retained inventory SHA is `77ff5c235443af4d85eb9371c244bf17a156fa7a8b225d9354ffd1cb2565047a`.

The evidence folder `actual-972c73b-build` contains complete source/build manifests, the control log and summary, narrow cache-cleanup receipt and retained-binary inventory. Full Xcode result bundles remain under `/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-coverage-stage-972c73b-20261129`. Only our inactive previous compiler intermediates/module cache were reclaimed,422,854,656 allocated bytes, after ownership and open-file checks. No products, results, SourcePackages, models or signing material were removed.

The frozen runner has11 passing no-model negative controls, including actual owned-child cleanup after a post-Popen receipt exception, atomic marker collision/failure, retained failed rows, individual class floors, protected prior-correct rows and compiled-identity mismatch. The execution manifest binds its exact source to this successful binary. Actual315 image inference remains unarmed until the coordinator reviews and grants that single run.
