# Isolated native WebKit browsing probe

This tool uses AppKit and **the installed macOS WKWebView engine** in an owned off-screen window. It complements the Chromium and aioquic protocol controls. It does not test physical iPad Network Extension behavior, Safari's complete application policy, or browser HTTP/3.

The browser's nonpersistent `WKWebsiteDataStore` uses a per-store HTTP CONNECT proxy with `allowFailover = false`. Point it at the already-running, isolated Mac WireGuard netstack client. No system route, proxy setting, Keychain trust, signing identity, user browser profile, or root app test workspace is modified. Apple documents HTTP CONNECT proxying as TCP-only; an H2 result here must not be reported as a WebKit H3 fallback test.

## Build and local controls

Run from the Oracle worktree through its existing pinned `scaleway-mac` SSH alias:

```sh
python3 tools/wireguard-lab/webkit-lab/run_webkit_lab.py \
  --action build --output /absolute/evidence/webkit-build.json

/srv/pureline-poc/.venv/bin/python tools/wireguard-lab/webkit-lab/run_webkit_lab.py \
  --action controls --tag controls1 \
  --output /absolute/evidence/webkit-local-controls.json
```

Build output is isolated under `/Users/m1/builds/pureline-network-protocols-20261128/webkit-lab/`, with a separate module cache under `/Users/m1/caches/DerivedData/PurelineNetworkWebKit20261128/`. The app uses a local ad hoc signature and does not touch the product distribution identity or entitlements.

Local controls generate new keys in memory and transfer **public certificates only**. They test a valid chain, wrong hostname, expired certificate, future certificate, and an untrusted root using the same trust evaluator as the browser. The evaluator supplies the explicit lab CA and calls `SecTrustEvaluateWithError` with server-auth, current validity, signature, and hostname checks intact. Certificate network fetching is disabled for this complete isolated chain, so trust evaluation cannot make hidden direct AIA/OCSP requests outside the lab proxy. There is no accept-all challenge path. Normal browser challenge evaluation runs off the UI run loop.

The offline browser control tests injected observation, JavaScript, a data-URI image, and actual scrolling without any filtering claim. The closed-loopback-proxy control requests the fixed public example page and requires a navigation failure with no successful content: a direct fallback would fail that control. Neither control contacts the filtering lab or invokes a model.

The stale-navigation control first loads a local, synthetic CAPTCHA-like document, then navigates through the closed scoped proxy. It requires a provisional navigation failure and an empty metrics record, proving that a previous document is not attributed to the failed target. Public navigation callbacks are matched to the current `WKNavigation`; DOM collection requires that navigation to have committed. A timeout before commit records `navigation_not_committed` and never classifies an earlier page's CAPTCHA, content, or images as the new target.

## Filtered browsing — coordinate the model slot first

Do not run this phase while another acceptance owner has the shared Oracle inference slot. The parent acceptance owner supplies the exact frozen runtime manifest, matching **public** CA, and active isolated client port. This runner never starts or changes that client or server.

```sh
/srv/pureline-poc/.venv/bin/python tools/wireguard-lab/webkit-lab/run_webkit_lab.py \
  --action browse --tag final1 \
  --ca /absolute/isolated-lab/mitmproxy-ca-cert.pem \
  --manifest EXACT_64_LOWERCASE_HEX_RUNTIME_MANIFEST \
  --proxy-port 18720 \
  --tests example,neverssl,wikipedia,google_images,google_images_query,commons \
  --repeats 1 --timeout 50 \
  --output /absolute/evidence/webkit-filtered.json
```

Before public navigation, the **same WKWebView** must reach the fixed tunnel-only health endpoint, validate its fresh nonce, `ready`, timestamp, and exact runtime manifest, and receive HTTP 200. This checks routing through the scoped proxy and the selected candidate. The nonce is neither included in the receipt nor intentionally logged.

Only fixed public test cases are accepted. Google Images uses the fixed public query `nature`. CAPTCHA and consent screens are explicitly classified and fail the content acceptance criterion; they are not silently counted as successful image-search loads. The runner does not solve CAPTCHA, click consent, authenticate, submit arbitrary forms, or record page text or screenshots.

The receipt records main-document status; DOM/JavaScript availability; script, stylesheet and image counts; resource-type timing aggregates; available `nextHopProtocol` values; page errors; scroll position; and before/after-scroll image completion. It records native FCP only when the engine supplies a paint timing entry. `firstDOMContentObservedMs` and `firstActiveImageObservedMs` are separately labelled instrumentation observations, sampled at up to 50 ms intervals, not a substitute for native paint timing.

The second optional repetition intentionally uses the same nonpersistent store's in-memory cache. A single default repetition is a fresh browser profile, but it does **not** imply an empty server filter cache: the acceptance owner must document that state separately. Cross-origin resource timing restrictions may hide protocol, transfer, or status details; `unknown` or absent values remain unknown. Aggregate resource completion is not a universal proof that every third-party page feature works.

Receipts contain fixed labels and aggregate counts/timings, not URLs, DOM text, query strings, cookies, headers, raw error messages, IP-address screenshots, keys, or certificate bodies. The runner discards captured framework diagnostics; its local process summary contains only the exit code, the harness's fixed completion line, and the number of discarded stderr bytes.

## Primary API references

