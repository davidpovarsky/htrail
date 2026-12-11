# Pureline recovery and acceptance — 11 December 2026

## Current verified outcome

Pureline 1.0 (1001) is available to David Internal in TestFlight. Apple readback at 2026-12-11T02:45:29.756843Z confirms VALID, IN_BETA_TESTING, expired=false and the exact internal group relationship. The original signed workflow completed successfully. The 802 simulator suite passed 10/10. The original 38-frame CPU capacity gate passed in a single bounded candidate run. Full product acceptance remains open.

## Source identities

| Lane | Exact source / outcome |
| --- | --- |
| 802 functional app and simulator | cfd83f10ea109b43030311cc66b7c42d0f15154e |
| 1001 signed CI input | 9f3ae5c9297fc9159585a762321634775cb7cf2d; same Swift/model pins as 802 |
| Release CI fix | PR #12; merged 072b28521d527dbdb40dd7ab5ca77924cc919dc2 |
| Canonical integration CI port | PR #14; exact three-file port 130fe5d7582af1db6c5c8a33588bca933ec8318d, merged 462c6eecc3628daaa62fa640ba307e7dd76f15c4 |
| Python decoder improvement | AI-Image-Classifier PR #1; candidate 543122c07224ee349fa84e0a750e499e66502996, merged 3c5edba7e915b76f47f1c91651d7c69be94485b2 |
| Relay deployment guard | PR #13; reviewed e905e71cbc5e2a575c11ef12806479ac06191588, merged 121b345bf91c574aab732af0a037c3e33ec95d78 |

Draft PR #3 remains open. The canonical branch's stronger SwiftDraw verifier, its four tests, project.yml, unsigned helper and parent-cache-expiry implementation/test are unchanged. The new lock is resolution attestation, not additional signed-workflow checkout attestation. Four existing canonical verifier cases and a fresh seeded-lock fixture passed. All eight shared root pins match the ten-pin Xcode lock. No additional build/upload was performed for the port.

## Signed CI and independent artifact audit

The original historical run 48591201491 attempt 1 failed before any runner steps. Its single resumed attempt acquired a runner and reproduced a missing generated Package.resolved input. That attempt failed before export/validation/upload; no 902 IPA was produced. Both failures remain retained.

The exact ten-pin lock qualified by local 802 is now staged after xcodegen. Xcode's build-settings, dependency-resolution and archive calls use -onlyUsePackageVersionsFromResolvedFile. The unchanged verifier fails closed on bad metadata.

- Original signed workflow: https://github.com/davidpovarsky/htrail/actions/runs/48698061406
- Job: 149690288068; result SUCCESS; one Apple upload.
- Actual hosted toolchain: Xcode 26.6 (17F113), iphoneos26.5 SDK, minimum iOS 26.5.
- Apple build: b3483dbf-d862-43f4-9327-c0e69325165f.
- David Internal: e40e239d-da2c-4fdb-b330-9a62085930ca; app 6809383144.
- IPA: 180,075,750 bytes; SHA-256 5546f0250e029e3c37243053513e6f4d7792997dfe98ef588093bdb17455fc5b.
- CI artifact 16479879232: 248,690,899 bytes; SHA-256 aaa4098b26a53ff8193352b4f0cebe7257eb85d3269090518605a206c1a027da.
- Independent Mac audit: 45/45 checks passed at 02:58:28Z. App, PacketTunnel and two frameworks have strict signatures; Apple CMS chains, signed/profile entitlements, team/bundle IDs, distribution identity, model assets and four arm64 dSYM UUIDs match.
- Audit receipt SHA-256: 11ba7f26f9cc1ffacdc2c9e630e4f325c0f05ce14cf649e38ec5d0b7a870b8d0.
- Apple availability receipt SHA-256: ed8683fe884dea8feccb5fe05bad3bff2b0fb3bcc052a6cbcb70feb25fb18e8c.

The original CI ZIP contains the IPA, four dSYM bundles and logs. It is not a complete retained xcarchive. The official TestFlight email was received at 02:44:30Z. No public App Store release or physical installation is claimed.

