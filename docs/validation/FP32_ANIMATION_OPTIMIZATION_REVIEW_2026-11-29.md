# Qualified FP32 animation and CPU optimization review

## Scope and present result

This is source-only analysis after the completed FP16 diagnostic. It adds no model calls, source samples, precision variants or product changes. The qualified server remains the original-bank FP32 V5 runtime. The rejected mixed-FP16 graph produced NaNs; its successful diagnostic completion is not model qualification.

The retained Pangea38 result is a real failure of the allowed-animation deadline: 14/38 displayed frames completed, then `animation-deadline` at 18,671.634 ms. Each inspected frame required a valid whole-scene classification. All 38 composited frames and all 38 hypothetical normalized scene inputs were distinct, and all 14 observed CLIP inputs matched those hypotheses. The remaining24 predictions have not been inferred by this receipt.

Evidence: `tools/filter-quality/evidence/remote-v5-resume-20261128/pangea-diagnostic-result-20261128-01/receipt.json`; companion events SHA256 `0b27fcdf8d63a64cab0184a5f084424bbef536381a646c0a6ff1d31dcb7bcdc5`. The run was 2026-11-28 21:45:30–21:45:56 UTC under CPUQuota100%, MemoryHigh768MiB/Max1GiB. The earlier full V5 format replay retained115/116, with this deadline failure. Neither safe replacement nor later warm-cache success closes it.

## What the profile can support

| Observed work in14 completed frames | Wall time | Fraction of replay |
| --- | ---: | ---: |
| Actual CLIP forwards | 14,453.836 ms | 77.4107% |
| Actual YOLOX forwards | 1,423.853 ms | 7.6258% |
| Actual NudeNet forwards | 1,757.724 ms | 9.4139% |
| Everything outside those measured ORT calls | 1,036.221 ms | 5.5497% |

The last row includes more than PNG encode/decode: YuNet, geometry, hashing, memo operations, policy work, Python/decoder overhead and timing instrumentation are among its possible contributors. It must not be attributed wholly to a codec. Startup5,665ms and the separate466.765ms preprocessing of all38 reference tensors were outside the18.672s replay.

At the observed prefix rate, model work alone projects to47.868s for38 frames; ideal division of that projection across two cores is23.934s. These are conditional engineering projections, not a measured two-core lower bound: the shared host and one-CPU quota affect wall time, and the unprocessed suffix may have different decisions. The older independent667.114ms CLIP diagnostic plus historical6.823s non-CLIP Pangea work projects to32.173s, whose ideal all-pipeline two-way time is16.087s. Thus the evidence does not prove that careful two-core FP32 execution is impossible, but it does not establish an18s pass either.

Even eliminating every observed non-ORT overhead would save at most5.55% in this particular prefix. Removing a PNG roundtrip cannot by itself explain the required improvement. Exact CLIP memoization cannot remove any of the38 distinct Pangea scene tensors. The existing request memo already eliminates repeated full-image/whole-crop NudeNet work: only14 actual NudeNet forwards occurred for14 frames; all observed actual model input keys were distinct within each model.

## Existing protections and the completed lifecycle improvement

The current animation reader validates advertised/decoded frame counts and format structure, composites every displayed GIF/APNG/WebP canvas, and checks fixed bounds:128frames,4MiB original bytes,4,194,304pixels per frame,33,554,432total pixels and18seconds. An ALLOW requires every required frame. A sufficient positive block can end with a protected static replacement. No source sampling, visual similarity, first-frame ALLOW, skipped scene classifier or deadline reset is a valid acceleration here.

The original ORT wrapper already uses ORT_ENABLE_ALL, ORT_SEQUENTIAL, CPU arena/memory patterns and1/1 threads. The image graph and adapter are fixed batch one. Passing a batch to that adapter or disabling optimization is not an evidence-backed speed fix.

The previously proposed cancellation-ACK stage is now implemented and qualified separately. The actual full-runtime WireGuard controls completed2026-11-29 00:47:11.425 UTC; two matching ACKs were29.121/29.620ms, worker reuse/shared-survivor and active shutdown passed. That removes unnecessary worker/model cold starts after acknowledged cancellation. It improves recovery and protects other requests; it does not reduce the38 required Pangea model evaluations. The later load matrix stopped at its shared-host memory guard and retained latency failures; it did not establish final performance acceptance.

## Concrete unchanged-FP32 opportunities, with explicit limits

### 1. Retain the existing ACK/reuse improvement and fix ownership races

This is the first useful server-side performance improvement because a genuine timeout should not force a five-second model reload when the worker acknowledges cancellation and is reusable. Queue/pool ownership remains with the queue lane. Matched generation/request identity, no ACK reuse after unknown errors and hard-kill fallback remain mandatory. Complete the already scoped race fix and final controls; do not broaden worker reuse by interpreting arbitrary error text.

