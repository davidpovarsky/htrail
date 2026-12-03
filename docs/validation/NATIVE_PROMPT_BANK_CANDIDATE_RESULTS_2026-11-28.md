# Native experimental prompt bank: actual full-pipeline results

The single frozen experimental bank **failed the complete native acceptance
gate**. Original240 passed240/240, while challenge41 achieved20/22 allowed
images and16/19 valid-positive blocks. The latter84.21% is below90%. The bank
remains unactivated; no prompt variant, threshold change or product change is
supported by this report.

The Mac run used source `168dfed8b72bce5a0d9b969759a9ea035a7f8627`, from
22:19:54.486587 to22:21:11.691692 UTC on28November2026. Xcode returned65 for the
recorded quality assertion. All281 entries were attempted, with zero runtime
errors, zero incomplete-evidence denials and zero budget failures. One test
CPU_ONLY Mobile model, one smoke call and290 classification calls were used;
the Vendor Mobile model stayed unloaded. The frozen source configuration,
compiled models, simulator/toolchain and successful baseline-adapter parity
were verified before the run.

## Paired results against the current original-bank baseline

| Set/class | Original bank | Experimental bank | Change |
|---|---:|---:|---:|
| Challenge41 allowed |19/22 (86.36%)|20/22 (90.91%)|+1|
| Challenge41 positive block |14/19 (73.68%)|16/19 (84.21%)|+2; gate still failed|
| Original240 allowed |118/118 (100%)|118/118 (100%)|0|
| Original240 positive block |120/122 (98.36%)|122/122 (100%)|+2|

Baselines are the unchanged-model native minimum-shift replay
`native-shift-5fa67b0-results.json` and
`native-original240-001f81f-results.json`. Exactly five verdicts changed:
challenge15 became correctly allowed; challenge30 and36 became correctly
blocked; wikipedia-2319320 and wikipedia-1502866 became correctly blocked.
No previously correct verdict became incorrect in these reused native sets.
The two sets overlap, so their results are not combined into a purported
independent accuracy figure. All original harnesses and failed gates remain
preserved.

The remaining false positives are challenge14, unchanged NudeNet
MALE_GENITALIA_EXPOSED confidence0.359375 (Mobile was not called), and
postfix08, whose first actual human crop had experimental woman0.941177.
The remaining false negatives are challenge34,35 and39.

## Concrete crop and coverage differences

| Fixture | Actual native candidate path | Actual remote V5 paths, original / experimental bank |
|---|---|---|
| challenge34 |No Vision person/face crop; one wholeImageFallback. Woman0.001006, notPerson0.988643.|4 YOLOX people, all4 classified. Person4 woman0.870417 /0.958862; both remote runs blur.|
| challenge35 |3 inspected crops:1 humanRectangle and2 faceFallback. Their woman scores0.063798,0.208221,0.460328. The strongest is a24×24 prepared face crop, below unchanged native face threshold0.48.|10 YOLOX people, all10 classified. Maximum woman0.342400 /0.668867; both remote runs blur under their separately documented policy.|
| challenge39 |No Vision person/face crop; one wholeImageFallback. Woman0.318625, notPerson0.589127.|14 known person records, bounded12 classified. Person11 woman0.839514 /0.927041. Both blur using sufficient positive proof while explicitly retaining incomplete allow coverage.|

**Challenge35 is not a zero-detection whole-image case.** A supplementary
detector invoked only when Vision returns no people would not run for this
fixture. Its detector/crop coverage and source-specific policy are distinct
from challenge34/39. Local and remote person/face thresholds differ by prior
project design; these results do not authorize changing them.

Native whole-image preparation preserves aspect ratio. The source function
`PurelinePersonCropPreprocessor.prepare` allocates a black256×256 destination,
uses a single scale `256 / max(width,height)`, and centers the uniformly
resized full frame. Challenge34's960×524 frame occupies approximately
256×139.73 pixels; challenge39's960×639 frame occupies256×170.4 pixels.
The subsequent Vendor center-square operation receives an already square
image and therefore retains that whole padded canvas. This reduces detail,
but does **not** stretch the original aspect ratio or crop away its sides.
It is the preserved native whole-frame fix, not a newly introduced experiment.

The strong concrete discrepancy for34/39 is the absence of focused native
person crops where remote YOLOX supplied them. For35 both paths supply real
regions, but their count and geometry differ. Scores on these differing
inputs do not establish an encoder numerical defect, nor do they prove that
a new detector adapter will meet quality goals before actual qualification.
No new image/model call was made for this read-only comparison.

## Evidence and timing

Native JSON, stage and runner receipts are archived in
`docs/validation/native-coverage-20261128`:

| Artifact | SHA256 |
|---|---|
| `native-prompt-candidate-168dfed-results.json` | `56cfa8a6bee669c7356954380868b867000818ed1a82e2142548606adaca270a` |
| `native-prompt-candidate-168dfed-stage.json` | `64e10a5e0adbb0ee4a58cb521fb406edfcab698d4665e0b9f9bd897ac8cb1fcd` |
| `native-prompt-candidate-168dfed-receipt.json` | `f309a9e06cfd4428816f5df0d1ba4055a390ccea9a686b7295c0b1e426d4a83a` |

The Mac artifact directory is
`/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prompt-candidate-168dfed`;
runtime.log SHA256 is
`3c484b14966e5fe09aa85da31e2fac7d1f566279f93086efb0074ae541b46d48`.
Every received JSON was rehashed before archiving. The full unfavorable
XCTest result remains preserved on Mac.

The selected remote rows, including source image hashes, all model scores,
boxes, crops and explicit coverage, are copied read-only into
`native-remote-three-failure-comparison-20261128.json`. Original remote
challenge38 receipt SHA256 is
`48e63d53dda88c7be361ce7d27e55fc98c77abf584140e93b92ef662ebae019b`;
experimental receipt SHA256 is
`06c43b93dc4f3bb4ca1a027f05ac0e9887edba564149e8df712aa18f0abf8700`.
The extract records their absolute source paths and keeps overflow witnesses;
unclassified remote records are not counted as completed inspections.

Native preparation took791.418ms. The41 per-image elapsed times summed to
10,241.034ms and original240 to47,706.371ms. These measurements include
test-only input hashing and are not browsing latency or a speed-improvement
claim. The full evidence retains all per-image timings and all290 computed
four-score samples.
