# Native local evidence completeness and face-preserving preprocessing

## Baseline checkpoint

The first checkpoint adds only `NativeCorpusReplayTests.swift`, the optional
public-fixture resource declaration, and the frozen manifest. It changes no
production native inference source. Run this checkpoint against the unchanged
Direct analyzer before staging the later native correction.

The corpus is frozen at 41 inputs: all 38 rows from the existing independent
challenge, `postfix-08` and `postfix-36` as previously identified server regression
controls, and the unchanged `randomuser-men-03` original holdout control. Labels,
bytes, source URLs and attribution are copied unchanged. There are 22 allow and
19 block labels. This is a targeted challenge/regression set, not a random sample
of the internet or a blinded external annotation exercise. Server outcomes were
known for the three regression controls; native candidate outcomes were not used
to select or relabel any input.

- Frozen manifest: `native-coverage-20261128/frozen-corpus.json`
- Manifest SHA-256: `8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0`
- Prepared Oracle directory: `/mnt/development/projects/pureline-native-corpus-20261128`
- Total source image bytes: 8,670,041. Source images are not duplicated into Git.
- Baseline Direct analyzer SHA-256:
  `fec595744ae640af1997c70b0809811a0c3f59cc3fa0c82a6eb2e40126cd9cd2`.

## Mac owner replay

The parent agent owns all Mac staging, build and test operations. Copy the exact
prepared directory to `iosapp/RuntimeFixtures/NativeCoverage20261128` in the owned
Mac source tree **before** regenerating `project.yml` with XcodeGen. The optional
folder resource is included in `HTTrailRuntimeTests`; normal builds without this
public corpus remain valid. Alternatively the test runner may explicitly supply
`PURELINE_NATIVE_CORPUS_ROOT` pointing to an accessible prepared directory.

Run scheme `HTTrailRuntimeTests` with:

```text
-only-testing:HTTrailRuntimeTests/NativeCorpusReplayTests/testFrozenPublicCorpusWithUnchangedLocalPolicy
```

Preserve separate baseline and corrected xcresult bundles and source manifests.
The same harness and input hashes must be used for both runs. The test verifies
every file before model loading, applies the unchanged built-in policy, and
records model preparation time plus every input's decision, duration, model list,
and source hash. It emits `PURELINE_NATIVE_CORPUS_ROW` and
`PURELINE_NATIVE_CORPUS_SUMMARY` and retains a complete JSON attachment.

The old decision type has no coverage counters. The identical harness reads only
an explicit allow-list of aggregate counters when the corrected decision exposes
them; no source bytes, crop data, model embeddings, URLs, or arbitrary reflected
objects are printed. Policy-positive blocks and incomplete-evidence denials are
reported separately. Errors are not counted as successful classifications.

The replay asserts at least 90 percent independently for the allow and block
classes. A failing baseline remains valid negative evidence; neither labels nor
thresholds should change to satisfy that assertion. An absent optional corpus
produces an explicit skip, which is **not** native quality acceptance.

## Current acceptance status

The baseline and first candidate have run on the Mac and failed the independent
class quality gates, as recorded below. The preserved ten-fixture CPU_ONLY
qualification is numerical conversion parity, not native filtering accuracy.
The server's 240-image result is not a substitute for this native replay. Physical
PacketTunnel memory, device networking and local Safari filtering remain separate
acceptance gates owned by the parent integration task.

## Downstream production correction

The correction is a separate commit after the baseline-only checkpoint. Vendor
source, model resources, prompts, policy thresholds, numerical conversion
qualification and the iOS 27 CPU_ONLY policy are unchanged.

`PurelineInspectionEvidence` records the known person count and only the selected
crop identities (maximum 24 under the existing configuration validator). An
ALLOW requires successful detection, a valid crop and matching finite MobileCLIP
evidence for every required person, plus every configured full-image and
person-crop NudeNet stage. The original largest-crop budget remains unchanged.
Known people beyond it, failed crops, mismatched IDs, invalid probabilities,
failed model preparation, failed inference or cancellation cannot produce ALLOW.

A valid result that satisfies the existing policy is sufficient to deny the
entire image even when another part of the inspection is incomplete. Its
`coverage.blockEvidenceSufficient` is true while `coverage.complete` and
`coverage.allowEvidenceComplete` remain false. Incomplete evidence without a
valid positive returns `allowed=false`, risk `incomplete-evidence`; it does not
throw into the legacy configurable fail-open error path. Explicit filtering OFF
still skips decoding and all model work.

