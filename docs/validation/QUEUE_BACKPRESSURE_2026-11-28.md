# Pureline P0-01: bounded admission, cancellation, and shared verdicts

## Scope and status

Implemented on `codex/pureline-queue-20261128`, based on
`2e5eeb99cc5a246fa7d65b2f2e7b78864396f377`, in the isolated Oracle worktree
`/mnt/development/projects/pureline-queue-20261128`. This change does not deploy
the production service or alter WireGuard profiles, certificates, model policy,
thresholds, training samples, or the original 240-image quality evidence.

The checked-in v7 receipts cover 74 focused cases: 11 admission/coalescing,
12 process ownership/recovery, 11 HTTP-object/serialization, and 40 actual
mitmproxy socket cases. The network cases include CA-verified TLS and HTTP/2.
Their worker is deterministic: these are transport and lifecycle proofs, not
model accuracy, real-world browsing speed, or physical-iPad acceptance results.
Real models, WireGuard HTTP/3, full browser/load/soak tests, and deployment are
owned by the integration and protocol workstreams.

## Root causes

The v6 response-header path immediately killed every image beyond the two active
workers plus eight queued payloads. A gallery could therefore receive many
broken image streams while capacity was only temporarily busy. Raising that
payload count would increase retained image memory without fixing scheduling.

Moving the same wait into an asynchronous `responseheaders` hook is unsafe in
the pinned mitmproxy 12.2.3 implementation. `Layer.handle_event` accumulates
events in `_paused_event_queue` while the hook is paused; origin `ResponseData`
can accumulate there before the image-body size check executes. The new wait is
placed before the origin request begins, and only for GET requests whose
end-of-stream status is established by the transport event.

Other identified ownership defects were concurrent duplicate work in separate
workers, cancellation of a hook without completing mitmproxy's hook protocol,
and a granted admission slot being released by a reset before its coroutine
resumed. A body-only timer also left a slot held while an origin sent no headers
or stalled during upstream TLS connection establishment.

## Admission and resource bounds

`fair_admission.py` maintains a payload-free FIFO for each connection and rotates
connections after each grant. Existing waiters cannot be overtaken by newly
arriving requests. Flow IDs and connection IDs are ephemeral ownership keys;
they are not included in the diagnostic counters.

Default limits remain **two worker processes and ten retained image slots**.
An additional queue holds at most **256 request-header waiters**, before any
origin image transfer begins. It does not retain 256 downloaded image bodies.
The default queue deadline is 54 seconds, configurable as
`proxy.image_queue_wait_seconds` with a 60-second ceiling. After admission, the
existing 18-second budget covers origin acquisition, body receipt, pool wait,
and inspection. `proxy.max_waiting_image_requests` controls the metadata queue
with a hard validated ceiling of 1,024. Existing configuration works unchanged.

Known document, CSS, JavaScript, font, event-stream, JSON, WASM, and media
scheduling hints bypass the image admission wait. These are scheduling hints
only. Every response still passes the existing MIME/ambiguous-image checks. If
a request that bypassed admission unexpectedly returns an image, it either
gets a free payload slot immediately or receives a valid safe PNG. The response
header hook never waits while unbounded origin data is arriving.

The existing 4 MiB image-body ceiling and bounded compressed decoding remain.
Ten slots therefore bound raw image buffering at 40 MiB; decoded representations,
IPC, normal connection metadata, model memory, and replacement/cache memory are
additional bounded resources, not included in that raw-body number. Actual
resident memory must still be measured in the integrated real-model soak.

Actual queue exhaustion, deadline expiry, startup unavailability, oversized
bodies, and worker failure produce complete replacement images with coherent
content headers and `Cache-Control: no-store`. The upstream transfer is
cancelled at its stream boundary. Capacity alone no longer calls `flow.kill()`
or resets the user's client connection. Original uninspected image bytes are
never substituted as a performance fallback.

## Cancellation, stalled origins, and the pinned seam

Lease release is idempotent across completion, queue timeout, client disconnect,
H2 stream reset, worker failure, and shutdown. Admission verifies the lease
still exists when a grant resumes, covering reset-after-grant races. A reset is
observed before a paused hook can hide it in the stream event queue. The HTTP
hook then completes normally after cancellation, allowing mitmproxy to retire
the stream. If its subscriber is the final owner of an inspection, the worker
and its private descendant process group are killed and reaped before reuse.

A weakly routed timer starts when the origin request is admitted. It covers
silent response headers and body delivery. If the stream is suspended waiting
for `GetHttpConnection`, the timer removes just that stream's pending connection
subscription and completes the exact suspended command with a sanitized
timeout. It closes the pending connection only when no other stream owns it.
Completed images are not retained by a strong timer-to-stream reference.

The process-local HTTP adapter still verifies the exact mitmproxy version and
four source-file SHA-256 pins before installation. No installed vendor files
are edited, and a pin mismatch exits startup with code 78. This is deliberately
a version-pinned integration seam, not a portable API claim. A mitmproxy update
requires review and rerunning these network tests.

