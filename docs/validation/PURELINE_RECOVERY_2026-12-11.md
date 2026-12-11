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

## Native launch measurements and CPU profiling

The exact compiled 802 simulator application was tested without rebuilding by `HTTrailUITests/HTTrailFullStackUITests/testApplicationLaunchPerformance`, using `XCTApplicationLaunchMetric(waitUntilResponsive: true)`. The XCTest case took 47.277942061 seconds within the 68.121904167-second supervised command. The final native run passed 1/1, with zero failures, skips, expected failures or runtime warnings. It began at 03:41:45.463757Z and ended with verified cleanup at 03:45:22.256933Z. All admission/visual work was included in the 216.7906734-second total, below the 300-second stage bound.

Five original metric values were 4.597089167, 3.768124083, 4.530156334, 3.8280986250000004 and 3.946737417 seconds. Mean: 4.1340411252 seconds; median: 3.946737417 seconds; range: 3.768124083–4.597089167 seconds. The population relative standard deviation was 8.612920078686908%, below XCTest's configured 10%. No baseline or numeric product launch SLA exists in the original QL-PERF task. Six actual app starts produced five metric values; the exports do not label cold/warm samples or provide per-value timestamps, so no separate cold scalar is inferred.

The retained 192 telemetry rows include 98 app observations and no sampling errors. Sampled maximum RSS was 420,144 KiB and sampled ps CPU 164.7%; these are neither true continuous peaks nor Network Extension device budgets. Output was 13,102,246 bytes. All owned app/runner processes ended and the owned simulator was shut down. The full product manifest binds both the 40,496-byte executable stub and 64,837,984-byte Debug dylib. Metrics, CSV, activities, test/summary exports and five native diagnostic files are retained, but that XCTest result did not contain a native .trace, .memgraph or .atrc.

Earlier screenshot and host-wide process-sampler failures remain retained. A 19-control no-app supervisor correction restricted sampling to owned target PIDs while preserving independent launch/output/deadline guards; the final passing run used unchanged app/test binaries. The result is real native launch measurement on shared Mac2/Debug simulator, not signed1001 or physical-iPad latency acceptance.

A separate launch-under-Time-Profiler attempt ended without a usable trace: the recorder stalled during startup, was stopped at the bounded margin, returned 1 after 74.54 seconds, and left only a 40,960-byte RunIssues SQLite store with an empty issue table. One existing-payload TOC export returned “Document Missing Template Error”. No sample attribution, application defect or permission-denial cause is inferred from that incomplete artifact. All owned processes/simulator were closed.

A separate normal-launch/attach route succeeded. The actual normal home was visually verified before attaching Time Profiler to the sole returned PID 45517, with UID/path/hash and frozen Debug dylib checks. The command returned 0 after 28.819129333 s and the complete stage ended at 04:11:03.610134Z in 136.1867765 s with normal own-app/simulator cleanup and no survivors. Raw TOC records Time Profiler 27.0 and 12.790525 s of target-only capture, ending at the 12 s requested time limit.

All four native exports succeeded: 21 Running timer samples at 1 ms sampling weight each, 12 separate Blocked/Stackshot rows, 82 main-runloop events and zero potential-hang rows at the configured 250 ms threshold. App/framework UUIDs and content match the frozen802 products; 18/21 running samples contain own frames, and RootTabView.refreshLocalEvidence appears in 16 inclusive stacks. Only 21 running samples exist, inclusive weights overlap, and many Apple frames remain addresses. No stable-hotspot ranking, CPU utilization percentage, full-hang acceptance, interaction cost, GPU/leaks or NE/model acceptance is inferred. One missing noncritical telemetry sample is retained. Raw trace: 165 files / 7,250,649 bytes remained unchanged through exports. Analysis SHA-256 1e22222128c8264af6d050c51d445c3f8c118a6d30d09d2e4a01b2b1012b0698; terminal SHA-256 5d857ffdb41c6a8703f5990cc9e31634d1e7a006965c51df37d73bd1cafaf252. The immutable attach envelope is 4,792,706 bytes, SHA-256 69711a097da1cee3dd8645baeb29c6eca481d6ed7f516348dad8f64331066160. Its outer 50-file GCP readback passed. Independent inspection found that the original nested trace tar rounded 163/165 file mtimes by up to 206 ns; its contents/modes remain exact, but it is not exact timestamp preservation. A separate native supplement, 983,549 bytes, SHA-256 4fe4884abdbd0c2db989db913e2da1aae8885a91804588d3f3a7317aa7331869, passed a fresh native restore for 221 file/directory records, all 165 file hashes, exact modes/UID/GID/mtime_ns/flags, the 32-byte FinderInfo xattr and empty ACL inventories. Original trace/envelopes were unchanged. ctime, access time and birthtime are explicitly outside the metadata claim. Independent supplement review: 602f2d01408fc55be3dd43b985c145dc37b1521ae6385a43d30562b8e207d63b.

