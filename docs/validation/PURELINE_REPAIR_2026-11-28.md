# Pureline Build 602 repair — integration and acceptance record

Status at 2026-11-28 22:05 UTC (29.11 00:05 Israel): **work in progress; release gates are open**.

This is an integration index, not a completion certificate. The live Oracle service
has not been replaced. No new signed build has been uploaded in this repair turn.
Do not interpret simulator previews as a physical Network Extension test.

## Latest checkpoint after the 20:45 snapshot

The detailed sections below retain their earlier checkpoint unless superseded here. Production remains v6. App Store Connect readback at21:50:12 UTC showed602 as the newest VALID build, with David Internal access to all builds;702 is reserved only. GitHub run46172629599 was observed completed/cancelled; this lane did not cancel it.

- Native original240 passed238/240:118/118allows,120/122valid positive blocks, zero errors and incomplete denials. The separate41 challenge still fails19/22allows and14/19blocks. See NATIVE_ORIGINAL240_2026-11-28.md.
- All66 observations of the18-fixture scene-resolution diagnostic are preserved. Tiles helped one blocked fixture and produced unfavorable allowed-control scores; they were not adopted. Established native uncertainty behavior was not silently changed. See NATIVE_SCENE_RESOLUTION_RESULTS_2026-11-28.md and NATIVE_WHOLE_SCENE_POLICY_HISTORY_2026-11-28.md.
- Remote V5 passes four reused quality sets(237/240,36/38,37/38,33/36), but the format gate remains115/116 FAIL. Pangea's38-frame GIF reaches the18-second deadline after14frames, and all38normalized scene inputs are distinct. See REMOTE_V5_REGRESSION_2026-11-28.md. The fresh34 remains unseen.
- Original-bank text-encoder parity passed against official and native references(worst absolute difference2.143e-7, minimum cosine0.99999999999965). One uniform108-prompt bank is experimental only, with no active runtime or image-test change.
- Raw TCP forwarding was discovered by a real encrypted-WireGuard namespace audit. The reviewed guard closes unknown streams before payload forwarding and rejects tcp_hosts bypass. The corrected7-phase audit matched98expected traffic outcomes with full TLS validation. Five abnormal intentional shutdowns are preserved and under lifecycle diagnosis, not counted as stability success. See NETWORK_RAW_TCP_IPV6_2026-11-28.md.
- Inner IPv6 traffic works in the isolated WG path with coherent routes. Partial IPv4-only AllowedIPs plus advertised AAAA can timeout. Oracle has no public IPv6 prefix/route; native public IPv6 needs a non-reversible shared-VCN enablement and subnet/VNIC/routing/security/guest changes. No shared network mutation was made. Physical containment remains open.
- Earlier Chromium runs used a CA-SPKI verifier exception and are functional browser controls, NOT full TLS-validation acceptance. Matching-chain hostname/expiry/chain checks can be bypassed despite ignoreHTTPSErrors=false. The root harness now has no verifier bypass and requires separately verified trust for intercepted HTTPS. Strict native WebKit SecTrust and protocol negative-certificate controls remain separate valid evidence. Upstream verification remains enabled.
- A separate global OOM at21:15:07UTC caused one automatic production restart. The187lab was stopped and tests received lower OOM priority with explicit memory limits. The original user's no-OOM observation is unchanged. See ORACLE_MEMORY_PRESSURE_INCIDENT_2026-11-28.md. Latest root observation was productionPID1979963/NRestarts1, active.

The final200-image matrix, final-runtime browser/gallery checks,30-minute full-filter soak, production cutover and signed TestFlight delivery remain open. Historical failures are retained.

## Starting evidence and scope

The owner's physical iPad test took place on 28 November, approximately
19:48–19:56 Israel time, using Build 602 from
`d89d53106d5db87aaa4c9356c9114dbe76daa839`. WireGuard connected and handshook, but
browsing was slow, Google Images did not finish, and an obsolete local-capture
stopping message remained visible. IPv6 was not in the profile. The public CA
provided to the owner matched the live server CA.

