# Balanced-domain prompt proposal — 28 November 2026

## Review state

This is **one unencoded experimental proposal**, prepared for integration-owner review before any new text or image inference. It is not an active runtime change. The original 27 prompts remain an exact domain within the proposed 108. No image/model checkpoint, threshold, label, existing corpus membership or policy rule changes here. The independent fourth34 remains unseen.

The preceding text-only qualification proved that the existing pinned text encoder can reproduce the original native and remote four-vector banks. The photographic language in the current bank supplies a domain-coverage hypothesis for art/illustration errors, not proof of their cause. This proposal tests that broad hypothesis with a uniform transformation instead of fixture-specific descriptions.

## Complete manifest and deterministic construction

All108 strings are in `tools/filter-quality/evidence/balanced-domain-bank-v1-proposal-20261128.json`. `prepare_balanced_domain_prompts.py` reproduces the manifest from the exact native resource SHA256 `8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf`, whose joined original strings were already verified against the pinned converter.

| Domain | Woman | Man | Uncertain | Not person | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, unchanged | 8 | 8 | 5 | 6 | 27 |
| Painting | 8 | 8 | 5 | 6 | 27 |
| Drawing | 8 | 8 | 5 | 6 | 27 |
| Illustration | 8 | 8 | 5 | 6 | 27 |
| Total | 32 | 32 | 20 | 24 | 108 |

For every original prompt containing the standalone word `photo`, replace that word with the domain noun. Correct only the leading indefinite article when `a illustration` becomes `an illustration`. Preserve every other character, including existing partial-person, cropped, child, body and uncertainty wording.

For each of the seven original prompts without `photo`, prefix `a painting of`, `a drawing of` or `an illustration of` to the exact original prompt. Apply the same rule to every class; there are no image/artist/site identities or failure-specific object additions. This preserves the original semantic distinctions while adding the declared depiction domain.

| Original example | Painting counterpart | Illustration counterpart |
| --- | --- | --- |
| a photo of a woman | a painting of a woman | an illustration of a woman |
| a full body photo of a man | a full body painting of a man | a full body illustration of a man |
| a person who appears female | a painting of a person who appears female | an illustration of a person who appears female |
| a photo of a person with an obscured face | a painting of a person with an obscured face | an illustration of a person with an obscured face |
| an animal | a painting of an animal | an illustration of an animal |

These examples are transformations of existing bank strings, not selected image-test descriptions. The full manifest is authoritative.

## Equal-domain aggregation

Normalize each text encoder output, average the vectors within its original class/domain group, and normalize that group mean. For each class, average the four normalized domain means with exactly0.25 weight each, then normalize again. Retain the original four-class order woman/man/uncertain/notPerson, float32 `[4,512]` output, temperature and scoring formula.

Equal-domain normalization gives each domain equal weight despite different within-class counts. It introduces no additional per-image inference calls and no new runtime category. It **does** change the four classifier prototypes and can change ALLOW/BLOCK decisions or uncertainty scores even though numerical thresholds remain unchanged. False positives in photographs, allowed art, objects and nature are an explicit risk, not assumed away.

## Review and acceptance boundaries

Only after source review may an owned experimental directory receive encoded vectors. Active `/srv/pureline-poc/models`, runtime configuration and native Vendor remain unchanged. Encode exactly this one frozen manifest; do not search prompt combinations, domain weights or thresholds using existing labels.

Before any independent validation, the candidate must be compared with the actual current baseline on remote original240, all three reused expanded sets and all116 formats, and on native original240 plus its41-case challenge and existing controls. Preserve per-class counts, exact errors, changed decisions and every historical failure. Existing baseline quality and coverage requirements remain in force; no acceptance floor is weakened by this proposal.

Root must approve the exact experimental integration and evaluation protocol before those runs. The fourth34 may then provide genuinely unseen image evidence only after the final candidate is frozen. It cannot be repeatedly used to choose prompts. Domain expansion is a single prospective experiment; failure remains failure rather than a reason to silently edit the bank.

This proposal does not solve the measured Pangea CPU budget by itself: the same image calls still execute, so the allowed-animation format gate remains open until separately demonstrated. It also does not establish universal filtering coverage or replace physical iPad acceptance.