## Actual simulator acceptance

Mac2's owned iPad Air 11 M3 simulator, iOS 27.2 (24B8117), reached a visibly verified Home screen and launched Settings. The old Mac1 Apple-logo failure remains historical; that original device was not declared repaired. Foreign simulators and work were not modified.

The exact 802 source was built and signed on Mac1 with Xcode 27.0 (27A266a), transferred with a verified 685-entry product manifest, and tested on Mac2 at 02:32:39.969–02:34:56.178Z. Ten of ten XCUITest cases passed, with zero failures, skips, expected failures or runtime warnings. Executable SHA-256: f9c728eaa15c15fe4db6e393c2dcc96844c07140c5c9c42285b661a86e344629.

The state cases explicitly use an injected preview backend: transitions, disconnect/reconnect, retry, stale statistics and readiness. Hebrew/RTL, navigation, prerequisites, XXXL content sizing and profile reachability are covered. Regular launches without preview were visually checked in English and Hebrew; they correctly remained Disconnected with a physical-device prerequisite and no active profile. This is real compiled UI interaction, not physical Network Extension acceptance and not a test of the signed 1001 binary.

The owned simulator was shut down at 02:37:33Z. The result bundle, 24 attachments, screenshots, commands and terminal receipt are retained. The Mac2 evidence envelope is 14,234,736 bytes, SHA-256 9bc63101f85c1044a1d2316206ab34b2f5eb2a6766742399a6f736a2a3c82acb.

## Decoder change and full 38-frame capacity result

NudeNet and YOLOX now perform one class-axis argmax for the result rows rather than one per box. The two-file runtime change preserves Python float arithmetic, first-class tie behavior, thresholds, shape/error ordering, boxes, sorting and NMS. No model, prompt, label or application pin was changed.

The original and candidate each passed 41/41 focused tests. Exact equivalence passed 152 cases: 144 deterministic cases plus eight real detector outputs from four already-frozen public frames. The bounded capture made eight detector forwards and no CLIP calls. In 160 alternating replay timing pairs, NudeNet median decode time was 6.5795 → 2.2639 ms and YOLOX 18.1517 → 7.4458 ms. These are decoder-only timings, not a historical whole-service speedup or a fresh quality sample.

One unprofiled x86 candidate then passed the original complete-response gate. Source downstream e9d5cf55d26b743a44a2da9edfffd9900beade6d was unchanged, with exactly the two merged classifier decoder files overlaid. The remaining 36 classifier runtime files, original pinned Python/ORT, models, prompts, inputs and FP32 bindings were verified.

| Metric | Observed result |
| --- | --- |
| Pangea frames | 38/38, ordered exact PNG/tensor/FP32-embedding bindings |
| Pangea delivery | Original 316,480-byte GIF, HTTP 200 ALLOW, 16.161666116 seconds; limit 18 seconds |
| Positive control | Two frames ALLOW → BLUR; exact 7,591-byte PNG, 1.968421519 seconds |
| Response safeguards | no-store and original representation headers invalidated on BLUR |
| Workers / CPU / memory | 2 / 150% / 2 GiB; swap 0; CPU affinity 0–1 |
| Native ORT accounting | 6 constructors, 6 initializations, 126 forwards including 6 warmups |
| YuNet accounting | 2 constructors, 40 detects |
| Actual request overlap | 1.947761385 seconds |
| Memory peak | 1,061,404,672 bytes; all memory-event deltas zero |
| Cleanup | Proxy exit 0, each worker spawned once, no recovery, external terminal true, no surviving process/cgroup |

The sole run completed at 02:56:52Z. Root independently verified all 113 file bindings, all 38 frame/tensor/embedding hashes, native counts, full response hashes/headers, limits and external cleanup. Receipt SHA-256: 42daa4fc62c87f8041b9de17ed80b8e69b0d1ce73c4a95c7358ed009dadbfbf7. External terminal SHA-256: 080e7fbd69cb3485139d6daba3fb1fb07171beb6d0dd134b9e2c5e65f12519b8. Independent review: c0975ba50442ce23295d9afbfaa4552ba19772885e230c7047a986bcbf0888df.

