# Full-filter HTTP/3 cancellation diagnostic — 28 November 2026

## Result

**The 50-request H3 test with ten requested stream cancellations did not meet the 60-second completion gate.** It is retained as a failure. There is no claim that all surviving output hashes, cancellation cleanup, or subsequent connection reuse passed.

The production candidate uses the separately validated TCP compatibility policy with bounded QUIC v1 refusal. This diagnostic used an isolated `auto` configuration specifically to exercise native H3 with the full models. It made no production changes. Earlier successful no-inference H3 probes do not substitute for this failed full-pipeline test.

## Exact test identity

| Item | Value |
|---|---|
| Phase | `/mnt/development/projects/pureline-throughput-lab-20261128/phases/native-v2-h3-auto` |
| Service | `pureline-acceptance-native-v2-h3-auto.service` |
| Parent source | `2683c0e51ec6e7900deed9516ac725f077050666` |
| Ready runtime manifest | `b8a401a164b528462f242ddacf86c678884217a99c15feebad197c7748e2f609` |
| Public fixture manifest SHA-256 | `6b08cdece4b3cbab662407ae43a1a711e8fbf5333327d2629c993eb76e30aa9f` |
| Fixture selection | 50 distinct source hashes, interleaving 25 frozen `blur` and 25 `allow` decisions |
| Route | Real encrypted WireGuard over native loopback UDP; client HTTP control port 18820, fixed UDP bridge 18843 targeting 192.0.2.1:443 |
| H3 TLS authority | `pureline.test`, explicit isolated public CA, `CERT_REQUIRED` |
| Parameters | `--count 50 --cancel 10 --cancel-after-ms 10 --timeout 60` |
| Start / finish | 19:55:19.981–19:56:22.500 UTC |

The fresh client bridge had not been used by another UDP client. The probe validated the fixed readiness endpoint's nonce, current timestamp, `ready=true`, and the exact runtime manifest before opening its H3 connection. The fixture bodies were the frozen public corpus through the real worker pipeline, not an approved UI-logo shortcut or a no-inference stub.

## Observed evidence and limits

The client receipt, [h3-full-filter-v2-50-reset10.json](../../tools/wireguard-lab/evidence/network-20261128/h3-full-filter-v2-50-reset10.json), records `passed=false`, `TimeoutError`, and successful readiness verification.

The original probe had an evidence defect: its outer timeout discarded the partial per-stream accounting. That prevents reconstructing the client's exact delivered-body count, completed hash comparisons, or unresolved stream set from this first run. The failed receipt is preserved unchanged. Counts from server response hooks are not substituted for missing client completion evidence.

The service's bounded privacy telemetry, captured separately in [h3-full-filter-v2-after.json](../../tools/wireguard-lab/evidence/network-20261128/h3-full-filter-v2-after.json), established:

- One successful client QUIC/H3 TLS handshake, with no recorded TLS failure in this isolated process epoch.
- 45 H3 request events, 45 H3 response-hook events, and five `local_cancel` error events. A response-hook event is **not** proof that the complete filtered body reached the client.
- Five `image_admission_cancelled` events; aggregate policy counters included 15 `image_allow` and 14 `image_blur` decisions.
- The process remained active, with zero systemd service restarts. Memory was approximately 795 MB, with a recorded peak of approximately 797 MB; two worker processes were present at the post-run inspection.
- Between 19:57:59 and 19:58:54, the service consumed only another 34.2 ms of CPU over approximately 55 seconds. It was quiescent before the parent reclaimed the inference slot.

The snapshot counters cover the **entire isolated process lifetime**, including the parent's setup. Three TCP 5xx responses and three `image_pipeline_failure`/replacement counters are not attributed to the H3 burst without a matching pre-test snapshot. Zero systemd restarts says nothing by itself about individual worker replacement inside the pool.

The bounded diagnosis rules out initial TLS establishment failure and an observed service crash as explanations for this run. It does not distinguish a pool/admission wait from H3 stream lifecycle or flow-control behavior: the deployed health endpoint intentionally exposes readiness, not live internal lease state, and the original probe lost its partial stream snapshot. Those uncertainties remain explicit. No unmeasured leak-freedom or complete-image-delivery conclusion is drawn from this run.

## Evidence-path repair

`tools/wireguard-lab/h3_filter_multiplex.py` now retains a bounded partial snapshot before cancellation unwinds the client. It records requested/completed/incomplete counts, requested cancellations versus shutdown cancellation, received-byte counts and partial digests, and available numeric QUIC connection/stream flow-control state. It records no packet buffers, TLS secrets, URL strings, response bodies, cookies, or raw errors. A partial digest is explicitly not proof of full output correctness or absence of a partial disclosure.

A local real-asyncio deadline control passed after this change: one completed future and one partially received, stalled future remained represented when the deadline canceled the gather. The receipt preserved seven partial bytes, one incomplete non-cancelled request, and the shutdown state, and serialized an unnegotiated QUIC version safely. See [h3-timeout-receipt-control.json](../../tools/wireguard-lab/evidence/network-20261128/h3-timeout-receipt-control.json). This control used no sockets or models and does not repair or rerun the failed H3 acceptance result.

No second model run was made merely to obtain a warmer or more favorable result. The parent moved the exclusive slot to full filtered TCP browser acceptance. The H3 concurrent-cancellation case remains unsupported by the current acceptance evidence; production's TCP mode refuses that protocol path and retains verified upstream TLS.
