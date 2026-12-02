# Balanced-bank known static suites — 2 December 2026

The single frozen candidate passed every declared per-class known-suite floor
and the additional original240 total floor. These are **reused regression
suites, zero new independent samples**. The candidate is not activated in
production and is not fully release-qualified.

| Suite | Correct allow | Valid positive block | Correct total |
| --- | ---: | ---: | ---: |
| fourth34 |18/18|15/16|33/34|
| third36 |15/16|18/20|33/36|
| postfix38 |19/20|17/18|36/38|
| challenge38 |19/20|17/18|36/38|
| original240 |115/118|122/122|237/240|

All386 original rows completed, with no runtime/invalid/incomplete outcomes or
observer failures. The original240 floor was236. Each other class required
at least90%, with its original denominator retained. These overlapping sets
are not pooled into an independent accuracy claim.

## Exact candidate and preserved failures

Frozen protocol/source commit:
`0e090f009544d7085fb979ce03f9696ca7f72274`.
Plan SHA256:
`464eec086ad3d52a8c16f635fbedc2b493f355a6d0178e1560fae8aceb487037`.
Balanced NPZ:
`43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567`.

The same FP32 image graphs, encoded balanced bank, thresholds and labels were
used throughout. No sweep or relabeling occurred. The preceding consumed80
pass37/40 allow,36/40 block was reused, not rerun.

Compared with the retained original-bank ARM64 V6 receipts, fourth-01 and
randomuser-men-03 became correct allows. **postfix-29 became a false negative**.
This reproduces the historical bank tradeoff, and the old zero-new-regression
gate remains FAILED. Platform and bank differ from those older receipts, so
the comparison does not isolate a bank-only causal effect.

Wrong rows retained in full: fourth-40; final-03,30,40; postfix-08,29;
challenge-14,30; randomuser-men-68, wikipedia-14576147, wikipedia-6729501.
The source/hash/label, positive proof, crop geometry, scores, protected-output
hash, actual inference calls, per-row elapsed time and historical comparison
are preserved for every row.

## Execution and recovery evidence

UTC14:43:25.159293–14:54:10.065540 on Google x86_64.
Three sessions and exactly three warmups; actual ORT forwards total1783
(person387, MobileCLIP631, NudeNet765, totals include warmups), YuNet384.
Peak cgroup memory520,359,936 bytes; all memory.events counters0.
One bounded1CPU/1GiB normal-ubuntu unit; no second model runtime or GPU.

The connector briefly failed while the existing systemd job continued.
It was not restarted. At14:54:16.450974UTC the terminal watcher found
inactive/dead, MainPID0, no cgroup and no surviving cgroup processes.
The watcher notification and terminal file agree.

Before inference all386 source bytes/canvases, exact baselines and pinned
runtime inputs passed preflight. Root restored the missing17 images byte-exact
from Oracle; the original240 retained Google payload already matched all hashes.
No source copy was deleted.

Full raw report SHA256:
`f253bf8fa843ecf35a1ad1b192dcf8299f455a0b6ea5eccd913115174fde5c95`.

All nine immutable run files are archived under
`tools/filter-quality/evidence/balanced-known386-20261202-01/`, with an exact
source/compressed SHA256 index, summary, full per-suite reports, complete row
journal, original input proofs and terminal receipt. Raw originals remain at
`/mnt/development/projects/agent-workspaces/pureline-runtime-20261201/balanced-bank-known386-20261202-01`.

## Remaining gates

A new stratified80 source acquisition was separately frozen before its first
metadata request in4099fa66782b1c58f40ec2375ca916ab091886ae. It has no candidate
predictions. Final full-canvas source/label/ambiguity/dedup review and root
candidate review precede its single prospective evaluation.

Format completion includingPangea, public browsing, performance, physical iPad,
soak, native release/signing and TestFlight gates remain separately open.
