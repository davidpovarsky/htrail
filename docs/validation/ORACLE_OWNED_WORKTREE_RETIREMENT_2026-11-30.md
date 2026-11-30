# Oracle storage recovery — 30 November 2026

## Outcome and limits

The development volume reached zero available bytes at 13:14:21 UTC while a small Pureline evidence archive was being prepared. That write failed before creating its destination. New source writes were paused and all model, public-browser and soak execution remained on hold.

Nine obsolete, inactive Pureline source worktrees have now been retired. Their branches and every Git object were preserved. A verified 501,892-byte incremental Git bundle protects the 52 commits reachable from these nine branches but not from the published canonical checkpoint. The bundle requires eight ancestors already reachable from canonical `217c00025ae2d97d4bde8c99f24cf7d794ad9fd2`; it is not a standalone full-repository backup.

Available development storage was 640,626,688 bytes at the start of the recorded retirement, after independent shared-volume activity had already recovered some space. It was 1,259,016,192 bytes when all nine removals and branch readbacks completed. These are observed free-space snapshots on a shared volume, not an exclusive attribution of every changed byte to this cleanup. The later final readback is retained separately.

This restores headroom for small source/evidence work. It does not resolve the [host-wide OOM](ORACLE_GLOBAL_OOM_2026-11-30.md), create memory isolation or authorize a new model/browser workload. The [containment proposal](SHARED_HOST_CONTAINMENT_PROPOSAL_2026-11-30.md) remains proposed, not installed.

## Exact retirement safeguards

Each selected worktree had the expected HEAD and no modified, untracked or ignored files. A repeated process audit found no references to the selected paths in command lines, environments, mapped files, working directories or open file descriptors. Only path matches were retained; unrelated environment contents were not exported. Every remaining file was independently compared with its exact Git blob identity before removal. Symlink contents were compared as symlinks, without following their targets.

The selected branches were `codex/pureline-native-prefix-20261129`, `codex/pureline-native-format-support-20261129`, `codex/pureline-local-containment-20261129`, `codex/pureline-service-budget-20261129`, `codex/pureline-queue-ownership-20261129`, `codex/pureline-native-coverage-20261129`, `codex/pureline-yolox-adapter-20261128`, `codex/pureline-ipv6-guard-20261128` and `codex/pureline-cancellation-20261128`. The receipt binds each name to its exact commit and tree.

The first source worktree was removed normally. The second Git removal returned Permission denied because five source subdirectories had root ownership. Git had already removed that worktree's registration and `.git` link. All 2,094 remaining files matched their expected tracked blobs with zero unexpected or modified files; only that verified orphan directory was then removed. The original failure and recovery method remain in the receipt. The remaining seven clean worktrees were removed through Git using a command-scoped exact safe-directory setting. No global Git safety or ownership setting changed.

The canonical worktree stayed clean at the same HEAD throughout retirement. The primary worktree containing the shared Git object database, current integration and agent worktrees, model assets, runtime evidence, shared lab processes, production release and Mac build witnesses were preserved.

## Recovery evidence

- `tools/wireguard-lab/evidence/20261130-owned-worktree-retirement/retirement-receipt.json` preserves preflight, exact identities, the bundle verification, initial permission failure, recovery and final branch readbacks.
- The receipt SHA256 is `c00cc0a8e7a30ea04eeeba013a4d4c7dc2579d8043afc72bb38008dc829bd5af`.
- The bundle SHA256 is `45dcf34a8630a28f64ff3aefefe114855a6929ffd6d3a2c361d7d6e0029d1df0`.
- The bundle and exact receipt are retained in the private Oracle directory `/srv/pureline-poc/quality-20261128/retired-worktree-backup-20261130-01/`; the bundle is not published as an opaque historical archive.
- `final-readback.json` records subsequent free space, production identity and all branch/directory checks. Existing production remained the automatically recovered incarnation; no operator restart or deployment was performed.

A retired source tree can be recreated with `git worktree add <new-path> <preserved-branch>`. Recovery from the incremental bundle additionally requires the documented canonical ancestors. No deleted source tree is needed to consume the already-published validation reports.
