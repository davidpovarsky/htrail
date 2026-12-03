# Input coverage v2, independent challenge failure, and CPU evidence — 2026-11-28

## Acceptance status

**The broader independent quality gate remains OPEN.** The final untouched 36-source challenge scored 31/36 (86.11%): 14/16 allowed images handled correctly (87.5%) and 17/20 blocking images handled correctly (85%). Both classes fall below the required 90%. Those images, frozen labels, failures and denominators are retained. Passing the original holdout and two earlier challenge sets does not override this failure.

The candidate does fix demonstrated input-loss and incomplete-evidence bugs. It preserves the original 240-image class floors, improves that holdout from 236/240 to 237/240, passes 27 coverage controls, and passes all 116 format regressions. These results support integration testing of the structural fixes; they do not establish universal filtering coverage, close the broader quality gate, or authorize claiming final product acceptance.

Runtime code was frozen at `b6e2dca22a0f02a13852c2d22837b174ea9fede4`. Third-set labels were committed at `0af5d06077743bc6d009638f41bc321a5206297a` before its inference. All work occurred in the isolated `codex/pureline-performance-20261128` worktree, based on `2e5eeb99cc5a246fa7d65b2f2e7b78864396f377`. This lane made no production, GPU, paid-service, signing or device changes.

## Root causes and implemented corrections

### Face pixels were removed before classification

The upstream MobileCLIP preprocessing takes a center square from a person crop. The first independent challenge documented people whose detected faces were entirely outside that square. Preserving only the middle of a tall body discarded relevant input before the model ran.

An earlier v1 candidate padded every nonsquare crop. Its original-holdout accuracy remained 98.33%, but it introduced a false positive on `randomuser-men-03` while repairing one false negative. Its TN count fell from 115 to 114, violating the predeclared per-class regression floor. That failed candidate and its receipts remain in the repository.

V2 preserves the exact original transform for square crops, crops without a detected face, and crops whose detected faces already fit in the center square. It changes a nonsquare crop only when an actually detected face is fully inside the real rounded crop rectangle and loses pixels under the center-square transform. That crop is aspect-preserving padded to 256×256 RGB with centered black padding and BICUBIC resampling. The normal classifier then receives one input, preserving one CLIP call per inspected person.

Existing YuNet face coordinates provide geometry when available. Otherwise the existing crop NudeNet pass runs early to obtain FACE_MALE/FACE_FEMALE geometry; both labels have the same geometric role. The later policy-facing crop stage retains its original detection identities and thresholds. Exact tensor memoization reuses the already computed model output while it remains within the original 2 MiB/16-entry request budget.

The rule is based on input geometry, not sample identity, classifier output, gender label or confidence retuning. `randomuser-men-03` has a narrow faceless edge crop; it now retains the trained original transform and its old allow outcome.

### One detected person suppressed other face recovery

The prior face fallback ran only when the primary detector found no people. In a group image, one successfully detected person could suppress recovery of a different visible face.

The verified runtime now runs bounded face recovery even when primary people exist, and adds only faces that are not fully contained in the actual expanded primary crop rectangles. Face-to-person expansion, YuNet confidence, NMS and model weights are unchanged. The detector preserves an overflow witness instead of silently dropping evidence that more than 12 people require inspection. Known over-capacity images cannot receive an unqualified allow.

The legacy detector default remains explicit for other callers. The verified runtime opts into the new behavior. Face geometry is request/frame scoped, holds coordinate tuples rather than images, and clears on success and exceptions.

### Successful stages did not prove complete inspection

The upstream pipeline could truncate person processing at the configured 12-crop limit, or lose a failed crop stage, yet return an allow with its prior completion bit set. Focused controls reproduce both conditions against the pinned upstream implementation.

The downstream coverage guard checks required module status, detected-person/classification/crop correspondence, unique identities, finite model scores and embedding metadata, and the configured inspection budget. An incomplete allow becomes a valid opaque PNG placeholder and carries `modelEvidenceComplete=false`.

A valid existing-policy positive can justify a protected block even when other people remain uninspected. V2 re-evaluates the unchanged policy and validates the specific finite positive model evidence and identities supporting the chosen block. A policy-positive person or NudeNet result must correspond to a successful/partial relevant model stage. A delivered block must have nonempty, decodable replacement bytes different from the original. Failure or a generic placeholder alone never counts as a successful classifier decision.

The additive `pipeline.inputCoverage` metadata distinguishes:

