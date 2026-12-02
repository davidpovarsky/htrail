# Project Board

This is the living project record for useful discoveries, decisions and remaining work. Keep it concise and evidence based; detailed execution history belongs in the linked validation reports.

## Current checkpoint — 2 December 2026

**Verified iOS setup and SVG fixes are integrated and published. Full release acceptance remains open while independent quality, animation performance, physical-device checks and the signed Release candidate are completed.**

- Published source `62efe47463c259e63f3df1f121f0e226ae2d6adb` has exact tree `b286bba6c44a505cc5a5478f5608647a740342fa`, verified against the local integration and a fresh Google fetch. Draft PR #3 is being advanced for applicable unsigned CI; no new CI pass is claimed.
- Known386 completed: every named class threshold passed, including 237/240 on the original corpus. These are regression suites; the stricter historical zero-new-regression condition still fails. The independent80 cohort is still being acquired under a frozen prospective protocol.
- The Hebrew setup fix passed 1/1 targeted iPad and 4/4 iPhone checks on source44843bf. Failed attempts remain retained; raw evidence was encrypted, read back and restoration-checked.
- The opaque-white SVG mask fix passed37 controls and exact inspected-PNG delivery in two actual WireGuard/WebKit Wikipedia visits. Pangea remains an operational timeout; two remaining neutral replacements do not count as successful positive blocks.
- The single FP32 intra2 candidate reached25/38 Pangea frames before the original18s deadline and was rejected. The host has two physical cores; pinned batch-export feasibility is being investigated without weakening the acceptance.
- Signed Release702 archive and IPA export passed from62efe474, followed by strict bundle/model/symbol checks and verified retention. Apple validation passed; one internal upload is in progress. Final702 processing and physical acceptance are not yet claimed. Existing602 was VALID / IN_BETA_TESTING.
- No physical iPad route is available. Existing physical VPN, OFF, crash/memory, pinning, IPv6/protocol and soak gates remain open.
- Modal December billing is zero with no apps/containers; saved caps and applicable credits remain unverified. No GPU workload or production deployment occurred.
- Four conversation-specific Heartbeat reporters are active during execution. Asana currently has53 tasks,24 complete and29 open; the added QL-13 campaign registration is NOT_RUN and does not represent tested work.

Details, exact source bindings and remaining acceptance are in [the parallel execution report](docs/validation/PURELINE_PARALLEL_PROGRESS_2026-12-02.md). The 30 November checkpoint below is retained as historical evidence, with its old current-state claims superseded here.

## Historical checkpoint — 30 November 2026

**The candidate is not ready for release. Native qualification and source improvements are complete within the scopes below; remote quality, public browsing, performance, physical-device and host-stability gates remain open.**

