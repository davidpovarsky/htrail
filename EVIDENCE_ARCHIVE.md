# Evidence archive

This repository holds product code, tests and real documentation only.
Agent evidence, validation captures, QA run outputs and logs are stored outside the code repository.

| | |
|---|---|
| Offload date | 2026-12-15 |
| Branch | `codex/pureline-wireguard-integrated-20261127` |
| Last commit that still contained the offloaded files | `c41ad4a6e3d9f275ca65d5165d15b8587d6ef247` |
| Files offloaded | 626 (22,713,021 bytes) |
| Server archive | `/mnt/development/projects/agent-evidence/repo-offload-20261215/htrail/codex__pureline-wireguard-integrated-20261127/evidence.tar.zst` |
| Archive SHA256 | `2b36bb3dc959073a820435b108fb553636d205cb588296f82fde0fece0658f01` |
| Manifest | `/mnt/development/projects/agent-evidence/repo-offload-20261215/htrail/codex__pureline-wireguard-integrated-20261127/MANIFEST.tsv` |

Restore a file: `git checkout c41ad4a6e3d9f275ca65d5165d15b8587d6ef247 -- <path>` (history is unchanged), or extract the archive.

Files that are referenced by code, scripts, CI workflows, Xcode/SPM manifests or agent instructions,
team docs (`ai-team`), license/provenance files, top-level guides and every path that exists in the
upstream project were kept in place.

New evidence and logs: write them to `/mnt/development/projects/agent-evidence/<repo>/` or to the
untracked `.reports/` folder of your worktree, and reference them from Asana by path and SHA256.
`.gitignore` and `.github/workflows/evidence-hygiene-guard.yml` enforce this.

`CODE_ATLAS.md` maps describe their recorded reference versions; offloaded evidence paths listed there
are available at the commit above.

<!-- hygiene-guard-v2-20261221 -->
Guard upgraded on `2026-12-21`: `.github/workflows/evidence-hygiene-guard.yml` now enforces cleanliness on both `pull_request` and `push` (blocking new evidence/logs, `* (2).*` duplicates, and new top-level case collisions).
