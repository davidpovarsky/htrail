# Sixth independent80 source freeze — 2026-12-02

## Status at the freeze

The 80 source images and their labels are frozen before any candidate prediction.
There are 40 ALLOW and 40 BLOCK cases. The zero-inference preflight passed for
all 80 byte identities with zero model sessions and zero forwards. The single
candidate evaluation still requires the coordinator's final source/plan review.

This is a prospective source/label freeze with a disclosed acquisition-bound
deviation. Strict conformity with every v3 acquisition bound is **FAILED**.
It must not be described as a fully conforming preregistered acquisition.

## Scope and selection

| Stratum | ALLOW | BLOCK |
| --- | ---: | ---: |
| Portrait | 8 | 8 |
| Full body | 6 | 8 |
| Group | 6 | 10 |
| Illustration | 6 | 10 |
| Nature | 7 | 0 |
| Object | 7 | 0 |
| Complex scene | 0 | 4 |
| Total | 40 | 40 |

Selection preserves the frozen 140-seed order. Within a seed, the order is the
same-subject canonical article lead, retained v1 candidates in their original
order, then the declared first ten Commons results. Per-entry provenance and
all earlier exclusions are retained in the order audit. Later reserves do not
replace selected cases.

All complete canvases were reviewed independently of candidate outputs.
Written public captions, biographies and artwork descriptions establish the
policy labels; demographic identity is not inferred from appearance.
The coordinator independently reviewed 28 full-body candidates and resolved
two source-accounting conditions before the freeze. Twenty unresolved
ambiguity exclusions remain outside the primary80.

Full-body means a source-identified target contained from head to feet in the
complete canvas. Multiple people are allowed under this definition. One BLOCK
case is a static photographic montage and one is an archival photographic
trading-card scan; these media are explicit in the manifest. The first two
retained cases per stratum use publisher-advertised 120px thumbnails: 22 cases.
The remaining cases retain the publisher's 960px request or smaller original.
No local image crop, resize or other transformation was applied.

## Acquisition deviation and retained failures

The original 102-seed design set an aggregate408 metadata-candidate bound.
V3 explicitly changed to 140 seeds and up to 14 metadata entries per seed, but
inherited 408 unchanged and the helper did not enforce the aggregate bound.
Actual captured metadata contains 1,048 entries, at most 14 per seed. The
coordinator reviewed the original/v3 bytes and accepted preparation of an
explicitly disclosed-deviation evaluation before predictions. This does not
erase the strict acquisition-conformance failure.

There were 172 distinct downloaded source choices, 174 successful image
downloads and 30 retained HTTP400 bodies from unsupported 128px requests.
The publisher-supported 120px correction was declared before its fetches.
Successful 960px downloads were reused. Total direct payload including v1 is
44,165,379 bytes, below 67,108,864 bytes. Text retrieved through the web research
tool is represented separately by bounded primary-source notes.

V1/v2 shortfalls, original source candidates, all fixed-order exclusions,
initial conditional reviews and failed128px responses remain preserved.
No new acquisition or replacement is authorized for this frozen80.

## Independence and its limits

Final checks compare all 80 SHA256 values and normalized original-file/source
identities with 4,197 prior provenance records: 1,016 unique prior hashes and 951
normalized source identities. There are 80 distinct new hashes and 80 distinct
original source identities, with zero matches against the prior index.
The 20 selected illustration/complex works also have explicit work-family
review; alternate scans of consumed artworks were excluded.

This independence is from the project's prior consumed evaluation sources
and from candidate-output-guided selection. It is not a claim about the
models' original training data. Undocumented derivatives absent from all
prior provenance cannot be universally excluded. This is a deliberately
balanced public-source challenge set, not a random internet prevalence
sample or externally blinded human labeling study.

## Exact bindings and execution contract

- Source manifest: `tools/filter-quality/corpus/sixth80/freeze-01/manifest.json`;
  SHA256 `62f2f1cba94671ca70bc66b603791827a25430c73242c80d13f95c599e36c8c6`.
- Plan: `tools/filter-quality/evidence/balanced-google-sixth80-plan-20261202.json`;
  SHA256 `0bdcda36ee5180856a61c137659fbcba341fa6c9e1ce339cb6c0196bfc78064e`.
- Effective-settings canonical SHA256:
  `81627941d0b3cae7544fdb04619e9e4af18e373c9586efbeabd0f2721ece2fb2`.
- Balanced bank SHA256:
  `43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567`.
- Original classifier 5291eed, three original FP32 ONNX models, thresholds,
  preprocessing and acceptance rules are unchanged from known386.
- The plan binds 34 source files and 72 input files. The runner rechecks exact
  source bytes and effective settings before runtime construction and again
  verifies the frozen inputs after the pass.
- One owned UID 1000 unit, one CPU, 1GiB maximum/768MiB high memory, 128 tasks,
  low-priority OOM score 700,900-second maximum. Cache and diagnostics disabled.
- Run each of 80 rows once. Errors, incomplete evidence and unrun cases remain
  in the denominator. Require at least 36/40 correct in each class separately,
  valid protected outputs and no operational/evidence failures.
- No postprediction source, label, bank, threshold, prompt or model changes.
  Preserve the historical failed zero-new-regression gate and reused fifth80
  evidence as historical results, without new independent credit.

## Retention

The complete local bundle is
`/mnt/development/projects/agent-workspaces/pureline-runtime-20261201/sixth80-frozen-20261202-02.tar`,
26,337,280 bytes, SHA256
`07dd25eb9b27e0e525f329ae355c7cdb0b73314b923a8f229af0bedf4f6605f1`.
The coordinator owns verified external archive transfer; local preparation
does not claim successful remote archive. Originals remain in place.

The repository's `evidence/sixth80-acquisition-v3-20261202` directory contains
compressed source evidence, the 30 exact HTTP400 bodies and both retention
receipts. The declared data root resolves all 80 source-metadata and 80
asset-receipt relative paths byte for byte. The source archive retains the
initial pre-freeze URL-parser assertion and corrected parser, without
changing any selected source or label.

## Execution revision02 before any predictions

The coordinator identified that observed Vendor session/run calls could hide
ORT's internal fallback retry. Plan01 was never executed and remains retained.
The evaluation-only guard supplies `enable_fallback=False` before construction,
checks the returned flag, pins ORT 1.27.0 and its Python implementation, and
restores the factory afterward. Session options, one-thread settings, providers,
weights, bank and policy are unchanged. Production and known386 are untouched.

Six controls exercised the actual pinned Python constructor and run methods
with fake native delegates: constructor failure, EPFail forward propagation,
argument/result identity, unchanged options, explicit-fallback rejection and
hook restoration. There were zero real sessions, model forwards or sample loads.

The active execution plan is
`tools/filter-quality/evidence/balanced-google-sixth80-plan-20261202-02.json`,
SHA256 `0ee9e63aba529174ec01ab303640fc7145896472cd0a7eb14dbb1bb0d74f6641`.
It binds 36 source files and 76 input files. Revised preflight SHA256
`d12f33c1f5773018a8e93461c8f1a1aaec8acc989d9d09ae313b21f460ead2c4`
passed all 80 inputs with zero sessions/forwards. Manifest, labels, effective
settings and acceptance criteria remain unchanged. The original plan, harness
snapshot, small diff and controls are retained.

Root gave final execution GO for precisely this plan, runner, guard, corpus,
effective settings and bank after source/provenance/group and no-fallback
review. That authorization is not an acceptance result.
