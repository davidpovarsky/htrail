# Strict WebKit public-page and bounded gallery acceptance

Date: 2026-11-28. Source preparation; public full-filter results are **pending a reserved acceptance slot**. This change does not modify the app, filter policy, production service, model assets, trust stores or host routes.

## Why the harness changed

Historical DOM totals mixed empty `<img>` elements with failed downloads. In the Google Images homepage control, six elements without usable sources must not be reported as six blocked network images. Historical Commons scrolling covered only part of the current gallery. Neither observation proved a complete gallery loaded. Historical Chromium SPKI exception runs remain functional evidence only; they do not satisfy normal certificate validation.

`WebAudit.js` now records bounded per-image metadata: a document-local ordinal; source/currentSrc/srcset presence; HTTP/data/blob/empty source category; lazy/eager state; rendered/viewport state; natural dimensions; actual Resource Timing request observation; response status when the engine exposes it; and known negotiated protocol. It never exports URLs, DOM text, document tokens, cookies or headers. A missing Resource Timing status remains unknown, not an assumed HTTP 200. Empty elements, active failures, hidden requests, displayed failures and pending lazy images have separate counts.

Google Images homepage is now the fixed public URL `https://images.google.com/`, aligning the intended homepage control with the Chromium baseline. Earlier WebKit `https://www.google.com/imghp?hl=en` receipts remain separate. A visible enabled search control, stylesheet, script execution, successful navigation and absence of displayed active image failures are required. A homepage with no image elements can be valid; it is not a completed search-result gallery. The fixed public nature query remains a separate case. CAPTCHA, consent and origin errors remain explicit failures/blocked acceptance, without solving or bypassing them.

## Current-navigation integrity

Every result is tied to the current `WKNavigation` and an observed `didCommit`. A provisional failure leaves empty metrics and `stale_document_not_inspected=true`; the previous document is never inspected as the failed page. Sampling also checks a per-document token that is removed before serialization. An unexpected new top-level navigation identity stops the current case with an explicit failure. Ordinary HTTP redirects retain their navigation identity; a JavaScript-created top-level navigation is not silently credited to the original target. This conservative treatment can leave NeverSSL's script redirect unaccepted, and must not be confused with a filter outage.

Every completed row is written atomically as `complete=false` before the next page. Normal completion writes `complete=true`. Each row retains its start/end UTC window, navigation error category/code, collection failure, navigation status, before/after metrics, trust rejections, scroll count and content checks. This preserves preceding evidence if a host/process fails later.

## Bounded full-gallery definition

The Commons case visits the current document's rendered `.gallerybox img` elements in overlapping 0.8-viewport steps, not a jump to the bottom. Its persistent ledger is capped at 200 observed image source versions. An element reused by a virtualized gallery counts again when its selected source changes; its earlier unresolved version remains a failure to complete, and the replacement must itself enter a viewport. A deferred element receiving its first source stays one image. Source-free decorations are excluded. Completion requires **all** of the following:

1. At least one relevant image still present in the current gallery, with no limit overflow.
2. Every relevant image has entered a viewport and decoded successfully.
3. No pending, failed or detached-unresolved relevant images.
4. The bottom of the current document is reached.
5. The height, image source/state ledger and image/script/style resource count remain stable at that bottom for at least two seconds.

Image/source changes or new critical resource activity reset the quiet interval. An explicit image failure does not become success merely because pending reaches zero. More than 200 observed relevant source versions returns `image_limit`; exhausting the default 120-second collection budget returns `gallery_time_budget`. Neither outcome is called full completion. The budget is separately bounded to 10–180 seconds and does not silently extend the navigation timeout. The 200 limit bounds tracked source versions and audit output; it is **not a claim that the browser could not already have requested more before the first snapshot, or changed sources between snapshots**. Source identities remain inside the page only; the exported ledger contains counts and the fixed counting unit `observed_image_version`.

Scope is the current category page. No next-page navigation, whole-site gallery, universal internet coverage, physical Safari/Chrome or iPad Network Extension result is implied. If Commons markup contains no matching gallery, it cannot pass gallery completion. A dynamic insertion above the last viewport that was never visited also prevents completion; bounded failure is preferred to a false completion claim.

## Trust and transport

The harness retains its nonpersistent WKWebsiteDataStore, scoped HTTP CONNECT proxy, disabled proxy failover and per-challenge `SecTrustEvaluateWithError` policy. Hostname, certificate time validity, server-auth usage, chain signatures and the explicitly supplied lab CA remain checked. There is no global Keychain import, generic trust acceptance, `ssl_insecure`, `ignoreHTTPSErrors` or Chromium SPKI exception. No trust downgrade was added.

