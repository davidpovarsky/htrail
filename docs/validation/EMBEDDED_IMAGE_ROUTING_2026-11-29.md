# Embedded-image routing — 29 November 2026

## Observed defect

The preserved real WireGuard control at source `614cc163b6cde501c54965d5eaf70fa54cfde3e6` delivered the fixed public blocked portrait unchanged inside an HTML data URI. The same portrait requested as an ordinary image was correctly blurred. This is an actual coverage defect; an external-image-only load test cannot establish HTML embedded-image coverage. The earlier failing receipt and source remain under `tools/wireguard-lab/evidence/20261129-inline-coverage`.

## Implementation and resource ownership

HTML image URLs are routed to transient, random 192-bit same-origin capabilities. Each capability is bound to the exact peer, scheme, host and effective port; a trailing DNS dot is not collapsed into another browser origin. An unknown, expired, foreign, queried or non-GET capability returns a generated valid image placeholder locally. This namespace never becomes a request to the origin.

Uninspected extracted bytes use the existing fair image admission and inspection hooks. They receive no terminal authorization marker. Only completed `allow` or `blur` bytes from this running policy can reuse the embedded cache and bypass another payload permit. Image inspection failures do not qualify the original or the placeholder as inspected output. Duplicate bytes share an entry without recording the content or its digest in browsing telemetry.

The store retains at most16MiB/512entries overall and8MiB/256entries per peer. One extracted image is limited to256KiB. Entries expire after300seconds; the owned periodic reaper is cancelled and awaited on shutdown. There are at most16 document parsers, a512KiB parser buffer and an8MiB decoded-document processing ceiling. Disconnect/error/RST cleanup discards unshared unfinished-document entries. A successfully completed document keeps its bounded tokens for subsequent image loads until expiry. A cancelled subscriber cannot remove an entry shared by another document.

The HTML observer preserves every original byte outside explicit URL replacement spans. It does not serialize an HTML tree. Identity, gzip and deflate representations remain in their declared wire encoding. Stale representation lengths/digests/validators and trailers are invalidated, and transformed documents are not cached. Document requests discard conditional/range revalidation headers so a pre-filter cached body cannot be silently validated by a bodyless304. Cookies and authorization headers are unchanged.

A large script/tag that exceeds the parser buffer switches to bounded containment-only streaming, preserving the rest of the document. It does not truncate a valid page merely because the parser cannot retain that script. The independent decoded-size ceiling still stops decompression expansion. Malformed or over-budget compressed content is not reported as a successful complete rewrite.

## JavaScript, CSS and origin integrity

Only whole HTML URL values, source-set URL candidates, whole quoted JavaScript/JSON image literals and CSS `url()` arguments can be rewritten. A conservative full-block lexical pass precedes every script/style patch. Script regex/division ambiguity, templates, malformed syntax, escaped HTML fragments, comments and ordinary CSS strings are left untouched. A later ambiguous token cannot leave earlier partial script patches behind. External JavaScript/CSS and SRI attributes are not rewritten.

Every enforced origin CSP and report-only policy remains intact. A separate enforced `img-src http: https:` policy contains data/blob image fetches that cannot be safely rewritten. Hash-authorized inline code is byte-identical; nonce/unsafe-inline rewriting is permitted only when every observed origin policy permits the same code. This is an intersection, not a relaxation of an origin's security policy. Unsupported document encodings use explicit containment-only treatment.

## Scope and limitations

This patch does not establish universal rendering coverage. Arbitrary canvas pixels, inline vector primitives, video, preexisting browser/service-worker content and data introduced by external scripts require separate coverage analysis. Unrewritable data/blob image fetches can be contained without preserving every site's thumbnail behavior; public-browser compatibility must be measured. A token used after the bounded lifetime can return a placeholder. These limits must not be hidden by calling an HTTP200 a successful recognized image.

No model, model threshold, prompt bank, TLS verification or customer VPN key is changed here. The local Network Extension's HTML handling is a separate integration seam and is not claimed corrected by this Python implementation.

## Verification status at source checkpoint

