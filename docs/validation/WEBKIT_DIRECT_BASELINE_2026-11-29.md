# Native WebKit direct baseline and comparison controls — 29 November 2026

## Actual executions

Source `133fc026438286a0e981b0dee1c22fcb10a23c48`. The Mac build completed, the ad-hoc signature verified, both bundled scripts matched their snapshots, and all20 JavaScript controls passed. The actual native controls then passed:19 comparison/purpose controls,5 trust cases,12 health-body cases, the positive private proxy path, and its closed-port negative. Every owned app process was reaped. Seven actual lab transport-health producer controls also passed with zero inference; peak memory55,250,944 bytes and all recorded memory events0.

The initial Oracle wrapper could not traverse the restricted quality directory as ubuntu. It stopped before Mac compilation or controls. Its prestart failure is preserved. The successful continuation used a new directory and tag, starting00:04:51.095020 and finishing00:05:51.520435UTC, without public requests or model calls.

## Direct public baseline

A separate owned run started00:12:36.491384 and finished00:14:25.361656UTC. Each target used a fresh nonpersistent WKWebView process, no proxy or laboratory anchor, and normal WebKit system certificate validation. Read-only route evidence found default interface en0, no enabled system proxy, and zero connected system network connections. This is a Mac baseline, not a physical iPad or Network Extension test.

| Fixed public target | Actual direct outcome | Observed timing |
| --- | --- | --- |
| example.com | Content checks passed | FCP197ms; navigation load134ms |
| neverssl.com | No committed navigation within50s |50,011.8ms timeout, no TLS challenge |
| Google Search | Consent interstitial, content acceptance failed | FCP197ms describes the consent document |
| Google Images landing | Content checks passed, visible search control | FCP86ms; navigation load126ms |
| Google Images fixed query | A separate script navigation hit the strict identity guard | No final-document content claim |
| Wikipedia Nature | Original single-scroll image gate failed | FCP327ms; first visible image338ms;57 pending images were all unvisited, lazy and not requested |
| Commons Mountain lakes | Full gallery completed:167/167 observed image versions, zero failed/pending/unvisited/retired-unresolved | FCP159ms; first visible image156ms; full scroll/quiet audit19,348.3ms |
| Unsplash nature | HTTP401, content acceptance failed | Not counted as a gallery |

The overall direct suite failed. No unfiltered result is a full-filter acceptance claim. Consent, challenges, origin/network failures, and the first measurement failure remain preserved. Timings include the declared browser observation/scroll schedule where applicable; gallery audit elapsed is not a network-only download duration.

## Evidence-driven measurement correction, not yet executed here

The57 Wikipedia pending images were all outside the visited viewport and had not been requested. The follow-up performs bounded overlapping scrolling through the full article, requiring all rendered article image versions to be visited and decoded before completion. It does not waive pending-image failures. Two new deterministic JavaScript controls preserve that distinction.

The fixed Google test family can now adopt at most4 explicitly recognized HTTPS service document replacements. Origins/paths are narrowly bounded. Each new document has a fresh navigation identity and empty measurement token, generation fencing rejects old callbacks, and the original overall deadline is retained. Unknown navigation, health, and local replacement negatives still fail. Consent and CAPTCHA still fail content acceptance; no click or authentication was performed. Thirteen native pure URL-policy cases cover the new guard. Actual compilation and affected browser cases remain pending for this source change.

## Limits

No public filtered comparison, production deployment, physical-device acceptance, or TestFlight upload is claimed by these results. The full-filter server/cache comparisons and final30–60minute soak still require their separate frozen runtime executions.

Full receipts, public-only bounded metrics, source snapshots on the Mac, and failed prestart evidence are preserved. No cookies, credentials, private image content, browser text, full observed browsing URLs or production peer keys are retained.


## Actual affected follow-up — source e0339ff

The exact source compiled and its ad-hoc signature verified. All22 JavaScript
controls,32 native comparison/service-navigation cases, and the native
navigation-replacement, document-token, stale-document and180-image gallery
controls passed. This run started00:25:04.165670 and ended00:26:37.374203UTC.

Wikipedia's full article now passed: 61/61 rendered source versions,
57 overlapping scroll steps, zero pending/failed/unvisited/retired-unresolved
versions, and stable completion. FCP was 212ms, first visible image 209ms.
The51,688.8ms total is the deliberately paced full-article audit, not a claim
that initial content took51seconds to appear.

The Google Images query's final committed document is now observed correctly:
HTTP429 with CAPTCHA. One bounded Google content navigation was explicitly
recorded; the case failed content acceptance. This occurred on the direct
normal-trust route without a VPN or filter. No CAPTCHA solving, consent clicking
or authentication was performed. Google Images landing and an actual image
search result are separate acceptance claims; only the landing passed.

Three bounded direct curl connectivity probes at00:28:21–00:28:30 found a
NeverSSL default-route HTTP200 in3.783seconds, while forcedIPv4 and forcedIPv6
connections each timed out at8seconds. This inconsistent public connectivity
does not establish a filtering cause or a browser success. Two timeout metrics
could not be parsed by the diagnostic JSON formatter; their raw stdout was not retained, so the precise formatting cause is unresolved;
the actual exit28 and timeout error are retained, with those metrics unknown.
No request was repeated to replace the failures.

Full raw follow-up receipts are beside the original failed baseline. The new
results do not change the original execution's outcome.
