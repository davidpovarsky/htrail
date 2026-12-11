# Native coverage candidate — 29 November 2026

Current status: the one frozen 315-row regression completed. Every per-class 90% floor passed, but the protected prior-correct-row gate **FAILED** on `original240:wikipedia-51773126`. No formats or new unseen-sample run followed. The original labels, strict gate and all failures remain unchanged. The source-only freeze and compiler controls below are historical steps, not a replacement for this outcome.

## Evidence motivating the change

The preserved six-ID observation (`b6745a09ec76e149be67f9d5a6a0a2156aca25d9`, `NATIVE_SIX_DIAGNOSTIC_2026-11-29.md`) reproduced all six earlier decisions with unchanged scores and model calls. Its full JSON SHA256 is `89640a88c49895a5ab4e23c72caad35e34efb6faba1be5ef5b32f87b779d3f2d`. In fourth29, a padded face crop incidentally contained another known face, so only two linked inspections were performed for three known faces. Fourth30 and fourth32 had narrow/tall body crops with no known face witness; the later square preprocessing removed their upper/lower source extent. Partial native detection in fourth29/32/33 skipped the existing supplemental detector entirely. These are measured geometry/call-path facts, not proof of a future classification result.

Fourth01 remains a face-policy borderline false block and fourth40 remains a zero-person-detector case with whole-image fallback. This candidate makes no claim to fix them. The remote fourth05 contact sheet establishes a distinct background person inside an expanded foreground region: a contained small region, or absence of a detected face, is not sufficient reason to discard it.

## Fixed implementation

1. Discover native body and face geometry once. Keep existing native bodies and source-specific face fallbacks. A native body can represent a known face only when its **original** visible body box and actual crop contain that whole face, and its actual crop intersects no second known face. Otherwise plan a separately linked fallback for that face before selection. One padded face fallback never owns a different face merely by containing it.
2. After successful native body and face passes, invoke the existing supplemental YOLOX detector once even if those passes are nonempty. Preserve native bodies/faces. Remove only cross-detector body proposals at the already fixed original-box IoU boundary 0.50 when they add no newly contained known face. Do not compare detector confidence scales, rerun YOLOX NMS, or remove small/nested regions by area. A failed/malformed supplemental result remains incomplete evidence.
3. For a nonsquare `.humanRectangle` crop with no fully-contained known Vision or already-computed NudeNet face, retain the entire original crop in the existing fixed 256 RGB black centered aspect-fit destination. Known-face shift/pad/center, square, faceFallback and whole-image rules retain their existing behavior. NudeNet receives the original crop exactly once before Mobile preprocessing.

Original native-body area order precedes the independently required native face regions, then supplemental body proposals. Every omitted region remains counted against the existing 12 crop limit; an uninspected omission cannot become ALLOW. All source-specific policy thresholds, model files, bank bytes, decoder and configuration are unchanged. A newly linked face input does not guarantee semantic isolation: its existing expanded crop can still include another person. Actual validation must retain the resulting decision, coverage and call counts and must not call geometrical ownership a recognition guarantee.

## Changed production files

- `DirectImageSafetyAnalyzer.swift`: bounded native/supplemental region planning and independent face accounting.
- `PurelinePersonRegionPlanner.swift`: additive geometry/ownership helper using original boxes and the existing YOLOX IoU constant.
- `PurelinePersonCropPreprocessor.swift`: faceless-body aspect-fit using the already existing fixed 256 rendering path.
- `PurelineInspectionEvidence.swift`: aggregate body-preservation count and truthful independent-face omission reason.
- `PurelineNativeInferenceDriver.swift`: documentation of the supplemental contract only.
- `iosapp/project.yml`: explicit helper source and optional test-only candidate reference folder.

No Vendor source/model, policy configuration, product asset manifest, bank, threshold, model loading or signing changes. The PacketTunnel response bridge is owned by the integration lane; this patch does not edit it.

## No-model controls and execution gates

Seven new planner cases cover original versus padded ownership, multiple/partially intersecting faces, the inclusive existing IoU boundary, a new face protected across overlapping detectors, small nested background proposals, and native face identity. Six new injected-driver cases cover the retained fourth29 geometry, crop-budget denial for two faces in one mixed body, partial detection union, native face priority, unmodified NudeNet input under Mobile body fitting, and malformed supplemental failure. Existing face-preprocessing and coverage controls are updated only where the new explicit contract intentionally changes the result. They use synthetic geometry and injected classifier values, not real model forwards.

