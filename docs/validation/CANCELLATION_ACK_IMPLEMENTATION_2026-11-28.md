# Cancellation ACK implementation: first independent stage

This change implements only the cancellation/terminal-ACK stage of
`ANIMATION_SCHEDULER_DESIGN_2026-11-28.md`. It does not add frame cursors,
change the 18-second request deadline, skip frames, change models/prompts or
thresholds, or claim that the 38-frame Pangea cold usability gate is repaired.

## Ownership and protocol

Each worker generation has a fresh 32-lowercase-hex identity; request IDs are
strictly increasing integers within that generation. The worker advertises
protocol 2 and cancel-ACK support only after real runtime preparation. New
requests and all terminal replies carry both identities. A previous ID,
generation, boolean masquerading as an integer, duplicate terminal response
or unknown response type cannot become another image's verdict. Legacy
fixture/workers that advertise no protocol retain the prior hard-kill path.
Pool, production worker and protocol modules must be deployed together.

A separate private inherited pipe carries at most 256-byte cancellation
messages. The parent's write is nonblocking and smaller than PIPE_BUF; a
blocked/broken control path selects hard-kill fallback. A daemon worker thread
can signal the matching token while the main thread is inside inference.
Cancellation arriving before the encoded body is fully read is retained only
for the immediately next request ID. Late controls for completed IDs do not
cancel a subsequent job; controls with a wrong generation or future sequence
are protocol failures.

Three existing raw ORT sessions are wrapped below the unchanged Vendor
`OnnxSession`. Vendor provider selection, session options, inference locks,
input/output handling and normal error conversion remain intact. A matched
request gets fresh RunOptions for each call. The token sets its terminate
flag and checks before/after inference. The owned cancellation BaseException
bypasses ordinary Vendor Exception handlers and is raised only from the
matched token; provider exception strings are never used to infer cancellation.
Pipeline, person/face-stage and animation-frame boundaries also check the
token. OpenCV/SVG kernels without this termination API remain subject to the
same bounded hard-kill fallback.

## Deadline, leases and memory

One shielded exchange task owns the pipe reader. On an aggregate job's deadline
or cancellation, the client returns at its existing deadline while an owned
background task retains the worker slot, admission count and a conservative
raw/base64/wire-body byte charge. There can be at most one drain per worker,
hence at most two for the existing configuration. No new work uses that slot
until its matching terminal reply is consumed. Shared subscriber semantics
are unchanged: cancelling one subscriber does not cancel an inspection still
needed by another; only the last subscriber cancels the aggregate job.

The default cleanup-ACK grace is 2 seconds, bounded at configuration time to
0.01–5 seconds. It is separate from, and cannot extend, the HTTP inspection
deadline. A matched cancelled/rejected ACK, or a completed result racing the
cancellation, proves the request has left the worker stack. A racing result
is discarded and is never published by that cancelled aggregate task to the
parent verdict cache. The worker releases raw/encoded input references before
writing its ACK. Existing request-scoped memo/geometry cleanup still runs via
finally blocks as cancellation unwinds.

Missing/corrupt/stale ACKs, a stuck provider, invalid control or process death
use the existing private-process-group kill, descendant cleanup and proactive
warm recovery. An uninterruptible dying process remains attached to its slot,
so recovery cannot create overlapping model processes. Shutdown owns pending
spawns, exchanges, drains and recoveries. Added metrics expose draining count,
peak draining, retained/peak request bytes, cancel requests/ACKs/fallbacks and
aggregate drain duration without URLs or input content.

A peer-reviewed close-before-first-step race was reproduced on checkpoint
`8392a295e6d34c34af71fab0979ad43c06650b21`: a newly scheduled drain cancelled
before running its coroutine skipped finally, leaving one admission/active
charge and 534 retained bytes plus an unobserved pipe-reader EOF. The negative
receipt is retained. Drain leases now exist independently of task scheduling,
release idempotently, and close explicitly reaps/releases never-started leases.
All exchange readers are separately tracked and observed. A forced scheduling
control verifies zero remaining admissions, active counts, byte charges,
drains, lease records or exchange readers after that exact race.

## Rejection is a narrow whitelist

Only validated input-size/encoding rejection, exact downstream bounded
animation errors and the explicit SVG-size bound receive reusable typed
rejections. Unknown categories, model/provider failures, malformed framing and
transport errors remain fatal. An inspection rejection still produces the
existing safe failure path; it does not allow original uninspected bytes.
All input bodies are bounded at 4 MiB before process admission/IPC.

## Validation boundary

`check_cancellation.py` uses actual child processes running the production
worker service and cancellation adapter around a deterministic fake provider.
It checks deadline-before-drain, retained leases/bytes, same-process reuse,
fresh options, one/last subscriber cancellation, hard-kill descendants,
stale/duplicate/generation/type errors, bounded rejection, text-only fake
"cancellation" errors, and shutdown. Its evidence explicitly says
`actual_models:false`. Existing process-bounds and recovery controls are run
unchanged to cover old hard-kill/readiness behavior.

Actual installed ORT cancellation and subsequent real-session reuse remain a
separate exclusive-CPU qualification gate. The source/API mechanism and fake
provider tests do not prove that installed model kernels stop within the ACK
grace, nor that model outputs after cancellation are unchanged. No deployment
or production behavior claim is made before that gate and integration review.

## Preserved results before real-model qualification

Oracle checkpoint `8392a295e6d34c34af71fab0979ad43c06650b21` passed the original
16 cancellation controls at 22:54:03–22:54:08 UTC. The following unchanged
process-bounds suite failed: its immediate post-kill recovery request exceeded
the existing 250 ms deadline. This failure is retained verbatim in
`evidence/cancellation-20261128/check_process_bounds.py.log` and
`pure-process-oracle-receipt.json`; the subsequent recovery suite was not run
by that stopped batch. The cause has not yet been established. No timeout was
increased to turn the failure into a pass.

The forced close-before-drain regression was then fixed in
`93d2d157bf3ebdf76ced3772c404795ddada4ae4`. Local Linux x86_64 tests passed all
17 cancellation, 12 unchanged process-bounds and 8 unchanged recovery cases.
Their exact tested process-pool SHA is
`ce0d538be00e1270b9da5dbd6d8af5f1aa409b197f9f6851b7d0527621ebc7f7`.
The current source differs only in an explanatory comment correcting the old
claim that every mitmproxy done hook runs after loop shutdown. Executable
statements are identical. The 37 local results remain local, fake-provider
process evidence; they are not reported as Oracle or real-model passes.

The actual Oracle failure and the local passes are preserved side by side.
After the host incident check, the integration owner released the isolated
process lane. The fixed Oracle 37-case rerun and unchanged 250 ms comparison
passed; exact results and the unresolved original failure are recorded in
`CANCELLATION_PROCESS_RESULTS_2026-11-28.md`. The separate four-forward ORT protocol
and five no-model receipt-failure controls are documented in
`REAL_ORT_CANCELLATION_PROTOCOL_2026-11-28.md`.
