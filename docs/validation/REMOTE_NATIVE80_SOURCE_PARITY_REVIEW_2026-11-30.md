# Retained remote/native80 parity review — 30 November 2026

## Finding

The two completed runs agree on **77 of 80 normalized ALLOW/BLOCK decisions**. They differ on fifth-13, fifth-74 and fifth-78. The review found no demonstrated arithmetic, threshold-comparison or policy-dispatch defect that explains these differences and can be repaired without changing the evaluated model/detector/policy candidate.

This was an offline comparison of existing reports and frozen source. No image was decoded, no model session or forward was created, no prompt bank/threshold/label changed, and neither run was repeated. Remote80 remains failed at ALLOW36/40 and BLOCK35/40. Native80 passed its separate direct-product criterion at37/40 in each class. Its result does not qualify the remote route.

Both reports have exactly the same80 IDs, source-byte hashes and labels, bound to corpus revision2 SHA256 `925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0`. Remote report SHA256 is `f54ce019980f02f052de36705bd0bfd53e90d7321fa2aa5f2587f279eb7d70c4`; native report SHA256 is `edcbecb04f68e064bca05bbdde0eccd3c00b5c5e48dc72664599924ad3b7f8f0`.

## What differs between the implementations

| Layer | Remote original FP32 | Native frozen source46efe772 |
| --- | --- | --- |
| MobileCLIP prototypes | Original bank26307bbc… | Balanced-domain bank98d2860b… |
| Image inference backend | Original FP32 ONNX / ORT CPU | CoreML CPU image encoder |
| Actual-person woman threshold | 0.20 | 0.42 |
| Face-fallback woman threshold | 0.20 | 0.48 |
| Other MobileCLIP boundaries | Woman margin0.10; high-score0.70; uncertainty0.90; whole-scene woman0.58 | Same numeric boundaries |
| Person/face proposals | YOLOX plus YuNet | Vision bodies/faces plus supplemental YOLOX |
| Decode maximum | 1536 pixels;4,194,304 total pixels | 2048 pixels;12,000,000 total pixels |
| Positive output | Strong blurred raster | Exact fixed527-byte SVG |
| Positive short circuit | Remote complete-evidence wrapper and original pipeline | Native may stop after sufficient positive evidence |

The two woman thresholds differ intentionally in the frozen configurations. They are not a missing calibration application discovered by this review. Native's stricter thresholds cannot explain why it blocks fifth-74/78 while remote allows them when the underlying scores and regions are held fixed.

There is also a source-level policy-scope difference: native's common MobileCLIP predicate includes uncertainty for a whole-image fallback, whereas remote migrates whole-scene evidence out of the actual-person list and does not treat scene uncertainty alone as detected-person evidence. It does not explain the three observed differences: fifth-13 and78 use actual-person/face evidence remotely, and fifth-74's scene uncertainty is only0.0212171.

## The three differing observations

| Input | Remote observation | Native retained observation | What follows |
| --- | --- | --- | --- |
| fifth-13, expected ALLOW | Two YOLOX regions. Second region uncertainty0.9085666 triggers unchanged0.90 rule; BLUR. Woman maximum0.0025378. One shifted face-preserved crop and one body-preserved crop. | Two regions and two MobileCLIP calls; same aggregate geometry counts. Complete ALLOW, woman maximum0.0122853. | Remote comparison is correct. Native's predicate would also block uncertainty≥0.90, so the actual evidence differs. Aggregate counts do not prove identical region boxes, pixels, embeddings or scores. |
| fifth-74, expected BLOCK | YOLOX returns no region and YuNet returns no row. The required whole-scene probe runs once: woman0.0137447, man0.00809975, uncertainty0.0212171, notPerson0.9569384; complete ALLOW. | One person region and one face-preserved/shifted crop; woman0.9594166 produces sufficient positive BLOCK. | The remote fallback was executed; this is not a skipped empty-person branch. Detectors/crop selection already differ before the classification evidence. Native's public result does not identify the precise proposal source or expose its crop tensor. |
| fifth-78, expected BLOCK | YOLOX empty; YuNet finds one face at0.7705616. Face crop woman0.19951777, man0.08438355, uncertainty0.71606678; ALLOW. | One region/one face-preserved shifted crop; woman0.8139711 produces positive BLOCK. | Remote score is0.0004822284 below its0.20 boundary and is correctly compared without rounding. Native score also clears the independent0.70 high-score rule. Raising remote thresholds to native values cannot repair this miss on the recorded vector. |

The native74/78 coverage reports list an unfinished full-image NudeNet stage because the actual pipeline short-circuits on a sufficient positive MobileCLIP result. Both have `blockEvidenceSufficient=true`, exact protected-output identity and `validPositiveBlock=true`. They were not counted as correct merely because a failure placeholder was returned.

The native report does not retain full per-person classification vectors, exact crop boxes, pixel/tensor hashes or image embeddings for these cases. The remote observer does. Therefore no matched-input ONNX/CoreML numerical-parity claim, detector attribution, or bank-only causal claim is possible from this pair of receipts. The presence of DEBUG recorder calls in source does not mean those records were captured by this frozen test.

All six common failures remain: false positives14,16,40 and false negatives41,43,77. The review did not remove their labels, count shared errors as success, or infer improvement on them.

## Balanced-domain history and current prospective criteria

The previous remote balanced-domain experiment used NPZ SHA256 `43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567`. It met the reused sets' numerical per-class floors but introduced the retained `postfix-29` false negative and was rejected for remote activation. Its original-bank uncertainty0.970291 fell to0.826890 under the experimental prototypes, without an alternative positive rule. That historical rejection is preserved in [BALANCED_DOMAIN_REPLAY_RESULT_2026-11-28.md](BALANCED_DOMAIN_REPLAY_RESULT_2026-11-28.md).

The newer native80 protocol declares a prospective36/40-per-class criterion for its already frozen native candidate and explicitly preserves known315's earlier zero-new-regression failure as separate evidence. This explains how a later, differently scoped native pass can coexist with a historical regression failure. It does not rewrite the old result, approve the remote experimental bank, or supply remote80 results for that bank.

A future root decision to reconsider the already frozen remote balanced-domain bank would be a new candidate/evaluation decision, not a source-parity bug fix. The remote80 run used the original bank; it provides no predictions for a different bank. These80 observations are now consumed for later candidate selection, so another pass cannot be described as new prospective evidence. No new candidate, experiment, activation or gate change is proposed by this review.

## Artifacts and evidence limits

`tools/filter-quality/evidence/remote-native80-source-review-20261130/review.json` retains all80 paired decision summaries, exact mismatches, the three complete retained native rows, relevant remote scores/detector facts and frozen source hashes. It contains no newly generated model observation.

Primary reports are [FROZEN_NATIVE80_RESULT_2026-11-30.md](FROZEN_NATIVE80_RESULT_2026-11-30.md), [FROZEN_NATIVE80_PROTOCOL_2026-11-30.md](FROZEN_NATIVE80_PROTOCOL_2026-11-30.md), and the original remote80 report under `tools/filter-quality/evidence/fifth80-remote-20261130/result/`. The numerical/format/performance, transport, physical-iPad and release gates remain separate.