- First Oracle dependency preflight failed before tests because the pinned cv2 vendor path was omitted. It created no model. Its failure is retained.
- The next run passed23 core controls but failed one of14 HTTP controls: the gzip fixture incorrectly supplied already compressed bytes to `Response.make`, which itself applies the declared content encoding. The failed source and receipt remain preserved; the corrected fixture first verifies its wire bytes decode exactly once to the intended HTML.
- The conservative lexical version passed31 core controls and14 actual mitmproxy-object controls. The next version added three actual candidate-hook controls proving that uninspected virtual images retain normal admission while invalid capabilities and already verified bytes consume no new payload permit:48/48 passed with zero model-creation attempts. The exact six-file source hashes and successful receipt SHA`80a52a1cbf1b23eef18ec2209cecc677ad99fb5e4d2503981e8b7d0437024a31` are retained in `attempt-04`.
- The subsequent large-script preservation change passed32 pure local controls. The base-class shutdown ownership correction and final source require the combined pinned-environment rerun before actual traffic. Earlier passes are not attributed to those later bytes.
- `probe_embedded_routing.py` is a fixed public-fixture, real WireGuard acceptance probe for document routing, exact qualified blurred bytes, verified repeat reuse, unknown-capability replacement and actual native-server shutdown. It has not been executed at this source checkpoint. Its six generated Mac scripts compile locally without network/model calls.

Production activation, public browser acceptance, physical iPad coverage and TestFlight availability are not established by these source controls.

## Final pinned source-control rerun

After the last source checkpoint, the exact six current source files passed32 pure controls and17 actual mitmproxy/candidate-hook controls (49total) with zero model-creation attempts. The run took1.4233seconds; maximum process RSS was94,156KiB. The unit exited0 and is inactive/MainPID0 after owned cleanup. Receipt SHA256: 4b04a316dec8ccfbc5bd93a0c293cb29685c465de13b7a2f15c7b66eeb21e9c0. All six source hashes were compared against the integrated canonical files before recording this result. This verifies the later large-script preservation and base-owned cleanup bytes; it is still not an actual WireGuard/browser result.

## Actual synthetic-response boundary failure and correction

The first real WireGuard routing probe, source da96432c5cd48649aff5188eed6052fb3da672d4 and runtime a0d6690473ae2036da9ceec044bf544e40df0cc90c457ba89f8c4ca5955b76be, FAILED on 2026-11-29 at 02:44 UTC. CSP and route headers were present but the fixed public blocked image remained embedded in the 8614-byte HTML. It was not an inference success. The original immutable failed receipt is retained in tools/wireguard-lab/evidence/20261129-embedded-routing/attempt-01.

Pinned mitmproxy12.2.3 HttpStream.state_consume_request_body yields responseheaders for request-created responses and goes straight to send_response, bypassing state_stream_response_body and its transformation callback. This differs from an upstream response with raw_content=None. The adapter now runs an already materialized wire body through the same bounded DocumentStream before returning responseheaders, finalizes it once, sets stream=False, and supplies the correct content length without conflicting transfer encoding. Existing identity/gzip/deflate representation limits, origin policies, opaque ownership and completed-only image caching remain unchanged. Upstream responses retain streaming.

Attempt06: 32 parser/store controls plus21 actual-mitm/candidate-hook controls PASS (53 total), zero model constructors and network requests, 0.781s, maximum RSS95,680KiB. Four controls specifically exercise direct-send synthetic identity, gzip, empty and truncated-compression response lifecycles. The prior45/48/49 control passes are not substituted for this boundary test. A fresh actual routing probe is still required.

## Actual WireGuard routing attempt02 PASS

At02:48:40–02:48:57UTC, exact source b1d17183f626f9647410ed548a4aa278b132a255/runtime a8f19565e6e69cabbcf4e52b5dc56f733b05808ae97ded895b26f31d0fc914d7 passed the same fixed-public-input probe. The254-byte protected HTML contained one opaque same-origin image route and no original data image. First image delivery was the expected qualified1009-byte blur (1.039s); repeat returned the identical qualified bytes with cache-hit (0.164s). Unknown capability returned a valid1813-byte PNG replacement; the ordinary external image returned the same qualified blur. These timings are single correctness observations over the SSH/TCP-carried WireGuard test path, not a latency benchmark or physical iPad result.

Owned shutdown joined1/1 real native server; both stream API waits are explicitly recorded as no-ops. Close errors, pending tasks and remaining connections were0; supervisor and worker unit exited0/MainPID0. Peak controlled memory was1,012,740,096bytes and all memory events were0. The previous attempt01 remains FAILED and archived. This qualifies the fixed synthetic HTML hook boundary; real upstream streamed pages and browser behavior still require their own acceptance.