### 2. Bound fair animation work separately from its final verdict

The existing `ANIMATION_SCHEDULER_DESIGN_2026-11-28.md` remains the right architecture for fairness: bounded begin/step/finalize state, serial compositing, one actual frame quantum, cursor lifetime/byte accounting, deadline fixed from original admission, cancellation/finally release, and coalesced subscribers sharing one result. A finite cursor budget must charge source bytes and all retained RGBA/disposal canvases, not merely encoded input bytes. Two admitted worker cursors can add tens of MiB each under the existing two-worker cap.

Frame quanta allow short static requests to run between animation frames. They do not inherently accelerate the same cold animation. A frame with12 real crop classifications can still be expensive, so fairness must measure actual time spent rather than claim a subsecond frame quantum. Do not emit original animation bytes while its verdict remains incomplete.

If there are no competing requests, a later two-worker frame strategy could use otherwise idle CPU. It would need a single bounded compositor, at most two materialized frames, order/coverage accounting, parent-owned absolute deadline and cancellation of every in-flight child. It cannot simply share the current mutable cache/diagnostics/pipeline across two Python threads. That is a separate scheduling implementation and acceptance gate, not a configuration toggle or a claimed measured speedup.

### 3. Exact MobileCLIP memo, only where observed inputs repeat

The existing `RequestInferenceMemo` already uses role, output selection, input names/shapes/dtypes and exact tensor SHA; it returns cloned numeric outputs, charges keys/arrays and clears in finally. A separate MobileCLIP role could reuse identical model outputs without reusing person IDs or skipping detector, crop, score or policy work. Its existing2MiB/16-entry total budget must remain shared and unchanged; the configured model is fixed for the request.

Do not implement this solely on an assumed benefit. The single approved public34 quality harness now records actual CLIP tensor hashes uniformly with no extra forwards; after its fixed run those receipts can quantify potential repeated inputs without a new inference experiment. Require meaningful saved forwards, exact output/decision parity and cancellation/memory controls before a patch. Pangea's measured benefit is zero, and inter-request duplicate bursts are already handled by parent singleflight/cache.

### 4. Monotone positive full-image NudeNet proof

The pinned policy's NudeNet branch is an OR: a configured raw-label threshold on a merged detection can independently require BLUR, regardless of later person classifications. A correctly implemented early sufficient positive proof could avoid later expensive detector/CLIP work on some already-blocked inputs while retaining the same policy. This is a computation opportunity, not a new threshold or label rule.

Before implementation, prove that the existing merge operation preserves the qualifying raw confidence and label, bind its valid source ID/status, construct the exact partial-coverage ledger, and verify the current coverage guard accepts only sufficient positive proof. Negative or ambiguous full-image evidence must continue through the full existing pipeline. An early block must still produce the ordinary valid strong-blur output; missing models must not masquerade as positive proof. Preserve all original scores/labels and measure actual opportunities in already-retained receipts before creating new calls.

No performance gain is measured for this proposal. It will not help Pangea, whose inspected frames were allowed. It can reduce work for real positive images, and it is structurally safer than skipping person/scene inspection on negatives. The current native/server false positives remain quality defects; early proof must neither conceal them nor be presented as an accuracy improvement.

### 5. Codec work and thread settings are secondary, bounded studies

A downstream decoded-frame entry point could avoid encoding a known composited frame as PNG only to decode it again, while retaining full byte/hash provenance, alpha compositing, exact pixel identity and every per-frame model/policy step. The pinned Vendor pipeline currently exposes byte input; such a change requires an owned adapter and parity, not Vendor edits or unverified monkeypatching. The5.55% upper envelope above bounds what this particular overhead class alone can plausibly solve.

A single two-thread FP32 worker versus two one-thread FP32 workers is also a valid fixed comparison under the same two-core total budget. It changes CPU scheduling, not model policy, but needs numerical/protected-output parity, cancellation, worker count/memory and fair concurrent-page measurements. No thread comparison was run in this review. The one-CPU public34 quality run is not that comparison.

## Decision

Finish the already frozen quality pass and the queue ownership/lifecycle correction first. Retain Pangea's18s cold failure as open. Use the new observations to reject or justify exact-memo work without extra model calls; use existing positive proofs only after merge/coverage semantics are proved. A fair bounded frame scheduler addresses page starvation, while any claim of18s all-frame completion needs a new measured result under declared resources. All rejected FP16 and INT8 evidence remains intact; hardware/GPU costs remain subject to the existing independent budget approval gate. This review starts no GPU and authorizes no spending or release.
