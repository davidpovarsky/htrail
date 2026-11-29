# Header and pool ownership: targeted real-runtime acceptance protocol

This is a source-frozen follow-up to `09ae53c80e99cd9196c94e24760d225713583183`.
It does not replace the failed first matrix or claim a real-runtime result before
the new plan is reviewed and executed. The implementation's independent source
review found no concrete lifetime blocker; that review is not a traffic result.

## Fixed scope

One fresh isolated native WireGuard/H2 phase uses the original FP32 models,
original prompt bank, and qualified V5 output-byte oracle. There are two workers,
eight additional retained bodies, 256 payload-free header waiters, a 4 MiB image
limit, an 18-second acquisition/inspection budget, and a 54-second header wait.
No model, policy, threshold, queue size, or timeout changes are made by this test.

The explicitly reviewed scheduling setting is CPUWeight 1000 with the unchanged
150% CPU quota, MemoryHigh 1536 MiB and MemoryMax 2 GiB. The plan records these
values; the runner reads `cpu.weight`, `cpu.max`, and the owned unit's memory
limits before traffic. Weight is relative priority, not a CPU reservation.
These controls cannot by themselves establish an isolated performance gain over
the earlier weight-100 measurement on the shared host.

The prepared plan must bind the exact integration commit, runtime source recipe,
all harness hashes, base configuration and versioned V5 oracle. The reviewed
preparation source currently expects runtime identity
`4323901a0aa489b704d49112a6b150293b5ba0cc8f978c24e1a8dc5d6c55f5fa`;
the actual plan remains authoritative and requires review if any bytes change.

## One bounded workload

The `ownership` runner mode first selects `lease-race`, without changing the
existing `controls`, matrix, or soak workload:

1. Request unchanged public fixtures 16 and 24 on separate verified H2
   connections, and observe two active worker exchanges.
2. Request eight distinct fixtures 0–7 and two further arrivals 8–9. Observe
   exactly ten charged inspections and ten held header permits, with two
   payload-free waiters. No artificial worker delay is installed. A missed
   natural precondition fails the run; there is no automatic attempt with
   different inputs or timing.
3. Reset the first two client streams. Require two actual matching worker
   generation/request-ID terminal ACKs, each within two seconds. At the
   validated cancellation request and terminal boundaries, bounded count-only
   snapshots must show that header permits still cover charged pool work and
   that deferred release ownership exists. No flow identity or content is logged.
4. Require all ten surviving/arriving requests to match the frozen V5 action and
   output SHA exactly. Require zero capacity rejections, timeouts, model failures,
   recovery attempts, worker replacements, and unverified/original unsafe bytes.
   Safe placeholders do not satisfy this completion gate.
5. Request fresh fixture 239 twice, observe single-flight sharing, cancel one
   subscriber, and require one completed inspection and the surviving qualified
   output, without cancelling or replacing its worker.
6. Reuse the existing ten-request active-stop control. Require real async addon
   close, worker reaping, native WireGuard transport joins and a PID/unit-bound
   normal exit receipt. Safe placeholders during an explicitly requested
   shutdown are reported as shutdown responses, not gallery completion.

This schedules at most 14 images in the race and ten in active shutdown, 24 in
total. Per-request observation remains 30 seconds; the race subprocess is
bounded at 120 seconds and active-stop at 90 seconds. Health probes and headers
do not invoke extra image inference. The existing host-pressure guard can abort
only this attested lab unit. A failed precondition, response, ownership,
resource, ACK or shutdown gate is preserved, with no automatic model retry.

## New ownership evidence

The parent-only observer adds `pool.owned_inspections`,
`admission.inspection_releases`, and `admission.release_requested` to its bounded
snapshot. Existing cancellation events also carry only aggregate ownership
counts. Both the cancellation-idle and final-shutdown assessments require
explicit integer zeros; missing fields or booleans cannot stand in for zero.
The observer never releases resources or changes request/results on behalf of
the runtime.

The separate pure contract checks reject an early header release, absent/full
queue evidence, a missing second ACK, placeholders, capacity rejections,
additional duplicate work, and absent/nonzero release counters. The runner also
rejects a mismatched effective cgroup quota, weight or memory setting and stops
after a failed race instead of proceeding to active-stop traffic. The 34
focused receipt/observer/runner tests passed locally, and Node syntax validation
passed. These controls use no service, network or model session.

## Remaining acceptance boundaries

The first source-only plan preparation at integration `116c0f23368308987ee3b7cc714236265a065136`
was rejected before a plan/service/model was created: the older immutable oracle
preparation was still bound to pre-09ae pool and addon hashes. The negative
receipt is preserved. Only those two already-reviewed lifetime-source hashes
are updated explicitly in the preparation allowlist; a new immutable oracle
preparation must retain every original V5 label, action and output hash. The old
expectation files remain untouched. This is a source-binding refresh, not a new
quality measurement or a waiver of the guard.

This targeted run does not authorize or replace another full matrix, public
browsing, 30-minute soak, production deployment or physical iPad test. The
previous cold-gallery latency/completion failures remain open. In particular,
at two completed images per second a 200-image burst would grant the last body
permits near 95 seconds, which is inconsistent with a 54-second header wait even
if the 100-second gallery target were achieved. That analytical discrepancy is
recorded for a separate bounded scheduling/deadline design; this comparison
does not alter the frozen 18/54-second configuration or relax the latency gates.
