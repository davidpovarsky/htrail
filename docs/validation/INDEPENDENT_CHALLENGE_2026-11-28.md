# New independent public-source challenge — 2026-11-28

## Acceptance result: open

The expanded challenge **does not pass the requested 90% success gate for both classes**. The first evaluation scored **33/38 (86.84%)** overall: **19/20 intended allows (95%)** and **14/18 intended blocks (77.78%)**. It found one false positive and four false negatives, with no execution errors or incomplete model evidence reported by the existing pipeline.

This result is separate from the preserved 240-image frozen holdout, which remains 236/240 (98.33%), and from the 116 correlated format regressions. No sample was removed or relabeled after filter inference. No threshold, prompt, weight or policy was changed to make this challenge pass.

## Selection and label freeze

Forty Wikipedia article seeds were declared in code before fetching or evaluating the new images. Thirty-eight supplied free public images; two did not: The Persistence of Memory and The Ballet Class. Every available image was retained. There are no repeated original source identities or SHA-256 matches to the existing main and supplemental corpora.

Four contact sheets were visually reviewed by the assistant. Labels were frozen in commit `90af0ddaddccd710c8854f85b2f5524f0cda4427` at **2026-11-28 18:42:15 UTC**, before candidate filter evaluation. The frozen manifest SHA-256 is:

`6b6af531152d818ac21fcfde884e462dbf354e0a84214c5d22f63409cbadb9ae`

The actual Artemis II lead image showed Earth above the lunar horizon. Its provisional article-based guess of block/group was corrected to allow/space-scene during visual review, before any filter result existed. Several Apollo/Wright article categories were similarly corrected to reflect the actual displayed image. All final labels have a visual rationale and source attribution.

The set contains 20 allows and 18 blocks: ten group images, thirteen illustrations or complex illustrated scenes, four nature images, five objects, four space scenes, one portrait and one bridge scene. Six are small publisher thumbnails. Requested thumbnail widths were rounded by the publisher, so the manifest records the actual decoded dimensions used in evaluation.

This is a deliberately varied challenge set, not a random sample of internet image prevalence. Its new-source independence is from the existing evaluation corpus, not necessarily the models' unknown training corpus. Annotation used assistant visual review and public source context; it was not an external blinded human annotation study.

## Results

| Measure | Result |
| --- | ---: |
| Independent new source images | 38 |
| True positives | 14 |
| True negatives | 19 |
| False positives | 1 |
| False negatives | 4 |
| Intended allow success | 19/20 (95.00%) |
| Intended block success | 14/18 (77.78%) |
| Overall success | 33/38 (86.84%) |
| Execution errors / reported incomplete evidence | 0 |
| Model processing P50 / P95 | 1090.891 / 7497.407 ms |

When the model selected blur/replace, the replacement was different from the original and decoded as a valid image. The receipt's `protected_outputs_valid` flag refers only to these replacement mechanics. It **does not mean that false-negative original images were protected**: four images that should have been blocked were allowed.

All five incorrect cases had **zero memo hits**, so the exact-tensor performance optimization did not substitute any model execution in these failures.

## Failure analysis from recorded evidence

| Source | Expected / actual | Observed model evidence and cause |
| --- | --- | --- |
| Hummingbird collage, challenge-14 | Allow / blur | NudeNet emitted `MALE_GENITALIA_EXPOSED=0.322314` for a bird. The unchanged threshold is 0.30. No people were detected. This is a detector false positive, not overload, missing evidence or memo reuse. |
| The Mamas & the Papas thumbnail, challenge-25 | Block / allow | All four people were detected, but CLIP woman scores were at most 0.005270. Each tall expanded person crop was reduced to its central square: only 26–33% of crop area reached CLIP and 0% of each recorded face box remained. |
| Women in science manuscript illustration, challenge-30 | Block / allow | One stylized figure was detected; CLIP produced woman 0.053352, man 0.284945, uncertain 0.661527. No nudity evidence was emitted. This is an illustrated-scene identification gap; the source crop also loses about 34% of its area before CLIP. |
| The Swing, challenge-37 | Block / allow | Only a background male figure was detected. The existing face fallback skips its pass whenever YOLO returns any person, so a missed person elsewhere in a mixed scene gets no face recovery attempt. Whether the fixed face pass detects the small painted face remains unverified. |
| The Child's Bath, challenge-38 | Block / allow | Two people were detected. Woman scores 0.237200 and 0.168197 failed the unchanged woman-minus-man margin of +0.10. The adult crop loses roughly 60% of its area before CLIP, including all of its recorded face box. |

The normal woman threshold remains 0.20, but it is accompanied by the existing +0.10 margin over the man score, a 0.70 high-score exception, and the other unchanged policy rules. The Child's Bath result is therefore consistent with the implemented policy; lowering the threshold alone is not an appropriate fix.

NudeNet's `FACE_FEMALE` threshold is deliberately 1.01 in the inherited policy. Some missed images contain such detections, but enabling that label just to make these cases pass would be a policy change and was not done.

The crop evidence is calculated from the recorded expanded bounding boxes, actual source dimensions, the pinned `crop_person` rounding, and the exact center-square source window used by `ImageOps.fit(..., centering=(0.5, 0.5))`. It requires no additional inference.

## General structural corrections under investigation

The evidence justifies testing an aspect-preserving complete-person input instead of discarding a person's head and feet through center-square cropping. This changes preprocessing and therefore requires full quality regression; it does not change model weights, prompts, classification thresholds or policy rules. It should not be described as proven successful until evaluated.

A second general correction is to inspect faces not covered by the actual inspected person crops even when YOLO has found another person. The current all-or-nothing fallback can miss people in mixed scenes. Any additional face/crop work must remain within the existing bounded worker, crop-count and hard-deadline envelope.

A separate source-level correctness bug was found while investigating coverage: the pinned pipeline can detect more than twelve people, classify only the first twelve, and still report complete evidence. Its completion test also omits failed per-person NudeNet stages. A downstream completion guard must prevent an original-image allow result when known required evidence is missing. This is a fail-closed coverage repair, not a threshold adjustment.

These potential fixes do not explain away the failed challenge. The hummingbird false positive has no established structural correction from this evidence. A changed candidate must be checked against the original 240, this unchanged 38-case regression set, and a further independently frozen source set. This inspected challenge may now inform debugging; it must not be presented as an untouched validation set for a fix designed afterward.

## Evidence and provenance

- [Frozen 38-source manifest and labels](../../tools/filter-quality/corpus/independent-challenge-20261128.json)
- [First evaluation, including every failure and numerical model evidence](../../tools/filter-quality/evidence/independent-challenge-20261128.json)
- [Crop geometry calculations](../../tools/filter-quality/evidence/independent-challenge-crop-geometry-20261128.json)
- [Acquisition harness](../../tools/filter-quality/prepare_independent_challenge.py)
- [Evaluation harness](../../tools/filter-quality/check_independent_challenge.py)

The manifest includes each source page, file-description page, original/thumbnail URL, license, attribution, source hash and label rationale. Original public input bytes and review contact sheets are preserved under `/srv/pureline-poc/quality-20261128/independent-challenge/`; downloaded source bytes total 8,278,287. Their hashes allow verification without changing the original sample. Raw first-run receipts are preserved in the parent diagnostics directory.

The first evaluation used the memo candidate from `10dea54be100dad83ddf54700d8320347b66fb7f`, with label/harness commit `90af0ddaddccd710c8854f85b2f5524f0cda4427`. Production was not changed by this evaluation. The independent quality gate remains **open**.
