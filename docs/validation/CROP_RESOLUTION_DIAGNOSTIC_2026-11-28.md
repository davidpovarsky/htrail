# Bounded crop and thumbnail diagnosis — 2026-11-28

## Outcome

The bounded diagnostic finished in 22.55 seconds wall / 18.89 seconds user CPU, used 22 CLIP calls, and peaked at 434,000 KiB (423.83 MiB) RSS. Its predeclared limits were 120 seconds and 40 CLIP calls. The CPU slot was released at 19:53:42 UTC.

**No product/runtime file, threshold, label or policy changed. The broader independent gate remains failed.** These are known diagnostic cases, not new independent acceptance samples. The third 36-source receipt and all five errors remain unchanged.

The code and protocol were committed before inference as `b90ce02057cbc0cece0415a3a04d57c8e892a5c7`. The protocol hash is `db8e6ebe54908e5737a3efe01f6d5b296fab22b76fb6e4314230ae06fda9953d`; the script hash is `243d35247f604a3679a164e7620aec776a67f348ff7bdb6cab288d2fda1a0fb0`. The runtime under investigation remains V2 `b6e2dca22a0f02a13852c2d22837b174ea9fede4`.

## Frozen protocol

The ten source IDs were final-01/03/11/30/35/40, postfix-08, challenge-25, randomuser-men-03 and randomuser-women-03. The proposed women-77 control lacked an original-240 full-semantic record, so the first available frozen women-03 holdout record replaced it before execution. Each image and its prior receipt were verified by exact SHA256. Groundtruth was used to select known diagnostic failures/controls and was not changed.

The two questions were kept separate:

1. A single current YuNet face pass versus a single pass whose long side is normalized to 768, retaining the existing 0.65 confidence, 0.3 NMS, top-K 100, pixel budget and under-90 eligibility gate. Sources already at the same detector dimensions reused the identical pass.
2. At most the first two existing person crops per source, using a square translated the smallest distance from the existing center square that keeps all fully contained detected face pixels. If no such square fits, retain V2's full-crop padding. Square/faceless/already-visible-face crops keep the original input. At most two largest normalized-YuNet faces also received the existing face-fallback expansion and a selected-face-preserving square as diagnostic context inputs.

The independent face-context probe explicitly reports whether another face is also contained in that context. It does not assert that every context contains exactly one person. No diagnostic score overrides a product decision. Existing per-crop NudeNet face geometry was read from frozen records; no new NudeNet inference was used.

Five geometry-only controls passed before model execution: tall and wide minimum shifts, infeasible multi-face preservation falling back to padding, and unchanged faceless/already-visible-face inputs.

## Thumbnail resolution result

The primary YOLOX model already resizes small inputs to its configured 416×416 canvas. Generic resizing before the whole pipeline therefore does not resolve a missing primary upscaling step. YuNet currently uses `min(1,768/maxDimension)`, making its smaller-input behavior different.

| Source | Current YuNet faces | 768-normalized faces | Current detector ms | Normalized detector ms |
|---|---:|---:|---:|---:|
| final-30, Corrs concert thumbnail | 0 | 0 | 5.463 | 39.088 |
| final-35, Klimt Kiss thumbnail | 0 | 0 | 9.657 | 96.456 |
| final-40, Primavera thumbnail | 0 | 0 | 10.727 | 48.750 |
| challenge-25, Mamas & Papas thumbnail | 3 | 4 | 8.220 | 137.986 |
| randomuser-men-03 | 1 | 1 | 2.616 | 71.772 |
| randomuser-women-03 | 1 | 1 | 2.605 | 70.293 |

Upscaling did not recover a single face in the three new false negatives. It added a face only in an already correctly blocked group case, and increased detector time. **Blanket upscaling is not supported as a fix for the failed acceptance gate.** The sample is small and diagnostic; the measurements do not prove upscaling never helps other images.

## Representation and false-positive findings

