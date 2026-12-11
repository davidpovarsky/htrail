# Remote V5 continuation and resumed execution — 28 November 2026

## Source and owners

The frozen model/format worktree is /mnt/development/projects/pureline-performance-v5-20261128, HEAD7d24f151e2080dd9a3d1fa70b7a3c56aac9399f2. It was clean when read at21:23:33UTC. Twenty-seven direct-pipeline, harness and corpus-metadata blobs match the retrieved GitHub integration reference748a92a4259ed07b246f2be8a9a541abb097245f.

This attestation covers direct in-process model/format testing. Integrated queue/process recovery belongs to root/network. Root alone owns /mnt/development/projects/pureline-integration-20261128 on codex/pureline-integration-20261128 and its clean ancestor-checked fast-forward to the freshly read GitHub head. No force/reset or other worktree mutation is part of these commands.

## Outage and resume chronology

- During the outage, the continuation artifacts were prepared locally and were not executed.
- Root reported recovered SSH at21:17:09UTC, then direct SentinelX access.
- Root/network reported a global OOM at21:15:07UTC involving the production parent/two workers and an unknown-owner WPE process. Production auto-restarted once; no manual deployment or restart occurred. The network owner maintains the incident's canonical evidence. This later event must not be conflated with the user's earlier physical-test window.
- Root explicitly released the CPU slot after the network lane stopped its idle laboratory. No other Oracle browser/model job is authorized concurrently with this lane.
- At21:23:33UTC, the former static probe had no matching process or output directory; its connector notification remained finished/failed. It was not restarted.
- Attempt01 at21:24:23UTC stopped in preflight before any inference because the new worktree lacked an SVG dependency directory. Its537 integrity checks and failed environment check remain retained.
- An untracked dependency symlink in the owned worktree reuses the existing canonical SVG dependencies:284files,24,807,234bytes, tree identity d7a755a10393a4da9c1c782dd2bce0abfd2c2e3750300e10fd0f944a09597c3d. No installation, upgrade or vendor write occurred. The prepared plan called this symlink ignored, but the later Git status showed that the directory ignore pattern did not match a symlink; it is explicitly excluded from the commit. The exact prepared plan remains unchanged as historical execution input.
- Attempt02 passed all537 checks, then began the240-image phase at21:26:40.512UTC. Results are pending at this document's creation.

The existing historical results.jsonl body was now verified on Oracle:1,702,403bytes, Git blob139c3caf3c35e9e72a780256af66e728d7516a63, SHA256b2fba60eed5e76f7d04f61872b93fa819199f636dafd6a0e67db33f3605c7369. This closes the current Oracle retrieval limitation; it does not make the earlier empty GitHub connector response nonempty or prove received native copies.

## Exact continuation files

The machine-readable plan contains the exact argument arrays for all five sequential phases, their time bounds, source identities and output paths:

- tools/filter-quality/evidence/remote-v5-continuation-resume02-20261128.json
- tools/filter-quality/preflight_v5_continuation.py
- tools/filter-quality/run_v5_continuation.py

The uploaded immutable controls are under /srv/pureline-poc/quality-20261128/v5-continuation-inputs-02-20261128. Their SHA256 identities are:

| File | SHA256 |
| --- | --- |
| preflight_v5_continuation.py | 32afc8f5b00c6d866f0907eec8da658c2d9f9c03928a8127f1044222c3633846 |
| run_v5_continuation.py | a8ef999a2f1fe2cc415bcc8fade434656dd07aece6d2f336c63b84a08ec68040 |
| remote-v5-continuation-prepared-20261128.json in inputs02 | 6246bf33df24b1723009d5fd7bf31e7f4878a00e800bc509f12677d521a03842 |

The exact launch argv and timestamp are preserved in inputs02/launch-receipt.json. The launcher runs as chatgpt-agent inside pureline-v5-acceptance-20261128-02.service, and verifies actual cgroup CPU quota, memory high/max, task cap, OOM score and OOMPolicy before running models. It does not merely trust requested properties.

All output paths are new beneath /srv/pureline-poc/quality-20261128/v5-resume-02-20261128. Neither the launcher nor the harnesses overwrite earlier receipts. Each phase has a log, GNU-time resource receipt and JSON result; an append-only runner journal records start/finish events. A process timeout or incomplete receipt aborts later inference. A completed quality failure is retained while the remaining reused suites are measured.

## Ordered phases and acceptance

| Phase | Existing harness | Acceptance |
| --- | --- | --- |
| Original240 | check_model_format_regression.py --quality-only | All240; TP at least121 and TN at least115; no runtime errors or insufficient decision evidence. |
| Reused first38 | check_independent_challenge.py | Per-class success at least90%, complete evidence, valid protected outputs. |
| Reused second38 | check_independent_challenge.py | Same; no pooling with other sets. |
| Reused third36 | check_independent_challenge.py | Same; retain its original independent31/36 failure. |
| Formats116 | check_format_replay.py | All116; Pangea all38frames before unchanged original animation; GIF/APNG/WebP late-blocked cases must reach frame2 and return protected replacement. |

For the three challenge commands, --data is the corpus root, not its images child. The previous images/images preflight mistake is not repeated.

The generic challenge harness retains its original new-source wording, but these three evaluations are reused regression. The enclosing continuation receipt explicitly reports zero new independent accuracy samples. Do not pool or describe them as three fresh holdouts.

The fourth34 manifest remains SHA256927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c. No command for its inference appears in the launcher. It stays unseen until root reviews these results and grants a final-candidate evaluation.

## Release conditions remain separate

V5 changes the evidence scope of an unconfirmed whole-scene probe; it does not change weights, thresholds, labels, actual-person uncertainty or NudeNet rules. Source review and67 synthetic controls are not model quality acceptance.

The one-CPU/high768MiB/max1GiB execution context is recorded separately from earlier runs. The global OOM incident, integrated WireGuard/browser load, long soak, native quality, signing, App Store Connect processing, David Internal availability and physical-iPad gates remain separate. No production configuration or TestFlight build was changed by this continuation.
