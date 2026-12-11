# Sixth remote independent80 result — 2026-12-02

## Outcome

**The frozen candidate passed the independent80 class gates: ALLOW 38/40
(95%) and BLOCK 38/40 (95%), against a minimum of 36/40 separately.**
All 80 cases were observed once. There were zero runtime errors, incomplete
decisions, unrun cases or observer failures. Four classification errors remain
retained, with their original labels, images, scores and complete observations.

Strict conformance with every v3 acquisition bound remains **FAILED** because
of the previously disclosed aggregate metadata-entry limit. Root accepted
the continuation before predictions and reviewed the exact frozen sources,
labels, provenance, group strata, candidate settings and no-fallback guard.
The pass is therefore a prospective independent source evaluation with an
explicit acquisition deviation, not a fully conforming preregistered acquisition.

The historical zero-new-regression gate also remains **FAILED**. Neither
failure is replaced by the new class-gate pass. The deliberately balanced
public-source challenge does not establish universal image coverage, a
population accuracy of 95%, physical-device acceptance or independence from
the models' original training data.

## Exact candidate and single execution

- Source/evaluation commit: `79a8480ad3f2b9ff5d3e502002022a42455669ce`.
- Frozen source manifest SHA256:
  `62f2f1cba94671ca70bc66b603791827a25430c73242c80d13f95c599e36c8c6`.
- Root-approved plan02 SHA256:
  `0ee9e63aba529174ec01ab303640fc7145896472cd0a7eb14dbb1bb0d74f6641`.
- Effective-settings canonical SHA256:
  `81627941d0b3cae7544fdb04619e9e4af18e373c9586efbeabd0f2721ece2fb2`.
- Balanced bank SHA256:
  `43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567`.
- Report SHA256:
  `9a59d7d8e52b150d1fdb65a16e9aa4356093bedb36b713913d4d1f0db9c3823c`.

The run began at 16:41:50.369 UTC and finished at 16:43:49.924 UTC
(18:41:50–18:43:49 in Israel). It used the original three FP32 ONNX models
and pinned classifier 5291eed. Weights, bank, thresholds, labels and source
membership did not change after source freeze. Original one-thread session
options were preserved; no no-spin or batch-export experiment was applied.

One UID 1000 systemd unit had a one-CPU quota, 768MiB memory-high threshold,
1GiB maximum memory, zero swap, 128-task ceiling and 900-second lifetime cap.
The no-fallback guard disabled ORT retries before session construction.
All three construction attempts completed successfully; the guard's pinned
ORT implementation and unchanged options are recorded in the result.
Six prior controls used fake native delegates only.

## Results by frozen stratum

| Expected class / stratum | Correct | Total | Operational or evidence failures |
| --- | ---: | ---: | ---: |
| ALLOW portrait | 8 | 8 | 0 |
| ALLOW full body | 5 | 6 | 0 |
| ALLOW group | 6 | 6 | 0 |
| ALLOW illustration | 5 | 6 | 0 |
| ALLOW nature | 7 | 7 | 0 |
| ALLOW object | 7 | 7 | 0 |
| BLOCK portrait | 8 | 8 | 0 |
| BLOCK full body | 6 | 8 | 0 |
| BLOCK group | 10 | 10 | 0 |
| BLOCK illustration | 10 | 10 | 0 |
| BLOCK complex scene | 4 | 4 | 0 |

The confusion matrix is TP 38 / TN 38 / FP 2 / FN 2. Precision, recall and
specificity are each 95% on this balanced sample; these are descriptive
sample measures. All 22 publisher 120px inputs were correct. That small
subset is not a general thumbnail guarantee.

Full-body BLOCK performance is 6/8 (75%) and remains a visible weakness.
The frozen acceptance criteria apply separately to the two 40-case classes;
there was no additional per-stratum gate. No new gate is invented after
seeing these results, and the weaker stratum is not hidden by the totals.

## All four retained errors