During implementation, an initial request-header generator wrapper failed to
forward command replies and caused the 8 MiB streamed-upload test to time out.
The wrapper now forwards values through `generator.send(reply)`. The final
network suite proves that large uploads, large HTML, and first SSE events remain
streamed. This regression was discovered and fixed before the integration
handoff; it was never deployed.

## Concurrent duplicate work and cache

The parent pool coalesces inspections only after the actual decoded input bytes
are available. The key is SHA-256 of those bytes plus normalized MIME within the
immutable pool/runtime instance. URLs, ETags, arbitrary request hashes, or
unverified origin metadata cannot authorize a cache hit. A new runtime/pool
starts with an empty cache.

Only one owned inspection task is created for concurrent identical inputs.
Each subscriber has its own remaining deadline and cancellation state. Losing
the first subscriber does not kill a surviving subscriber's work. Losing all
subscribers cancels and reaps it. Distinct in-flight tasks remain bounded by
the existing pool capacity even before their coroutines run.

The shared result cache is an LRU of serialized completed verdicts with a
**16 MiB total byte ceiling, 128-entry ceiling, and 300-second lifetime**. It
admits only completed model-evidence decisions (`allow`, `blur`, `replace`).
Exceptions and incomplete model evidence are never cached. Serialized result
bytes count against the limit, including replacement-image payloads. Original
input image bytes are not retained in this cache. Existing per-worker behavior
and classifier thresholds are unchanged.

## Timing and bounded diagnostic fields

These response headers are attached to inspected/replaced image responses:

| Header | Meaning |
| --- | --- |
| `x-pureline-queue-ms` | Request admission wait plus process-pool wait |
| `x-pureline-inspection-ms` | Subscriber wall time awaiting the inspection result, including pool wait |
| `x-pureline-origin-headers-ms` | Admission until receipt of origin image headers |
| `x-pureline-body-ms` | Image response headers until the response hook receives the complete body |
| `x-pureline-worker-ms` | Worker exchange time, including IPC/startup/processing; not pure neural inference time |
| `x-pureline-cache` | `parent-hit`, `coalesced`, `worker-hit`, or `miss` |

Fields without a completed timing stage are omitted. A coalesced subscriber
receives the shared job's pool/worker timings; its inspection time is its own
wait. Do not sum shared worker durations across duplicate subscribers as CPU
work. For parent-cache hits, pool/worker duration is zero. The runtime also
exposes bounded aggregate counters for active/peak admission, waiting/peak
waiting, total/max admission wait, releases, cancellation, pool wait, worker
time, coalescing, and cache bytes/hits/evictions. No URL, body, cookie,
credential, certificate key, or user browsing history is added to diagnostics.

## Verification and receipts

Executed under the existing Oracle runtime account using
`/srv/pureline-poc/.venv/bin/python`, with `PYTHONDONTWRITEBYTECODE=1` and
`PURELINE_EVIDENCE_DIR` directed to an isolated test-artifact directory. Source
edits and Git operations were made as the existing `ubuntu` source owner.
Permissions, active releases, user keys, and production service state were not
changed.

Run from `tools/filter-quality`:

```sh
python check_queue_admission.py
python check_process_bounds.py
python check_runtime_http.py
python check_http_network_bounds.py
```

| Receipt in `tools/filter-quality/evidence` | Cases | Evidence |
| --- | ---: | --- |
| `queue-admission-v7.json` | 11 | 200 waiters complete; fair connection rotation; caps; timeout; reset-after-grant; 100 duplicates = one computation; independent subscriber deadlines/cancellation; byte/entry cache bounds; failures excluded |
| `process-bounds-v7-regression.json` | 12 | Process/descendant kill, spawn cancellation, deadlines, invalid reply/crash recovery, bounded distinct work, shutdown |
| `runtime-http-bounds-v7-regression.json` | 11 | Real mitmproxy response serialization, compressed allow preservation, valid placeholders, nonimage streaming, hook completion after cancellation |
| `http-network-admission-v7.json` | 40 | Actual TCP/TLS/H2 network behavior, size/decode limits, no pre-verdict image leakage, body/header/TLS stalls, bursts, resets, connection reuse, streaming and source-pin refusal |

The network burst cases submit 10, 25, 50, 100, and 200 distinct fixture images
and all complete. They prove payload admission rather than speed of real model
inference. Ten held responses plus an eleventh queued request prove that only
ten origin requests start before a slot is released. Critical HTML still loads
during that saturation. A misleading critical hint returning an image gets a
valid PNG instead of bypassing inspection.

The H2 case sends 50 unique image streams concurrently through a real
CA-verified TLS connection. Further cases reset a queued stream and an active
stream, verify surviving streams complete, and reuse the same H2 connection
after those resets. Silent headers and stalled upstream TLS both terminate
around the deliberately shortened 800 ms test deadline, release their lease,
and return a safe image. These are not WireGuard or physical-device tests.

Final receipts contain exact source hashes and UTC execution timestamps. Prior
v6 evidence is preserved. Quality, real Google Images, production resource
use, full 30–60 minute stability, and physical-iPad acceptance must use the
separate integration evidence; this report does not mark them complete.