`PurelineNativeInferenceDriver` is an internal deterministic test seam. Normal
product construction always uses the existing vendor model singletons and native
Vision wrapper. The actor retains the existing model lifecycle gate. Model
failures are captured as bounded reason enums so other available evidence can
still provide a valid denial; failed or missing evidence can never authorize the
original image.

### Conditional geometry adaptation

`PurelinePersonCropPreprocessor` retains the exact original CGImage object for
square crops, crops with no detected face, and crops whose detected face is
already fully inside the center square. A face elsewhere in the source image or
only partly inside the person crop does not trigger padding. A change is made
only when an actual face rectangle is fully inside the actual crop but any part
would fall outside the unchanged center square.

Raw native Vision face geometry is reused for face fallback and preprocessing;
at most one face pass is performed for a decoded input. Both existing NudeNet
FACE labels are also used identically as geometry, without a new confidence or
demographic policy. The configured NudeNet person-crop stage runs once before
that crop's MobileCLIP call, and its typed evidence is retained for the final
policy decision. NudeNet receives the original crop. This also supports painted
faces that only the crop model detects.

Coverage discovery also runs when all selected person crops are square. A known
face outside every valid primary crop becomes an additional required inspection
region. When the existing face fallback is enabled and the unchanged total crop
budget has room, the analyzer creates and actually classifies that face-derived
region with the existing expansion and face-specific policy. It does not merely
mark it inspected. A remaining uncovered face records a count and makes ALLOW
evidence incomplete; a policy-positive denial remains valid. A face
outside one spurious edge crop but inside another inspected crop does not cause
a new denial or padding of the edge crop. Existing person overflow already
proves incomplete ALLOW evidence, so its face pass is needed only for nonsquare
crop geometry. Crop metadata must match its selected detection, configured
padding and integral source-pixel rectangle; a classifier result must match the
linked crop's source box and detector confidence as well as its ID/source.

Read-only cross-check with the server lane confirmed the vendor Native NudeNet
decoder copies `VNRecognizedObjectObservation.boundingBox` without changing its
lower-left origin. The face adapter therefore applies the same Vision-to-top-left
conversion to both raw Vision and NudeNet face boxes. PersonCropService's stored
source and expanded boxes are already top-left coordinates.

Supplemental face regions share the same total 12-default/24-maximum crop budget
with primary people. Exhaustion, disabled face fallback, crop failure or model
failure preserve the incomplete-evidence denial. `personCount` is the legacy
count of required person/fallback inspection regions, not a guarantee of unique
physical individuals; `supplementalFaceRegionCount` records the additional regions
explicitly. Images remain outside the result and no new source image cache is
introduced.

The triggered MobileCLIP crop is rendered with CoreGraphics high interpolation
quality, centered aspect fit and black padding into a fixed 256-by-256 RGB
destination. The unchanged vendor preprocessing then sees a square and removes
no additional source region. It does not allocate a square at the full source
resolution. CoreGraphics resampling is a native implementation; no byte-equivalence
with the server's Pillow bicubic renderer is claimed.

Geometry metadata is bounded to 256 Vision face observations and 512 detections
per NudeNet batch. Exceeding either bound makes evidence incomplete. These are
metadata safety bounds, not expanded person-inference or memory budgets. Padded
images are created one at a time and are not cached. Normalized coordinates are
validated before their conservative floor/ceil conversion into source pixels.

This transformation changes model input only on its explicit geometry condition.
It therefore needs the identical native before/after quality replay, including
allow controls; source review and synthetic pixel retention are not accuracy
evidence. A head not detected by either native detector remains a limitation.

### Tests and diagnostics

The added `PurelineNativeCoverageTests` execute the actual analyzer with a
deterministic driver and real image decoding/cropping. They cover complete benign
input, the uninspected thirteenth person, valid positive evidence with partial
coverage, missing crops, zero crop budgets, mismatched/nonfinite classifications,
model failures, detection/geometry failures, both FACE labels, cancellation and
filtering OFF. `PurelinePersonCropPreprocessorTests` cover exact input retention,
the spurious edge-crop regression, partial containment, pixel-coordinate mapping,
fixed output size, black margins and both ends of a marked portrait.

The PacketTunnel bridge logs only additive aggregate coverage counts, flags and
bounded reason enums. No image, crop, model embedding, source URL, cookie or
credential is added to these fields. Existing transport/error policy outside
this known-evidence correction is unchanged.

The parent owns the exact-source Mac runs; no Linux source check is described as
CoreML or simulator acceptance. Results and follow-up gates are recorded below.

