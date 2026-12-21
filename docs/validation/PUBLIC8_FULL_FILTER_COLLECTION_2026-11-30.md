# Fixed public8 full-filter browser collection — 30 November 2026

## Outcome

The fixed collection completed all eight labels and all sixteen planned
navigations exactly once. The existing page-render checks passed five labels
and failed three. Full filtering acceptance remains failed: the transport
recorded six operational image-error replacements, three on Wikipedia and
three on Commons. Those replacements are not correct positive-filter output.

A further harness limitation was found in the retained evidence. The
`google_search` label passed the existing generic page checks even though its
final document had no visible search control, links, external resources or
images. It therefore does not establish functioning search. Its original raw
pass is preserved; the missing functional assertion needs a prospective
harness correction.

All eight phase cleanup gates passed. All owned Oracle units, cgroups and
main PIDs, all eight native WebKit application PIDs, and the final phase's
Mac proxy/relay PIDs were verified absent. The production service's PID,
start identity and restart count did not change.

## Frozen execution

Source commit:
`98789325f43c29077590efbced452db4d014c281`.

Ordinary runtime manifest:
`4383324bf27a3827af3f07cb95ccd7ecf40a082d2c0ef3bc30c5662cb81078e4`.

The lab-only Stream02 upstream route addon was absent. The canonical source
remained clean and pinned throughout the eight phase startups. Existing
`run_filtered_webkit.py`, SHA256
`ffff0eea39a7e204f14457fed172bd754dc543abcdd1eedc41ec5e3aff0077dd`,
performed the collection. The frozen wrapper SHA256 is
`b8547a3e88d70b9c8122b6dc527f4a7d01f30dffb66e94a567970f229d5e8f64`;
plan SHA256 is
`9af5e874d9032bd05be060a2e8b7e44341687100e960e0cc3c4664a244874558`.

The collection ran from 12:03:37 to 12:11:53 UTC, taking 495.97 seconds.
The eight labels and order were fixed before launch. Each label used fresh
workers and an empty filter cache. Its two navigations shared one
nonpersistent WKWebView store. The second observation is explicitly a combined
browser/server-cache repeat, not a server-only cache measurement.

The carrier was actual encrypted WireGuard framed over the existing pinned
SSH/TCP lab route, with normal scoped CA validation in native macOS WKWebView.
This was not physical iPad, Safari, native WAN UDP, HTTP/3, IPv6 handover or a
Network Extension lifecycle acceptance run.

The original 50-second navigation and 120-second gallery budgets, 470-second
browser-command deadline, CPU150%/weight1000, MemoryHigh1.5GiB/MemoryMax2GiB and
host-pressure guard remained unchanged. The wrapper had a 3300-second outer
deadline inside the 3600-second job ceiling. No automatic retries, challenge
bypass or public target expansion occurred. A completed page failure was
retained while remaining frozen labels continued.

## Results by fixed label

| Label | Existing page checks, both visits | Actual observation and limitation |
| --- | --- | --- |
| example | Pass / pass | HTTP200; generic content checks passed. |
| neverssl | Fail / fail | Neither document committed before its 50-second deadline. Two upstream TCP connect errors were recorded. |
| google_search | Pass / pass | HTTP200 and generic checks passed, but the44-character final document had3inline scripts,0external scripts/resources/links/images and no visible search control. This raw pass does not establish functioning search. |
| google_images | Pass / pass | HTTP200; the search control was visible. This was the landing page, with0active DOM images. |
| google_images_query | Fail / fail | HTTP200, committed final document, but no active image or search control. The44-character document had3inline scripts and0external resources/links. No CAPTCHA or consent was detected by the audit. |
| wikipedia | Pass / pass |62/62active images and61/61displayed images loaded in each visit;0failed/pending. Three transport pipeline-error replacements still occurred. |
| commons | Pass / pass |173/173displayed images loaded;0displayed pending or failed. Of175active slots,2non-displayed slots remained pending. Three transport pipeline-error replacements still occurred. |
| nature | Fail / fail | A new navigation identity replaced the requested document. The harness rejected stale-document inspection; no accepted final-document content result was obtained. |

The original Google query target was the frozen
`https://www.google.com/search?tbm=isch&q=mountain+lake+nature`.
The current HTTP200/no-image result is distinct from the earlier direct
collection's429 challenge observation. Existing browser receipts deliberately
omit exact URLs and DOM text. They retain the fixed label, accepted final
document state, navigation status, permitted service-navigation categories and
bounded content audit. No permitted service-navigation entry was recorded for
this query. Its exact final URL and body cannot be recovered retrospectively
from this privacy-preserving receipt.