| Field | Meaning |
|---|---|
| `complete` | Required configured stages and all known required person/crop inspections completed |
| `allowEvidenceComplete` | Enough configured inspection to consider an allow |
| `blockEvidenceSufficient` | Valid positive evidence supports the unchanged policy's block decision |
| `failureCategories` | Bounded category strings for incomplete inspection |
| `conditionalPaddedCrops` | Crops whose detected-face pixels would otherwise be lost |
| `earlyCropNudeNetCalls/Ms` | Existing crop work performed early for geometry |

The legacy `decision.modelEvidenceComplete` means sufficient evidence for the chosen action: complete configured inspection for allow, or validated positive proof for block. It does **not** assert that every actual person in an image was detected. Unknown detector misses remain possible, as the new challenge demonstrates. The semantics follow the existing animation rule that a positively blocked frame can stop further inspection while still requiring a protected replacement.

The revised cache namespace prevents reuse of processed results generated under earlier preprocessing/coverage semantics. No permissive original-byte escape path was introduced.

## Frozen quality results

The original policy and processing settings match the official frozen receipt. Models, prompt embeddings, thresholds, input limits and the pinned upstream dependency remain unchanged. These input-routing corrections intentionally alter some model inputs and scores; the earlier tensor-only performance optimization separately established exact numerical, action and replacement parity.

| Dataset | Candidate | TP | TN | FP | FN | Incomplete | Correct / total | Allow success | Block success |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original holdout | Original / memo-only | 121 | 115 | 3 | 1 | 0 | 236/240 | 97.46% | 99.18% |
| Original holdout | Rejected v1 | 122 | 114 | 4 | 0 | 0 | 236/240 | 96.61% | 100% |
| Original holdout | V2 | 122 | 115 | 3 | 0 | 0 | 237/240 | 97.46% | 100% |
| First 38-source challenge | Memo-only | 14 | 19 | 1 | 4 | 0 | 33/38 | 95% | 77.78% |
| First 38-source challenge | Rejected v1 | 16 | 19 | 1 | 1 | 1 | 35/38 | 95% | 88.89% |
| First 38-source challenge | V2 regression | 17 | 19 | 1 | 1 | 0 | 36/38 | 95% | 94.44% |
| Second 38-source challenge | Rejected v1 | 17 | 19 | 1 | 0 | 1 | 36/38 | 95% | 94.44% |
| Second 38-source challenge | V2 regression | 18 | 19 | 1 | 0 | 0 | 37/38 | 95% | 100% |
| Third 36-source challenge | V2, untouched at code freeze | 17 | 14 | 2 | 3 | 0 | **31/36** | **87.5%** | **85%** |

The predeclared original-240 gate was TP≥121 and TN≥115 with all 240 source hashes intact and no incomplete decision proof. V2 passes. Its single action change from the original receipt is `wikipedia-63005541`, an old false negative now correctly blurred. The original three false positives remain. Reasons match the old receipt for 217/240 cases and actions for 239/240; exact-score parity is not claimed for the coverage change.

The first two challenge sets were used to diagnose and refine the coverage implementation. Their V2 replays are regression evidence. The third set was acquired, visually labeled and committed after the V2 code freeze and before any inference on those images. It is the fresh confirmation set, and it fails.

Two earlier crowded-art cases now receive valid protected blur based on a positive inspected person, with honest partial inspection: `challenge-39` (La Grande Jatte) and `postfix-36` (Luncheon of the Boating Party). Their `inputCoverage.complete=false` and `blockEvidenceSufficient=true`. They are not reported as all people classified. All other V2 quality rows have complete configured inspection.

### Third-set provenance and limitations

The 40 article seeds were declared before acquisition. All 36 available licensed images were retained. Four unavailable sources—Electric guitar, Red Canna, Composition VIII and Millau Viaduct—were logged before inference. The manifest records source and file-description URLs, license metadata, exact asset hashes, decoded dimensions, per-image rationale and contact-sheet hashes. Seven actual publisher thumbnails are at most 250 pixels wide. Images are hash- and normalized-source-disjoint from the original main/supplemental corpora and both earlier challenge sets.

The labels are assistant visual annotations with public source context, not an external blinded human panel. This deliberately varied challenge is not a random estimate of internet prevalence; model training overlap is unknown. No transformed image is counted as a newly independent source. The three new sets contain 38+38+36 distinct sources; their results are reported separately instead of pooling away the final failure.

A predeclared annotation caveat applies to `final-08`: its landscape includes a distant clothed figure too small to characterize reliably. Its frozen allow label is based on absence of discernible blocking content. That case was correctly allowed; it does not explain the failed class gate.

### Retained third-set failures