The reported server HTTP, DNS, QUIC, TLS, capacity, and model counters include
process-lifetime totals. They are not all measurements of that physical test.
No service crash or OOM was reported in that observation window.

The original independent 240-image result (236/240, 98.33%) is retained. All later
results below have separate source versions and receipts. Failed experiments,
invalid harness runs, and corrected test expectations are retained rather than
silently replaced by passing numbers.

## Owners, sources, and release controls

- Canonical integration worktree: `pureline-integration-20261128`, branch
  `codex/pureline-integration-20261128`; integration checkpoint before this report:
  `027d8be4f0f7dd412c65344dd3d1d34407d34470`.
- Separate queue/native, protocol/recovery, and model-quality worktrees have one
  owner each. Actual Oracle model jobs are serialized between lanes so benchmark
  intervals do not accidentally overlap.
- Lab WireGuard keys and lab CAs are separate from the owner's production profile.
  Test fixture interception and no-inference controls must never be deployed.
- Production remains on `20261127-wireguard-header-bounded-v6`.
- A root-only rollback snapshot was prepared at
  `/srv/pureline-poc/rollback/20261128-build602-repair-preflight`. It contains the
  previous unit, effective drop-ins, configuration, hashes, and service properties.
  This is preparation, not evidence of a deployment or rollback test.
- Build 702 is reserved for this lane; App Store Connect must be checked again
  before using it. Another owner's existing Build 701 workflow is not cancelled.

## Defects identified and implemented changes

### Admission, cache, and model process lifecycle

The old response-header capacity branch killed image requests when two processing
slots plus eight queue reservations filled. The new admission path waits with
bounded reservations, fair per-connection scheduling, cancellation cleanup, and
safe image replacement on a real capacity/deadline failure. Non-image critical
resources do not wait behind image inference. Original uninspected image bytes
are never a successful filtered response.

Identical simultaneous image content shares one owned inspection. The parent
result cache is bounded by both bytes (16 MiB) and entries (512); MIME, content
hash, and immutable runtime identity are used rather than trusting a URL or
client validator. Per-image exact-tensor reuse removes repeated model executions
without changing model thresholds or reusing approximate results.

Real Chromium navigation then exposed a second lifecycle defect: cancelling an
active inspection correctly stopped its worker, but the old pool only restarted
the worker when a later uncached image arrived. Idle or cache-only browsing could
therefore leave the filtering health endpoint honestly reporting unavailable.
The repair proactively owns one bounded recovery task per worker slot, waits for
the actual model-ready acknowledgement, reaps the old process before replacement,
limits retries, and prevents shutdown from respawning workers. Recovery tasks do
not retain a request body/context. Exhaustion remains visible as unavailability.

Recovery source `31ceef42f43594a41df5e4717ab739a3b4e84c17` was integrated as
`8907e7af230238b99ef9f91b068351972996b444`. Its 71 focused process/admission/real
HTTP tests passed, including OS process ownership and concurrent HTTP/2 resets.
The actual-model cancellation → idle/cache-only → health recovery test and
subsequent public WebKit navigation are still pending at this checkpoint.

See `PROCESS_POOL_RECOVERY_2026-11-28.md` and
`tools/filter-quality/evidence/recovery-20261128/`.

### QUIC, TLS, and IPv6 containment

The lab distinguishes HTTP/1.1, HTTP/2, and forced HTTP/3 over actual encrypted
WireGuard traffic. Positive and negative CA/hostname/expiry/pinning controls are
separate. An ordinary raw UDP forwarding path was found to bypass interception;
the strict filtering policy disables that bypass. No upstream TLS verification
was disabled.

The TCP fallback candidate refuses a valid QUIC v1 Initial promptly, with a
bounded authenticated QUIC response, and strips filtered Alt-Svc advertisement.
The isolated seeded-client control changed six retries over eight seconds into
one prompt refusal, followed by working HTTP/2. This is a measured fallback
mechanism, not a claim that every QUIC client is compatible. A later 50-stream
full-model HTTP/3 experiment timed out; it is not a successful delivery result.
The candidate production setting is explicit TCP fallback, not unverified H3.