The lab proxy carries real WireGuard-encrypted frames through the existing pinned SSH/TCP carrier between Mac and Oracle. This validates WebKit TCP compatibility with the filtering path. It does not measure native UDP WAN performance or WebKit HTTP/3; separate native-UDP protocol controls cover those boundaries.

## Source and planned controls

Changed harness files:

- `tools/wireguard-lab/webkit-lab/WebKitLab.swift`
- `tools/wireguard-lab/webkit-lab/WebAudit.js`
- `tools/wireguard-lab/webkit-lab/run_webkit_lab.py`
- `tools/wireguard-lab/webkit-lab/check_web_audit.cjs`

Thirteen deterministic JS controls pass in `web-audit-source-controls.json`. They cover empty-image false alarms; actual 404 metadata/privacy; srcset deferral; hidden requests; unvisited images; two-second completion; failure retention; pending load; 201-image overflow; unresolved detach; source/resource changes; CAPTCHA privacy; and script/style failure categories. These controls test instrumentation, not WebKit or the filter.

The separate follow-up receipt `web-audit-image-version-controls.json` preserves those thirteen controls and adds six passing controls for source-free decorations, one element cycling through 201 images, unresolved replaced sources, the new source's own viewport visit, deferred first-source identity, and removal of the entire current gallery. All nineteen pass. The original receipt and compiler evidence remain unchanged. The follow-up only changes the bundled JavaScript and its deterministic controls/documentation; it must still be bundled and signed before native execution.

The isolated Mac compile and ad-hoc signature passed (11.115 seconds, macOS SDK27.0), with both source hashes recorded in `web-audit-compile.json`. The initial Oracle dispatch timed out at20 seconds while the bounded Mac build completed; the receipt was recovered read-only without starting a duplicate compiler or browser. Before public use, run the native local controls: normal offline page, two decoded/six empty/one failed image audit, 180-image lazy gallery completion, 201-image explicit cap, closed-proxy fail-closed behavior, seeded-CAPTCHA stale-navigation exclusion, and the existing valid/unknown-root/wrong-host/expired/future SecTrust checks. No model inference is needed for those controls. Build receipts hash both Swift and the bundled JS source; modified JS must be bundled before ad-hoc signing.

## Reserved final acceptance sequence

The root integration owner grants the Oracle inference slot and a frozen runtime/manifest/public CA. No public browser test starts until that handoff.

1. Confirm the exact staged source/config/runtime hashes; lifecycle addon explicitly loaded and its evidence destination epoch bound; pool genuinely warmed; unique nonce health says ready for that exact manifest. Capture CPU/memory/process/telemetry baseline and UTC start. Use only fresh test keys, never the user's profile.
2. Build and run the local harness controls above. Preserve any compile/control failure, fix the harness, and rerun only affected controls before interpreting public metrics.
3. Run fixed `example,neverssl,wikipedia,google_images,google_images_query,commons`, repeats two, through full filtering and normal trust. Record native FCP only when Paint Timing is exposed. `firstDOMContentObservedMs` and `firstActiveImageObservedMs` remain instrumentation observations, never substitutions for FCP.
4. Keep first/repeated navigation timing separate. If other public tests warmed the server cache, label it explicitly; a new nonpersistent browser store does not make the server cold. Preserve CAPTCHA/origin failures and distinguish `transport_passed` from `passed` content checks.
5. For Google homepage, adjudicate actual active/requested/displayed images using the bounded metadata. An isolated no-inference control may run only in a new lab phase after the root owner authorizes the sequential phase change. It must use the same URL, engine, trust path and collection logic. No production filtering bypass is allowed.
6. Correlate only bounded counter deltas and public test windows with server queue/inference/cancellation/cache metrics. Any concurrent inference invalidates isolated timing claims for overlapping rows; retain functional evidence and rerun only affected measurements once exclusive.
7. After browser close/cancellation, check the pool recovers while idle or receiving cache-only requests and that nonce health returns genuinely ready. A tunnel connection alone is insufficient.
8. Run the root-owned integrated **full-model graceful shutdown gate**: normal service SIGTERM with newly admitted owned TCP/UDP activity, native lifecycle `done` on a live loop, actual server/stream close acknowledgements within the deadline, zero pending native handlers, all model workers stopped/reaped, exit 0, no core/native process leak, no forced exit masking. Preserve lifecycle/model receipts. Existing stub/native controls do not replace this final integrated gate.
9. Continue the separately scheduled 30–60 minute protected soak and app/local-filter acceptance. Physical iPad networking, profile switching, IPv6 containment and fresh TestFlight delivery remain separate gates.

No public or model-dependent run was performed for this source preparation. A successful source/compiler check alone does not close these acceptance gates.
