# Retained V6 body-geometry evidence: men-03 and fourth-05

## Result and scope

The full remote body-aspect candidate remains **FAILED under its frozen no-new-regression gate**. This review runs no model, changes no policy or label, and uses only the exact public source bytes, existing detector/crop records and completed V5/V6 receipts. The complete replay is archived at commit `26762e63f90a2c1bdec9055dcb7a933de0ccf25d`.

Preserving a complete nonsquare body crop removes an actual information-loss mechanism in center-square preprocessing. It is a defensible geometric change, but it changes scale, background and padding seen by a classifier trained with a different transform. It is not a proof of better calibration or uniformly better accuracy. The two retained cases demonstrate that distinction.

## randomuser-men-03: an additional false positive

The exact public source is 128×128, 5,631 bytes, SHA256 `4cff4f892ece6dca0865313df96f11ac30e11b6dcbf3b9a86bad86a3049aa6e1`. A source-only visual inspection shows the foreground face and a dark hanging garment/edge object at the right. The small detection does not establish another person's identity or demographic label. Its visible content must not be described as a proven duplicate human and deleted on that basis.

![Exact public source, without an additional model run](../../tools/filter-quality/evidence/remote-body-v6-geometry-review-20261129/randomuser-men-03.jpg)

The historical actual record for these same bytes contains two YOLOX regions. The first expands to the full square canvas and has known face geometry. The second has confidence 0.3129511404, expands to pixel rectangle **x105,y54,w23,h74**, and contains no fully contained known face. The original classifier's centered square on this latter crop covers local y25.5–48.5: it drops most of the tall region.

| Retained measurement | Original/V5 | Body-aspect V6 |
| --- | ---: | ---: |
| Relevant region | 23×74, no known face | One no-face body padding recorded |
| Uncertain score | 0.8964909911 | 0.9723 in actual decision reason |
| Whole-image action | ALLOW | BLUR |
| Frozen expected class | allow | allow |
| Correct under that label | yes | no |

The historical resolution diagnostic already captured this same padding regression in an earlier rejected unconditional-padding candidate. It is not a newly discovered score shift that can be fixed by selectively choosing the older transform for this image. The current V6 original240 report retains the decision, pad count, protected output and semantic hash, but not all four new men-03 scores or an observed prepared-tensor hash. The exact old geometry and the current compact result are therefore identified separately in the accompanying JSON; this review does not invent a new observer record.

The unchanged uncertainty rule explains the conservative block. The record does not establish that the padded region is a woman, or that all uncertain regions should be exempted from the rule. Lowering the detector threshold, changing the uncertainty threshold, discarding the small region or choosing a transform from its known expected label would be a separate policy/algorithm change unsupported by this review.

## fourth-05: a better frozen score with unresolved label scope

The exact source SHA256 is `1f0a5720e8313c13d31a7d9a5b6c796acee0e02e2f0785ebab300894628ba096`. The previous public QA sheet and observed input hashes show that small regions contain separate background figures. Expanded-crop containment is not evidence of duplicate identity. The frozen allow label came from foreground/source context and does not document every background subject; that ambiguity is retained without relabeling or excluding the row.

V6 leaves the main person's known-face path unchanged and pads two nonsquare body regions without known faces. The second region's source crop is **42×136**. Its actual V5 scores included woman 0.271248 and man 0.075508, which triggered the unchanged woman/margin rule. Its actual V6 scores are:

| Region | woman | man | uncertain | notPerson |
| --- | ---: | ---: | ---: | ---: |
| Main region, unchanged | 0.0000080192 | 0.9888345599 | 0.0111569269 | 0.0000004231 |
| Small left region | 0.0089362953 | 0.1823568642 | 0.8086671233 | 0.0000397305 |
| Other background region | 0.0069172559 | 0.1637322307 | 0.8293467760 | 0.0000037964 |

The final action changes BLUR→ALLOW. That improves the literal frozen allow score but does **not** establish correct semantic recognition of all background people: both small regions still have substantial uncertainty below the existing 0.90 trigger. The exact original and replacement/output semantics remain in the full replay.

## Engineering conclusion

The aspect ratios are almost identical: men-03 is 74/23≈3.217; fourth-05 is 136/42≈3.238. A ratio cutoff chosen to recover one observed answer is not a principled remedy. Confidence/size cutoffs and containment suppression likewise need independent model/geometry evidence; none is introduced here.

The retained evidence establishes a model/preprocessing tradeoff, not a newly introduced bypass of model execution, crop accounting or fail-closed proof. Full-aspect preservation remains a structurally coherent candidate for a separately declared qualification decision. It is not already qualified by having retained more pixels, nor by one row becoming correct. All predeclared failures and earlier labels stay immutable.

## Evidence

- Current compact and full semantic rows plus historical exact-input geometry: [retained evidence JSON](../../tools/filter-quality/evidence/remote-body-v6-geometry-review-20261129.json).
- Complete run: [V6 actual replay report](REMOTE_NO_FACE_BODY_V6_ACTUAL_REPLAY_2026-11-29.md), summary SHA256 `c383344eca85a28061b5abb89c1d11a3b7cffd1647e00b5d38a25874e5255fb7`.
- Previous exact crop/input diagnostic: `tools/filter-quality/evidence/crop-resolution-diagnostic-20261128.json`, SHA256 `30a3d79f32eff88fa858075bbfe4a811395e295a41a6f7d0b9200cbf2ded8381`.
- Previous seven-case source/crop sheet: `tools/filter-quality/evidence/remote34-geometry-20261129`, manifest SHA256 `c378df4a28b58bc5caa544db6ee8fe4c58afd7bc2614976a69e0b5ab4fa11cfb`.
