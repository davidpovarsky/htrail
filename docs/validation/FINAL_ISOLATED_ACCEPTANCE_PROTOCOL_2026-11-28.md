# Final isolated acceptance protocol

This source freeze prepares the final integrated tests. It does **not** report a
model, WireGuard, gallery, soak, public-browser, production, or physical-iPad pass.
The root integration owner grants each actual CPU slot after reviewing the frozen
source and the generated plan. Production and its keys are outside this harness.

## Identity and scope

`tools/wireguard-lab/run_final_acceptance.py --prepare-plan PATH --expectations GENERATION` performs only
source/configuration/fixture reads. The plan includes the exact source commit,
every staged runtime file and its aggregate identity, all thirteen harness hashes,
the existing public fixture and safe-placeholder hashes, and the unmodified
base-configuration hash. The source recipe covers the cancellation token,
protocol, worker service, pool, full filter worker, runtime, animation and addon,
plus network policy, health, diagnostics and native WireGuard lifecycle hooks.

An actual invocation requires a separate approved copy with
`prepared_for_review_only=false`, an explicit `--approved-cpu-slot`, a unique
`--label`, and `--mode controls|matrix|soak`. The same sources, plan, fixtures and
base configuration are checked again. No automatic retry occurs. A new plan is
required after any source, configuration, model recipe or harness change. The
existing 18-second inspection deadline, 54-second admission wait, two workers,
eight queued reservations and 4 MiB body limit remain unchanged.

All traffic uses the owned 18820 lab client and real encrypted WireGuard over
loopback UDP. This isolates filtering/transport behavior on the shared Oracle
host; it is neither a WAN speed measurement nor a physical Network Extension
test. The existing public fixture oracle supplies exact expected original or
blurred hashes. It is a regression fixture, not a new independent quality set.

The oracle is now selected from an explicit versioned expectations directory.
Its complete 240 rows are bound to the actual original-bank FP32 V5 receipt
`04b7fed24c6409da7cb4e4675b4f904fb1c2e6b9e4be34923b8f1a1ec5712646`,
qualified source `7d24f151e2080dd9a3d1fa70b7a3c56aac9399f2`. The private
index-to-original-source manifest is separately pinned to
`eed58ca45cf605ef123811a3d8211995a424a08eded7ad703e37134f5ed4cf80`.
All ground-truth labels and index order remain unchanged. Existing V2 manifests
are retained; their 240 expected actions and output hashes happen to match V5
exactly, as verified row by row. This matching result does not erase V5's three
quality false positives or make the delivery test a new accuracy denominator.

`prepare_load_expectations.py` permits only the frozen V5 receipt, unchanged
upstream/model contract and configuration, ten byte-identical V5 modules and
the exact seven reviewed transport/cancellation/shutdown deltas. It verifies
complete ALLOW evidence or sufficient positive BLUR evidence and decoded,
distinct replacement hashes. It hashes at most 11.3 MB of original public
fixtures and generates/decodes the pinned dimension-only opaque placeholders;
it imports only the raster-rewrite helper and Pillow, with no model session or
image inference. New public, placeholder and preparation manifests are written
to a fresh directory; no active manifest is overwritten. Each final client
independently checks the plan-selected manifest bytes before traffic.

## Ownership and pressure guard

Before each model phase, refuse low available memory or already severe memory
pressure. During startup, readiness, traffic and stop, record host memory/PSI and
the owned cgroup every second. Abort only the owned client and exact transient
lab unit on any of:

- MemAvailable below 1,536 MiB;
- memory PSI `full.avg10 >= 10%` continuously for ten seconds;
- a sampling gap over five seconds, missing/invalid required observations;
- any owned-cgroup `memory.events` max/OOM/OOM-kill event;
- an unexpected main PID change, restart or stop.

The unit lease checks the exact lab path, unit name, transient fragment, cgroup,
main PID and process start time before stopping. It refuses an already active
other lab phase, PID reuse and replaced units. Startup failures and timeouts
still attempt verified cleanup of the newly created unit and preserve the
negative receipt. It never searches for or kills an unknown browser/process,
and does not alter the production service or other agents' work. Unknown WPE
ownership remains unknown.

The lab unit retains its existing CPUQuota 150%, MemoryHigh 1.5 GiB,
MemoryMax 2 GiB, TasksMax 128 and OOMScoreAdjust 700. A cgroup limit alone does
not establish shared-host stability; host pressure samples are part of the result.

