# TCP public browsing after worker recovery — 28 November 2026

## Result and frozen scope

The recovery-enabled candidate completed the real-model cancellation controls and then rendered several public targets through isolated real encrypted WireGuard. **The complete public browsing acceptance gate has not passed.** Google query challenges, an external403, NeverSSL failures, incomplete gallery coverage and a later whole-host outage remain explicit in the receipts.

Frozen phase tcp-v2-recovery-browser used source54070a8b68aae0ff709d0cc74414c9f93d55cafb, runtime manifest9168f129e951fba2c6068478b347b3f089f61f574e8eb962bff2f40d90dc7120 and config SHA2565cb553a4c5844cf0f33026c65a66b4bd7cabb41947abc0a93004fa7a9cf4e22d. This is the accepted V2 candidate plus proactive worker recovery, not the later unaccepted model revisions.

Browser transport was Mac scoped HTTP CONNECT to the existing isolated netstack, with actual encrypted WireGuard frames carried over the pinned interhost SSH/TCP relay. This validates filtering/protocol integration on that route. It is not a native UDP WAN latency comparison, physical iPad Network Extension test, or native browser H3 test.

The preceding actual-model cancellation control is documented in [NETWORK_ACTUAL_MODEL_RECOVERY_2026-11-28.md](NETWORK_ACTUAL_MODEL_RECOVERY_2026-11-28.md): readiness recovered in9,452ms idle and4,327ms with only a cache hit and health probes, never falsely reporting ready while workers were still restarting.

## Chromium159 / Playwright1.65.1

The fresh-profile run was20:52:13.268–20:55:04.984UTC. It preceded the later guest outage and did not overlap the earlier native model diagnostic. The public server cache had not been deliberately warmed by a public-page browser, although the preceding cancellation control had populated two synthetic fixture results. Repetition2 reused browser/server cache.

| Target | Observed result | FCP cold / repeated |
|---|---|---:|
| example.com | HTTP200 and content checks passed | 744 /124ms |
| neverssl.com | Initial35s timeout, subsequent ERR_ABORTED; the direct baseline also failed this target | Unavailable |
| Google Search query | Challenge document; not target-content acceptance | Not counted |
| Google Images query | Challenge document; not image-search acceptance | Not counted |
| Google Images home | HTTP200, initial rendering worked; active-image audit still needed | 1,404 /836ms |
| Wikipedia Nature | HTTP200, scripts/styles/images and bounded scroll worked | 1,308 /232ms |
| Commons Mountain_lakes | HTTP200, partial gallery and bounded lazy loading worked | 1,396 /376ms |
| Unsplash | HTTP403 for both repetitions | Not counted |

Google home had8 DOM image elements, one decoded and seven zero-width. Only two actual image HTTP responses were observed: one200 PNG with allow-policy output and one404 HTML response without a filter decision. The seven zero-width DOM elements are **not seven proven failed downloads**. The direct baseline had two decoded and six zero-width elements. The prepared active-image probe distinguishes assigned src/currentSrc/srcset, visible/active/loaded/pending counts and hashed resource outcomes; it has not yet run against this frozen phase.

Wikipedia showed62 DOM image elements and7/10 decoded after the fixed scrolls, with zero failed decoded-image requests reported. Commons showed186 DOM image elements and31/45 decoded after scrolling only to1800/3600pixels. Network image decisions were33 responses (30allow,2blur,1replacement) cold and50 (43allow,5blur,2replacement) repeated. These are partial viewports; **neither row proves complete-gallery loading**. First observed Commons images were3,407.5/376.3ms; these instrumented image observations are distinct from FCP and full-gallery completion.

Challenge screenshots were clipped to a short top section; no IP-bearing Google challenge screenshot was retained. Raw summary correctly has all_documents_rendered=false and all_target_content_available=false.

## Native macOS WKWebView

The Mac harness used a nonpersistent data store, scoped CONNECT proxy with no failover, and per-challenge SecTrust evaluation anchored only to the explicit lab CA. Hostname, validity, chain signatures and server-auth policy were checked; no global trust was installed or bypass enabled. Initial nonce health was valid at20:56:05UTC. Nine challenges were accepted, none rejected.

The run ended21:00:30UTC. It followed Chromium, so its server cache was already warm; repetition1 means a fresh WebKit store, not a cold filtering server.

