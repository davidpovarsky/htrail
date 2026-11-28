# Local and remote filtering policy intent — 28 November 2026

## Finding and decision

The reviewed project record does not establish that native Local filtering was required to adopt the remote candidate's woman/face thresholds of 0.20/0.20. It instead documents two existing configurations: native defaults of 0.42/0.48 and an explicitly described remote research recalibration of 0.20/0.20. Changing native thresholds now would be a new policy decision, not correction of proven configuration drift.

The integration owner accepted this conclusion on 28 November 2026. Native thresholds remain unchanged. Native misses at scores between 0.20 and 0.30 remain visible in the native quality results.

## Dated evidence

| Source | Observed evidence | Implication |
| --- | --- | --- |
| [Initial local configuration commit, 7 September 2026](https://github.com/davidpovarsky/htrail/commit/03fa9206eb3140a83ca2b3c703cab1e9f3f69123) | Git commit timestamp 2026-09-07T23:07:21Z; typed built-in configuration already specifies woman 0.42, face fallback 0.48, whole-image fallback 0.58. | The native values predate the November remote candidate. |
| [Build 602 typed configuration](https://github.com/davidpovarsky/htrail/blob/d89d53106d5db87aaa4c9356c9114dbe76daa839/iosapp/ImageFilterIntegration/Core/PurelineFilterConfiguration.swift) and [bundled default JSON](https://github.com/davidpovarsky/htrail/blob/d89d53106d5db87aaa4c9356c9114dbe76daa839/iosapp/PurelineIntegration/Configuration/PurelineDefaultFilterConfiguration.json) | Both retain 0.42/0.48. Build 602 commit d89d531 was committed 2026-11-27T15:53:07Z. | The persisted native default and recovery fallback agree. This is not a discrepancy between those two files. |
| [Build 602 downstream integration contract](https://github.com/davidpovarsky/htrail/blob/d89d53106d5db87aaa4c9356c9114dbe76daa839/docs/PURELINE_DOWNSTREAM_INTEGRATION.md) | The default MobileCLIP values are explicitly sourced from CrossPlatformImageFilter/config/default.toml. The document describes the choice as deliberate and distinguishes the vendor iOS UI policy from the combined policy. | The available contract supports the native values; it does not prescribe the remote override for Local. |
| [MASTER / HANDOFF](https://app.asana.com/0/0/1220470755711164), retained 12 November snapshot | Describes remote 0.20/0.20 as research-only against original 0.42/0.48; explicitly limits the early 17-image demonstration, records failed iPad V3 and rollback, and maintains separate Local and Remote tracks. | A research result is not an approval to replace Local defaults. |
| [Accuracy task](https://app.asana.com/0/0/1220467012829839), original scope created 11 November | Requests a representative comparison of original 0.42/0.48 with experimental 0.20/0.20 and forbids changing live policy before sufficient labeled QA. | The task calls for comparison and validation, not automatic convergence of both configurations. |
| [Remote candidate introduced 27 November](https://github.com/davidpovarsky/htrail/blob/2c1e09247204f414ac45a50f7daca13e4a45212e/tools/filter-quality/candidate.toml) | Commit timestamp 2026-11-27T02:56:39Z. The file describes a research-only recalibration overriding the pinned packaged defaults; its woman and face values are 0.20. | This is an explicit remote override. |
| [27 November quality report](https://github.com/davidpovarsky/htrail/blob/d89d53106d5db87aaa4c9356c9114dbe76daa839/docs/validation/FILTER_QUALITY_2026-11-27.md) | Reports calibration before a frozen 240-image remote holdout and 236/240 success. It identifies configured woman/face values as 0.20, limits the corpus to portraits/biographical images, and separates native/physical acceptance. | This validates the specified remote experiment within its scope. It does not document a Local policy migration or native accuracy equivalence. |
| [Build 601 configuration task](https://app.asana.com/0/0/1220425375863513) | Records JSON import/export, runtime acknowledgement and configurable models/thresholds. | Capability to import a configuration is not an instruction that a specific remote policy must become the Local default. |

## Search scope and limits

The audit read all 52 currently returned Pureline project task descriptions, the relevant MASTER, accuracy, Remote-testing and Build-601 task records/comments, the pinned Build-602 source/default JSON/integration contract, relevant file histories, and the PR 3 discussion timeline. The PR discussion tool returned no comments or review submissions.

No retrieved source contains a dated user decision requiring Local to use remote 0.20/0.20. Absence from these records cannot prove that no unseen conversation ever discussed another policy. It is sufficient to reject a claim that the retrieved record proves accidental native drift.

Asana notes are mutable. Git commit timestamps are repository metadata, not proof of the date of a user approval. No such approval is inferred from commit authorship, test success, or the current task's authorization for routine fixes.

## Frozen constraints

- No native or remote threshold, model weight, label or expected result was changed by this audit.
- Native 0.42/0.48 results must retain their observed failures.
- The remote 240-image result must not be presented as native product accuracy.
- Any future policy unification requires an explicit product decision and prospective, independently frozen validation. Existing failing cases cannot alone justify selecting new thresholds.
- No Oracle host job or production change was made. The audit used available Asana/GitHub evidence while Oracle access was held.

## Original-240 recovery is a separate operation

The accompanying recovery manifest reconstructs membership from the exact frozen main manifest and composition audit. Public bytes may be recovered only when their SHA256 and length equal the original recorded values. Missing sources, changed bytes and budget exhaustion remain failures; no replacement source, transform, relabeling or silent removal is allowed.

The original results.jsonl body was not independently retrieved in this audit: the connector returned empty content for that body despite blob metadata. Consequently, the membership proof relies on the verified manifest, audit and receipt, and does not claim archived prediction-row verification.