- [WKWebsiteDataStore](https://developer.apple.com/documentation/webkit/wkwebsitedatastore): nonpersistent browsing state and per-store proxy configurations.
- [ProxyConfiguration](https://developer.apple.com/documentation/network/proxyconfiguration): scoped proxy behavior and disabled failover.
- [HTTP CONNECT proxy initializer](https://developer.apple.com/documentation/network/proxyconfiguration/init(httpconnectproxy:tlsoptions:)): TCP-only transport scope.
- [SecTrustSetAnchorCertificates](https://developer.apple.com/documentation/security/sectrustsetanchorcertificates(_:_:)): explicit per-trust anchors, with no global Keychain modification.
- [SecTrustEvaluateWithError](https://developer.apple.com/documentation/security/sectrustevaluatewitherror(_:_:)): policy, chain, hostname and validity evaluation.

The actual MacOSX27.0 SDK was inspected and the harness compiled against its public `WKWebsiteDataStore.proxyConfigurations` and `Network.ProxyConfiguration` APIs, available since macOS 14.

## Strict active-image and full-current-page gallery audit

The v2 harness bundles `WebAudit.js` and hashes it in the build receipt. Run
`node check_web_audit.cjs` for deterministic instrumentation checks, then rebuild
before native controls. Controls now include a six-empty/two-decoded/one-failed
DOM audit, a 180-image lazy gallery, and an explicit 201-image cap.

Public `commons` collection scrolls overlapping viewports until the current
`.gallerybox img` gallery is fully decoded and stable at the page bottom for two
seconds. At most 200 observed image source versions are retained, including
replacements within reused DOM elements. Every replacement must itself enter a
viewport; unresolved retired versions remain incomplete. Deferred first sources
count once, and source-free decorations are excluded. More source versions, detached
unresolved images, time exhaustion or load failures are explicit incomplete
outcomes. `--gallery-timeout` is bounded to 10–180 seconds (default120). This is
current-page completion only; it does not follow category pagination.

The Google Images homepage target is now `https://images.google.com/`; older
`www.google.com/imghp?hl=en` results are a different page variant. It requires a
visible search control and critical content, and reports actual requested/active
images separately from empty DOM elements. CAPTCHA/consent remains explicit.
See `docs/validation/WEBKIT_STRICT_GALLERY_PLAN_2026-11-28.md` for the exact gate,
privacy limits, trust requirements and staged full-model shutdown acceptance.

The source-version follow-up has nineteen deterministic controls; its separate
receipt preserves the original thirteen-control and native compiler evidence.
The cap covers observed snapshots, not unobserved requests between snapshots.

## Native offline acceptance, 28 November 2026

The final offline pass has20 deterministic audit controls and24 selected native
invocations, including five normal SecTrust cases, twelve actual WK health-body
cases and full180-image lazy gallery completion. See
docs/validation/NATIVE_WEBKIT_OFFLINE_ACCEPTANCE_2026-11-28.md for exact source
attempts, retained failures and cleanup. OfflineControls.js is bundled alongside
the audit script and is executed only in the owned local version-control
mode. The fixed .invalid proxy fixture has no upstream forwarding. Public
browsing and models remain separately scheduled; this pass changes neither.

Use a fresh alphanumeric --tag for each build/run. Source snapshots, build logs
and process receipts are retained by tag. --control-modes and --health-cases
permit focused reruns after a concrete correction. Local gallery controls honor
--gallery-timeout; their process deadline is larger than that collection budget.
# Four explicit public comparisons

The public runner now requires `--comparison direct`, `wireguard_no_inference`,
`wireguard_full_cold`, or `wireguard_full_warm`. Direct uses WebKit's normal
system server-trust handling and omits the proxy, lab CA and synthetic health
request. It rejects a supplied lab CA, manifest or proxy identity in that mode.
The fixed eight targets match `plans/public-four-comparison-20261128.json`.

The isolated no-inference phase has a separate hashed producer,
`lab_transport_health.py`. Its response explicitly says `transport-only-control`
and `unfiltered-control`; it cannot satisfy the full-filter health validator.
The producer requires the lab-only opt-in and owned fixture path. It is never
included by `stage_candidate` or the production deployment addon list.

Each full-filter target requires a bound `--cache-receipt`: schema 1, matching
target/runtime, and kind `empty-filter-cache` or `retained-filter-cache`.
A cold receipt must establish zero SQLite rows and freshly started workers.
This is supplied by the acceptance owner after checking the actual lab state;
a fresh WebKit data store alone does not establish a cold server cache.
An immediate second navigation shares the browser store and is labelled warm;
its timing can reflect both browser and server caches. Server-only warmed-cache
throughput is measured separately by the authenticated load harness.

`comparison-controls` validates routing options and all crossed readiness
purposes without network requests. Existing strict CA/hostname/time controls
remain applicable. Compilation and control receipts must precede public runs.



## Direct-page findings and exact follow-up (29 November)

The first strict direct baseline is retained unchanged. Wikipedia's57 pending
images were all off-screen, lazy and not yet requested after the single viewport
scroll. Wikipedia now uses the same bounded full-page scroll/decoding ledger as
the gallery, over all rendered article images. No pending-image check was waived.

The fixed Google test family may perform at most4 explicitly classified HTTPS
service document replacements on pinned Google origins/paths. Each replacement
gets a new WKNavigation identity, empty document-token/measurement state and
generation fencing; the original overall deadline remains. All metrics belong
to the final committed document, with total entry elapsed time separately kept.
Health and local replacement negatives retain their strict no-replacement rule.
Consent and CAPTCHA still fail content acceptance and are not treated as search
results. No cookies, final URLs, query strings or DOM text are retained.
