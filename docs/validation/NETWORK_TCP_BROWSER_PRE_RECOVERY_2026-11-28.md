# Filtered TCP browser evidence before worker recovery — 28 November 2026

## Scope and result

These receipts preserve the failed readiness gate that led to the proactive process-pool recovery fix. They are not final acceptance for the repaired runtime.

The isolated TCP phase was `tcp-v2-public-browser`, source `b3c03d56f5c502346022d9ab130d9ba0b298a035`, runtime identity `b8a401a164b528462f242ddacf86c678884217a99c15feebad197c7748e2f609`. The Mac browser reached the Oracle filter through real encrypted WireGuard frames carried over the existing pinned SSH/TCP link. This route is not a native UDP WAN performance measurement. No production keys, routes, certificates, service or configuration were changed.

The Chromium run began at 20:02:46 UTC and finished at 20:05:34 UTC. Its 14 rows and clipped public-page screenshots are preserved in [chromium-filtered-tcp-v2](../../tools/wireguard-lab/evidence/network-20261128/chromium-filtered-tcp-v2). Query challenge pages were not solved and their screenshots were restricted to a 220-pixel header clip.

- example.com rendered in both repetitions.
- neverssl.com timed out cold and returned ERR_ABORTED on the second attempt. The earlier direct, no-VPN baseline showed the same pair of failures, so this is not evidence of a filter-specific cause.
- Google Search and Google Images query pages presented challenges. Their target-content gates remain blocked; HTTP 200 alone is not success.
- Google Images home rendered, but its aggregate DOM-image count was eight with one decoded and seven complete zero-width entries. The no-VPN home baseline had two decoded and six zero-width entries. These counts include empty or hidden image elements and cannot all be called failed image downloads. A bounded resource/DOM audit is prepared separately.
- Wikipedia and Commons rendered and decoded images during scrolling. These observations do not claim completion of all lazy images.
- Unsplash returned HTTP 403 in both repetitions.

The native WebKit run began at 20:09:46 UTC and stopped at 20:09:50 UTC before any public navigation: its strict readiness check failed. The receipt [webkit-filtered-tcp-v2.json](../../tools/wireguard-lab/evidence/network-20261128/webkit-filtered-tcp-v2.json) remains unchanged. A separate fixed-health probe through the same proxy received HTTP 503, correct nonce/schema/runtime identity and a fresh timestamp, with `ready=false`.

The integration owner then confirmed that the still-running proxy had zero model-worker children, approximately 150 MB memory, 148 cancellation counters and no OOM or systemd restart. Source inspection found that cancellation stopped a worker and returned it to the available queue, while only a later uncached inspection restarted it. Quiet periods and cache hits could therefore leave the filter unavailable indefinitely. The dedicated recovery patch and its process-level controls are documented separately in PROCESS_POOL_RECOVERY_2026-11-28.md on the integration branch. The health gate was correct and was not relaxed.

The only overlapping-lane concern was resolved by actual timestamps: another agent's 30-CLIP/one-NudeNet diagnostic ran 20:07:45.206–20:08:07.793 UTC. It overlapped neither this Chromium run nor the later WebKit start. Those runs do not need a contention correction.

## Harness updates

- WebKit now records only bounded readiness failure fields: status, body length, schema, nonce/manifest match booleans and timestamp age. It still requires HTTP 200, ready=true, the exact runtime identity and a fresh valid nonce. No nonce, full URL or header is persisted.
- The fixed Google Images home audit hashes resource identities and records requested versus empty DOM-image elements, verified status/MIME/filter decision headers and bounded failure categories. It captures no screenshot or cookies. It has not yet run on the repaired phase in this commit.
- Raw framework stderr remains discarded before public browsing.
- The modified WebKit harness compiled successfully; the build receipt is included. Public WebKit browsing must be repeated against the recovered runtime, rather than treating this blocked first attempt as success.