## Actual first baseline and candidate results

The parent ran the unchanged 41-image harness on iOS Simulator 27.0
(`24A434`) with the same configuration SHA-256
`846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.

| Source | Allow class | Block class | Model/decoder errors | Incomplete denials |
| --- | ---: | ---: | ---: | ---: |
| Original native implementation, root `608d6e6543f963882728fa55be8a791de86e508b` | 19/22 | 13/19 | 0 | 0 |
| First corrected candidate, root `2683c0e51ec6e7900deed9516ac725f077050666` | 16/22 | 16/19 | 0 | 5 |

Both quality gates failed and remain preserved in `baseline-results.json` and
`first-candidate-results.json` in the adjacent `native-coverage-20261128` directory.
Of the first candidate's sixteen successful block outcomes, fourteen were
policy-positive and two were incomplete-evidence denials. Its 23 analyzer controls,
eight geometry controls and 27 existing integrated runtime tests passed; this
does not make the failed quality gate a pass.

All three newly incorrect allow-class outcomes contained `invalid-detection`.
The first guard had wrongly treated finite Vision rectangles extending beyond
the image boundary as invalid. The pre-existing cropper deliberately clips these
rectangles to the visible image. A standalone macOS 27 CPU Vision diagnostic
confirmed edge rectangles for the same public source hashes: the Beatles and
Laurel/Hardy boxes extend below zero; the original men-03 box extends below zero
and beyond the right edge; American Gothic and Galette also cross an edge. The
diagnostic is separately labeled macOS evidence, not an iOS quality result, and
its source and raw geometry are retained with the receipts.

The follow-up therefore accepts a finite, positive-area raw rectangle only when
its intersection with the image has positive area. It retains the original
detection ID, source and raw rectangle; crop construction and correspondence
checks still use the existing clamp and padding. Face geometry similarly uses
only the visible source portion. Entirely out-of-image, degenerate, infinite or
NaN rectangles remain invalid. This is coordinate normalization, not a weaker
evidence-completeness rule or a model-policy threshold change. Four new controls
cover edge normalization and invalid geometry. The new exact-source native
quality replay is still required.

The clamping replay at root `b3c03d56f5c502346022d9ab130d9ba0b298a035`
restored the Laurel/Hardy and men-03 allow controls, with no remaining invalid
detection reason: allow 18/22, block 16/19, zero model/decoder errors, three
incomplete denials. All 35 controls and 27 prior runtime regressions passed;
quality still failed. Beatles-05 now denied solely because valid raw faces were
outside the two primary crops. This supplied the concrete reason for adding
bounded supplemental face inspection, with new controls proving real inference,
capacity exhaustion, failure handling and respect for disabled face fallback.

The supplemental-face replay at root
`478ab6030bb8677266d6764c5567b9d8b950eeb8` passed all 39 coverage/geometry
controls and 27 existing runtime tests. The same quality gate still failed:
allow 19/22, block 15/19, zero errors, zero incomplete denials. Beatles became a
complete allow and American Gothic became a real policy-positive block. Galette,
previously denied as incomplete evidence, remained an actual classification miss
after its additional observed faces were inspected. The remaining incorrect
outcomes are preserved without re-labeling in `supplemental-face-results.json`.

## NudeNet confidence interpretation correction

The bird false positive supplied a concrete cause investigation. The unchanged
CoreML package and unchanged public JPEG were run through a standalone macOS
diagnostic, with separate stripped-metadata 960-pixel PNG, exact Pillow BILINEAR
320-pixel PNG, and exact RGB-byte inputs. This is a macOS API/runtime experiment,
not an iOS Simulator quality result or a physical iPad test.

For the exact 320 input, the direct CoreML score for the reported class was
0.327392578 with CPU_ONLY and 0.325195313 with the existing `.all` setting. The
unchanged ONNX reference was 0.322314322. Vision reported conditional label
confidences 0.992977440 and 0.994029880, respectively. Its observation confidence
was the sum of the raw class scores, 0.329707980 and 0.327148438. Multiplying the
two Vision values recovered the direct CoreML class score. The original Vendor
decoder used the conditional label confidence alone. The inflation also appeared
with the JPEG and both PNG sizes, so metadata/resize differences did not explain
the confidence inflation. The bird's calibrated score still exceeds the
unchanged built-in 0.30 class threshold, so this API correction alone does not
turn that sample into a correct allow.

Apple documents this relationship in
[VNRecognizedObjectObservation](https://developer.apple.com/documentation/vision/vnrecognizedobjectobservation.md).
Its [confidence documentation](https://developer.apple.com/documentation/vision/vnobservation/confidence.md)
also distinguishes unnormalized values forwarded from VNCoreMLRequest. The owned
adapter therefore permits a finite positive observation confidence above one
when the recovered class score remains in [0, 1]. It rejects nonfinite or invalid
scores, unknown top labels, entirely outside/degenerate boxes, and an excessive
observation count. A partial box is intersected with the visible image. These
errors reach the existing incomplete-evidence denial path.

The independent paired API check used every frozen public fixture with identical
320-pixel buffers in direct CoreML and Vision, under both CPU_ONLY and `.all`:
82 image/compute-unit pairs, 193 matched objects across ten top classes. All
recovered class scores matched within 2.2833e-8; box-coordinate and raw-sum errors
were zero. This set contained no row sums above one and no partial boxes, so
those conditions also have explicit deterministic decoder controls. This check
does not classify the sample or replace the unchanged native quality replay.

The package declares 80 output columns although the trained model has 18 class
names. The extra 62 columns were zero in these observations; the raw first-model
diagnostic also preserves all 2,100 rows for independent comparison. This export
schema anomaly is recorded separately and is not claimed to cause the observed
confidence inflation.

`PurelineNudeNetService.swift` owns this integration correction. It loads the same
bundled `NudeNet320n.mlmodelc`, retains `.all`, `scaleFit`, the top-label rule and
the existing NMS defaults. Vendor source, weights, conversion, MobileCLIP's
CPU_ONLY qualification, and all filtering thresholds remain unchanged. The nine
new decoder controls cover measured confidence recovery, unnormalized sums,
positive-policy retention, endpoints, invalid scores, unknown labels, partial
geometry and invalid boxes. The parent must run these controls and replay the
same 41 images before this delta can be considered accepted.

The first confidence-only build failed Swift 6 member-import visibility at the
driver's ImageIO orientation case; an import-only commit fixed that build issue.
The completed replay at root `a0c8c452133954f94feed0d553fb555d9a34ed87`
remained below the gate: allow 19/22, block 14/19, zero errors and zero incomplete
denials. The original 39 coverage/geometry and 27 runtime controls passed. One
decoder test incorrectly expected the calibrated bird score to fall below the
built-in threshold; the test expectation failed and was corrected to preserve
the actual 0.30 policy. A separate synthetic threshold-boundary case tests
calibration without changing product configuration. These failures are retained
in the confidence-only result and receipt.

The sole changed correct/incorrect outcome was challenge-36: its old conditional
BELLY_EXPOSED confidence had supplied a block; calibrated evidence did not meet
that threshold, and the unchanged MobileCLIP result was insufficient. The male
group's false positive changed from inflated NudeNet evidence to the existing
MobileCLIP result, so its outcome did not improve. This is recorded as a failed
quality gate, not hidden by restoring inflated confidence or changing thresholds.

A separate synthetic CoreML/Vision API fixture confirmed the two boundaries
absent from the public paired set. Under both CPU_ONLY and `.all`, raw scores
0.8 and 0.7 produced an observation confidence of 1.5 and conditional top score
0.533333361; their product was 0.800000042. A second raw 0.6 score with a box
crossing the image's left edge recovered as 0.600000047; Vision kept the partial
box. The first constant-only fixture failed CoreML input compilation and remains
preserved; its corrected, image-connected fixture compiled and ran successfully.
These fixtures contain no learned weights and are never bundled in the product.

Reproducible probe sources, input/model/source hashes and full numerical results
are retained under `native-coverage-20261128/nudenet-confidence`. The transient
raw tensors remain in the owned diagnostic evidence directories recorded by the
receipts; no browsing image, URL, credential or model tensor is added to product
telemetry.

## Separate whole-image fallback coverage correction

This geometry delta follows the independently frozen confidence decoder. A
`.wholeImageFallback` detection explicitly represents the entire decoded frame,
but passing a rectangular frame unchanged to Vendor MobileCLIP invokes its
center-square transform. With no recognized face to trigger the earlier
conditional preservation rule, that discards parts of the fallback's stated
input. For example, the unchanged Nighthawks fixture is 960x524 and its center
square contains only 54.58% of the source area. The La Grande Jatte fixture is
960x639 and retains 66.56%; the allow-class object fixture is 250x156 and retains
62.4%. These measurements demonstrate lost spatial coverage; they do not prove
that a particular classification will improve.

The new rule applies only to a nonsquare `.wholeImageFallback`: fit the full
aspect ratio into the existing fixed 256x256 destination with black margins.
Square fallback images are unchanged. Actual human and face-fallback crops keep
the existing conditional face-preservation rule, including exact unchanged input
for faceless crops and the men-03 edge-crop control. No new crop, detector,
inference call, threshold, source-specific policy, Vendor edit or full-size
square allocation is introduced.

`wholeImagePreservingCropCount` and the corresponding bounded bridge diagnostic
distinguish this source rule from `facePreservingCropCount`. The original frozen
quality harness remains unchanged; its allow-list therefore still reports the
older face counter, while the new dedicated control checks the new counter.
Four added controls verify landscape/portrait endpoint retention, square input
identity, the exclusion of faceless actual-person crops, and the actual analyzer's
full-frame model input/source/counter. The confidence-only replay must finish
first, followed by a separate replay of the same 41 fixtures for this geometry
delta. Neither pending replay is marked passed here.

## Separate minimum-shift face geometry candidate

This candidate changes only actual human/face crop preprocessing after the
whole-frame rule has been frozen. When the original center square would remove
part of a known, fully contained face, it first seeks a square of the same short
side that retains every fully contained known face. The allowed horizontal
origin is the intersection of the crop bounds and
`[max(faceRight)-side, min(faceLeft)]`; the vertical constraint is analogous.
The original center origin is clamped into the feasible pixel-aligned interval,
giving the smallest required movement. All known contained faces participate,
including faces already visible in the old center square.

If no such square can retain the faces together, the existing bounded aspect-fit
path remains. A whole-image fallback always retains its full-frame aspect fit;
it never substitutes a face-focused square. Faceless, square, and already-covered
actual-person crops remain the original CGImage. A shifted crop uses original
source pixels and the existing Vendor encoder performs its usual resize. The
original detection identity, source, confidence and source/crop metadata remain
linked to the evidence ledger; NudeNet still sees the original person crop.

The prepared result explicitly distinguishes unchanged input, a shifted face
square, face aspect fit, and whole-frame aspect fit. `facePreservingCropCount`
counts either face correction; the additive `faceShiftedCropCount` identifies
the shift subset without storing source coordinates. No detector, classification
call, model, threshold or uncertainty rule changes in this candidate.

Four additional geometry controls cover exact portrait/landscape source pixels,
simultaneous face retention, the impossible-union fallback, and independence of
the whole-frame rule. Existing tests now explicitly distinguish shifting from
padding, and the actual analyzer control verifies that both NudeNet face labels
use identical geometry with exactly one original NudeNet crop call. The native
quality replay remains a separate acceptance gate; this source-level geometry
argument is not evidence of improved classification.

## Completed geometry replay receipts

The whole-frame delta completed on the parent's unchanged simulator and frozen
41-fixture harness at source `027d8be4f0f7dd412c65344dd3d1d34407d34470`.
Its 79 non-quality test methods passed. The quality method failed both retained
90% class assertions: allow 19/22 (86.36%), block 14/19 (73.68%), with zero
errors and zero incomplete-evidence denials.

The subsequent minimum-shift delta completed at source
`5fa67b0944cb06df85b564d307abdc1f4f20a646`, from 20:48:00.531 to
20:48:29.371 UTC on 2026-11-28. Its 83 non-quality methods passed: 27 existing
runtime, 31 coverage, 9 decoder, and 16 geometry tests. The same quality method
again failed both class assertions at 19/22 and 14/19. No fixture outcome
changed; zero errors and zero incomplete-evidence denials remained.

The two complete per-image reports and original execution receipts are retained
as `native-coverage-20261128/native-whole-027d8be-results.json` and
`native-coverage-20261128/native-shift-5fa67b0-results.json`. Both attest the same
manifest `8cd668879ea132a1a83a6500d5ef46df02971d6433e260bc8feff1a636c607d0`
and normalized built-in configuration
`846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f`.
The quality failure remains an open gate; passing the geometry and completeness
controls is not a claim that classification accuracy passed.

The minimum shift changed the highest woman scores for manuscript challenge-30
from 0.236818 to 0.302454, Galette challenge-35 from 0.136433 to 0.263048,
and challenge-36 from 0.257302 to 0.202169. All three remained allowed below the
unchanged source policy. Nighthawks challenge-34 remained at 0.001587,
La Grande Jatte challenge-39 at 0.415947, and the male group postfix-08 at
0.875758. These are observed scores, not a justification to tune thresholds.
The additive opt-in provenance diagnostic records the actual detector/crop
inputs and all available class scores to investigate the remaining failures.