The prior 28/38 and instrumented 20/38 failures remain unchanged. Shared-host contention and instrumentation differ, so these runs do not establish a causal whole-service speedup. Full cold/warm gallery, 10/25/50/100/200 burst, all 60 critical-resource latency samples, real Google Images and 30–60-minute soak acceptance remain separate. The first retained ten-image tier is being prepared as a distinct candidate stage.

## ARM and relay limits

Oracle's authorized systemd context supports scoped 1.5-CPU/2-GiB/swap-zero isolation. Two preparation failures were retained: an addon timestamp of zero prevented the watcher from loading it, and a missing original approved-ui-rasters asset prevented the post-warmup constructor from completing. Exact original timestamp/asset data were restored within the isolated workspace. Fake-boundary startup checks used zero real model calls.

The third ARM attempt failed exact FP32 embedding parity on Pangea frame 0, despite identical PNG/tensor input hashes. The positive blur control passed in 2.027594 seconds. No full ARM throughput acceptance exists. Raw failed embedding bytes were not saved, so an offline vector-error comparison is not computable; no diagnostic inference rerun was made. All owned units/processes ended, and production service identity remained unchanged.

Relay PR #13 adds a default read-only plan and a bounded atomic deployment/rollback helper. Ten controls passed. Apply requires a current independent receipt for the exact Modal workspace/app: net-spend cap $0, positive applicable credit and a finite positive usage cap no greater than $30. Baseline hashes, ownership and host identity are checked. Applying only reloads systemd metadata, without restarting the service or resetting counters.

The helper is merged but not activated. Modal API/CLI evidence did not establish the saved billing caps, and the browser has no authenticated Modal session. No credentials, budget values or production services were changed and no paid GPU was started. Cloudflare remains metadata/QA only; no broader provider integration is claimed.

## Retention and remaining acceptance

Decoder evidence has a persistent Library copy plus encrypted secondary GCP retention. A fresh ciphertext return, Mac decrypt and native Linux extraction verified all 77 content/metadata/ACL entries with zero differences. The primary Drive attempt returned shared-client 403 RATE_LIMIT_EXCEEDED; that is not a storage-quota repair. The initial Darwin extraction's POSIX ACL mask mismatch is retained and resolved by a native Linux restore, not ignored.

The signed CI artifact and closed simulator, Apple, ARM, x86 and inspection evidence passed encrypted secondary retention and a fresh GCP-to-Mac restore at 03:11:34.826217Z. The restored file set is exact: 87 payload files plus one manifest, with SHA-256, size, mode, uid/gid, integer mtime_ns, flags and xattr/ACL absence verified. All 55 inner-envelope members retain their content and stored Linux metadata. The original 248,690,899-byte CI ZIP has the same aaa4098b26a53ff8193352b4f0cebe7257eb85d3269090518605a206c1a027da digest. Plain PAX: 265,277,440 bytes, SHA-256 a549059e3b1e42e91d3707a72d96ef6d4db7eadb89861cb573cace895501d523. Retained ciphertext: 265,342,240 bytes, SHA-256 be9f04cf7e24550075cb88051f4c94947aa01d0bdc47ad1e5779479bce920c1c. Fresh-restore receipt SHA-256: 4c18321972331f3f082b85834cc55bd1c073406eae6568460b50274e427b0f65. Source and crypt configuration metadata remained unchanged; all owned transfer/restore children are terminal. This aggregate made no further primary Drive attempt and does not contain a full xcarchive.

The remaining physical gate requires the actual iPad: VPN/NE operation, OFF effective-state ACK, synchronized browsing, ChatGPT sign-in/message roundtrip, other applications, full JavaScript/lazy-loaded pages, IPv6 behavior, NE memory/Jetsam and lifecycle/network changes. The last user answer was that the iPad was unavailable; no new availability has been received. Laboratory WSS/HTTP checks and preview UI tests do not replace those outcomes. The longer QL-13 stress, multi-client and 2h/8h/24h requirements remain unfulfilled until their original terminal evidence exists.