## Real cancellation and shutdown first

The optional, lab-only observer records bounded numeric ownership state, worker
slot/PID/generation, matched cancellation request IDs and accepted terminal ACKs.
It wraps the original methods without changing arguments, results or exceptions.
It never changes the worker command, model, policy, deadline or cache behavior.
No URL, content, crop, score, credential or private key is stored. Ready history
and ACK samples are bounded; overflow or observation failure prevents a pass.

`controls` requires both actual workers to advertise protocol 2 and cancel ACK
support for the expected runtime. It cancels two observed active inspections,
requires at least one actual matched cancelled terminal in under two seconds,
unchanged worker PIDs/generations, no hard fallback, and complete ownership
release. A subsequent request must return its exact expected output. Two
subscribers then share a new image: cancelling one must leave the other correct,
with one completed inspection and no worker cancellation/restart.

Next, the client schedules ten images and publishes an active-work marker. The
supervisor independently observes active work before stopping the leased unit.
Planned connection closure is recorded; original unchecked or unverified bytes
still fail. The final observer must show the awaited addon shutdown, all worker
processes reaped, closed admission, and zero active, queued, draining, retained
or cached pool ownership. The native WireGuard lifecycle must independently
show successful joins on a live event loop with zero connections/tasks/errors.

`ExecStopPost` records systemd's actual SERVICE_RESULT/EXIT_CODE/EXIT_STATUS
before `--collect` can discard the unit metadata. Its source SHA, exact unit,
runtime manifest and positive observed parent PID are checked. A default
post-collection `Result=success` is insufficient. All normal-exit and ownership
fields must be present; absent fields cannot pass by comparing two nulls or
defaulting missing charges to zero.

## Frozen matrix targets

Each count starts a fresh, verified lab runtime/cache generation. The client
observation bound is 180 seconds; this does not change either server deadline.
Each phase measures distinct cold, first repeat, second repeat and duplicate
bursts, with a separate multiplexed connection requesting HTML/CSS/JavaScript.
The first repeat is not called fully warm merely because it is a repeat: a cold
failure can leave work uncomputed. The second repeat requires a complete prior
pass, exact correct outputs, actual `parent-hit` on every image, and zero
additional completed inspections. A duplicate burst uses fresh fixture 239 and
must show exactly one completed inspection with unchanged worker generations.

| Gate | Frozen target |
| --- | --- |
| 10 distinct cold images | All correct within 5.5 s |
| 25 distinct cold images | All correct within 12 s |
| 50 distinct cold images | All correct within 25 s |
| 100 distinct cold images | All correct within 50 s |
| 200 distinct cold images | All correct within 100 s |
| Fully primed repeats, every count | All correct parent hits within 3 s |
| Critical resources, pooled 60 requests | P95 <= 250 ms; maximum <= 1 s; zero errors |
| Complete gallery | Zero placeholders and zero transport errors |

A known safe placeholder can satisfy safety but **fails gallery completion**.
Incorrect/uninspected output, transport failure, observer/ownership failure or
host pressure stops subsequent phases. A latency or safe-placeholder completion
failure is retained while the remaining predeclared counts continue, so the
matrix does not hide a difficult count. No threshold is relaxed after results.

Earlier V2 observations were 5.656 s (10), 17.502 s (25), 35.258 s (50),
59.634 s (100, with nine placeholders), and 95.037 s (200, incomplete). The last
two are not complete-output speed baselines. Public WebKit goals and the Pangea
38-frame/18-second format gate remain separate; safe replacement does not close
the Pangea usability failure.

## Thirty-minute stability

`soak` requires exactly 1,800 seconds of bounded steady and burst/cancellation
traffic using the existing four-session client, exact output hashes and live
health identity. The same pressure guard and final full shutdown proof apply.
Unsafe original detection is evaluated even when a response is followed by a
stream reset. All partial/failed receipts and resource observations are retained.

## Source controls and review

The first local freeze passed 37 pure controls (12 host guard, 17 identity,
receipt, observer and latency controls, and eight supervisor sequencing controls)
plus Python/Node syntax checks. They use synthetic receipts and mocked service
operations: zero model loads, image forwards, network requests or service starts.
The network peer identified missing-positive-PID, missing-charge-field and
wrong-unit-proof false-pass risks during review; these are now explicit negative
controls. Actual integrated cancellation, active shutdown, matrix and soak
results must be appended as separate exact-source receipts after root approval.
