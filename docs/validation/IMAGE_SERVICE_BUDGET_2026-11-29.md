# Bounded image service budget — 29 November 2026

## Scope and preserved evidence

The previous 54-second header wait and 18-second combined acquisition/queue/inference limits remain the recorded configuration for every earlier result. They are not reinterpreted after the failures. The root coordinator approved implementation review of the explicit 100-second dispatch and 120-second finish envelope described here. Actual inference or a new load matrix requires a separate frozen plan and grant.

The existing active-work limit starts when a body permit is granted, then is reused while downloading and waiting for an available worker. The pool's own 18-second clock also starts before its worker-queue wait. A valid body can therefore lose its execution budget to unrelated queued work. The independent 54-second header deadline cannot support a 200-image gallery near the frozen 100-second completion target.

With two workers and ten retained-body permits, if each worker services one image per second, the final group in a 200-image burst receives body permits after approximately `(200 - 10) / 2 = 95` seconds. The final worker dispatch is near 99 seconds and completion near 100. This calculation is an illustrative service-rate assumption, not a measured throughput improvement or a worst-case guarantee. An 18-second worst-case inspection cannot yield 200 completions in 100 seconds on two workers. The frozen latency targets continue to fail when actual throughput is insufficient.

## Immutable stage budgets

| Boundary | Proposed bound | Meaning |
| --- | --- | --- |
| Request headers arrive | Record monotonic arrival once | Scheduling hints may bypass image admission, but a later unexpected image response cannot obtain a fresh overall clock |
| Actual worker dispatch | Arrival + 100 seconds | One common bound covers payload-free admission, origin acquisition and retained-body queuing |
| Complete result for that subscriber | Arrival + 120 seconds | Fixed overall budget; cache/coalescing cannot renew it |
| Origin connect, headers and body acquisition | At most 18 seconds from the body permit | Also clamped to the remaining dispatch/overall budget |
| Actual worker execution | At most 18 seconds from worker assignment | Queue residence no longer consumes this clock; individual subscribers still obey their overall deadline |
| Shared unique job's retained-body queue | Capacity-derived, immutable at creation | `max(1, floor((capacity - 1) / workers)) × execution_limit`; 72 seconds for the current 2+8 pool |

The 100/120 envelope is an explicit bounded scheduling policy change. It is not a change to the performance acceptance targets or to the models' execution limit. Later duplicate subscribers cannot extend a unique job's 72-second queue bound or 18-second execution bound. A subscriber can expire independently while another still needs the shared job; only departure of the final subscriber cancels the aggregate. Release of body/header ownership still waits for the existing terminal acknowledgement or hard-drain cleanup.

The maximum body count stays ten, each body stays at most 4 MiB, the payload-free waiter limit stays 256, and the parent cache stays 16 MiB/512 entries/300 seconds. Per-connection round robin and the no-overtaking rule remain. Critical non-image requests continue to bypass image admission; unexpected image MIME responses still must obtain an immediate bounded permit or receive a safe replacement. No image is forwarded before a complete inspection. New constants/effective policy are exposed explicitly to the next configuration/plan instead of reporting the old 54-second setting as active.

## Transport and cancellation details

The pre-origin request-header seam remains the backpressure point. The code must not move waiting into responseheaders, where the pinned proxy can accumulate uncharged origin data. One immutable service budget is kept as bounded scalar metadata; source contents and browsing URLs are not added to telemetry.

Separating active inference removes the old incidental acquisition-deadline check inside inspect. To preserve the actual 18-second acquisition limit, the HTTP body seam records completion at the real end-of-message boundary and checks expiry on data/end events as well as the existing wakeup. A delayed wakeup cannot make a late body timely. A local virtual-image response uses its response-entry boundary. Body streaming never resets the acquisition deadline.

Pool dispatch is an explicit future containing its monotonic assignment time, or a terminal-before-dispatch marker. That future must settle on every path, including cancellation before the aggregate task's first instruction, queue expiry, worker failure and close. Receipt of a dispatch marker is checked against each subscriber's own immutable dispatch deadline. Worker execution uses a separate clock. Existing generation/request identity, cancellation ACK, drain leases and exactly-once release remain authoritative.

