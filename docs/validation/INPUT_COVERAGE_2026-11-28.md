# Complete-person input and evidence coverage — 2026-11-28

## Why this change is needed

The first expanded source challenge exposed a structural loss of input information before classification. The person detector and cropper retained a person's head, but MobileCLIP's square center fit discarded it. Exact recorded geometry showed that all four faces in the missed Mamas & the Papas image, and the adult face in The Child's Bath, were outside the pixels actually supplied to the encoder. Another group-coverage problem suppressed face recovery whenever any primary person was detected, including an unrelated person elsewhere in a scene.

A separate completion defect was reproduced with the pinned upstream pipeline: thirteen detected people produced twelve inspected crops and an ALLOW result with complete evidence; a failed per-person NudeNet call could also produce ALLOW with complete evidence. Both require a fail-closed repair independently of statistical model accuracy.

Candidate code was frozen in commit `85f343ba2dcb2f38af19b24ea87c6235a49383ce` before acquiring the second independent source set. Model weights, prompts, confidence thresholds and all policy rules remain unchanged. This is an intentional preprocessing and evidence-coverage change, so exact numerical parity with the old crop is not an appropriate acceptance criterion; classification quality, bounded resource use and protected delivery must be revalidated.

## Implementation

`AspectPreservingClassifier` pads a rectangular person crop to the existing 256-square encoder input while preserving its aspect ratio and full extent. Padding is black, matching zero-valued input with the current mean/scale settings. Square inputs retain the original preprocessing. There remains exactly one MobileCLIP call per inspected crop, and padding is performed directly at encoder size, avoiding a large intermediate square.

The existing YuNet detector keeps its score threshold 0.65, maximum input dimension 768, NMS settings and face-to-person expansion. In the verified runtime, it also checks faces after YOLO detections. A face is already covered only if its entire visible pixel rectangle lies inside an actual rounded, expanded person crop. Other detected people do not suppress this recovery. Uncovered faces use the existing face-fallback policy source and thresholds.

The maximum number of inspected crops stays at twelve. If more primary people or uncovered faces are known to exist than can be inspected within that bound, the detector reports incomplete coverage. It does not silently truncate additional known people. All work remains inside the existing isolated worker and its parent-owned hard deadline/cancellation mechanism; this patch does not lengthen the deadline.

`CoverageCheckedPipeline` validates every result before delivery, including cached analyses. Every detected person must have a corresponding crop and finite classification with matching identifiers; required stages include the per-person NudeNet stage. Known missing evidence becomes a decodable PNG placeholder with `model_evidence_complete=false`. Such a result is ineligible for the parent cache's complete-result gate. The replacement has no original image content.

The analysis cache namespace incorporates `complete-person-and-uncovered-faces-v1`. Existing results from center-crop preprocessing cannot be reused by the corrected runtime. Production integration must also start the parent result cache from the new deployed revision. Old source, configuration and cache namespaces remain available for rollback.

Only downstream modules are changed. The pinned upstream classifier files, model artifacts, prompts, candidate policy and threshold values are unchanged.

## Focused verification

All nineteen synthetic controls passed without real model inference. They prove preservation of head/feet and side content that the old center crop removed; one classifier call per crop; unchanged square inputs; uncovered-face recovery despite another primary person; no duplicate classification for a fully covered face; strict full-face coverage rather than center overlap; bounded primary/face overflow; and legacy detector callers' explicit default behavior.

They also exercise count/identity mismatches, nonfinite scores, malformed and cached incomplete evidence, and valid fail-closed replacements. Two controls execute the actual upstream pipeline with synthetic detectors to reproduce the thirteen-person and failed-crop-stage completion bugs before confirming that the guard rejects both.

[Focused controls](../../tools/filter-quality/evidence/input-coverage-controls-20261128.json)

## Predeclared acceptance

The original 240-image corpus must retain at least TP=121 and TN=115, with no failed/incomplete analyses. This prevents an overall score from hiding a loss in either original class. The first 38-case challenge remains unchanged and is now a regression/debugging set. A separate 38-source challenge was acquired and visually frozen after the code decision, with no source overlap to any earlier evaluation set.

The second manifest was frozen in commit `4a650b16e159af76b8d18b92cb8eb18ce7e00ac8`, SHA-256 `5ac2373ce013ed0ef254f01a2dd2325859a69aef2e1d9c08eb0444e912eea001`. It contains twenty allows, eighteen blocks, twelve group images, thirteen illustrated scenes and seven small publisher thumbnails. Its per-class gate is at least 90% with complete evidence; placeholder fallback is reported separately and cannot inflate the classifier quality score.

The second challenge uses assistant visual labels, not an external blinded human study; model training-data overlap remains unknown. Two unavailable free images were logged before evaluation. The actual G20 lead image was a logo and its provisional article-based label was corrected to allow during visual review, before any candidate evaluation on this set.