Diagnostic v3 output uses an allowlist of side, transport, stage, category,
protocol, address family, and bounded timings. Raw exceptions, browsing URLs,
cookies, credentials, and content are not published in telemetry. Client trust,
upstream validation, cancellation, and transport failures are distinct.

The current Oracle host has no usable public IPv6 route. Adding `::/0` alone is
not presented as working IPv6. The app uses the system containment setting and
truthful coverage text; dual-stack/IPv6-only physical behavior remains a gate.

### App interface and lifecycle

One main connection screen selects local or remote filtering and uses a central
connection action. Original capture tools remain under advanced controls. The
central coordinator handles Network Extension states, serialized profile
transitions, on-demand disabling, refreshed preferences, generation-scoped
errors, and connection/request epochs for statistics. A connected tunnel and
healthy filtering are separate observations. Remote readiness requires a fresh
nonce response; local readiness requires applied policy and an engine heartbeat.

Simulator previews explicitly display that no VPN is running and avoid real
profile operations. The existing 33 unit tests and six distinct UI scenarios
passed after a strict accessibility query repair. An actual screenshot revealed
insufficient contrast in the navigation title; the two-line color-scheme fix was
then checked by a further passing simulator transition test. Screenshots are in
`build602-repair-20261128/`.

Physical lock/wake, app relaunch, local/remote switching with real Network
Extensions, rapid taps, Wi-Fi/cellular handover, and IPv6-only operation cannot be
closed by those previews. They remain explicitly open.

### Native classifier correctness

The native lane now records a complete bounded inspection ledger, preserves crop
provenance, handles visible edge boxes, reuses exact repeated model inputs, and
fails closed when required evidence is missing. A separate adapter corrects the
Vision object-detection confidence boundary: a normalized label confidence must
be multiplied by the enclosing observation confidence. The latter can exceed
one for a Core ML request. This was verified against direct model outputs and
synthetic API fixtures; model weights and policy thresholds were not replaced.

The original decoder's inflated class scores caused false policy evidence.
Correct calibration can also remove an old accidental block, so the change is
not claimed to improve every quality case. The frozen 41-image challenge set
contains 22 allow and 19 block cases. Confidence-only replay yielded 19/22 correct
allows and 14/19 correct blocks, with no incomplete ledgers. It fails the class
quality gate. A test that incorrectly expected a score of .327 to pass a .30
policy threshold was corrected; the product threshold itself was not changed.

The next isolated native experiment preserves the whole frame for the
whole-image fallback instead of center-cropping away scene edges. Its 80-method
runtime suite is running at this checkpoint. Geometry preservation is a causal
fix, not proof of classifier accuracy. See `NATIVE_COVERAGE_2026-11-28.md`.

## Measured load results

The final V2 matrix below used two model workers, CPU quota 150%, a 2 GiB memory
limit, real native UDP WireGuard transport, and isolated fixture origins. It is
not iPad WAN latency. Each count had a fresh server/cache generation. The first
repeat can still fill entries missing after a cold deadline.

| Images sent together | Cold elapsed | Correct filtered responses | Safe placeholders | Client deadlines | First repeat elapsed | Same-image burst elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 5.656 s | 10 | 0 | 0 | .046 s | .974 s |
| 25 | 17.502 s | 25 | 0 | 0 | .092 s | 1.060 s |
| 50 | 35.258 s | 50 | 0 | 0 | .176 s | 1.176 s |
| 100 | 59.634 s | 91 | 9 | 0 | 5.564 s | 1.591 s |
| 200 | 95.037 s | 146 | 8 | 46 | 42.776 s | 2.289 s |

All 45 critical HTML/CSS/JS controls returned 200; the slowest was 105.76 ms.
Strict body-hash/action audits found zero unsafe original images. Memory was
approximately .77–.83 GB, within the 2 GiB ceiling. The 95-second client deadline
is part of the measurement, including unsent HTTP/2 stream wait, not a claim that
all 200 images completed. A 180-second diagnostic plus a second fully primed
repeat is required to distinguish processing capacity from cache speed.

