# Local response safety and document containment — 29 November 2026

## Scope and current evidence

This source change is independent of the frozen native image-quality candidate
`972c73b`. It changes no model, prompt bank, detector, crop plan, inference
threshold, asset manifest, or native quality result. Compiler and no-model
network results will be appended after the isolated checks execute.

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
