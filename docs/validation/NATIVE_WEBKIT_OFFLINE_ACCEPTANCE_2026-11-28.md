# Native WebKit offline acceptance and gallery timer correction

## Result and scope

The isolated macOS WKWebView harness passed 24 selected native control
invocations, including five SecTrust cases in one invocation and twelve separate
HTTP health-document cases. Twenty deterministic JavaScript controls pass. The
final affected native run completed at 23:49:48 UTC on 2026-11-28.

This is offline instrumentation, trust and navigation evidence. No public page,
Oracle filter, model inference, physical iPad, native UDP WAN path or production
configuration was exercised by this pass. All fixture listeners were owned,
temporary and bound to Mac loopback. The `.invalid` proxy target was synthesized
inside the owned proxy; it was never forwarded to an origin.

The exact final bundle compiled and received an ad hoc signature, passed strict
signature verification, and contained the checked JavaScript bytes. Sources for
all four attempts A–D are retained in an 82,234-byte archive with SHA-256
`155d171647c5c58fc71a0b368afd190db57dfc6654ab7d4c19123f0dc3dbde96`.
The D audit script SHA-256 is
`e9e75e942c4264ab533c1caf2edd488f0ca86e53872c2f43a0cc63fb741fe2ee`.

## Native-discovered failure and narrow correction

The initial 180-image lazy gallery hit the outer 60-second process watchdog.
Attempt B then used a 12-second collection budget and preserved final metrics:
all 180 images had decoded, every image had entered the viewport, and the page
was at the bottom, but `stableBottomMs` remained zero. Attempt C recorded the
specific condition: unchanged height, resource count and image ledger,
`performance.now=14399`, and `galleryStableSince=null`.

The timer was initialized only when the ledger changed. A final scroll could
reach the bottom after all images were already loaded/visited, leaving that
ledger unchanged and the timer uninitialized. The correction adds exactly the
missing null-timer condition. It does not relax the two-second quiet interval,
image limit, viewport requirement or pending/failure checks.

A deterministic control reproduces this bottom-only transition and fails on the
prior audit source. After the one-condition correction, all twenty JS controls
pass. The native 180-image control then completed in 7,568 ms, including the
harness's initial settling, scrolling and a 2,450 ms quiet interval. It recorded
180 decoded, zero failed, zero pending, zero unvisited, zero retired-unresolved,
and `complete=true`. These data-URI fixture timings are not filtering performance.

The runner now gives gallery controls an outer deadline that exceeds their
collection budget and preserves aggregate progress before a completed row, so
another watchdog interruption retains the last observation.

## Retained loopback proxy boundary

Attempts A and B reached an ordinary `127.0.0.1` fixture directly despite a closed
per-store proxy and disabled failover. Explicit matching of that loopback host
did not change the observation. Both controls remain failed in their original
receipts. This is an observed loopback boundary, not proof of a public filtering
path bypass; no global route or proxy workaround was added.

The corrected proxy control uses the fixed logical target `pureline.invalid`
through a temporary owned HTTP CONNECT proxy. The positive run recorded exactly
one CONNECT, one tunneled GET, one synthetic health response, and a verified fresh
nonce/manifest. The closed-proxy counterpart failed navigation with no successful
content. The proxy has no upstream forwarding implementation. The paired control
establishes this non-loopback logical target uses the configured proxy; it does
not replace final server-counter correlation on the real WireGuard candidate.

Separately, the stale-document control seeds local CAPTCHA-like content and then
connects to a checked-closed loopback origin. It records a real provisional
navigation failure with no old DOM, CAPTCHA or HTTP status attributed to the
failed navigation. Another native control rejects a new JavaScript navigation
identity, and a document-token mutation rejects subsequent metrics.

## Covered controls

- Valid scoped CA chain; wrong hostname; expired certificate; future certificate;
  and unknown root. The same normal `SecTrustEvaluateWithError` evaluator is used;
  no accept-all or SPKI exception is introduced.
- Valid actual WK HTTP health document, wrong nonce, wrong manifest, not ready,
  stale/future timestamp, wrong schema, Boolean schema, numeric ready, Boolean
  timestamp, oversized body and HTTP503. JSON Booleans are distinguished from
  numbers before acceptance. Nonces and raw response bodies are not persisted.
- Normal local JS/image/scroll page; six empty image elements, two decoded images
  and one real image failure; 180-image lazy gallery completion; explicit
  201-element cap; and a real element cycling through 201 source versions.
- The version control first requests a deliberately pending local image, retires
  it, loads a replacement outside the viewport, then visits it. The retired
  unresolved request remains represented, and the replacement cannot inherit the
  earlier version's viewport visit. All four native version checks pass.
- Owned CONNECT proxy positive/closed negative, closed-origin negative,
  provisional-failure stale-DOM exclusion, changed-document token rejection and
  unexpected top-level-navigation rejection.

The unchanged A trust/health/non-gallery controls are reused explicitly. Changed
gallery, proxy and navigation paths were rerun on D. The acceptance receipt names
each selected invocation's source attempt; it does not relabel A as a D execution.

## Evidence and cleanup

All evidence is under `tools/wireguard-lab/evidence/network-20261128/`:

- `native-webkit-offline-acceptance.json` indexes the 24 selected native runs,
  artifact hashes and retained negative attempts.
- `native-webkit-offline-build-{a,b,c,d}.json` bind compiler, signature, source,
  bundle and deterministic-control results.
- `native-webkit-offline-controls-{a,b,c,d}.json` retain complete native outcomes;
  `native-webkit-health-controls-a.json` retains twelve health cases.
- `web-audit-bottom-transition-negative.json` and
  `web-audit-bottom-transition-controls.json` retain the deterministic before/after.
- `native-offline-source-snapshots-a-to-d.tar.gz` preserves every exact harness
  source used. `native-offline-cleanup-receipt.json` verifies all owned harness
  main processes reaped and fixture/negative ports18696–18699 closed at23:52:37UTC.

No other project's WebKit process was inspected or stopped. Historical Pureline
receipts do not establish ownership of Oracle WPE PID2284802; it remains unowned
by this lane. No new public or model run starts until the integration owner grants
the final candidate slot. The prepared four-comparison public manifest lists the
remaining runner/baseline readiness requirements explicitly, without results.
