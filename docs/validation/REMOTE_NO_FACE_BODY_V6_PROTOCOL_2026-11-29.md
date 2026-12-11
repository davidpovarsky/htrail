# Remote no-face body aspect preservation — one prepared V6 candidate

## Why this change is justified

The single frozen public fourth34 run retained the actual detector/crop geometry and input hashes. Exact reconstruction proves that several narrow body crops with **no usable detected face** are subsequently center-squared by MobileCLIP. The fourth-05 left-edge body and fourth-30 narrow performer regions lose upper context in their actual 256-pixel inputs. This is an input-coverage limitation; it does not establish a new correct prediction or justify changing a model threshold.

Fourth-05 also contains real small background figures. The original allow label therefore has a disclosed source-annotation ambiguity, retained without changing the label or failure. Spatial nesting of detections/expanded crops is not person identity. This candidate does **not** remove or consolidate any detection. Fourth-01's current uncertainty and fourth-40's full-scene semantic miss remain separate unresolved cases.

## Exact rule

Only a crop whose frame provenance is `yoloPersonDetector` is eligible. The existing YuNet geometry and the existing early crop NudeNet face witnesses are collected as before. The same validity/containment filter used by the existing face-preserving helper determines whether any usable face remains.

For a non-square confirmed body with no usable fully-contained face, use the already established `ImageOps.pad` RGB, BICUBIC, centered black 256 × 256 transform. This preserves the entire selected source field of view at the fixed model resolution. It does not preserve every source pixel at original resolution and may reduce the apparent scale of a small subject; numerical/quality regression is therefore mandatory.

Known-face square positioning is unchanged: a centered face retains the original preprocessing; a clipped known face uses the existing minimum shift or existing padding when all faces cannot fit. Square inputs, faceFallback sources, whole-image scene semantics, legacy unscoped callers, all IDs, returned classifications and required-stage errors remain unchanged. The rule is based on source provenance and geometry, never IDs, file names, sites or known labels.

The existing early NudeNet request uses the original crop and remains in the same bounded memo/deadline scope. This candidate adds **zero model calls**, new detections, workers or sessions. It introduces no prompt/model/threshold/precision/thread changes. The only added image allocation is the bounded 256² RGB representation in the existing sequential crop path. Model input size remains unchanged.

## Code and evidence contract

Only `downstream/coverage_pipeline.py` changes product behavior. It adds `FrameGeometry.is_detected_body`, an opt-in argument to the existing pure geometry helper, and the additive `facelessBodyAspectPaddedCrops` counter. Coverage revision becomes `face-preserving-input-and-no-face-body-v6`. The decision-evidence completeness rules, positive-proof validation and scene/person boundary remain unchanged.

Candidate file SHA-256: `9c68e887c50cb5585e2ff23d250d50c7c75c052cb086cc8170c816abb0b34fe1`; baseline `9df4ca8c204b70095facf46f5e57823a8013c2511e3c7ca868afc8775bab3f8a`.

The 39 existing synthetic controls remain, with two descriptions/expectations explicitly updated for the newly authorized body behavior. Ten new controls cover tall/wide four-corner retention, exact unchanged single-call delegation and identity, known YuNet/NudeNet witnesses, other-source and square compatibility, invalid/uncontained witness handling, failure/cancellation propagation with cleared frame state, and additive metadata. They use synthetic images/mock models; they do not provide quality evidence. The original historical control receipts remain unchanged.

## Frozen regression proposal, not executed

The adjacent `evidence/no-face-body-v6-source-plan-20261129.json` describes **one candidate**, not a search. After source/controls review and a separate root CPU grant:

1. Replay the exact original240 (118 allow / 122 block).
2. Replay first38, second38, third36, and now-reused fourth34 with all unchanged source bytes, labels, membership and order.
3. Replay all116 format cases, retaining every distinct animation frame and the original18-second inspection bound.
4. Report separate per-class rates, every changed row, no new previously-correct-row errors, valid output proof, all incomplete/placeholder cases, source/config/model hashes, call counts, CPU/wall times and memory.
5. Preserve every result and stop on infrastructure/resource failure. A completed quality failure is not an infrastructure retry. No parameter sweep or alternate padding variant follows automatically.

The proposed direct replay uses one-CPU/1-GiB owned bounds, fresh disabled verdict caches, original FP32 models/bank and no simultaneous Oracle browser/model work. Actual commands require a pinned immutable full runtime and corpus preflight; the source plan deliberately does not pretend to be an execution receipt or session-count proof. The five static corpora total386 reused rows; per-frame maxima remain person1, CLIP12 and NudeNet25 plus YuNet1. Existing animation/SVG worker accounting must be attested before the execution grant.

V5 baselines remain separate: original237/240; first36/38; second37/38; third33/36; fourth31/34 with its allow-class failure; formats115/116 with Pangea open. All images and per-class denominators are retained. A later independent success claim requires a genuinely unseen, source-level defensibly labeled set frozen before predictions; no new sample is included or run by this preparation.

## Boundaries

This candidate does not solve the separate expanded-face ownership/multi-person crop limitation, native Vision partial coverage, HTML data/blob coverage, gallery queue deadlines, shared-host contention or long-animation runtime. Root/network own the corresponding native and inline work. No runtime_factory, pool/addon, Vendor, model asset, active server configuration, deployed release or TestFlight artifact is modified here.