- **Native classification and compilation passed.** The one frozen native80 run produced 37/40 correct allows and 37/40 valid positive blocks, with all 80 observations, zero runtime errors/incomplete denials and no skips. Six wrong decisions remain visible. Exact native product source `8c8daa8b5d61d2c02e61696ccb58a80303f0df94` then passed a complete Debug arm64 iOS Simulator app/PacketTunnel build: zero errors, 48 retained warnings and both model-resource verifiers passed. These are not signed-device or physical Network Extension results. See [native80](docs/validation/FROZEN_NATIVE80_RESULT_2026-11-30.md) and [the complete build](docs/validation/FINAL_NATIVE_APP_COMPILE_2026-11-30.md).
- **SVG composition passed its focused qualification.** The adapter passed 32/32 new controls, 15/15 independently frozen WebKit comparisons and 31/31 known SVG rasterizations. Historical comparison failures remain retained. The bounded downstream adapter leaves Vendor unchanged. See [the SVG result](docs/validation/SVG_COMPOSITION_RESULT_2026-11-30.md).
- **Remote classification failed.** The fixed 80-image corpus produced 36/40 correct allows and 35/40 valid positive blocks against the unchanged 36/40 minimum per class. All80 inputs completed without runtime or observer errors. The nine wrong decisions remain. An offline review found 77/80 native/remote decisions equal and no demonstrated rounding/dispatch bug explaining the differences. A changed candidate needs a new qualification plan; the consumed corpus cannot become unseen evidence. See [remote80](docs/validation/FIFTH80_REMOTE_RESULT_2026-11-30.md) and [source parity](docs/validation/REMOTE_NATIVE80_SOURCE_PARITY_REVIEW_2026-11-30.md).
- **Image delivery repairs passed; public browsing failed.** Actual WireGuard/WebKit delivered calibrated protected pixels for inline/misdeclared images, and all seven upstream stream cases passed with exact CSS/JavaScript preservation. The fixed public8 collection retained six operational image replacements and three failed page labels; its raw Google Search pass also lacked a visible search control. A two-visit Wikipedia diagnostic retained a timeout, worker failure and repeat-navigation failure. New failure-origin diagnostics passed 85 controls, 37 existing counter cases and 21 unchanged complete HTTP snapshots. They do not establish a retrospective cause or successful live repair. Search acceptance now requires a visible audited control. The lab uses its documented SSH/TCP carrier and does not qualify direct physical UDP/VPN behavior. See [public8](docs/validation/PUBLIC8_FULL_FILTER_COLLECTION_2026-11-30.md), [Wikipedia](docs/validation/WIKIPEDIA_FAILURE_REASON_DIAGNOSTIC_2026-11-30.md), [diagnostics](docs/validation/FAILURE_ORIGIN_DIAGNOSTICS_2026-11-30.md) and [search acceptance](docs/validation/SEARCH_FUNCTIONAL_PREDICATE_V1_2026-11-30.md).
- **Performance remains failed.** The gallery delivered 1,540 exact protected responses but missed all frozen cold-latency targets; Pangea remains failed. A six-input FP32 thread probe had bitwise-identical embeddings and about 1.50× lower median latency with more CPU work; it was not activated. FP16 is rejected and stopped: overflow and a later severely divergent embedding remain explicit. See [the performance conclusion](docs/validation/CPU_FP16_PERFORMANCE_CONCLUSION_2026-11-30.md).
- **Oracle suffered two global OOM incidents.** At 12:56:21 and 14:15:54 UTC, host-global OOM killed a Pureline production worker. Systemd recovered automatically; the later readback was active PID 452564/start_ticks 757523960/NRestarts 4. No operator restart or deployment occurred. Later active-cgroup memory is not incident-time memory evidence, and the allocation context does not identify the sole cause or owner. Nine exact inactive clean worktrees were retired with all branches/objects and a verified bundle preserved; shared disk headroom subsequently fell again. At 14:39:59 UTC root had 266,412,032 B free, below the 268,435,456 B reserve, so even the attempted Heartbeat update was held. At 15:03:51 UTC, production remained active at the same PID/NRestarts and host OOM count 11; root/development free space was 280,043,520 / 495,083,520 B. A small Heartbeat update then succeeded. This did not establish sustained headroom or memory isolation; Oracle workload admission remains blocked. See [first OOM](docs/validation/ORACLE_GLOBAL_OOM_2026-11-30.md), [second OOM](docs/validation/ORACLE_SECOND_GLOBAL_OOM_2026-11-30.md), [owned storage recovery](docs/validation/ORACLE_OWNED_WORKTREE_RETIREMENT_2026-11-30.md) and [containment proposal](docs/validation/SHARED_HOST_CONTAINMENT_PROPOSAL_2026-11-30.md).
- **Validation admission and cleanup:** The source now holds a stable advisory lock through terminal child cleanup, records launch intent before dispatch, checks exact slice membership/unit identity and resource budgets, and preserves unknown cleanup as blocked. The reviewed v3 source passed all 36 local synthetic groups in 0.919489 s, with 11 bounded dummy children and in-run terminal absence verified. Root independently checked exact receipts and source hashes. Root UID/GID metadata and systemd were simulated; flock, descriptors and child processes were real. Per-process address-space limits are not an aggregate cgroup/RSS cap. No Oracle slice or lease was installed; historical live plans retain their stale N3 binding and remain unexecuted. Both prior source reviews, the rejected first local runner and a corrected extra root PID-only verification assertion are retained. See [the admission implementation and local result](docs/validation/VALIDATION_ADMISSION_GUARD_2026-11-30.md).
- **Modal executable preparation is complete; no GPU run occurred.** The plan binds 100 deterministic reused JPEGs plus the existing Pangea animation, original FP32 models, fixed operation ceilings and one model worker. The fifth80 corpus is excluded. Controls passed 14 process/protocol groups, 7 atomic-claim groups, 9 initial static gates and 4 focused review groups. A durable one-time claim precedes model creation; automatic ORT recovery is disabled; late errors cannot turn completed rows into a passing report. Saved Usage/Spend caps, applicable remaining credits, the existing physical-browsing prerequisite and current host admission remain unverified. The11:38UTC workspace observation of $0.09002797 metered / $0 billed and no apps/containers does not establish current credit or saved caps. See [the plan](docs/validation/MODAL_FP32_DIAGNOSTIC_PLAN_2026-11-30.md), [executable preparation](docs/validation/MODAL_FP32_EXECUTABLE_PREPARATION_2026-11-30.md) and [review corrections](docs/validation/MODAL_FP32_ACCEPTANCE_CORRECTION_2026-11-30.md).
- **Fresh-checkout native asset preparation is repaired.** The common preparation script obtains the exact qualified 3.84 MB YOLOX package from same-repository asset 812873337, checks archive plus all three file hashes, and uses the existing atomic stager. Eleven dummy controls and an independent unauthenticated exact public download passed. No model conversion, native/model byte change or workflow edit occurred; no fresh CI/device build is claimed. See [qualified asset preparation](docs/validation/QUALIFIED_NATIVE_ASSET_PREPARATION_2026-11-30.md).
- **Release and integration status remain explicit.** Existing Build 602 is the verified VALID/READY_FOR_BETA_TESTING upload with David Internal association; unsigned CI on 45a7155 passed previously. Queued 701 was canceled before execution. Build 702 is reserved, not archived/signed/uploaded. Main 3080871 was merged with four conflicts reviewed, preserving Pureline identifiers, signing team and dependency pins. Draft PR #3 remains the integration review target; PR #1 is the product-to-main path, and PR #2 remains the separate experiment. No final merge or deployment occurred.

