# CPU and format budget review — 28 November 2026

## Subsequent measured result

The source-only review below was prepared before final V5 results. The completed V5 run subsequently passed 115/116 format cases. A separately authorized unchanged Pangea replay confirmed `animation-deadline`: 14/38 frames completed in 18,671.634 ms, with 14 CLIP calls taking 14,453.836 ms. Pure preprocessing found all 38 hypothetical whole-scene tensors distinct; all 14 actual CLIP inputs matched their references. The earlier unanswered uniqueness question is therefore resolved for these inputs, without claiming predictions for the unprocessed frames. See `REMOTE_V5_REGRESSION_2026-11-28.md` and its exact diagnostic receipt. The independent fourth34 remains unseen.

## Status

This is a source-and-evidence review. It does not report new V5 format measurements. V5 reused-corpus regressions began at 21:26:40.512 UTC under the resource controls below; their results must be attached separately. The fourth independent34 remains unseen and excluded.

The current18-second all-frame animation budget is a real unresolved acceptance constraint. V3 failed the116-format gate at103/116, including the Pangea38-frame deadline. V5 corrects evidence scoping; it does not reduce the amount of model work relative to V4.

## Measurements and their scopes

| Evidence | Observation | Limit |
| --- | --- | --- |
| [V2 format replay](https://github.com/davidpovarsky/htrail/blob/748a92a4259ed07b246f2be8a9a541abb097245f/tools/filter-quality/evidence/coverage-v2-format-replay-20261128.json) | Pangea38 displayed frames allowed in approximately6.823seconds, with no whole-scene CLIP calls in V2. | Existing experiment, not V5. |
| [V3 format replay](https://github.com/davidpovarsky/htrail/blob/748a92a4259ed07b246f2be8a9a541abb097245f/tools/filter-quality/evidence/coverage-v3-format-replay-20261128.json) | Pangea raised AnimationInspectionError after18.483604seconds. Three late-blocked animations incorrectly stopped on the benign first frame. SVG23/31 and supplemental80/81 passed; all-format103/116 failed. | Failure retained. A safe replacement does not satisfy this allowed-animation usability gate. |
| Prior bounded whole-scene diagnostic | Thirty CLIP calls ranged642.517–741.643ms, mean667.114ms. | Diagnostic samples, not per-frame Pangea measurements. |
| [Verified original holdout receipt](https://github.com/davidpovarsky/htrail/blob/748a92a4259ed07b246f2be8a9a541abb097245f/tools/filter-quality/evidence/official-holdout-frozen-v1/receipt.json) | Records CLIP image input[1,3,256,256], embedding output[1,512]. NudeNet records symbolic batch/height/width. | Historical actual-runtime metadata. A fresh ONNX graph read did not complete during the outage. |
| [V3 resource receipt](https://github.com/davidpovarsky/htrail/blob/748a92a4259ed07b246f2be8a9a541abb097245f/tools/filter-quality/evidence/coverage-v3-run-resources-20261128.json) | Holdout peak420692KiB, formats428172KiB; the largest expanded-set process reached458148KiB, approximately447.41MiB. | Process RSS from those runs; not interchangeable with cgroup memory accounting. |

The interrupted source-only probe job_a5ec133d5e35 ended with a connector/agent timeout at20:59:26UTC. At21:23:33UTC, no matching probe or quality process was active and its intended output directory did not exist. The probe was not rerun. No result is inferred for resized-tensor uniqueness or today's graph metadata.

## Cost envelope, not a prediction presented as a measurement

If all38 required scene tensors are distinct and each requires one CLIP call at the diagnostic rate, the additional serial CLIP time is24.416–28.182seconds. Adding the historical6.823seconds of other work gives31.239–35.005seconds, with a mean-based estimate32.173seconds.

To fit18seconds while keeping6.823seconds of other work, CLIP would need to average no more than294.13ms per frame: approximately2.27times faster than the observed667.114ms diagnostic mean. Even an ideal twofold speedup of CLIP alone leaves approximately19.498seconds, before new scheduling overhead. Ideal parallelization of the entire pipeline is a different hypothesis and has not been demonstrated.

These calculations assume the older non-CLIP work remains comparable, that the scene path runs on all frames, and that the tensors are unique. They are engineering estimates. V5 might also fail for classification reasons, which cannot be predicted away by a timing estimate.

## What the current code actually does

[AnimationInspectingPipeline](https://github.com/davidpovarsky/htrail/blob/748a92a4259ed07b246f2be8a9a541abb097245f/tools/filter-quality/downstream/animation_pipeline.py) composites every displayed GIF/APNG/WebP canvas through Pillow. It checks advertised/decoded frame counts, frame pixels, total pixels, bytes and wall time. Exact composited-PNG hashes reuse an existing frame outcome. An ALLOW requires every required frame; a valid positive can end the scan with a protected static replacement.

Bounds remain128frames,4,194,304pixels per frame,33,554,432total decoded pixels,4,194,304input bytes and18seconds. Pangea has38 distinct composited frames. Distinct frames do not prove distinct normalized model tensors; that narrower equivalence remains unmeasured.

[RequestInferenceMemo](https://github.com/davidpovarsky/htrail/blob/748a92a4259ed07b246f2be8a9a541abb097245f/tools/filter-quality/downstream/inference_memo.py) reuses only exact input tensors and clones model outputs. It is request scoped, limited to2MiB/16entries with keys and arrays charged, and cleared in finally. The [runtime factory](https://github.com/davidpovarsky/htrail/blob/748a92a4259ed07b246f2be8a9a541abb097245f/tools/filter-quality/downstream/runtime_factory.py) currently wraps NudeNet only. This removes repeated full-image/crop inference when tensors match; it does not eliminate new CLIP calls.

The CLIP wrapper emits one image and expects one512-value embedding. The historical graph also records batch1. A batch implementation requires a validated export, correctly shaped per-item outputs, exact coverage/provenance, cancellation and memory limits. Changing a thread count or passing a larger tensor is not a demonstrated solution.

The pinned ORT wrapper already uses ORT_ENABLE_ALL, ORT_SEQUENTIAL, CPU memory arena and memory patterns. Candidate intra/inter thread counts are 1/1; only DirectML takes the wrapper's explicit inference lock. These settings were read, not modified. An existing rejected dynamic-QInt8 experiment produced slower 1.414–1.474-second calls versus FP32 0.630–0.638 seconds, incorrect winners in four of five examples and very poor embedding cosine agreement. Its 143,048,878-to-36,809,801-byte reduction is not a valid performance improvement. The old experiment was not rerun or deployed.

Frame geometry and memo state use ContextVars; YuNet has an internal lock. The surrounding pipeline, cache, diagnostics, model sessions and per-frame response ownership have not been qualified for concurrent calls. A new per-frame thread pool cannot be treated as safe solely because the geometry ledger is scoped.

## Bounded next investigations, after the frozen V5 run

1. Complete and preserve the current116-format run. Report errors and per-format successes separately; retain the18-second limit and both late-frame coverage assertions.
2. In a separately allocated diagnostic slot, compute exact normalized-tensor identities without calling models. This establishes the maximum benefit of additional exact CLIP memoization. No approximate similarity, frame sampling or skipped validation is allowed.
3. If repeated tensors exist, qualify a bounded exact CLIP memo with cloned outputs and unchanged per-frame detector/policy work. Require output parity, source-independent tests and measured retained memory. No gain is assumed if all tensors differ.
4. If tensors differ, measure the actual stage profile before proposing concurrent frame processing or a new batch export. Any such candidate needs cancellation, thread-safety, scheduling fairness, memory and numerical/decision parity acceptance.
5. Reevaluate hardware only within independently verified existing budget limits. This lane activated no paid GPU and made no spending commitment.

Cold unique-image galleries are a separate compute constraint. Warm-cache gains do not prove acceptable cold loading, and safe timeout placeholders do not prove that allowed galleries finish acceptably.

## Resumed V5 resource context

After the global OOM incident, root granted one exclusive Oracle inference slot. The owned transient unit uses CPUQuota100%, MemoryHigh768MiB, MemoryMax1GiB, OOMScoreAdjust700, OOMPolicy=stop and TasksMax128, running as chatgpt-agent. The launcher reads actual cgroup controls before any model call and refuses missing or looser limits.

The initial host check found4,142,739,456bytes MemAvailable. The earlier417MiB estimate and the observed447.41MiB expanded-set peak both fit with material margin. Swap was nearly full and is recorded as context; no arbitrary load-average gate was used. The first running snapshot recorded cgroup MemoryPeak434,397,184bytes and six tasks.

These wall times will belong to a new one-CPU resource context and must not be presented as causal before/after acceleration against earlier unconstrained runs. Root/network own integrated load, browser, process recovery, soak and the global OOM incident report. This lane owns the model/format receipts.
