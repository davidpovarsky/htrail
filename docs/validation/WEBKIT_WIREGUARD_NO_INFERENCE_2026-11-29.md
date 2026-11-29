# WireGuard public browsing without inference — 29 November 2026

## Scope and identity

Actual native Mac WKWebView, fresh nonpersistent data store per site, scoped CA with normal SecTrust hostname/time/chain verification. Real encrypted WireGuard crosses a pinned SSH/TCP carrier. This is not an iPad Network Extension or native UDP WAN test. No model session or inference is involved. The unfiltered transport control reports its purpose and coverage explicitly.

Source `1d115620a166d54d4f9a592b7be63034559aee4d`; transport identity `b5d2a39b8760dc9d963dff8c3f41ae90dbd57101a82fbc0f556e2adbc5371bb8`. Started 01:06:23 UTC; finished 01:08:45 UTC. CPU quota 150%, relative weight 1000, 2 GiB ceiling; no host guard failure.

## Observed results

| Public target | Result | HTTP | FCP ms | First visible image ms | Load event ms | Paced observation ms | Gallery |
|---|---|---:|---:|---:|---:|---:|---|
| example | content_checks_passed | 200 | 662 | — | 630 | 4079.9 | not a completed gallery |
| neverssl | navigation_identity_changed | — | — | — | — | 2803.1 | not a completed gallery |
| google_search | content_checks_passed | 200 | 1360 | 1376 | 2057 | 6952.8 | not a completed gallery |
| google_images | content_checks_passed | 200 | 1413 | — | 2052 | 5461.8 | not a completed gallery |
| google_images_query | captcha | 429 | 738 | — | 4641 | 7798.4 | not a completed gallery |
| wikipedia | content_checks_passed | 200 | 1427 | 1536 | 2515 | 53763.5 | 61/61 complete |
| commons | content_checks_passed | 200 | 1205 | 1232 | 3489 | 21296.2 | 167/167 complete |
| nature | navigation_identity_changed | — | — | — | — | 2016.2 | not a completed gallery |

Wikipedia and Commons paced observation includes deliberate scrolling and a stable-bottom wait. It is not download latency. Wikipedia rendered article gallery completed 61/61. Commons completed 167/167 gallery images; two non-rendered auxiliary image elements remained pending outside that gallery, with zero displayed-image pending or failed elements.

Google Images landing page passed its search-control checks. The actual results query returned HTTP 429 and CAPTCHA. No challenge was solved, and no Google Images results success is claimed. Google Search displayed six data-URI images; this unfiltered comparison does not prove whether the full filtering path would cover those inline bytes. A controlled full-filter inline-image test is a separate pending release gate.

NeverSSL and Unsplash were stopped by the harness document-identity guard before final document inspection. Subsequent bounded primary-site fetches identified NeverSSL’s intentional JavaScript navigation to a generated same-service HTTP subdomain and an Unsplash HTTP 401 Anubis challenge route. These observations explain where a narrower measurement update is needed; neither failed browser case is relabeled a pass.

## Cleanup and integrity

All eight owned Mac browser processes were reaped. The owned transport unit stopped normally with native waits 2/2, pending tasks 0, no close/wait errors and process exit 0. The supervising unit completed successfully; its exit indicates completed collection, not all-site acceptance. Production was not changed. Raw privacy-scoped receipts, resource samples and SHA-256 inventory are adjacent.
