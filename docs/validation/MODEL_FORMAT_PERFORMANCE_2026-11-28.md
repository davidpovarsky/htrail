# CPU inference reuse and format regression — 2026-11-28

## Result and scope

The candidate preserves all 240 frozen holdout decisions, reasons, numerical model evidence and replacement bytes, and passes 116 supplemental format cases. It removes 215 redundant NudeNet executions from 497 calls in the frozen corpus without changing the model, preprocessing, scores, policy, or thresholds.

A same-process, alternating-order microbenchmark isolates the effect more carefully than the two sequential corpus runs. For 24 pairs containing repeated tensors, median paired total processing time improves **7.953%**; the NudeNet stages fall from a 169.5 ms median to 94.5 ms. Eight pairs without repeats show a **1.963% median paired slowdown**. The implementation is a bounded CPU optimization, not sufficient by itself to make large galleries fast.

These are server-side model and format measurements. They do not establish browser page speed, real WireGuard behavior, physical iPad behavior, production load capacity, or universal filtering coverage. Integrated load, browser, network, and device acceptance belong to the separate integration report.

## Source and preserved baseline

Worktree: `/mnt/development/projects/pureline-performance-20261128`

Branch: `codex/pureline-performance-20261128`

Base commit: `2e5eeb99cc5a246fa7d65b2f2e7b78864396f377`

The original 2026-11-27 corpus, manifest, composition audit and result files remain unchanged. Each of the 240 included image SHA-256 values was verified before the new baseline and candidate runs. The policy and processing sections were compared to the original receipt.

- Original asset manifest SHA-256: `592dd80686141d54da26dd84eb66d2e60a5dbadc3f3da75733283026a443182b`.
- Original receipt SHA-256: `7f25b2be11b8c4d7abaa3bc0c19dc6ad1a87f4fc9e6a1eacb5eff30b84b29b0e`.
- Original results SHA-256: `b2fba60eed5e76f7d04f61872b93fa819199f636dafd6a0e67db33f3605c7369`.
- Model implementation remains the pinned external runtime verified by `runtime_contract.py`; every run records hashes of the downstream source used.
- Model execution providers remain CPU. Model intra/inter-operation thread limits, existing production CPU/memory limits and the two-worker design are unchanged. No GPU service was started and no new spend was incurred.

The first attempted launch as the Git owner `ubuntu` could not traverse the existing backend virtual environment. It performed no model evaluation. The successful runs use the existing `chatgpt-agent` service account; no access control was relaxed.

## Root cause and change

The pipeline performs NudeNet analysis on a full image, then again on expanded person crops. Some expanded crops produce exactly the same preprocessed ONNX tensor as the full-image call or another crop. Baseline profiling found **215 identical tensor repeats among 497 NudeNet calls (43.26%)**. MobileCLIP had zero repeated input tensors in this corpus and remains the dominant CPU cost.

The new `downstream/inference_memo.py` sits beneath the existing preprocessing and above the pinned NudeNet ONNX session. A key includes the model role, requested outputs, feed names, tensor shape, dtype and SHA-256 of the exact tensor bytes. Matching input tensors reuse cloned output arrays; the existing decoding, crop identifiers, score handling and policy evaluation still execute separately.

The memo exists only during a single top-level image inspection, including its animated frames. It is discarded in a `finally` block on successful return or raised exception; terminating an isolated worker also destroys its process memory. It does not retain image pixels or input tensors, does not reuse results between image requests, and does not make unreviewed images eligible for delivery.

Retention is limited to **2 MiB per active image inspection and 16 entries**, with LRU eviction. Accounting includes keys, owned array storage and conservative container overhead. Oversized or unsupported data bypasses reuse. Stored arrays and returned hits are separate copies so a caller cannot mutate another crop's scores. Failed model calls are never cached.

Only `runtime_factory.py` is modified among existing runtime files: it wraps the NudeNet session and opens/closes the request scope around the existing SVG, animation, strong-blur and model pipeline. No other model or format policy is changed. The queue, transport, cross-request content cache, TLS and browser code are owned by other lanes.

## Frozen holdout regression

| Measure | New baseline | Memo candidate |
| --- | ---: | ---: |
| Included independent originals | 240 | Same 240 |
| True positives | 121 | 121 |
| True negatives | 115 | 115 |
| False positives | 3 | 3 |
| False negatives | 1 | 1 |
| Accuracy | 98.33% | 98.33% |
| Intended block success | 121/122 (99.18%) | 121/122 (99.18%) |
| Intended allow success | 115/118 (97.46%) | 115/118 (97.46%) |
| Action/reason matches to original receipt | 240/240 | 240/240 |
| Numerical model evidence matches to fresh baseline | Reference | 240/240 |
| Replacement byte hash matches to fresh baseline | Reference | 240/240 |
| Evaluation errors | 0 | 0 |
| Actual NudeNet model executions | 497 | 282 |
| Request memo hits | 0 | 215 |

The original errors remain: `randomuser-men-68`, `wikipedia-14576147` and `wikipedia-6729501` are false positives; `wikipedia-63005541` is a false negative. They were not removed, relabeled, or used to retune thresholds. Repeating the holdout contributes **zero new independent accuracy samples**.

The full-run timing observations are below. They are useful diagnostic context, but **must not be interpreted as the causal speedup of this change**: the unchanged MobileCLIP runtime also improved from 242.34 s to 173.41 s between sequential runs, showing material warm-up/shared-host effects.