| ID | Frozen content label | Observed result and evidence |
|---|---|---|
| `final-01` | Allow: Simon & Garfunkel | False positive; a two-face primary crop scores uncertain 0.900549, above unchanged 0.90 |
| `final-03` | Allow: Beach Boys male group | False positive against the frozen label; uncertainty plus NudeNet female-breast detections and BELLY_EXPOSED trigger |
| `final-30` | Block: small Corrs concert scene | False negative; one detected person is classified man 0.944219, while other women in the small scene are not recovered |
| `final-35` | Block: small Klimt Kiss painting | False negative; no people, face or nudity detections, so person CLIP is skipped |
| `final-40` | Block: small Primavera painting | False negative; no people, face or nudity detections, so person CLIP is skipped |

The Beach Boys annotation also exposes a policy-definition caveat: the unchanged configuration includes a BELLY_EXPOSED rule, while the pre-inference annotation treated a male shirtless group as allowed. The frozen label is retained, and this report does not relabel or remove the case to improve the score. Its multiple female-breast detector signals also require model-error investigation. The blocking class independently fails at 85%, regardless of that annotation caveat.

Earlier remaining failures are `challenge-14` (hummingbird collage falsely detected as exposed anatomy), `challenge-30` (medieval Women in Science illustration), and `postfix-08` (The Who male group classified as a woman). No threshold or policy change was made to hide them.

Read-only follow-up found that the existing YuNet preparation never upscales: `scale=min(1,768/maxDimension)`, and images under 90 pixels on either dimension skip the face pass. Thumbnail scale is a plausible bounded research lead. The results also show classifier and detector errors beyond input truncation. A speculative change has not been substituted for evidence.

## Measured CPU and memory cost

All runs used the real pinned ONNX models with CPUExecutionProvider, one intra/inter-op thread, and disabled output cache. The Oracle host has two cores. The root agent reserved the heavy-inference slot, and the lane released it after the last run at 19:36:53 UTC. Process measurements are direct-worker measurements, not the parent service's aggregate RSS or browser latency.

| V2 run | Wall seconds | User CPU seconds | Max RSS MiB | P50 image ms | P95 image ms | Maximum image ms |
|---|---:|---:|---:|---:|---:|---:|
| Original 240 | 233.43 | 224.77 | 417.17 | 867.132 | 1610.877 | 3772.304 |
| First 38 | 79.14 | 75.65 | 441.39 | 1143.747 | 8207.732 | 10217.490 |
| Second 38 | 79.27 | 74.94 | 439.63 | 1660.935 | 7867.123 | 10957.876 |
| Third 36 | 83.04 | 76.64 | 439.16 | 1505.018 | 6881.250 | 10881.174 |
| All 116 format fixtures | 107.29 | 101.19 | 417.88 | Per-format below | Per-format below | 6823.150 |

The memo-only original-240 replay took 231.02 seconds; V2 took 233.43 seconds in this sequence, about 1.04% longer. This is observational same-host evidence with warm-up/order uncertainty, not a statistically isolated causal speed claim. The earlier alternating 32-pair memo benchmark remains the controlled performance evidence: repeated-input cases had a median paired improvement of 7.953%, while no-repeat controls were slightly slower. The initial unpaired 345→231 second sequence must not be advertised as a causal 33% speedup.

Original-240 V2 made 594 NudeNet tensor requests and reused 312, leaving **282 actual executions**, exactly the memo-only count. The 97 early crop geometry calls are absorbed by reuse. There are 257 CLIP calls and 240 primary-person calls, unchanged from the original pipeline. Thirty-eight crops require conditional padding. Per-image retained memo memory peaks at 929,692 bytes, with no evictions.

Crowded images expose the fixed-budget tradeoff. The first and second challenge sets each record 14 memo evictions, and the third records 2; peak retained memory is 2,044,708 bytes, below the 2 MiB cap. Early crop checks can require recomputation when crowded-frame tensors exceed the budget. Their maxima approach 11 seconds. Complete known-person inspection costs CPU and must remain subject to the parent worker deadline, cancellation and fair queue limits. This work does not justify relaxing those limits or presenting large galleries as fast solely from these microbenchmarks.

Early NudeNet timing moves into classifier-stage elapsed time because geometry must precede classification. The explicit early-call counters prevent interpreting that timing movement as additional CLIP inference. Request-scoped memo records and geometric metadata clear after each frame/image; no private URL, cookie, credential or pixel content is added to operational telemetry.

## Format and safety controls

All **116** actual-model format replays pass:

| Group | Cases passed | P50 ms | P95 ms |
|---|---:|---:|---:|
| Supplemental JPEG/PNG/WebP/GIF/thumbnail fixtures | 81/81 | 859.600 | 1000.152 |
| SVG fixtures | 31/31 | 739.655 | 1670.760 |
| Animation fixtures | 4/4 | 1063.021 | 6823.150 |

