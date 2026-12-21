# Evidence archive

This repository holds product code, tests and real documentation only.
Agent evidence, validation captures, QA run outputs and logs are stored outside the code repository.

| | |
|---|---|
| Enforcement date | 2026-12-21 |
| Branch | `main` |
| Parent commit | `de86d489ad2de0ccf2365aade0478b640a131823` |
| Files offloaded | 7 (207,614 bytes) |
| Server archive | `/mnt/development/projects/agent-evidence/repo-offload-20261221/htrail/main/evidence-delta.tar.zst` |
| Archive SHA256 | `86212a1f97cdfe44fdf5e3e8c91ddab58f6d70668310040e4ede10cd86bb22db` |
| Manifest | `/mnt/development/projects/agent-evidence/repo-offload-20261221/htrail/main/MANIFEST.tsv` |

Restore any offloaded file: `git checkout de86d489ad2de0ccf2365aade0478b640a131823 -- <path>` (history is unchanged), or extract the archive.

Files referenced by code, scripts, CI workflows, Xcode/SPM/build manifests or agent instructions,
team docs (`ai-team`), license/provenance files, top-level guides and every path that exists in the
upstream project are kept in place.

New evidence and logs: write them to `/mnt/development/projects/agent-evidence/htrail/<task>/` or to the
untracked `.reports/` folder of your worktree, and reference them from Asana by path and SHA256.
`.gitignore` and `.github/workflows/evidence-hygiene-guard.yml` (on both `pull_request` and `push`) enforce this.

See [`CODE_ATLAS.md`](CODE_ATLAS.md) and `.github/code-atlas/current/` for the live repository catalog.

<!-- hygiene-guard-v2-20261221 -->
Guard upgraded on `2026-12-21`: `.github/workflows/evidence-hygiene-guard.yml` now enforces cleanliness on both `pull_request` and `push` (blocking new evidence/logs, `* (2).*` duplicates, and new top-level case collisions).