### Remaining release gates

| Gate | Current evidence / remaining requirement |
| --- | --- |
| Remote classification |35/40 blocks fails36/40; any candidate change requires a new qualification plan |
| Native classification |37/40 in both classes passed; six errors and historical known315 failures remain retained |
| Public browsing | Six operational image replacements, navigation/search failures; no successful final-source recheck |
| Performance and soak | Cold gallery and Pangea targets failed; final-source soak unperformed |
| Shared host | Two global OOM incidents and recurring disk pressure; admission source is not installed host isolation |
| Physical device | Latest test observation remains partial/slow browsing on 602. Mac had no available physical device; the Windows read at 15:02:43 UTC found iPad Bluetooth components but no Apple USB endpoint or verified developer route. No new physical acceptance |
| Paid compute | Authenticated saved caps, applicable credits, physical prerequisite and host admission required |
| Release | Fresh final-source device build, signing/upload and physical validation remain open |

The integration owner alone publishes accepted source/evidence and reconciles Asana. See [the selected physical-route inventory](tools/wireguard-lab/evidence/20261130-physical-device-availability/selected-availability.json) and [the later coordination readback](tools/wireguard-lab/evidence/20261130-second-global-oom/coordination-selected-1503.json). Asana was read back with 52 tasks: 24 completed and 28 open; no composite physical/release task was closed on a source-only result. [The integration branch](https://github.com/davidpovarsky/htrail/tree/codex/pureline-integration-20261128) and [draft PR #3](https://github.com/davidpovarsky/htrail/pull/3) retain Vendor pins and historical failed receipts. GitHub API publication during the disk hold advances the remote branch while the Oracle local checkout remains at 304ffcd; fetch and reconcile before any later local publication. No new GitHub CI pass is claimed for the skipped checkpoint.


## Historical record

The following 27 November report is retained as history. Its old tester-group, workflow-access and Heartbeat limitations are superseded by the current checkpoint above.

## Completion pass — 27 November 2026

Asana reconciliation was read back on 27 November 2026 at 17:00:53 UTC: **47 tasks, 24 completed and 23 open**, compared with 19 completed and 28 open at intake. Five tasks closed in this pass: connection pooling, realistic streaming/framing, focused QA, upstream compatibility and this documentation synchronization. All updated task notes preserved their previous history. Local CoreML, production HTTPS and physical-device acceptance remain separate.

- Archived/published app source: d89d53106d5db87aaa4c9356c9114dbe76daa839, on product base 09dfa21d5b27557e77d181d7aa31888d749aa91c. Later evidence and lab diagnostics do not change the compiled app inputs.
- Native: 29 distinct core cases and 27 distinct Direct local-runtime cases pass. Bodyless pooling, next-request progress, bounded inspection/decode, strict defaults, OFF bypass and terminal-flow cleanup are repaired. The iOS 27 Vision adapter uses advertised CPU devices and passed the unchanged original repeated-inference smoke. The embedded standalone classifier UI/server still uses the unchanged vendor service and has separate runtime acceptance.
- Remote runtime: v6 passed 26 actual-network controls, 12 process controls and 11 HTTP controls. Earlier 100-image actual-model workload and 12 enabled-cache checks retain their v5 identities. Browser v6 has successful evidence for five distinct assets across runs; its initial SVG worker failure remains unexplained. Exact-input follow-ups passed.
- Production: v6 activated through registered SentinelX service management at 16:46:43 UTC, PID 1405719. All 9 verified-HTTPS requests passed: both workers' allow/block misses and hits plus exact SVG. The existing 2 GiB/128-task limits and all 7 profile/CA files are unchanged; peak cgroup memory was about 893 MiB, with no OOM/limit event. This is not physical iPad VPN acceptance.
- Apple: full Pureline 1.0 (602), including PacketTunnel and both model resources, was signed, exported, verified, uploaded and processed VALID; internal state READY_FOR_BETA_TESTING. Source 129 Swift inputs and 4 dSYM UUIDs matched. Tester-group readback returned HTTP403, so installation access is not claimed.
- Model resources: all 10 original numerical fixtures passed CPU_ONLY with original tolerances and semantics; the failing ALL negative control is retained. Vendor and dependency pins are unchanged.
- Integration owner alone accepts evidence, updates this board, publishes and reconciles Asana. Draft PR #3 remains a reviewable integration branch.

### Gates still requiring evidence

Physical iPad access is absent; simulator and Mac tests do not close historical iPad browsing, extension memory, VPN, effective OFF, termination and cross-app gates. Workflow-only commit 676d317039815f7b97131a35d96c3ab2c30701d7 is preserved separately; its publication requires OAuth workflow scope. This does not negate the completed authorized Scaleway archive/upload. Modal saved usage/spend caps remain unverified; the supported budget getter returned a permission denial for an unavailable workspace feature. No GPU deployment or T4 benchmark was started. Development Heartbeat has no registered Pureline project; milestones are recorded in Asana without relabeling the run.

Detailed evidence is indexed in [the completion report](docs/validation/PURELINE_COMPLETION_2026-11-27.md), [the production rollout](docs/validation/PRODUCTION_ROLLOUT_2026-11-27.md) and [Asana](https://app.asana.com/1/1219597879016953/project/1220424906877685/task/1220941302170999).

## Discoveries

- iOS Simulator does not run a Network Extension packet-tunnel VPN. Simulator UI and WebKit tests must remain separate from physical-device VPN acceptance. The 2026-11-27 laboratory uses genuine WireGuard encryption in a Mac userspace route, with an explicitly documented SSH/TCP carrier.
- The pinned WireGuard upstream manifest declares tools 5.3 while using platform constants introduced in 5.5. SDK 27 also needs an explicit sys/types.h import at the C module boundary. Packages/PurelineWireGuard provides these narrow overlays without modifying the submodule.
- In mitmproxy, assigning response.content while Content-Encoding is present may recompress new bytes. Remove invalid representation headers before assigning a rewritten image; otherwise browsers can receive a compressed body with plain-image headers and a wrong length.
- A classifier decision and a valid Pillow output do not establish browser delivery. Actual WebKit, URLSession, and Chromium decoding exposed the HTTP defect that the offline image audit missed.
- Fixed-pixel blur is relatively weak on high-resolution images. Presentation strength and classifier accuracy must be measured separately.

## Implemented on the WireGuard integration branch

- [x] Secure WireGuard profile parsing, shared-keychain references, remote-mode lifecycle, sanitized traffic statistics, and truthful simulator status.
- [x] Official Go C bridge builds for iOS device and simulator arm64, with pinned inputs and verified platform/link outputs.
- [x] Full Pureline Remote variant of the existing app, preserving the default local-model build while explicitly excluding local inference in Remote.
- [x] Actual device Release archive and Simulator Debug builds; full app installed and launched in its own iPad simulator.
- [x] Thirteen profile/state/statistics unit tests and post-HTTP-fix focused-host UI verification, with six WebKit pages (51 decoded image instances) and four native-client images.
- [x] Final full-app UI suite: four tests passed, eight WebKit pages with 60/60 decoded image instances and a 4/4 native URLSession client, against the frozen /srv filtering runtime.
- [x] Narrow v4 legacy Creative Commons SVG metadata compatibility fix: four targeted cases passed and the actual Wikisource SVG rendered in Chromium through WireGuard, without a new curated exception.
- [x] Independent frozen portrait/biographic-photo holdout: TP121 / FN1 / TN115 / FP3 across 240 images. Additional resized/format controls are reported separately and do not inflate that denominator.

Implementation starts at b66864a8f022e913b9fb099b77b7e6f34676275c; the branch history and validation documents record subsequent fixes.

## Remaining acceptance work

- [x] Production v6 promotion and same-process HTTPS/cache acceptance completed through registered service management; rollback remains available.
- [ ] Existing physical iPad P0: successful handshake with Safari failing to load remains unresolved by this lab. Read-only Mac preflight found no physical device; do not close this gate on simulator evidence.
- [ ] Physical iPhone/iPad: shared-keychain access, system VPN permission, actual Network Extension start/stop, direct UDP, sleep/wake, reconnect, DNS, and IPv6 coverage.
- [ ] Measure third-party apps, certificate pinning, caches, animation/video, and representative group scenes separately from the portrait benchmark.
- [ ] Keep the known archival-group false negative and three holdout false positives visible. Do not tune repeatedly on that holdout and continue calling it unseen.
- [x] Full 602 signed archive, IPA validation, upload and Apple processing completed through the existing authorized Apple workflow.
- [ ] Verify tester installation access and physical-device acceptance; uploaded/processed status alone does not establish either.

No universal or perfect-filtering claim is supported by the current evidence.