The aggregate retains only its subscribers' immutable scalar budgets. At the actual worker-assignment boundary, at least one subscriber must still be eligible. This explicit check prevents a ready queue getter from dispatching after every subscriber has expired while timeout callbacks were delayed. A completed, policy-qualified cache result may be returned after the dispatch boundary because it starts no new work; it must still be delivered before that subscriber's finish boundary.

Timings must identify admission wait, body acquisition, retained queue wait and actual execution separately, including on failures. Bounded timeout phase enums distinguish a queued subscriber's budget from active execution. The existing safe replacement representation is retained; no timeout is counted as a completed gallery image or a valid positive quality decision.

The embedded-image implementation is incorporated from canonical `324347b846726df2307546d69114a571009ca772` before editing. It routes uninspected virtual images through the same image hooks and preserves the trusted terminal return plus document/client/done cleanup hooks. No classifier, worker model, prompt, threshold, Vendor source or production service is changed by this work.

## Meaningful verification and later actual gate

Deterministic controls must prove queue residence longer than the active limit can still receive the full bounded execution window, dispatch exactly at/after the boundary cannot slip through, final budgets never reset, a late duplicate cannot extend the aggregate, expiry of one subscriber preserves a valid survivor, and slow bodies remain bounded. Cancellation, unavailable/recovering workers, close before task start and host-pressure-triggered shutdown must settle dispatch and ownership futures without leaving charged inputs. Existing cancellation/ownership controls are reused and rerun only where these paths changed.

The next actual comparison must freeze source, settings, V5/V6 delivery oracle as appropriate and both effective budgets before launch. The original 10/25/50/100/200 cold targets, warm-cache targets, critical-resource latency gates and 180-second client observation window remain unchanged. Larger counts should not proceed after a safety, transport, resource or shutdown failure. A longer but bounded wait is not itself a latency pass. The 38-frame animation's 18-second active-work gate and all physical-iPad gates remain independent.

## Completed source and deterministic verification

The new ten service-budget controls passed locally and on Oracle with synthetic child workers, zero model sessions and no network sockets. In the scaled queue control, the fourth job waited 367 ms before executing for 124 ms under an unchanged 300 ms active limit. The old combined clock would expire that queued job. Separate cases prove delayed assignment performs zero forwards, a late duplicate cannot renew the aggregate queue, an expired subscriber preserves a live survivor, active/final expiry retains bytes through ACK, and an owned stop settles every dispatch/charge future. This demonstrates scheduling correctness, not production throughput.

The existing 11 release-ownership, 11 fair-admission/cache and 17 cancellation controls also passed locally against the changed pool. Oracle's pinned mitmproxy 12.2.3 event controls passed 6/6, and the actual addon/header ownership controls passed 7/7 at 02:53:45–02:53:47 UTC on 29 November. They cover late body data/end events, timely body completion followed by a delayed response hook, critical-resource bypass with a later image MIME, local virtual-image acquisition, immutable hook reentry and the trusted embedded cache. No original image bytes are emitted before the response hook completes in these transport controls.

Three earlier negatives are retained. The first unit used the source-owner UID and could not execute the runtime owner's private venv (203/EXEC; zero tests ran); the corrected unit uses existing UID1002 without changing permissions. The first hook control found that a generated timeout placeholder was stamped as original body completion; the production condition now excludes terminal placeholders. A subsequent fixture failed because its bare Options object lacked the registered body_size_limit option; the fixture now declares the pinned default without changing runtime limits. Final cleanup at 02:54:26 UTC proved an inactive unit, MainPID0, absent cgroup and zero owned test processes. The passing hook unit peaked at 75,657,216 bytes, with zero memory limit/OOM events. These negatives are not rewritten as passes.

Root's later synthetic embedded-response integration is outside this branch's baseline and must remain intact when merging. All `.py` files under downstream are included by the existing release copy/identity recipe, including service_budget.py; the explicit acceptance required-module list and old 54-second plan fields need a separate reviewed update before any actual budget run. A source-only heavy-animation proposal remains separate: this commit does not introduce a 90-second animation execution limit, another queue, new model precision, or a throughput claim.
