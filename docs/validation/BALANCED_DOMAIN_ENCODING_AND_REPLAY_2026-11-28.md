# Balanced-domain encoding and test-only replay recipe — 28 November 2026

## Actual completed work

Following source review of the complete108-prompt manifest, one bounded text encoding completed at **22:02:39.313–22:03:06.153 UTC**. The manifest remained SHA256 `228145ebd18dd243c245ff7a0d21634b99fc988baf34849480314e71b473f959`, frozen at `02ec373e7e08f6601fd39b190f2d3a9a16bc08e4`. Encoding code/plan were frozen at `67eecf156366e90a482020d83a6cc2a4ee410366` before execution.

Exactly108 text calls ran, with **zero image-model and fresh34 calls**. Original-domain means still reproduce both exact baseline references. All16 domain/class means and all4 final class vectors are finite and unit length. Four-domain arithmetic weights remain0.25 each; no prompt or weight selection occurred after encoding.

| Experimental output | Bytes | SHA256 |
| --- | ---: | --- |
| experimental-balanced-domain-v1.npz | 8,864 | `43e76a0b8f5010af37020b1bfb8a07e9feefa72f6ff9f660682a67bd42335567` |
| ExperimentalBalancedDomainPromptEmbeddings.json | 59,448 | `98d2860be89003c83360874db4c507c02edcdcddc6d78b5b8f7701951e1b8d38` |
| all-text-and-domain-vectors.npz | 262,956 | `64a423933f9bbc1f3be2876e689d628f87b8f3c6a2d998f5f2d7537b73183d22` |

Raw row-major float32 `[4,512]` class-vector SHA256 is `6c9051bfbc92db746887a873d064a0f4d48e26722ea55ba3b40d28c5a47cdb3b`. The native-compatible JSON declares an explicit experimental identity containing the new manifest hash. Its `promptConfigurationHash` does not impersonate the original27-template literal string. None of these outputs was copied into active runtime/models or native Vendor.

The prototype changes are material: cosine similarity to the original class means is0.948694 woman,0.950327 man,0.953087 uncertain and0.927432 notPerson. Encoding success therefore supplies no assurance of unchanged decisions or improved image quality.

The process used CPUQuota100%, MemoryHigh1GiB, MemoryMax1536MiB, OOMScoreAdjust700, OOMPolicy stop, TasksMax128 and a120-second hard limit. Text forward calls totaled22,240.223ms; initialization254.683ms. Live memory peak516,517,888 bytes, all memory-event counters zero. This timing is text encoding, not per-image or browser performance. The CPU slot was released after process exit and only the owned exited unit was stopped.

## Prepared image replay: not executed at this source freeze

The integration owner must review this explicit recipe before allocating image inference. `run_experimental_prompt_replay.py` invokes the original unmodified V5 harness through `runpy`, with its imported runtime factory replaced **only in that test process** by the reviewed adapter. Production entrypoints do not import this adapter. No source/config/model file is rewritten during replay.

`experimental_prompt_runtime.py` performs these checks and changes:

1. Verify exact experimental NPZ bytes in the owned quality directory and the original active NPZ bytes. Reject wrong class order, shape, nonfinite values or nonunit rows.
2. Require disabled cache before creating any model session. Build the unchanged V5 runtime, preserving all settings, detectors, preprocessing, learned image weights, temperature, thresholds and coverage rules.
3. Verify the observed original prototypes exactly match the original NPZ after the existing normalization, and require an empty disabled cache.
4. Replace only the in-memory classifier's four prototype rows with the normalized experimental rows; make the new array read-only. This changes class prototypes explicitly, not learned image-model weights.
5. Qualify the fresh cache namespace with the experimental NPZ SHA even though cache is disabled. Attach full bank identity, both bank hashes, effective vector hash and identical before/after settings hashes to runtime provenance.

This explicit cache step is necessary because the pinned base container's namespace fingerprints the model manifest/policy/processing, rather than an arbitrary overridden prompt-file path. The test cannot reuse original-bank verdicts. It makes no attempt to solve production cache migration by changing a setting silently.

The original harness JSON remains untouched. A separate `.experiment.json` records the injected bank, exact child receipt hash, baseline receipt hash, code hashes and every changed action/error/completeness result. Candidate IDs, labels and asset hashes must match the baseline exactly. Wrapper errors preserve the child evidence and fail the phase; they cannot turn a failed quality result into a pass.

Six synthetic isolation/provenance controls passed locally in0.011s, with no model sessions: unchanged settings/original file, cache namespace separation, read-only prototypes, enabled-cache rejection before builder invocation, tampered bytes rejection, nonfinite vector rejection, unexpected original-bank rejection and settings-mutation rejection. Several assertions share one test; six is the actual test count. These controls do not establish image acceptance.

## Exact sequence and evidence reuse

`tools/filter-quality/evidence/balanced-domain-replay-plan-20261128.json` specifies the original240, first38, second38, third36 and116-format suites, in that order. It pins every baseline receipt from the completed V5 run and the same27 runtime/harness/corpus metadata blobs, all historical original assets and the existing SVG dependency tree.

The existing `run_v5_continuation.py` supervisor and `preflight_v5_continuation.py` can execute this plan after root approval, as `chatgpt-agent` in the named `pureline-balanced-domain-replay-20261128-01.service` cgroup. Required controls remain CPUQuota100%, MemoryHigh768MiB, MemoryMax1GiB, OOMScoreAdjust700, OOMPolicy stop, TasksMax128, RuntimeMax45min, with no concurrent Oracle browser/model jobs. Each child is the explicit test wrapper, not a production service.

Prepared command arguments, **not executed here**:

```text
/srv/pureline-poc/.venv/bin/python
/mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/run_v5_continuation.py
--plan /mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/evidence/balanced-domain-replay-plan-20261128.json
--preflight-script /mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality/preflight_v5_continuation.py
--cpu-slot-label root-approved-balanced-domain-v1-replay
```

The cgroup must be created with those bounds around the command. The supervisor rejects missing or weaker limits. It preserves completed quality failures and stops on infrastructure interruption/incomplete receipts. Existing per-class acceptance floors are not loosened. Compare every class against the retained V5 baseline, and report any regression rather than hiding it behind an aggregate score.

No fresh34 command exists in the plan. Native original240 and41-case challenge plus its controls are a separate parent-owned evaluation. The same physical-device, cold-gallery, browser and format gates remain open, including Pangea's measured CPU deadline. No additional prompt variants, domain weight search or threshold adjustment is authorized by this recipe.