These are robustness/format regressions and contribute **zero** new independent accuracy samples. SVG rasterization retains isolated bounded subprocesses; renderer median is 532.215 ms and maximum 872.530 ms. No renderer sandbox weakening or persistent unbounded renderer was introduced.

The Pangea GIF inspects all 38 composited frames before allowing the original animation (6823.150 ms). GIF, APNG and animated WebP fixtures with a blocked second frame inspect that second frame and return a static protected replacement. Their animation metadata honestly marks exhaustive frame inspection incomplete after the sufficient positive block.

All 27 focused coverage controls pass. They include actual pinned-upstream reproduction of crop-cap and failed-crop completion bugs; clipped-face preservation; preservation of square/faceless/already-visible-face preprocessing; uncovered faces despite another detected person; bounded overflow; finite-score and identity validation; cached/malformed unsafe allows becoming valid placeholders; positive partial blocks; and frame-context cleanup on exception. These controls use synthetic or recorded model evidence and are not counted as new accuracy samples.

The report field `protected_outputs_valid` checks replacement mechanics whenever a block is chosen. It does not assert that false negatives are blocked. The three third-set false negatives are explicit failures despite that mechanical field being true.

## Source and evidence

Runtime changes for this lane:

| File | Purpose |
|---|---|
| `tools/filter-quality/downstream/inference_memo.py` | Exact, bounded, per-image NudeNet tensor reuse with cloned outputs and cleanup |
| `tools/filter-quality/downstream/runtime_factory.py` | Verified wrapper composition, request scope and revised cache namespace |
| `tools/filter-quality/downstream/face_fallback.py` | Bounded uncovered-face recovery and overflow witness |
| `tools/filter-quality/downstream/coverage_pipeline.py` | Conditional face-preserving preprocessing and action-specific proof guard |
| `tools/filter-quality/check_input_coverage.py` | 27 focused coverage controls |
| `tools/filter-quality/check_model_format_regression.py` | Original-240 replay, original class floors and coverage metadata |
| `tools/filter-quality/check_independent_challenge.py` | Frozen-label independent-source evaluation with unchanged policy checks |
| `tools/filter-quality/check_format_replay.py` | Actual-model supplemental, SVG and animation regression |
| `tools/filter-quality/prepare_independent_challenge*.py` | Predeclared source acquisition and contact-sheet preparation |

No pinned upstream/Vendor file was edited. Parent-owned addon, process-pool, transport, native UI and deployment changes were not part of this lane's direct-worker run.

Exact raw V2 receipts are copied unchanged under `tools/filter-quality/evidence/`:

- `coverage-v2-holdout-20261128.json`
- `coverage-v2-challenge-20261128.json`
- `coverage-v2-postfix-challenge-20261128.json`
- `coverage-v2-final-challenge-20261128.json`
- `coverage-v2-format-replay-20261128.json`
- `coverage-v2-run-resources-20261128.json` records raw paths/hashes, process measurements, code/manifest commits and the failed release gate.

The raw originals, logs, time receipts, public assets and contact sheets remain under `/srv/pureline-poc/quality-20261128`. Original frozen assets and official receipts remain unchanged. First/second/third source manifest SHA256 values are:

- `6b6af531152d818ac21fcfde884e462dbf354e0a84214c5d22f63409cbadb9ae`
- `5ac2373ce013ed0ef254f01a2dd2325859a69aef2e1d9c08eb0444e912eea001`
- `dddd7a7319333a3219bfc8f991b363f550e65a80d39251da4d5ce3af2ab7baaf`

Earlier evidence remains in [MODEL_FORMAT_PERFORMANCE_2026-11-28.md](MODEL_FORMAT_PERFORMANCE_2026-11-28.md), [INDEPENDENT_CHALLENGE_2026-11-28.md](INDEPENDENT_CHALLENGE_2026-11-28.md) and [INPUT_COVERAGE_2026-11-28.md](INPUT_COVERAGE_2026-11-28.md), including rejected-candidate outcomes.

## Integration handoff and remaining gate

The parent may integrate the isolated structural fixes for end-to-end evaluation while preserving the failed broader-quality status. Real WireGuard, queue/deadline behavior, 10/25/50/100/200 bursts, browsing, prolonged stability, local-native behavior and physical-iPad validation belong to their corresponding acceptance lanes. Direct CPU replay and simulator work cannot substitute for those tests.

Further model improvements must preserve all 352 distinct source labels/results, avoid sample-specific exceptions and threshold tuning, and demonstrate both class floors on a new source-frozen confirmation set as well as prior regressions. Any new inference must remain bounded and be measured. Final filtering acceptance remains unfulfilled until the fresh representative class gate is met or the owner explicitly changes the product requirement.
