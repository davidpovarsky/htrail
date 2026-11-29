# Local response safety and document containment — 29 November 2026

## Scope and current evidence

This source change is independent of the frozen native image-quality candidate
`972c73b`. It changes no model, prompt bank, detector, crop plan, inference
threshold, asset manifest, or native quality result. **All 18 distinct focused
controls now have passing evidence**, with the earlier compiler and fixture
failures retained. This is not a full iOS/physical-device acceptance result.

The shared HTTrail core gains an optional response disposition that appends
headers before forwarding the head and then streams the original body. The
Pureline adapter selects it only when both filtering flags are enabled and a
declared Content-Type is HTML or XHTML. It appends three fields:

```
Content-Security-Policy: img-src http: https:
Cache-Control: no-store
X-Pureline-Embedded-Images: contained-local
```

Every origin CSP, duplicate CSP, report-only policy and other end-to-end header
is retained. The existing framing code continues to handle hop-by-hop headers.
There is no document-body buffering, decompression, re-encoding, or rewriting in
the ordinary streaming path. CSS, JavaScript and ordinary image responses keep
their existing policies. HTML containment consumes no image admission slot.

Multiple enforced CSPs apply together; adding a separate policy avoids
weakening an origin policy. This follows the [CSP specification's multiple-policy
rules](https://www.w3.org/TR/CSP3/#multiple-policies). The response no-store
directive follows [RFC 9111 section 5.2.2.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.5).

## Advanced Capture routes

The source audit found that response rewriting, response breakpoints and
throttling previously used an unbounded collector without the existing image
disposition/inspector. Engine map-local responses also bypassed that gate and
read the complete file without a bound.

An optional, dynamic fallback callback now rejects those legacy operations
before unbounded buffering/file reads when required filtering is active. It
returns a small, explicit 409 text response with no-store and a fixed diagnostic
cause. It preserves the saved Capture rules. With filtering OFF the existing
editing capabilities remain available.

Already-built synthetic and rule-edited responses pass through the same
disposition and inspector contract before their first client bytes. The final
gate enforces the declared inspection cap, fails safely when a required
inspector is absent or throws, and applies document header containment to a
synthetic/edited document. A buffered operation begun while OFF rechecks the
active requirement at each response part and after an awaited editor, before
output. Its upstream can be closed after rejection; the client receives a
framed response rather than an arbitrary disconnect.

The callback exposes only an enum cause. It does not add URLs, response content,
header values or credentials to diagnostics. PacketTunnel's existing
`verifyUpstreamCertificates = true` is unchanged. The bridge also serializes
the existing aggregate `coverage.bodyPreservingCropCount` as
`bodyPreservingCrops`; this does not run or alter an image analysis.

## Explicit boundaries

This is local **containment**, not the remote server's bounded data-URI routing.
Allowed embedded thumbnails can be suppressed in the local path. No universal
canvas, inline SVG, video, already-cached-page, content-sniffing, WebSocket or
arbitrary application-protocol coverage is claimed. A response whose headers
were already committed while filtering was OFF cannot retroactively acquire a
CSP; new response heads and not-yet-committed buffered responses use the current
filter flags. Ordinary disabled Capture stays transparent.

## Focused validation contract

`ResponseSafetyTests` uses an owned loopback HTTP origin and client, two NIO
threads and a fake inspector. The origin sends a head and prefix, then waits
for the test to release the suffix. This makes pre-body header timing and
absence of full-body buffering observable, including a 256 KiB suffix with a
four-byte capture cap. Other controls cover duplicate headers, OFF behavior,
advanced-rule rejection before origin I/O, map-local preservation, synthetic
GET/streaming POST inspection, modified-response inspection, OFF-to-ON during
buffering/editing, missing inspectors, size overflow and thrown inspection.

`PurelineLocalDocumentContainmentTests` uses exact production configuration and
admission types, with no decoder or model calls. It checks declared MIME
handling, both flags, non-document behavior, preserved raster/SVG policy,
bounded fallback responses and zero admission for HTML.

The standalone staging helper compiles the complete exact HTTrailCore and the
exact production configuration/policy/admission files in a separate SwiftPM
lab. Its small ImageFilterCore target contains only real configuration value
types, with no model stubs. It does not replace full iOS extension compilation,
browser enforcement, or physical-iPad acceptance. Those remain explicit later
integration gates.

## Actual results and source chain

- `d2f58ca30fcfd391e1ab514d1d192cd1b648839f`: initial implementation and controls.
- `7aae7f43153ff354e954a453ab2963d4fea3e7d4`: explicit `self` capture required by
  the actual compiler, plus a control for materialized HTML responses.
- `9e5901cac459336634b8637e81139f17be6d4198`: test-only correction of the HEAD
  fixture's expected representation length. The word `UNCHECKED` has nine
  bytes; the retained failing assertion incorrectly expected eight. Runtime
  code did not change in this commit.

The Mac lab is
`/Users/m1/builds/pureline-local-response-safety-20261129-d2f58ca`.
Apple Swift 6.4 compiled the complete HTTrailCore in its existing Swift 5
language mode and the real downstream policy/configuration/admission types.
All eight dependency revisions matched the existing pinned checkouts before
and after the build; dependency reads used project-local `file://` mirrors.
No global trust, routing, dependency configuration or main-app workspace was
changed. The final 57-file source inventory has SHA256
`fe1bb122f4223b3d0f92e0f5c2bf7821adad992cc9aa825faf581002fe2871b1`.

| Attempt | UTC window | Actual result |
| --- | --- | --- |
| 01 | 02:49:42–02:53:19 | Compile failed at the nested capture; no tests ran. |
| 02 | 02:56:32–02:56:50 | Compile passed in 12.48s; six policy and 11/12 loopback methods passed. HEAD failed only its wrong expected length. |
| 03 | 02:58:36–02:58:50 | Only the corrected HEAD method reran; passed in 0.018s. Other successful cases were not repeated. |

The resulting coverage is **12 distinct real-loopback methods plus six pure
policy methods**, not an independent accuracy sample. There were zero real
model calls, public requests or physical-device tests. The small fake-inspector
controls prove routing/ownership and safe response behavior, not classification
accuracy. Final process verification found no active owned compiler/test
process. Full iOS extension compilation and browser enforcement remain later
integration gates.

The complete receipts, logs, prior source snapshots, case list, dependency
identity, source audit and cleanup record are retained under
`tools/local-response-safety/evidence/20261129/`.

| Evidence | SHA256 |
| --- | --- |
| Summary | `86e565d86887f27b2041436cd7c578b0858de6b06493b18e859c5312f9a4c0ac` |
| Attempt01 receipt | `340239f82cac170b8957a674ce18adb0f273e979ae8bb4cf5daa0eff4a1f3c60` |
| Attempt02 receipt | `403c08fe63eebbb2a4b0b8d84d4bc1975c79276d1e491b6b9fa589aa06ceab50` |
| Corrected HEAD receipt | `34ffb09964632279bdae160e98f993c860a0baac955cc684b796e70803d85bf7` |
| Unchanged-model/TLS source audit | `6499172d3b9b99ab58d37b91f3d5282f6bfb4e3502f9ac8d211bb0a0e7aeedac` |

## Owned storage cleanup

At 02:55:20 UTC, zero-open-file/process checks and UID501 ownership checks allowed
removal of only the inactive native972 build's reproducible
`Build/Intermediates.noindex` (339,996,672 allocated bytes) and
`ModuleCache.noindex` (84,467,712 bytes). All 557 frozen Product files retained
the same sizes and modification times; all source, model assets, archives and
evidence remained intact. Measured free space immediately changed from
3,362,557,952 to 3,791,237,120 bytes. The separately owned SwiftPM lab used about
762,684 KiB at its post-failure inventory. Other observed free-space fluctuations
are not attributed to a particular owner without evidence.
