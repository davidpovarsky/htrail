# Modal/T4 diagnostic plan — 30 November 2026

## Decision and present state

This is a **source-only, unexecuted diagnostic plan**. It does not authorize a GPU launch. The exact current FP32 image pipeline remains the target because it is the current implementation, not because it has passed release qualification: the frozen remote80 run scored ALLOW **36/40** and BLOCK **35/40**, below the unchanged minimum of 36 in each class. Native80's separate 37/40 results do not qualify this remote implementation.

The FP16 lane is closed as recorded in [CPU_FP16_PERFORMANCE_CONCLUSION_2026-11-30.md](CPU_FP16_PERFORMANCE_CONCLUSION_2026-11-30.md). Its proposed one-session, zero-forward serializer was never executed. The original FP32 two-thread result remains valid for isolated calls; the mode remains inactive because it used 8.58% more CPU and did not establish shared-gallery throughput.

Preparation read source, historical receipts and public input bytes. It created **zero model sessions, zero forwards, zero Modal calls and zero account changes**. No application, container, image build, purchase, permanent service or production configuration was created.

## Why the retained T4 script cannot simply be rerun

The seven retained script/report identities are frozen in `source-audit.json`. The previous worker constructs the older classifier runtime and face fallback directly. It omits the current downstream coverage, scene-evidence, animation, SVG, strong-blur, memo and cancellation wrappers. Its original configuration is a historical experiment, not the present product route.

The historical timings remain useful background: approximately 14.57 ms median for MobileCLIP, 80.73 ms for the earlier 17-image pipeline, and 294.2 ms median for a later 17-image private RPC trial. The larger burst receipts show queue/delivery overhead. They used different code and dependency versions; they are not current full-route, page, physical-iPad or representative-gallery acceptance. A legacy local cache simulation does not establish production cache behavior.

The current direct pipeline is frozen to runtime identity `cd25adbdaf5aa5ddee35429332fafb611183d1a0ed75e404dbfd88fca1487131`, source `0c906fd843d6b858abfa4bcf712c54211164633a`. Fifteen direct pipeline/configuration dependency files were checked against the current canonical checkout and match. The full 29-file retained runtime recipe, classifier contract, original model manifest and exact CPU configuration are included in the audit. Transport source changes outside the direct factory are not claimed to have been tested by this plan.

## Frozen workload

The manifest contains **100 distinct already observed public JPEGs**, with 25 in each allow/block × portrait/biographical-photo cell. Selection uses the retained original-240 membership, sorts by SHA256 and ID within each cell, takes the first 25, then interleaves cells by rank. Correctness was not a selection input. No fifth80 image is included.

All 100 byte hashes and sizes were verified without decoding or inference. Their total is **4,941,447 bytes**; the largest is 428,741 bytes. The retained CPU outcomes are ALLOW 47/50 and BLOCK 50/50 for this selected subset. Its three existing false positives remain included. These are reused observations, not a new accuracy estimate.

The additional request is the original **38-frame Pangea GIF**, SHA256 `21de2a3e19a60fd4d933919f6aa491a775fa1a42d0709aa3e677fac51d712bdd`, 316,480 bytes. All displayed frames and the original **18-second product deadline** are mandatory. Its 24 formerly unprocessed frames have no assumed prediction.

The future sequence has exactly three original ONNX sessions, one YuNet instance and the three existing zero warmups. The MobileCLIP warmup output can be captured at its existing call and compared with the saved original FP32 zero embedding; no extra forward or exported graph output is permitted. The screen requires finite values, nonzero norm and cosine at least 0.9999, and records maximum absolute/RMS differences. Passing one zero input would only permit the diagnostic to continue.

The image phase has **100 static requests followed by Pangea once**, without repeated image warmups, alternate inputs or retry. The fixed upper bound is 5,247 ONNX calls including warmups, derived conservatively from the existing per-frame limits, and 138 YuNet calls. Actual counts must be reported and normally will be much lower. Decision-cache reuse is disabled as in the pinned configuration; request-local exact-input NudeNet memo remains. Warm-cache and browser-route testing are outside this first diagnostic.

## Proposed resource and timing envelope

| Item | Frozen proposal |
| --- | --- |
| GPU / containers | One T4; one container and one class instance |
| CPU / memory | Request and limit of two CPUs / 4,096 MiB |
| Pipeline concurrency | One serial pipeline; up to six client RPCs, at most five waiting at the server |
| Warm capacity | Minimum 0, buffer 0, scaledown window 2 seconds |
| Retries / variants | Zero; container identity changes abort |
| Startup / platform function limit | 90 seconds / 20 seconds |
| Product request deadline | 18 seconds, including server admission |
| Workload / owned-app watchdog | 180 seconds after readiness / 300 seconds outer controller |
| Oracle client | CPU quota 25%, memory maximum 512 MiB |
| Evidence archive | At most 32 MiB; stop and retain the failure if exhausted |
| Host precheck | At least 2 GiB available memory and 256 MiB free disk |