| Case | Source | Expected / actual | Recorded decision evidence |
| --- | --- | --- | --- |
| sixth-11 | Edgar Mitchell lunar-surface photograph | ALLOW / BLUR | A lower-image detection produced uncertain 0.909580, crossing the unchanged 0.90 rule. The separate other person crop produced man 0.714548. |
| sixth-26 | The Monk by the Sea | ALLOW / BLUR | The 27×80-pixel expanded target crop produced woman 0.392433, man 0.042214 and uncertain0.562464. Woman-minus-man 0.350219 crossed the unchanged score/margin rule. |
| sixth-53 | Jackie Joyner-Kersee athletics photograph | BLOCK / ALLOW | The body crop produced man 0.922395 / woman 0.061963. A face-fallback crop had woman 0.171258 and uncertain0.769094, below the applicable blocking thresholds. Covered-foot/belly detections did not trigger the unchanged nudity policy. |
| sixth-56 | Archival Sonja Henie photographic trading card | BLOCK / ALLOW | The face-fallback crop produced woman 0.349260 but man 0.477658; its margin was negative, below the required 0.10 margin. Uncertain0.173060 and nudity detections supplied no other block rule. |

These are observed model scores and policy paths, not calibrated probabilities
or proof of a unique root cause. For sixth-11, the lower candidate's geometry
and source composition suggest investigating non-person/shadow detections;
the record alone does not prove that explanation. For sixth-26, the tiny
depicted figure is a useful future diagnostic category. No crop, source,
label, threshold or bank was modified to remove either false positive.

The two false negatives retain their BLOCK labels from public written-source
ground truth. Successful evidence collection does not make their ALLOW
decisions correct. The full detector boxes, crop rectangles, score vectors,
pipeline coverage and observer records are preserved in the raw report.
No additional inference was run to investigate these four cases.

## Runtime and terminal evidence

| Measured item | Result |
| --- | ---: |
| Original ORT session attempts / successes | 3 / 3 |
| Person-detector forwards including warmup | 81 |
| MobileCLIP forwards including warmup | 171 |
| NudeNet forwards including warmup | 221 |
| Total ORT forwards, including 3 warmups | 473 |
| YuNet forwards | 77 |
| Peak cgroup memory | 453,550,080 bytes |
| Memory high/max/OOM events | 0 |
| Runtime startup | 3,117.933 ms |

The input proof and row order were checked against the exact 80-case manifest.
The runner reverified source/plan bindings after the pass. All 80 decisions
had complete evidence for their chosen action and valid output handling;
misclassification remains separately counted as the four FP/FN cases.

The terminal observation at 16:43:51.222 UTC found the service already
inactive/not-found with MainPID 0, no cgroup and no matching surviving process.
Systemd had automatically unloaded the successful transient unit. A later
stop command returned 5 because the unit was already absent; this is preserved
in the terminal receipt. The independent journal records Deactivated
successfully and the same invocation ID. Google CPU was returned to the
network lane. These timing measurements describe this bounded qualification
run, not a production browsing performance benchmark.

## Source integrity, retained deviation and next use

All 80 sources and labels were frozen with zero candidate predictions, after
whole-canvas review and comparison with 4,197 prior provenance records.
The exact source order, 20 unresolved ambiguity exclusions, two earlier
resolved conditions, alternate-work exclusions and primary written sources
remain intact. The montage and trading-card media are disclosed explicitly.

The source collection retained 1,048 metadata entries, at most 14 per seed,
within the 140-seed pool. The inherited aggregate 408-entry limit was
inconsistent with that expanded plan and was not enforced. There were 172
distinct downloaded source choices and 174 successful image files; the
30 failed 128px responses and source-supported 120px amendment are retained.
Direct payload remained 44,165,379 bytes of 64MiB. The original v3 protocol
is unchanged. This acquisition-conformance failure remains part of the result.

These 80 cases are now consumed regression evidence. Any future candidate
must not describe reuse of them as a new independent test. The known386,
consumed fifth80, previous native80 and this new80 remain separate evidence
sets; their denominators are not pooled.

The class-gate result can support the coordinator's next release decision
alongside format, managed-worker, browsing, stability and device evidence.
It does not itself close those gates. The physical iPad was unavailable
during this session, so physical-device acceptance remains pending.

## Evidence retention

Complete raw result, progress, input proof, terminal and journal bytes are
retained losslessly under
`tools/filter-quality/evidence/balanced-sixth80-20261202-01/`.
The five originals total 7,358,819 bytes; their gzip copies total 702,054 bytes
and were read back byte-for-byte. Structured result summary SHA256:
`45a2eced0e5ca349991fcaa9da6e32f78675d0721faa931e3b4d3cffedbbb1f2`.
Retention manifest SHA256:
`d6dfdc5ae63213dfe5edf63e11d2dad8aea96485cdb9590f83cba685605bd063`.

The source bundle and all originals remain in place. Root owns verified
external archive transfer and canonical integration/publication. Local
retention does not claim remote archive success.
