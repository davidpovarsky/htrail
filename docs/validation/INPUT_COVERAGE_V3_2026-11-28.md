# Input coverage V3 regression — 2026-11-28

## Acceptance status: rejected for format accuracy and animation cost

V3 runtime ad694cd7d930ee711c714b475d17ce19a64b4812 combines the source-causal minimum-shift face crop correction with activation of the previously dormant remote wholeImageFallback source. The original240 and each reused expanded set meet their numerical class gates, but the broader116-format replay fails. This candidate is not accepted for deployment. All labels, denominators, previous failures, current false positives/negatives, and raw results are preserved; no threshold or label changed.

## Immutable corpus results

| Set | Count | TP | TN | FP | FN | Allow success | Block success | Use in V3 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Original holdout |240|122|115|3|0|97.46%|100%|Original regression,237/240=98.75% |
| First expanded |38|17|18|2|1|90%|94.44%|Reused regression,35/38 |
| Second expanded |38|18|18|2|0|90%|100%|Reused regression,36/38 |
| Third expanded |36|18|15|1|2|93.75%|90%|Reused regression,33/36 |

All four runs have zero model errors or incomplete decision proofs. The original240 preserves the predeclared TP>=121/TN>=115 floors.239/240 actions match the frozen original, with the prior false negative corrected. These results do not establish a new independent pass: the three expanded sets informed development after their first frozen evaluations. The raw harness's historical new-source field denotes each manifest's size; the effective new independent count for this V3 replay is zero.

First38 retains the hummingbird false positive and medieval Women in Science false negative, and introduces Coffee(challenge-15) as a new false positive. Its scene scores are woman .0028877,man .0080956,uncertain .9810106,notPerson .0080059, with no independently detected person and no NudeNet findings. The unchanged PolicyEngine nevertheless treats the synthetic whole-image inspection unit as a person for the .90 uncertainty rule.

Second38 retains The Who false positive and introduces postfix-30 (the frozen allowed source associated with the G20 seed) as an uncertainty .9782 false positive. Third36 fixes Simon&Garfunkel through minimum-shift geometry and the small Klimt Kiss through whole-image positive evidence. It retains Corrs and Primavera false negatives. Beach Boys remains a false positive against its unchanged frozen allow label, with the already disclosed gender-neutral BELLY_EXPOSED .7528>=.75 annotation conflict plus other findings. That label is not rewritten to improve the score.

## Format regression

| Group | Passed | Failed | V2 result |
|---|---:|---:|---:|
| Supplemental static/thumbnail formats |80/81|1|81/81 |
| SVG |23/31|8|31/31 |
| Animation controls |0/4|4|4/4 |
| Total |103/116|13|116/116 |

New static false positive: skimage-coffee.png. New allowed SVG false positives: wiki-svg-01,02,07,09,13,15,16,18. The three late-blocked GIF/APNG/WebP controls still return protected static replacements, but incorrectly stop after blocking their benign first frame. Their purpose was to prove examination reaches a later prohibited frame; therefore those tests remain failures, even though no original prohibited animation is emitted. The38-frame Pangea animation now raises AnimationInspectionError after18483.604ms because the added scene inference cannot finish all frames within the unchanged18s budget. Its V2 run inspected all38 frames in about6.8s.

This is a real regression, not a reason to weaken the test, skip frames, increase the timeout silently, remove uncertainty findings by known label, or claim that connected VPN status implies usable filtering.

## Resource measurements

| Run | Wall seconds | UserCPU seconds | PeakRSS MiB |
|---|---:|---:|---:|
| holdout | 242.09 | 227.92 | 410.83 |
| challenge | 94.74 | 85.89 | 438.58 |
| postfix-challenge | 106.26 | 86.83 | 442.37 |
| final-challenge | 91.45 | 80.01 | 447.41 |
| format-replay | 143.91 | 132.48 | 418.14 |

Original240 p50/p95 latency:881.782/1594.159ms. First38:1178.734/7787.201ms; second38:2046.480/9249.453ms; third36:1435.526/6963.748ms. Measurements were sequential in the reserved Oracle CPU slot with no competing actual model job from another lane. Lightweight source/protobuf/static data work continued; these are acceptance timings, not a randomized causal speed experiment. No GPU or production capacity changed.

## Harness correction and provenance

The first three expanded-set launch commands erroneously appended images to a root whose manifest paths already began with images/. They failed during source-hash preflight, before any model construction or output. The initial logs and job-progress file are retained. Only the corrected-root reruns produced the actual38/38/36 results above. No successful holdout or format run was repeated to conceal a result.

The active V3 worktree stayed unchanged at runtime-file level throughout all phases. V4 full-context padding was prepared in a separate worktree and is not part of these receipts. Original artifacts and all previous V1/V2 failures remain. The reserved inference slot was released after final process completion20:35:27.465UTC. The separately frozen fourth34-source corpus has no model outputs yet and remains held for final source-contract review.

## Next design issue, not an accepted fix

The literal upstream policy applies uncertainty to any people entry, including wholeImageFallback. Remote V2 never emitted this source; native already did. A proposed downstream evidence-type correction must represent a synthetic scene probe separately from an independently detected person, preserve all real-person/face uncertainty rules and all NudeNet thresholds, and explicitly document any behavioral scope change. It cannot be described as identical policy behavior. Any implementation requires focused proof/failure tests, original/format regressions, and the untouched34-source test after final freeze. Ambiguous unobserved women remain a documented detection limitation, not grounds to manufacture success.
