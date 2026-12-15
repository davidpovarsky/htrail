# Wikipedia failure-reason diagnostic — 30 November 2026

## Result

The single reviewed Wikipedia diagnostic completed its two planned visits once. The first visit passed the existing page checks; the second did not commit a navigation before its unchanged 50-second deadline. Full filtering acceptance did not pass: transport recorded two operational error replacements, one with reason `inspection_timeout` and one with reason `worker_failure`. Neither replacement is classified as correct protected image output.

The run identifies two failure categories. It does not identify their underlying causes. No retry, additional public target or causal product fix followed this observation. The original public8 receipts and its six operational replacements remain unchanged.

## Exact execution and scope

The clean canonical source was `58f11f3551b9acc1ba46d89d0819316832084d7f`; runtime manifest SHA256 was `9d9a99abb83bed0cc100573cda95a946da0b5c851f9ff8f37bb2cad8c14f8e16`. Its only runtime change from the preceding public8 collection was the reviewed fixed-enum image failure reason counter.

Frozen plan SHA256: `99d581dca92c3f8b43c16255834fe131bac7251275e5d1aa79461d3976caef51`.
Supervisor SHA256: `5e2501f462487cdf1bd33251993387c022fd129cfb10ea86bb2eb2d63a4c1857`.
Existing collection runner SHA256: `ffff0eea39a7e204f14457fed172bd754dc543abcdd1eedc41ec5e3aff0077dd`.

The collection ran from 12:30:36.485 to 12:32:51.315 UTC. Supervisor elapsed time was 134.96 seconds. It used one fresh worker/cache phase and two visits in the same nonpersistent browser store. The unchanged budgets were 50 seconds for navigation, 120 seconds for the gallery audit and 470 seconds for the browser command, with a 600-second supervisor deadline inside a 900-second outer ceiling. There were no automatic retries.

The actual transport was the established isolated WireGuard over pinned SSH/TCP route to native macOS WKWebView with scoped CA validation. This observation does not establish physical iPad, native WAN UDP, HTTP/3, Network Extension or soak acceptance. The new search functional predicate was not included in this pinned browser source.

## Browser and processing observations

| Visit | Result | Retained observation |
| --- | --- | --- |
| First | Page checks passed, HTTP 200 | 62 of 62 active images and 61 of 61 displayed images loaded. The complete gallery audit took 70.934 seconds; first contentful paint was 1.072 seconds and the first visible image was observed at 3.346 seconds. |
| Same-store repeat | Failed, navigation not committed | The 50.010-second deadline expired. No stale document was inspected and no final navigation status was claimed. |

Transport counters recorded 65 allowed image responses, one blur response and two operational replacements. They also recorded 53 MIME corrections, ten streamed non-image responses and one transport-error aggregate. The two replacements incremented exactly one `image_pipeline_failure_reason_inspection_timeout` and one `image_pipeline_failure_reason_worker_failure` counter.

Separately, worker records contain 82 completed pipeline inspections: 80 allow and two blur decisions, with no worker-reported module failure. Each of the four stage families recorded 82 executions. These are recorded stage executions, not instrumented low-level forward counts. Frame, worker, response and browser-image counts have different scopes; the completed worker summaries do not cover every possible exception before an event is written.

At 12:32:49 UTC the transport retained a connection-closed HTTP error, an upstream TCP connect error with the bounded category `other`, and another bounded HTTP error. These are separate evidence associated with the unsuccessful repeat navigation. The current receipts do not establish that either operational image replacement caused this navigation failure, or the reverse.

## What the source can and cannot establish

The frozen code can originate an inspection timeout in acquisition, dispatch, service, pool queue or execution. The candidate already stores the acquisition phase directly and receives the other four phases through its timing callback, but these transient per-flow metadata were not archived by this collection. The retained enum therefore cannot distinguish the actual phase of this timeout.

The same `worker_failure` reason covers closed workers or pools, readiness, protocol and identity checks, overlapping requests, a sanitized pipeline failure and transport failures. The worker service emits fixed private protocol error codes; the parent currently collapses several of them. Worker standard error is discarded by the existing launcher. The evidence does not identify a particular model, image representation, queue or protocol defect.

Zero memory OOM events and zero completed-event module failures do not narrow these possibilities enough for a causal fix. The next source-only diagnostic proposal preserves fixed timeout phase and fixed failure-origin categories, with synthetic privacy and propagation controls. It does not expand raw logging, response headers, exception text or public targets.

## Resources and terminal ownership

The unit retained the approved CPU quota of 150%, CPU weight 1000, MemoryHigh 1.5 GiB and MemoryMax 2 GiB. Peak unit memory was 960,802,816 bytes; the highest sampled MemoryCurrent was 957,308,928 bytes. Minimum host available memory was 2,423,050,240 bytes. All terminal memory.events counters were zero, and the host guard did not fire.

The native shutdown receipt reports one requested and completed server join, zero pending tasks, zero remaining connections and zero close or wait errors. Oracle PID 159333, its transient service and its cgroup were verified absent. Mac WebKit PID 22387, relay PID 22289 and proxy PID 22290 were verified absent after identity-bound cleanup. The extra Mac helper returned zero, and its standard output and error were retained. The preexisting shared Oracle carrier was not modified.

Terminal verification completed at 12:35:11.934 UTC, after which the canonical pin and Oracle model slot were released. Production remained active with PID 2286638, start_ticks 743462794, NRestarts 2 and MemoryCurrent 691,081,216 bytes. No production, firewall, profile, signing or credential change occurred.

## Archive

The exact source manifests, frozen plan and supervisor, launch/preflight/status receipts, browser receipts, enum counters, worker events and summaries, lifecycle evidence, terminal helper source and receipts, and resource ledger are preserved under `tools/wireguard-lab/evidence/20261130-wikipedia-reason-diagnostic/`. The archive manifest binds every payload by SHA256. The resource ledger is losslessly gzip-compressed with its uncompressed hash and size recorded. A separate source-cause analysis records the limits above without rewriting an original receipt.

The archive contains 32 payload files and one archive manifest; payload size is 443,527 bytes. Its resource ledger contains 260 samples.