| Target | Repetition1 /2 | Valid FCP1 /2 |
|---|---|---:|
| example.com | HTTP200, content checks passed twice | 587 /176ms |
| neverssl.com | HTTP200 but blank body, then timeout without response | Unavailable |
| Wikipedia Nature | HTTP200, CSS/JS/images and actual scroll passed twice | 1,572 /278ms |
| Google Images home (www.google.com/imghp?hl=en) | HTTP200,94body characters,7links,3stylesheets,2external JS resources; zero DOM img elements | 1,377 /317ms |
| Google Images query | First HTTP429 CAPTCHA; second navigation timed out | First988ms is challenge paint, not target content |
| Commons Landscapes | Both navigations timed out with no current document status | Excluded |

The native Google home URL differs from the Chromium home URL. Its generic image-page gate failed because the responsive page had zero DOM img elements. That alone does not prove the page was broken; visible SVG/background/search-form evidence is still needed. The gate has not been loosened to manufacture a pass.

Native harness elapsed times include a deliberate2s settle and3s post-scroll observation; they are not page-load durations. Wikipedia scrolled1,640pixels of a37,620pixel document and decoded six images. This is bounded lazy-load evidence, not complete-page or complete-gallery coverage.

## Outage and stale-document correction

The late query repeat and both Commons attempts timed out during the interval of guest unresponsiveness. Their original DOM metrics repeat the preceding Google429 challenge verbatim, because WKWebView retains an earlier document after provisional navigation fails. Therefore their captcha=true classification is not evidence that Commons served a CAPTCHA. Original receipts are preserved; a separate derived interpretation excludes these stale fields.

The harness now matches delegate completion/failure callbacks to the current WKNavigation and requires its didCommit before evaluating or scrolling DOM. A pre-commit failure records navigation_not_committed and no DOM/captcha metrics. A new local control seeds a synthetic challenge-like document and then navigates through a closed proxy, verifying that retained old content is never attributed to the failed target. The corrected harness compiled successfully on the Mac and passed eight local controls: five SecTrust cases, offline CSS/JS/image/scroll, closed-proxy rejection, and the seeded stale-document failure. The new stale-document row has no DOM metrics and no CAPTCHA attribution. This is a harness correction only; it does not change filtering policy.

See [ORACLE_MEMORY_PRESSURE_INCIDENT_2026-11-28.md](ORACLE_MEMORY_PRESSURE_INCIDENT_2026-11-28.md) for the subsequent global OOM and automatic production restart. The isolated frozen lab itself did not restart or exceed its cgroup limit. It returned verified ready health after recovery and was stopped orderly on parent instruction to free memory.

## Remaining bounded controls

The additive google_home_image_metadata.cjs probe is ready for a coordinated full-filter versus explicitly isolated no-inference control, preserving exact origin and browser settings. It records no full URLs, DOM text, cookies, raw errors or screenshots.

The additive commons_gallery_completion.cjs probe has a180s absolute navigation/scroll deadline, up to200active/requested images and120scroll steps. It requires bottom-of-page stable height, completed assigned images and a quiet network interval. It records image decisions and HTTP/transport failures separately from visual-quality correctness. The Playwright waitForFunction options are supplied as the third argument so per-step waiting stays within the intended6s ceiling. Syntax validation passed; **the full-gallery run has not executed**.

These probes require a new isolated runtime/CPU handoff. The previous187lab is stopped. Full-model H3 multiplex/cancellation remains a separately preserved failed diagnostic; the selected production candidate uses TCP with bounded valid QUIC refusal. Physical iPad switching, real Safari/WebKit on-device behavior, IPv6 containment/IPv6-only and full remote acceptance remain separate gates.

## Evidence

All paths are relative to tools/wireguard-lab/evidence/network-20261128:

- chromium-filtered-tcp-v2-recovered/summary.json and its page receipts/screenshots.
- webkit-filtered-tcp-v2-recovered.json (unaltered original).
- webkit-filtered-tcp-v2-recovered-interpretation.json (stale-metric exclusions).
- webkit-navigation-guard-build.json and webkit-navigation-guard-controls.json.
- tcp-v2-recovery-final-snapshot/ and tcp-v2-recovery-orderly-stop.json.
- chromium-recovery-dispatch-first-failure.json records an initial wrapper SyntaxError before any browser launched. The corrected wrapper completed the separate run above; no product source changed for that harness failure.
