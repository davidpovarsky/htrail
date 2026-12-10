## Current evidence index — 10 December 2026

The original relay candidate below was subsequently activated on 6 December;
see `relay-only-production-receipt.json`. Later real failures are retained in
Asana. The new bounded-backoff candidate and its isolated systemd evidence
are documented in [AVAILABILITY_2026-12-10.md](AVAILABILITY_2026-12-10.md).
That additional service-policy change is **not deployed**. Physical iPad
and authenticated application acceptance remain open.

The original 6 December staging narrative follows unchanged.

# Pureline relay recovery — 2026-12-06

Base production manifest: d8cbfffe3edfc86c6fcd1f49179ccbccc73c582534b7eb603ddc503119cd692c.

Validated staged candidate: 4e02cd589d040ab661f424a0b954bb998c340971e6c1383b08e2707e45145a3b.

This isolated patch changes only modal_relay.py and adds relay_recovery.py. It preserves the existing Modal EU input-plane route, model policy, image verification, original deadlines, max container count and TLS policy. Modal SDK 1.6.3 rejects spawn on this input plane; the final candidate retains direct remote calls. A late response is discarded. The local watchdog exits with status 75 after a stuck RPC exceeds 36 seconds or an unresponsive startup exceeds 128 seconds. Existing systemd restart throttling must remain enabled. Remote cancellation is not guaranteed; expired cloud inputs are still rejected by the existing backend. Repeated provider failure can exhaust the restart budget.

Run python3 -B test_relay_recovery.py in this directory: 8 focused tests passed on GCP and Oracle. The live isolated relay test passed 6/6 valid fixtures plus unsafe SVG rejection and a subsequent health check. Startup was 16.005 s; no induced production outage or live stuck-GPU recovery was tested.

The candidate was staged and verified, not activated. SentinelX service policy does not currently authorize management of pureline-modal-relay. Operator approval for the narrow service permission and a reviewed activation/rollback are still required. Do not bypass the service policy or publish the staged code as deployed. The main proxy and TLS compatibility registry remain unchanged. ChatGPT physical-device acceptance is separately open.