The old v6 baseline accepted only 10 of each 25/50/100/200 simultaneous burst and
terminated the remainder (15/40/90/190 transport errors). Its 10-image cold run
took 6.534 seconds, with 5.878 seconds on repeat. The change therefore improves
availability and cached work substantially, while first-load CPU throughput
remains a constraint. No-inference 200-image controls were 1.732 seconds over
WireGuard and .692 seconds through the regular proxy; they are intentionally
unfiltered controls, never accuracy results or production configurations.

Raw matrix rows, hashes, and source scope are in
`build602-repair-20261128/index.json`. Earlier candidate-b 100/200 runs had a
fixture-addon response overwrite and are INVALID for acceptance; the fixture
guard and strict unsafe-original audit were fixed before the matrix above.

## Actual browsing evidence and limits

Chromium rendered example.com, Wikipedia, Wikimedia Commons, and the Google
Images home page through full filtering over an encrypted WireGuard lab path.
That Mac path carries UDP through a framed SSH carrier; it is not native WAN UDP
and is reported separately from the Linux throughput lab. Bounded scrolling,
JavaScript, CSS, image decoding, and observed protocol were checked.

Google Search and Google Images query requests encountered CAPTCHA responses
in both direct and filtered controls. A challenge page is not counted as usable
search content. The Images home page did render with full filtering; failed or
empty image slots need per-resource comparison with the direct control, which
also had failed image slots. Unsplash returned 403. NeverSSL timed out/aborted in
both the no-VPN baseline and the full-filter run; its cause is not attributed to
the filter without a successful current origin control.

The native WebKit harness passed seven scoped TLS/offline controls. Its public
site run was blocked by genuine worker readiness failure, not bypassed. No
public WebKit site result is claimed yet. The recovery fix will be used for that
next run.

## Quality experiments and remaining acceptance

Remote V2 preserved the original 240-image benchmark and improved its result to
237/240 (TP122, TN115, FP3, FN0). Two expanded 38-image sets produced 36/38 and
37/38. A third, newly frozen 36-image set failed the allow-class floor (14/16)
and achieved 17/20 blocks. These are separate denominators, not pooled to hide a
class failure.

The V3 experiment added minimum-shift face preservation and the configured
whole-image fallback when no person was detected. It retained 237/240, and the
third set improved to 33/36 (allow15/16, block18/20), but format acceptance fell
to **103/116**, including false blocks of coffee/SVG/animation material and an
animation deadline. It is not approved for production. The generic uncertain-
person predicate was being applied to a virtual scene with no observed person;
any correction to evidence scope must be documented as a behavioral change,
while actual detected-person uncertainty, NudeNet rules, and thresholds remain
intact. It must not be described as numerically identical policy.

A fourth 34-image set (18 allow, 16 block) was frozen and visually labelled before
model inference, with disjoint image/source identities. It remains unseen by
models until the final source candidate is fixed. Failed cases and labels are
not removed or relabelled to manufacture a passing set.

Open gates include:

- Actual-model recovery, public WebKit navigation, and Google resource audit.
- Final model/format regression, native quality, and the fresh independent set.
- Extended 200-image cold/fully warm controls and a 30–60 minute stability run.
- Final source/config attestation, production activation and post-deploy smoke.
- Signed app/extension verification, upload, App Store Connect processing, and
  actual availability to David Internal.
- Physical iPad acceptance where simulator and lab traffic cannot substitute.

No paid GPU was started. Existing Modal records show historical credit use and
zero billed cost but do not verify current saved Usage/Spend caps. The supported
browser connector was unavailable; the budget gate remains open and is not
bypassed. A GPU model-only benchmark is not substituted for end-to-end browsing.

## Tracking

Asana master: 1220470755711164; project: 1220424906877685. All eight repairs were
mapped to existing or newly created nonduplicate tasks before implementation.
Accuracy and performance notes were read back after the 20:42 UTC V3 milestone;
both remain incomplete. Development Heartbeat registration rejected this
project as an allowed choice, so no heartbeat publication is claimed.