The one-pipeline choice is explicit: it avoids concurrent mutation of current frame geometry and request state and measures one full pipeline per GPU container. It does not reproduce the two-worker CPU service.

The current installed Modal 1.6.3 resource-conversion source supports explicit request/limit tuples; its SHA256 is retained. Official [resource documentation](https://modal.com/docs/guide/resources) confirms that scalar CPU/memory values are requests and that explicit limits are separate. The future executable must verify the effective limits and retain their receipt.

Modal's [timeout documentation](https://modal.com/docs/guide/timeouts) separates startup from execution, excludes scheduling from an execution timeout, and applies it per attempt. The plan therefore also requires a monotonic workload watchdog, explicit zero retries, owned-request cancellation and an outer owned-app stop. A timeout or max-container setting is not an invoice cap. [Scaling documentation](https://modal.com/docs/guide/scale) also distinguishes minimum, maximum, buffer and idle settings; only one class instance is allowed.

## Measurements and stopping rules

Every row retains its input digest, request state, client admission wait and RPC elapsed time; server queue, pipeline and existing model/rewrite timing; actual model calls, providers and available node-placement evidence; action/reasons, evidence completeness and protected-output validation. Compare both the retained CPU action and the original frozen label, reporting them separately.

Record p50/p95/p99 using nearest rank with the sample count, the unique-image phase wall time, all errors and all 101 ledger rows, including unstarted rows after an abort. The residual between RPC and server time includes delivery, scheduling and serialization; it must not be labeled pure network latency. Resource observations must occur during the same requests and add no inference.

A source, input, dependency or provider mismatch stops before image work. A failed zero screen, unexpected CPU-only main execution, timeout, incomplete decision, invalid protected output, CPU-action difference or exhausted budget stops new submissions and preserves all in-flight outcomes. At an 18-second deadline, cancel only the matching request. An unacknowledged cancellation after one second kills and reaps only the owned worker and aborts the experiment. No region/model/precision alternative or retry follows automatically.

Finally stop the recorded ephemeral app, verify its container/worker termination, preserve counters and the production PID/start/restart identity, and report app-scoped actual usage where available. If billing attribution is unavailable, say so; do not allocate unrelated workspace usage to this benchmark.

## Remaining launch prerequisites

The plan is intentionally not executable yet. Root owns account authentication and launch scheduling.

1. **Saved financial boundary:** verify the current saved workspace Usage budget, net Spend limit and applicable remaining credits in the authorized account. The owner-reported USD30/zero-dollar values remain unverified. The retained November usage of USD0.09002797 with zero billed amount establishes historical usage only. The root's newer console observation was a login page. No login, setting change or extra account read was attempted here. Official [budget documentation](https://modal.com/docs/guide/budgets) distinguishes pre-credit usage and post-credit spend; neither historical usage nor an environment default proves either saved workspace setting.
2. **Physical browsing prerequisite:** retain the existing task requirement for an evidenced working physical-iPad/browsing baseline before the GPU benchmark. This lane did not establish that prerequisite.
3. **Exact GPU dependency lock:** the current CPU environment uses ONNX Runtime 1.27.0, while the historical T4 image uses 1.23.2/CUDA12.6.3. Current official [CUDA-provider documentation](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html), retrieved 30 November 2026, specifies CUDA13.0 for the default 1.27 GPU package and a separate CUDA12 build requiring at least12.8. Freeze an actual same-version GPU wheel, compatible image digest, cuDNN and architecture-appropriate dependencies. Preserve the truthful OpenCV metadata contract; copying an ARM binary or manufacturing metadata is not a port. No wheel download/build or GPU compatibility session was performed.
4. **Reviewed implementation:** build the external bounded RPC harness without modifying the pinned classifier/policy/model sources, and verify admission/cancellation/cleanup with synthetic controls only. Freeze its exact source/image/configuration identities and receive root's launch grant under the already verified financial boundary.

No current price, remaining balance or new cost allowance is invented. No performance result, complete format result, physical-device acceptance or release qualification is claimed by preparing this plan.

## Evidence

The four files under `tools/filter-quality/evidence/modal-diagnostic-plan-20261130/` contain the exact 100-row manifest plus Pangea, complete source/model/configuration audit, bounded benchmark proposal and preparation receipt. The receipt binds every artifact by SHA256. The benchmark-task scope is [Asana 1220461357904448](https://app.asana.com/0/0/1220461357904448); financial and route prerequisites remain in [1220465992561672](https://app.asana.com/0/0/1220465992561672) and [1220467013046239](https://app.asana.com/0/0/1220467013046239).