Closed launch envelope: 20,557,085 bytes, SHA-256 f4abec6bdc1a75acaff835889fd8e3f66cdb27870414ef5346b5398c532911d5. Closed initial profile-attempt envelope: 3,471,208 bytes, SHA-256 8dbca5adfde94aa427a47193e958ddcbd211d3232962030fde42eeb2b56d0b23. Both passed GCP transfer/readback, with originals retained.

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

The prior 28/38 and instrumented 20/38 failures remain unchanged. Shared-host contention and instrumentation differ, so these runs do not establish a causal whole-service speedup. The separate first10 gallery stage subsequently passed under its original gates; its scope and the continuation are recorded below.

## Original gallery/cache acceptance

The original first10 tier passed once on the same accepted x86 candidate and original runtime/model/configuration, under 1.5 CPU, two workers, 2 GiB and zero swap. This stage used the explicit HTTPS proxy only. The older retained WireGuard client was not source-bound to this exact environment; its previous transport acceptance is separate.

All 40 image GETs and 12 HTML/CSS/JavaScript controls matched their original complete-body hashes, status and verdict. Eight CONNECT sessions used verified TLS1.3 and HTTP/2. Cold time was 5471.30 ms against the original 5500 ms limit—a margin of only 28.70 ms, not repeatability proof. The first repeat was 134.39 ms. Fully primed second repeat was 105.65 ms with ten actual parent-cache hits and zero new inspection/forward. Ten duplicates completed in 814.72 ms with one inspection and nine coalesced requests. All twelve critical requests were at most 146.25 ms. The complete 60-sample p95 gate still requires the remaining original tiers.

Six ORT sessions were constructed/initialized, with 40 forwards including six warmups; two YuNet instances made eleven detects. Memory peak was 1,001,324,544 bytes with no swap or memory events. All 147 source bindings were unchanged, normal DoneHook ACK and listener join completed, and external terminal proof shows no surviving process or cgroup. The original wrapper could hide a failed DoneHook, so an independently reviewed no-model correction explicitly required normal acknowledgment before execution. The initial NO_GO and its correction are retained.

Accepted `elapsed_ms` includes CONNECT/TLS/HTTP2 through body EOF. The original diagnostic `stream_window_ms` was sampled after connection close and fresh-idle observation and is not a body-delivery duration. The continuation captures `body_delivery_window_ms` before those observations without changing accepted timing gates.

First10 closed envelope: 464,920 bytes, SHA-256 a487d0bf0c2e59791076e13c5b3f7cb86cde5283953d25e30e6386889c6cfcd6. Summary SHA-256: 6282b4e95d29d2a039012f190fb37d530ce3e3a4bfe374a4878fbfe66403ec18.

The sole measured tier25 failed only the original cold latency target: 14,400.28 ms versus 12,000 ms, an excess of 2,400.28 ms. All 100 image responses and 12 critical responses matched the original body/status/verdict/TLS oracle. First repeat was 327.33 ms; fully primed repeat was 337.24 ms with 25 parent hits and zero new forwards. The duplicate burst was 1,420.54 ms with one miss, nine coalesced requests and fifteen parent hits, requiring exactly one inspection. Critical maximum was 235.35 ms. Across the two executed tiers, 24/60 required critical samples exist; the complete p95 gate is open. Tiers50/100/200 were not run after failure.

The first admission failed the unchanged available-memory/PSI conjunction before creating any execution claim, unit or model call. The failing numeric sample was not saved and is not replaced by the later recovered snapshot. One separately authorized renewed admission, with current numeric prechecks and the identical plan, produced the sole measured tier25 run. All admission history is immutable.

