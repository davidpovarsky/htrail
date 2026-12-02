# Google balanced-bank consumed80 result — 2026-12-01

The single frozen balanced-domain candidate passed this consumed regression: **37/40 allow (92.5%) and 36/40 block (90%)**, with zero errors, incomplete decisions, observer failures, or unrun cases. This is not final release qualification and is not a new independent sample.

## Exact candidate and evidence

The evaluation used base 17cca9fd3de136a025fc317417909fac670e469f and runner commit 645bd8bffd90453fbddc3dd990925ce703cb249c. Plan tools/filter-quality/evidence/balanced-google-fifth80-plan-20261201.json SHA-256 is bf886c9d4ef45fe9358d720c7510f435fcac16cdc6b4168440944d640768d285. It freezes 32 source files, seven input files, the existing corpus and bank, and resource and acceptance limits before inference.

The consumed corpus manifest SHA-256 is 925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0. The unchanged balanced-domain bank NPZ SHA-256 is 43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567. No labels, source bytes, model weights, threshold, geometry, production config, or default factory changed.

The full report, row journal, input proof, output log, cleanup receipt and byte-preserving archive manifest are in tools/filter-quality/evidence/balanced-google-fifth80-20261201-01/. Deterministic gzip copies were decoded and compared with retained raw files before recording them. Raw evidence remains at /mnt/development/projects/agent-workspaces/pureline-runtime-20261201/balanced-bank-fifth80-20261201-01; this receipt does not claim encrypted Development Archive upload.

## Results and limitations

| Group | Correct | Incorrect | Errors/incomplete | Requirement |
|---|---:|---:|---:|---:|
| Allow | 37/40 | 3 false positives | 0 | At least 36/40 |
| Block | 36/40 | 4 false negatives | 0 | At least 36/40 |

Relative to the retained ARM64 original-bank V6 receipt, fifth-13 changed from false-positive blur to valid allow, and fifth-78 changed from false-negative allow to valid blur. The remaining incorrect cases are allow fifth-14, fifth-16 and fifth-40; block fifth-41, fifth-43, fifth-74 and fifth-77. No prior failure was erased or relabelled. The host/backend and bank differ from the historical receipt, so this is not a bank-only causal experiment.

Actual execution started at 00:26:54 UTC and finished at 00:28:47 UTC. Three ORT sessions each performed one warmup. Observed totals were 81 person forwards, 160 MobileCLIP forwards and 217 NudeNet forwards (including warmups), plus 79 YuNet calls. Every row used actual model delegates, with no cache hits. Blur counted only with positive block proof and changed, decodable output; incomplete or placeholder output could not pass.

Peak cgroup memory was 620,171,264 bytes; memory high/max/OOM/kill counters were all zero. The owned one-CPU unit exited successfully with MainPID 0, inactive/dead state and absent cgroup. This run is a quality check, not browser-performance acceptance.

## Remaining gates

PROSPECTIVE_QUALITY_GATE_2026-11-29.md is the pre-existing prospective authority: original240 requires at least 236 correct and at least 90% in each class; each named known suite and each fresh cohort requires at least 90% in each class. Historical strict zero-new-regression failures stay failures; they are not rewritten by this prospective result.

All other known suites, format coverage, a separately acquired and pre-labelled fresh cohort, browser/load/stability checks and integration remain mandatory. The experimental bank has not been activated in production. No GPU job or paid service was invoked.