## Candidate v1 results

Candidate v1 is **not accepted** under the declared gates. The original corpus maintains the same aggregate accuracy but introduces one new false positive; both new sets also contain a safe capacity placeholder with incomplete evidence. All inputs, labels and failed receipts remain preserved.

| Set | TP | TN | FP | FN | Incomplete | Correct complete | Gate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Original 240 | 122 | 114 | 4 | 0 | 0 | 236/240 (98.33%) | Fail: TN 114 < 115 |
| First 38, unchanged regression | 16 | 19 | 1 | 1 | 1 | 35/38 (92.11%) | Fail: complete block success 16/18 (88.89%) |
| Second 38, newly frozen validation | 17 | 19 | 1 | 0 | 1 | 36/38 (94.74%) | Fail: not all evidence complete |

The first challenge allows remain 19/20 (95%); its blocks are 16/18 with complete evidence. The second challenge reaches 19/20 allows (95%) and 17/18 blocks (94.44%) with complete evidence, so both class percentages exceed 90%, but its separate all-complete gate is still false. No placeholder is counted as a successful classifier decision.

On the original 240, v1 fixes the known false negative `wikipedia-63005541`, but adds a false positive for `randomuser-men-03`. Its second detected region is a narrow edge crop without recorded face evidence. Unconditional padding changes its uncertain score from 0.896491 to 0.9723, crossing the unchanged 0.90 rule. This shows why changing preprocessing for every rectangle is too broad.

On the first challenge, the Mamas & the Papas, The Swing and The Child's Bath misses are corrected. The manuscript illustration remains a false negative, the hummingbird remains a false positive, and La Grande Jatte becomes a safe placeholder because v1 aborts before any person classification when its detected count exceeds twelve.

On the second challenge, The Who is the one false positive (woman score 0.645847). Luncheon of the Boating Party becomes a safe capacity placeholder. There are no false-negative original-image allows on that set. The placeholder is a safe delivery outcome, but not a complete classification and therefore was not credited as such.

## Measured resources

These are separate real-model processes on the shared two-core Oracle host. CPU/RSS values were collected using `/usr/bin/time`; the raw receipts and timing output are retained. They are model evaluation measurements, not browser or WireGuard page-speed results.

| Run | Process elapsed | User + system CPU | Maximum RSS | Image P50 / P95 |
| --- | ---: | ---: | ---: | ---: |
| Original 240 | 239.84 s | 226.90 + 1.80 s | 424,864 KiB (414.9 MiB) | 886.474 / 1605.038 ms |
| First challenge 38 | 67.30 s | 65.78 + 0.74 s | 450,064 KiB (439.5 MiB) | 1085.239 / 5183.150 ms |
| Second challenge 38 | 67.82 s | 65.11 + 0.72 s | 453,196 KiB (442.6 MiB) | 1237.937 / 4802.024 ms |

The original 240 still makes 257 MobileCLIP calls, 497 NudeNet wrapper calls with 215 exact-input repeats, and 240 primary detector calls. New face coverage did not increase crop-model calls on that corpus. CPU scores and durations must not be conflated with a deployment throughput guarantee.

## Follow-up design, not yet validated

Two general refinements follow from the measured failures, without modifying thresholds or sample labels:

1. Preserve the original trained center fit unless an actually detected face fully inside the crop would lose pixels. Full-crop padding should correct measured information loss, rather than transform a faceless edge region. Existing per-crop NudeNet face geometry may need to be available before CLIP; exact-tensor reuse can avoid repeating that model execution within its byte bound.
2. Keep the bounded first twelve inspections when more people exist. An ALLOW decision still requires complete coverage. A valid positive blocking decision from an inspected person or nudity detection is sufficient to blur the whole image; additional uninspected people do not invalidate that positive evidence. Explicit flags must distinguish complete allow evidence from sufficient positive block evidence, without claiming that all people were inspected.

Any revised implementation must preserve these v1 results as failures, freeze its new rule before evaluation, rerun the original and two regression sets, and obtain a further independently frozen validation set. This report does not claim that the proposed refinements already pass.

## Receipts

- [v1 original 240](../../tools/filter-quality/evidence/coverage-holdout-20261128.json)
- [v1 unchanged first challenge](../../tools/filter-quality/evidence/coverage-challenge-20261128.json)
- [v1 newly frozen second challenge](../../tools/filter-quality/evidence/coverage-postfix-challenge-20261128.json)
- [Second source manifest](../../tools/filter-quality/corpus/independent-challenge-postfix-20261128.json)
- [First challenge and initial failures](INDEPENDENT_CHALLENGE_2026-11-28.md)

No production deployment, new GPU spending or model/policy retuning was performed by this lane.