Native accounting was exactly six ORT constructors/initializations, 96 forwards including six warmups, two YuNet constructors and 26 detects. Memory peak was 933,670,912 bytes; all 55 resource snapshots preserved limits with swap and memory-event deltas zero. All 174 source bindings matched. Original normal DoneHook ACK, pool/ownership drain, listener join and external cleanup passed. The broad aggregate label nonnormal-owned-cleanup is triggered by inner overall passed=false due to the cold target; actual cleanup evidence passed. Raw labels and failed verdicts remain unchanged.

The continuation source was independently corrected before inference so that failed/missing/noninteger/nonzero outer launch status, timeouts, failed status queries and nonsuccessful external exit properties cannot allow a successor. All 23 supplied no-model controls passed. The original NO_GO packet is retained. Frozen series: 4651df65e7fa65f161d5168335e7e1b2dfda4d57eb2e003fec90ca3889289709. Independent result audit passed 54 evidence checks while correctly reporting product FAIL_COLD_LATENCY; SHA-256 2754b32386326e0734a3fb11b2175f020e26c737f015c180b010afd6d00f788c.

The closed failed-stage envelope is 8,373,969 bytes, SHA-256 d658cce0f1eb569ab3870af35acb76ea2d428ebf755a9d7a777ccc91ac4ff38c. Summary: 187dd336c5bfedb67ac21e7a4b932ea3023cb91b2251394fb08539a3c4f1ae49. External terminal: 637a9f434d89e2710eb581be22f594fefc58c584a088f9562224fa2b53047180.

A separate offline diagnosis found 15.590841 process-CPU seconds in 87 cold native calls: MobileCLIP 12.831410 s/29 calls (82.30%), NudeNet 1.669467 s/33 calls, person detector 1.089964 s/25 calls. Both workers remained busy, with only 0.182 s and 0.271 s of between-request gaps. A wholly interior 13.783 s resource window recorded 18.216 unit CPU-seconds and 3.537 s quota throttling; an outer 14.792 s bracket recorded 19.242 CPU-seconds. These finite windows do not provide exact whole-cold or per-stage attribution.

Source inspection confirms startup-only prompt preparation, ORT_ENABLE_ALL/memory reuse/no-spin/intra2/inter1, bounded reuse of exact NudeNet tensors, and no repeated initialization or worker respawn. The saved run lacks full decode/preprocess/encode/IPC/audit CPU splits and MobileCLIP feed/crop identities needed to prove extra reuse. No demonstrated same-contract source correction follows from those observations; no guessed patch, changed priority, relaxed target, model substitution or favorable rerun was made. The diagnosis envelope is 606,363 bytes, SHA-256 b9ae7340d405e62ff1d3e8db9e2f5825923f7f7dd68785a41fbf0a8c1ef4de78. The original cold gate remains open.

## ARM and relay limits

Oracle's authorized systemd context supports scoped 1.5-CPU/2-GiB/swap-zero isolation. Two preparation failures were retained: an addon timestamp of zero prevented the watcher from loading it, and a missing original approved-ui-rasters asset prevented the post-warmup constructor from completing. Exact original timestamp/asset data were restored within the isolated workspace. Fake-boundary startup checks used zero real model calls.

The third ARM attempt failed exact FP32 embedding parity on Pangea frame 0, despite identical PNG/tensor input hashes. The positive blur control passed in 2.027594 seconds. No full ARM throughput acceptance exists. Raw failed embedding bytes were not saved, so an offline vector-error comparison is not computable; no diagnostic inference rerun was made. All owned units/processes ended, and production service identity remained unchanged.

Relay PR #13 adds a default read-only plan and a bounded atomic deployment/rollback helper. Ten controls passed. Apply requires a current independent receipt for the exact Modal workspace/app: net-spend cap $0, positive applicable credit and a finite positive usage cap no greater than $30. Baseline hashes, ownership and host identity are checked. Applying only reloads systemd metadata, without restarting the service or resetting counters.

The helper is merged but not activated. Modal API/CLI evidence did not establish the saved billing caps, and the browser has no authenticated Modal session. No credentials, budget values or production services were changed and no paid GPU was started. Cloudflare remains metadata/QA only; no broader provider integration is claimed.