The new opt-in `PurelineNativeCoverageCandidateReplayTests` uses `DirectImageSafetyAnalyzer()` with its actual live services. It verifies all 315 source hashes and prior result identities before preparing models. One known regression run reports original240, challenge41 and known fourth34 separately, with at least 90% valid allow and policy-positive block in each, zero runtime/incomplete failures, and no previously correct row becoming wrong. It never counts an incomplete denial as recognition. Original 240/challenge41 overlap; no aggregate315 accuracy claim is permitted. Existing labels and all failures are retained.

Only after that gate passes may the unchanged 14 format cases run in a fresh host using the exact same compiled asset manifest. Eight static-image classifications and six explicit unsupported-container rejections remain distinct. A new unseen, frozen sample is a later integration gate and is not armed by this harness. No retries, candidate search, label changes or threshold tuning are authorized by the plan.

The execution manifest must bind the committed Swift source, full source/Vendor attestation, compiled asset manifest, exact runner and request marker before any actual image inference. Source-only checks and compilation do not establish accuracy, iPad latency or Network Extension behavior.

## Actual compiler and synthetic control receipt

Runtime source `972c73b3b4013394a46e474b702c4959d863ca78` built successfully on the existing Scaleway Mac at 02:06:36–02:08:40UTC (123.533s). The three selected synthetic suites then passed 70/70 controls,0failures,0skips at 02:08:40–02:08:50UTC. There were no real image-model calls and no inference request marker; all classifier operations in these suites are injected values. The actual bundle asset verifier passed. These are compiler/geometry controls, not an accuracy result.

- Full155-runtime/180-Vendor source attestation: `8b597bb21bfbe04fdc1c8b3891cc70328c148d2e3c1ef5fb78e3d026310a94fa`.
- Actual compiled asset manifest: `86bed08f301030f3b0a6973c7e9ea2273d774fa7641576c64ef8c496bd17273b`.
- Complete build/control receipt: `0a23d6d93efc57b221f3d98479d0a41738796a5e14963421405557d7b84da48f`.
- Native70-test summary: `370a5b5fe6248b383a5caba7ddcf118f330edabc9ecbfcfb9cc91745e0a1dad6`.
- The prior d581 observer binary remains in its existing derived-data products directory; its full retained inventory SHA is `77ff5c235443af4d85eb9371c244bf17a156fa7a8b225d9354ffd1cb2565047a`.

The evidence folder `actual-972c73b-build` contains complete source/build manifests, the control log and summary, narrow cache-cleanup receipt and retained-binary inventory. Full Xcode result bundles remain under `/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-coverage-stage-972c73b-20261129`. Only our inactive previous compiler intermediates/module cache were reclaimed, 422,854,656 allocated bytes, after ownership and open-file checks. No products, results, SourcePackages, models or signing material were removed.

The frozen runner has 11 passing no-model negative controls, including actual owned-child cleanup after a post-Popen receipt exception, atomic marker collision/failure, retained failed rows, individual class floors, protected prior-correct rows and compiled-identity mismatch. The execution manifest binds its exact source to this successful binary. Actual315 image inference remains unarmed until the coordinator reviews and grants that single run.

## Actual known 315 result — retained FAIL

The authorized single run used source `972c73b3b4013394a46e474b702c4959d863ca78`, the exact compiled assets above, runner `87e5080804c1b69247e1f709335c85c2b2ef359064fd519a3e0760d77c24aa48`, and frozen execution manifest `1830296600a1b292988a9b37bd1626972de1397651332b8f9791fe195740f1b9`. It ran at 02:15:21–02:22:15UTC and retained all 315 rows. There were no runtime errors or incomplete-denial results; policy-positive short-circuit blocks still report their remaining unrun stages honestly.

| Known set | Correct allows | Valid policy-positive blocks | Total correct | Frozen gate |
|---|---:|---:|---:|---|
| Original 240 |117/118 (99.15%)|122/122 (100%)|239/240|One previously correct allow became block|
| Challenge 41 |20/22 (90.91%)|19/19 (100%)|39/41|Class floors passed|
| Known fourth34 |17/18 (94.44%)|15/16 (93.75%)|32/34|Class floors passed|