The Simon & Garfunkel image has two actual detected faces inside its first primary person crop. V2's conditional whole-body padding preserves both faces but reduces their raster scale. A minimum-shift square retained their pixels at greater scale without adding a classifier call.

| Source/crop | Recorded V2 uncertain score | Minimum-shift uncertain score | Recorded V2 man score | Minimum-shift man score |
|---|---:|---:|---:|---:|
| final-01 person-1 | 0.900549 | 0.716310 | 0.064937 | 0.277709 |
| final-01 person-2 | 0.840870 | 0.453684 | 0.104383 | 0.534181 |

The first crop crossed below the unchanged uncertainty rule under this different input. This is a useful geometry hypothesis for general testing, not permission to suppress an existing positive result by looking at groundtruth. No full-corpus or fresh-set acceptance run exists for a shifted-square product candidate.

The faceless edge crop in randomuser-men-03 retained exactly the original scores, including uncertain 0.896491. The square women-03 control retained exactly woman 0.993751. These narrow controls verify the proposed transform's unchanged-input behavior.

The Who's false-positive primary crop remained woman 0.709445 under its unchanged center representation. Diagnostic face-context inputs yielded man scores 0.886095 and 0.902155. One of those contexts still contains two source faces. Only two of four detected faces were probed, so this is **not** proof that a complete per-face pipeline would allow the image correctly. It does show that classifier representation can materially change scores even with the same weights/prompts.

Minimum shift did not rescue the Corrs false negative: its one existing person crop remained classified man (0.609492), with woman 0.020727. The two small art cases still had no person crops. There is no evidence here for declaring those three misses fixed.

Any future per-face routing must record which actual face/crop was classified, retain all other required person evidence within the bounded inspection budget, and fail closed if required inputs are omitted. A second opinion cannot silently override the unchanged uncertainty or NudeNet rules. Any new product algorithm needs source-independent validation after its code/rules freeze, plus all existing regressions.

## Beach Boys: exact immutable-rule caveat

The original frozen final-03 annotation is allow. It remains counted as a false positive against that frozen label in all receipts. The pre-inference annotation treated a male shirtless group as allowed, but the existing configuration contains a **gender-neutral BELLY_EXPOSED threshold of 0.75**.

The merged exposed-belly confidence is 0.7527773976. It comes from the person-2 crop; the corresponding full-image score is 0.7264115810. The normalized top-left box is x=0.77633789, y=0.70577567, width=0.14276421, height=0.19922423, covering the rightmost man's exposed abdomen in the 960×658 source.

That evidence alone triggers the unchanged rule. Removing mistaken FEMALE_BREAST_EXPOSED labels or the spurious left-edge person crop's uncertain 0.921946 would still leave a policy block. Therefore this image must not be targeted for an allow by changing preprocessing to evade that rule.

The female-breast detections on male anatomy and the spurious partial-person detection remain model-error evidence. Annotation review is a separate provenance question; this report neither relabels nor removes the source. Third-set blocking success is independently only 17/20 (85%), so the annotation caveat cannot close the quality gate.

## Evidence and limits

- Frozen protocol: `tools/filter-quality/corpus/crop-resolution-diagnostic-plan-20261128.json`.
- Reproducible diagnostic: `tools/filter-quality/probe_crop_resolution.py`.
- Exact raw receipt: `tools/filter-quality/evidence/crop-resolution-diagnostic-20261128.json`, SHA256 `30a3d79f32eff88fa858075bbfe4a811395e295a41a6f7d0b9200cbf2ded8381`.
- Resource/hash sidecar: `tools/filter-quality/evidence/crop-resolution-diagnostic-resources-20261128.json`.
- Raw image assets, result, log and time receipt remain under `/srv/pureline-poc/quality-20261128`.

This diagnostic contains no browser, transport, native CoreML, service deployment or physical-device acceptance. The parent resumed its own browser/protocol/stability work after CPU release. The most concrete supported next investigation is preserving facial resolution and making multi-person classifier inputs explicit; a proven complete product fix has not yet been established.