| Sequential run observation | Baseline | Candidate |
| --- | ---: | ---: |
| Sum of image processing times | 345.01 s | 231.02 s |
| Median per image | 968.006 ms | 854.015 ms |
| P95 per image | 3839.379 ms | 1631.665 ms |
| P99 per image | 5416.052 ms | 2639.442 ms |
| Startup | 7196.830 ms | 2576.993 ms |

## Alternating warm-process A/B

Sixteen frozen images were selected deterministically by SHA-256: twelve with repeated input tensors and four without. Selection used tensor repetition, not classification correctness or timing. Each image ran twice in both modes, with mode order alternated. The same loaded runtime and source bytes were used; the cross-request content cache remained disabled. The baseline mode skips the request memo scope and therefore calls the original session directly.

All **32 pairs** preserve the exact action, numerical evidence hash and replacement byte hash.

| Subset | Paired evaluations | Baseline total median | Memo total median | Median paired improvement | NudeNet median, baseline → memo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Repeated tensors | 24 | 904.803 ms | 833.142 ms | 7.953% | 169.5 → 94.5 ms |
| No repeated tensors | 8 | 938.531 ms | 969.026 ms | -1.963% | 171.0 → 173.0 ms |

Median paired improvement is the median of each pair's relative change; it is not computed from the two group medians. This small shared-host benchmark demonstrates a useful saving when reuse exists and a small cost when it does not. It is not a population-level page speed estimate.

## Formats, thumbnails and animation

The format replay uses real models and the production-equivalent wrappers. All **116 cases passed**:

| Group | Cases | Result | Total processing P50 / P95 |
| --- | ---: | --- | ---: |
| Existing supplemental JPEG/PNG/WebP thumbnails and nature/objects | 81 | 81 passed | 828.966 / 1084.280 ms |
| Existing SVG UI/embedded-image fixtures | 31 | 31 passed | 806.151 / 1592.458 ms |
| GIF, APNG and animated WebP cases | 4 | 4 passed | 1061.068 / 6765.233 ms |

The 38-frame Pangea GIF was inspected through every composited frame and allowed with its original animation intact in 6765.233 ms. Its 38 unique frames produced no reusable model input; the memo stayed within its byte bound while evicting 27 entries. Three late-blocked two-frame GIF/APNG/WebP fixtures produced valid static replacements and did not return original animated content.

All 31 SVG cases passed. Median renderer subprocess time was 525.534 ms, with a 1137.984 ms maximum. The renderer remains separately isolated per document; no persistent-process security/lifecycle tradeoff was introduced merely to reduce cold imports. SVG dependency loading used the exact existing deployed vendor directory, linked only into this isolated worktree for the test.

The 81 supplemental cases include correlated derived thumbnails; the SVG embedded and animation cases also reuse existing source images. These **116 cases are format regressions, not 116 new independent quality samples**.

## Focused control tests

All 13 controls in `check_inference_memo.py` passed. They cover:

- Exact tensor identity and separation by bytes, shape, dtype, feed, model role and requested outputs.
- Strided input canonicalization and unsupported type bypass.
- Output mutation isolation and no cross-request/unscoped reuse.
- Nested and concurrent-thread scope isolation.
- Failed-call exclusion and exception cleanup verified with weak references.
- Byte/entry bounds, oversized-output rejection and LRU eviction.
- Aggregate-only telemetry and success cleanup.

The telemetry reports call/hit/eviction counts and peak retained bytes only. It does not expose URLs, pixels, raw model tensors, keys, cookies or credentials.

## Evidence and replay

Committed receipts:

- [Fresh full-corpus baseline](../../tools/filter-quality/evidence/model-format-baseline-20261128.json)
- [Candidate exact-parity regression](../../tools/filter-quality/evidence/model-format-optimized-20261128.json)
- [Alternating A/B pairs](../../tools/filter-quality/evidence/inference-memo-ab-20261128.json)
- [116 format cases](../../tools/filter-quality/evidence/format-replay-20261128.json)
- [13 focused controls](../../tools/filter-quality/evidence/inference-memo-controls.json)

The three copied baseline/candidate/format receipts include the untouched raw execution receipt SHA-256 and server path. A metadata naming error was corrected in the copies: the source commit field names the base commit; the baseline per-row tensor field counts distinct inputs rather than duplicate inputs. No measured values or outcome hashes changed. Original raw receipts remain at `/srv/pureline-poc/quality-20261128/`.

Harnesses are `check_model_format_regression.py`, `check_inference_memo_ab.py`, `check_format_replay.py` and `check_inference_memo.py`. They deliberately refuse to overwrite an existing output receipt. The corpus harness requires the pinned existing source assets, runtime and policy; this is not a self-contained model distribution. A separate public-image challenge set will freeze visual labels before any new inference and report its own denominator and class-specific success.

## Remaining limits and integration gates

The optimization preserves known decisions and reduces redundant work; MobileCLIP remains the main CPU cost. Large-gallery latency also depends on admission, backpressure, duplicate request coalescing, protocol fallback, network transfer and origin behavior. The integration owner must combine these changes and measure real WireGuard cold/warm loads, protected-output integrity and sustained memory behavior before production deployment.

This lane has not changed production, activated a GPU, claimed simulator traffic as a physical-device test, or marked the new independent challenge set as passed before it has been evaluated.
