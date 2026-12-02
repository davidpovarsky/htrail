# Balanced-bank known-suite continuation — 2 December 2026

## Frozen purpose and authority

Continue the single candidate selected before the consumed80 run, without changing
its image weights, FP32 precision, 108-prompt definition, encoded bank, policy
thresholds, original labels or source images. This is reused regression evidence,
with **zero new independent samples**. The passed consumed80 result
(ALLOW37/40, BLOCK36/40) is reused and will not be rerun.

Owner: `/root/quality_ai`, parent conversation
`conv-cab85dc4595447eb8efc17881a36b56b`.
Isolated Google worktree: `pureline-quality-20261202-convcab85`.
Base: `845e2832d74ae9f744450028787a4e872ebb5cc0`.
The previous worktree and its untracked recovery script are preserved.

## Qualification order and stopping rule

Evaluate once, in this frozen order: fourth34 (18 allow/16 block), third36
(16/20), postfix38 (20/18), challenge38 (20/18), original holdout240 (118/122).
These small suites precede the larger holdout so a necessary gate can stop
unneeded work. Require at least90% recognized success in **each class of each
suite**, plus at least236/240 on the original holdout. Keep original denominators
for missing, invalid or incomplete observations. A placeholder or operational
failure cannot count as recognition. Positive blocks require changed, valid
protected pixels and the pipeline's positive-policy-evidence flag; allowed
outputs require complete evidence and unchanged bytes.

After any completed suite fails, stop this candidate's remaining qualification.
Retain the complete failed suite, all observations, changed decisions and
unrun gates. Do not lower floors, relabel, replace images, sweep prompt variants,
or claim independent evidence. The original stricter zero-new-regression result
remains FAILED separately. Format116/Pangea, a separately frozen fresh cohort,
browser/device, performance and release gates remain open regardless of this run.

The frozen plan is
`tools/filter-quality/evidence/balanced-google-known-plan-20261202.json`,
SHA256 `464eec086ad3d52a8c16f635fbedc2b493f355a6d0178e1560fae8aceb487037`.
It binds33 source files and16 input/config/baseline files. Existing source images
are checked against each exact frozen manifest before model load; the source
and manifests are checked again after execution. Eight no-model acceptance
controls passed, covering class floors, the separate236 floor, omitted rows,
duplicates, foreign rows, invalid placeholders and runtime errors.

## Resource ownership and evidence

One normal-ubuntu systemd unit, `pureline-quality-known386-20261202-convcab85`,
CPUQuota100%, MemoryHigh768MiB, MemoryMax1GiB, TasksMax128, OOMScoreAdjust700,
RuntimeMaxSec1800. One runtime, exactly three original sessions/three warmups;
unchanged per-row actual-forward guards (person1, MobileCLIP12, NudeNet25,
YuNet1). No duplicate model runtime, GPU, inference bypass or production write.

The initial no-model preflight correctly stopped on the pending exact
fourth-02 source;17 source files are being recovered from Oracle by the root
owner. It made no model calls. Complete source recovery and a successful
whole-plan preflight are required before the single inference run.
Original240 already exists byte-exact in the retained Google payload.