Nature's current result establishes a navigation identity change. This run
does not contain enough final-document evidence to independently attribute it
to a specific upstream challenge.

## Image processing and timing

The worker event logs and summaries record280completed pipeline inspections:
274allow and6blur decisions, with0worker-reported module failures. The totals
are2inspections for Google Images,102for Wikipedia and176for Commons. Each
model-stage family—MobileCLIP, person detection, full-image NudeNet and
person-crop NudeNet—records280stage executions.

These are actual recorded stage executions, not instrumented low-level model
forward-call counts. Frame-level inspections, repeated requests, browser
images, response decisions and worker-stage counts have different scopes and
must not be equated.

Separately, transport counters record427allow responses,10blur responses and
6error replacements, plus421MIME corrections,66streamed non-image responses and
2transport errors. Outer response reuse/cache effects can contribute to a
different response count from worker inspections. Worker `cacheHits=0` and
persistent SQLite row counts of0 do not prove that outer runtime or browser
cache reuse was absent.

The six operational replacements are retained as failures. The existing
aggregate `image_pipeline_failure` counter combines bounded-content decode
errors and the enumerated model/policy/worker/queue/timeout failure branches.
Its current schema cannot determine which reason caused these six events.
Zero worker module failures does not establish that they were queue timeouts.
A bounded enum-only reason counter is the next diagnostic change; no causal
fix is justified from this collection alone.

For Wikipedia, the first/repeat visits took70.45s/51.99s through the complete
gallery audit, with first contentful paint1.276s/0.205s and first visible
image3.415s/0.242s. Commons took113.09s/19.51s, with first contentful
paint1.180s/0.435s and first visible image1.951s/0.289s. These are observations
under the fixed resource envelope and browser-store scope. The native lane
announced its independent native80 pass during the later part of this
collection. These results do not make an isolated performance claim.

No semantic labels or expected output bytes exist for every live public
asset in this collection. A loaded image, including a renderable error
replacement, is insufficient evidence of correct image classification or
protected output. The separate fixed positive/negative-byte tests remain the
relevant containment evidence.

## Resource and ownership evidence

There were951resource samples. The maximum unit memory peak and sampled
MemoryCurrent were936,878,080bytes. Minimum host available memory was
2,360,078,336bytes; maximum full memory-pressure avg10 was2.27%. Every phase's
terminal memory.events counters were zero. The host guard did not fire.

All eight native server joins completed as requested, with0pending tasks,
0connections at shutdown and0close errors. The final production observation
was PID2286638, start_ticks743462794, NRestarts2,
MemoryCurrent691,085,312bytes. Its identity and active state remained unchanged.

The reusable Mac lab proxy and relay are outside each Oracle phase's process
tree. They were explicitly stopped after the collection using the last
phase's existing transport receipt and exact process ownership checks. The
first extra stop wrapper returned nonzero after both helper processes had
exited; its Oracle caller did not preserve the remote exception text. The
cause of that wrapper error is therefore unknown. It is not silently treated
as a successful command. Fresh read-only verification at12:13:36UTC established
that relay15234, proxy15235 and all eight recorded browser PIDs were absent.
The raw inspection and final verification receipts preserve this distinction.

The preexisting shared Oracle carrier listener was not modified. No production
service, firewall, native profile, credentials or signing settings changed.
The Oracle model slot and canonical pin were released only after terminal
verification.

## Evidence and next bounded work

`tools/wireguard-lab/evidence/20261130-public8-full-filter/` retains the
original collection and per-label browser receipts, all startup/health/cache
and cleanup evidence, transport and both worker event/summary logs, source
manifest, frozen plan/wrapper, resource ledger, terminal observations and
derived summary. The raw resource ledger is gzip-compressed with its exact
uncompressed size/hash recorded. The archive contains122files, including
`archive-manifest.json`, which binds the other121files. Their payload is
2,469,650bytes before the manifest itself.

The operational follow-up is a source-only fixed-enum failure-reason counter
with privacy controls, followed by one separately reviewed bounded Wikipedia
diagnostic. The original public8 outcomes remain immutable. The Google search
functional gate also needs a prospective negative check. No fresh full8,
soak qualification, deployment or TestFlight success is claimed here.
