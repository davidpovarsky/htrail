# Pureline V5 — native VPN lifecycle validation

Date: 14 December 2026. Erez, conversation conv-0ce28aaefdba4a4c83d0e3f08186425a.

## Result

The merged HTTP/VPN candidate passed **33 of 33 native macOS XCTest cases** with zero failures or skips: 31 VPN lifecycle cases and 2 remote-health validation cases. The run includes the **9 previously unexecuted profile, resume and session regressions** from the V4 delivery. It completed once at 16:50:05 UTC (18:50:05 Asia/Jerusalem), after 37.6 seconds including compilation; XCTest execution took 3.75 seconds.

The source now rejects statistics and health replies from an old remote connection, distinguishes same-profile reconnects using the system connection date, and requires a heartbeat observed after resuming local monitoring. Ordinary refreshes retain evidence for an unchanged connection.

## Source identity

- Approved development base: ae3e34baa1c01cf0349dd218a9a3b5fba86e36d5.
- HTTP conditional/full-image, unsolicited-304 and representation-integrity history: ca1cb393d60f4066f2d0a9a91648c292c1385e5c, including its original ancestors.
- VPN profile/resume/session history: bb5f9f539e1297b40e93480095139b6f140dc796, including 52275c3 and ccc5823.
- Native merge commit: 7c98456708a34b6688bfbaf617f11a36fab0a969.
- Tested index tree, before the merge commit was written: 25695ecaeb8576e18fd11fa1bfd16777365c4e51.
- Fixture manifest SHA-256: 543b55923aebc0bdd6091c12eca8c4e30a5553e70a1cc1f0ac54a8966a9d9983.
- Full terminal log SHA-256: 1735bf5d5f1e81d95228a0f88c63aa68a4c775f19cf3e2a8f44256e9852e1d25.
- Production coordinator SHA-256: bf1e5fd09e82d9e9f6d74e0e2ed95b900a1db6fefa500d6381a3b56f23c15b80.
- XCTest source SHA-256: e5a7f7d209fdd8d4ba8a3dcbc54c1051f1a1766117a33a50c41e6719df4230b7.

All six source-input hashes and all seven generated fixture-file hashes were checked after transfer. The production source inputs remained identical after the WireGuard test-only merge.

## Method and limits

The existing source-pinned `scripts/prepare_local_readiness_host_validation.py` prepared the fixture. It copies the production coordinator, health and localization code verbatim, extracts the system state/protocol and statistics declarations, and injects a fail-closed test backend. Only the candidate package ran; the helper's historical baseline package was not run and is not presented as a paired baseline for these V4 changes.

Actual platform: Apple M4, macOS 27.2.1, Apple Swift 6.4, real Combine and NetworkExtension SDK. The isolated SwiftPM invocation used two compilation jobs and dedicated managed build/cache paths. The host had 91% free memory before this small test. It exited normally without timeout. The time utility reported 1,207,189,504 bytes maximum resident set size; this is a host test/build measurement, **not** physical Network Extension memory acceptance.

No real VPN profile was installed or started. This does not establish the full app build, PacketTunnel execution, physical iPad browsing, WireGuard transport, model inference, signing or TestFlight acceptance. Those original gates remain open as applicable.

## Reused evidence and integration

The HTTP regression results (12/12 candidate cases) and the WireGuard platform-pin negative-control result (1/1 on the qualified Linux runtime) are exact-source V4 evidence, not new runs. The WireGuard repair changes the test's patched platform dictionary entry; production verifier source and hash pins remain unchanged. Both sides of the PROJECT_BOARD documentation conflict were retained.

The original Combined50 failure remains **38,011.96 ms / 25,000 ms**. This lifecycle validation does not change that result or authorize Combined100/200. Release branches, application model pins and production service configuration are unchanged.