## Retention and remaining acceptance

Decoder evidence has a persistent Library copy plus encrypted secondary GCP retention. A fresh ciphertext return, Mac decrypt and native Linux extraction verified all 77 content/metadata/ACL entries with zero differences. The primary Drive attempt returned shared-client 403 RATE_LIMIT_EXCEEDED; that is not a storage-quota repair. The initial Darwin extraction's POSIX ACL mask mismatch is retained and resolved by a native Linux restore, not ignored.

The signed CI artifact and closed simulator, Apple, ARM, x86 and inspection evidence passed encrypted secondary retention and a fresh GCP-to-Mac restore at 03:11:34.826217Z. The restored file set is exact: 87 payload files plus one manifest, with SHA-256, size, mode, uid/gid, integer mtime_ns, flags and xattr/ACL absence verified. All 55 inner-envelope members retain their content and stored Linux metadata. The original 248,690,899-byte CI ZIP has the same aaa4098b26a53ff8193352b4f0cebe7257eb85d3269090518605a206c1a027da digest. Plain PAX: 265,277,440 bytes, SHA-256 a549059e3b1e42e91d3707a72d96ef6d4db7eadb89861cb573cace895501d523. Retained ciphertext: 265,342,240 bytes, SHA-256 be9f04cf7e24550075cb88051f4c94947aa01d0bdc47ad1e5779479bce920c1c. Fresh-restore receipt SHA-256: 4c18321972331f3f082b85834cc55bd1c073406eae6568460b50274e427b0f65. Source and crypt configuration metadata remained unchanged; all owned transfer/restore children are terminal. This aggregate made no further primary Drive attempt and does not contain a full xcarchive.

The remaining physical gate requires the actual iPad: VPN/NE operation, OFF effective-state ACK, synchronized browsing, ChatGPT sign-in/message roundtrip, other applications, full JavaScript/lazy-loaded pages, IPv6 behavior, NE memory/Jetsam and lifecycle/network changes. The last user answer was that the iPad was unavailable; no new availability has been received. Laboratory WSS/HTTP checks and preview UI tests do not replace those outcomes. The longer QL-13 stress, multi-client and 2h/8h/24h requirements remain unfulfilled until their original terminal evidence exists.

## Acceptance inventory and later evidence

After closing only release task 1220441940127638, the live inventory is 54 project members: 27 closed and 27 open. Including six QL children outside direct project membership gives 60 unique records: 28 closed and 32 open. Independent readback verified original note bodies, parents and project memberships; all 54 member IDs were preserved. QL-13-MAP was already closed. Historical section equality is not claimed when the baseline omitted section data.

The later first10, remaining-gallery and native measurement/profile envelopes are separate from the immutable 03:11:34Z encrypted restore. A separate existing-crypt secondary archive was freshly returned from GCP, decrypted/restored on Mac, and its Linux PAX returned/restored on GCP at 04:29:42.401479Z. Ten outer files plus manifest and 41 inner files plus manifest matched exactly; all 41 Linux xattrs/POSIX ACLs, content, modes, UID/GID and integer mtime_ns were verified without post-extraction metadata changes. The native 221-record preservation supplement and its independent review are included. No primary Drive retry, key/config change or source retirement occurred. Plain outer PAX: 39,782,400 bytes, SHA-256 121bc58d9415baf1d3c1d8bfbd9a2634aff019bc047c2f00b0d083924c1a1a89. Ciphertext: 39,792,160 bytes, SHA-256 9c6443cf06c3f0338ca5eb2fddca1533b841c40202c2754c5795f3cbfd6e3a2e. Fresh Mac receipt: 0b00d96b18be3cc00c147346e9b1e2e2499f6ee76aeeba5428551770003a7670. Fresh Linux receipt: f051e4fbe813fb5097f5ee3246d4092f5c7ca5d78853a63d05906240995050c5.

All benchmark, application, simulator and recorder experiments are terminal; no model/test job is left running. Full product acceptance remains open: physical iPad availability and Modal billing evidence remain blocked, gallery25 cold performance has a measured FAIL, and the original higher-tier, protocol, NE, provider, interaction and soak gates still require their own evidence. The live Asana census was read again at 04:28:18Z with the same 54/60 record and 27/32 open-task counts.