These sets are reported separately: original 240 and challenge 41 overlap, and fourth34 is now a known regression set. There is no aggregate independent315-image accuracy claim. The strict zero-new-regression result remains FAIL despite the aggregate improvements. Current fourth01/fourth40 and the other unchanged errors remain in the full rows. Thresholds, labels and model/bank bytes were not changed.

The five ALLOW→BLOCK improvements were challenge35 and fourth29/30/32/33. Fourth29 was blocked by existing NudeNet `MALE_GENITALIA_EXPOSED` evidence; that decision is **not proof of corrected woman recognition**. Its previous and new results and this caveat remain explicit. The run used 435 Mobile calls plus one smoke test, 315 supplemental calls with one model load, zero product-model failures and zero Vendor Mobile loads. Both owned test markers were removed and no owned RuntimeHost process remained. No automatic retry or next phase ran.

- Complete result, 643861 bytes: `bf8a551390e85aaa4f4369453aa2e443f5f319a948c58c1f1afd49f243d4d860`.
- Complete runner receipt: `3b2cceb1e6b6949b9a45170b323971da3f46ac5668643f35214b6f7456bbb99b`.
- Full retained raw rows, log, Xcode summary, marker and derived summary are under `tools/native-models/evidence/20261129-native-coverage-candidate/actual-known 315-frozen-once`; `Runtime.xcresult` remains in the corresponding Mac artifact phase.

### The one new regression and its annotation limit

The exact public source JPEG for `wikipedia-51773126` is 500×519, 47707 bytes, SHA256 `4cd2d110325097261a723339ee2b79d8792199e94a184cc9081a4d4b1157e31f`, originally sourced as `Jovan_Adepo_FENCES_Interview.jpg`. It contains a foreground portrait and a separate, partially visible grayscale portrait/poster at the left edge. The old narrow inspection crop `[0,197,60,322]` overlaps that background depiction. Visual review therefore disproves the earlier unsupported description of this region as merely a duplicate/spurious foreground fragment. Small size, overlap and absence of a detected face cannot justify suppressing it.

The frozen allow label came from the foreground article's `American_male_film_actors` category. That provenance does not separately annotate every depicted background subject. This annotation limit is recorded without relabeling the image, inferring the background person's identity/gender, or changing the failed gate.

The retained V2 trace had no native body, one native face, one faceFallback crop `[0,0,477,519]`, and a man score approximately 0.991867. The earlier V1 trace recorded two supplemental bodies, including the left-edge crop with an uncertain score 0.92768055. The current 315 row has three inspected regions, one body-aspect-fit adjustment, and a person-policy block. Its highest woman score 0.004106669 is below every unchanged woman threshold. Given the unchanged policy's available branches, at least one current crop therefore met the existing uncertain threshold 0.90. The exact current uncertain value/triggering crop was not captured; the old V1 score must not be represented as a current observation. The source's aggregate `confidence` for Mobile blocks reports the woman's score and is not the uncertain score.

`wikipedia-51773126-review.json` preserves the full old V1/V2 traces, current row, source provenance, visible-image observation and these limits; SHA256 `a193183ef1a9f4a9cc267cf01b23d3981f008918837e449c8750b6029a3a1cf3`. No new model call or suppression rule was introduced during this read-only review.

### Measured cost, with comparison limits

| Measurement | Previous281 plus previous34 | New single315 run |
|---|---:|---:|
| Recorded phase wall time |81.710s+34.487s=116.197s|414.861s|
| Sum of recorded row times |73.438s+27.320s=100.758s|368.384s|
| Mobile calls |293+46=339|435|
| Supplemental calls |17+16=33|315|

The new run's row median was 1.033s and P95 was 2.532s. This Debug simulator replay was materially slower; there is **no local performance-improvement claim**. It is not a controlled iPad/browser comparison: the older results used two fresh hosts and two model warmups, while the new run used one host and a different set order. The increased always-on supplemental work is directly counted, but its isolated causal latency effect was not measured. Release-mode/device timing remains a separate gate after quality review. All prior receipts and the derived `timing-comparison.json` are retained, SHA256 `185295c669027aa70fd3698efc359241af4885bc032f72b8e565327d07a01a02`.
