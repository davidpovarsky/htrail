# Project Board

This is the living project record for useful discoveries, decisions and remaining work. Keep it concise and evidence based; detailed execution history belongs in the linked validation reports.

## Device registry follow-up — 27 December 2026

- [ ] Move SQLite reads for new connections, the watcher and health to one worker. The 10 ms
  busy timeout leaves filesystem latency and full scans on the proxy loop. Coalesce refreshes,
  publish a complete snapshot together, and hold or refuse clients awaiting a confirmed identity.
  Keep disconnects on the loop. Test registry replacement, lock contention and address reuse.

## Video follow-up — 27 December 2026

- [ ] Before trying an earlier wake for X, compare visible request headers in the proxy with actual
  page and app-video submissions from both processes. Count quiet starts with no check too.
  An opaque API connection exposes no individual requests, and a cached image never reaches the relay.

- [ ] When nine groups of a looping video fail together, the eight retained pictures can
  recover while the ninth stays covered. Resample dropped groups when visible again,
  keeping the eight-picture memory bound and covering each group until judged.

- [ ] Verify representation identity when a cross-origin viewer is unreadable. The same address and duration
  yielded a green anonymous scout and a red visible picture in Chromium. Preserve working cross-origin playback.
- [ ] Cover direct media navigation, cached unguarded pages, inline frames, declarative shadow roots and animated
  blob images. Check plain WebM separately from WebM inside YouTube UMP.
- [ ] Measure native buffering, fullscreen, PiP, certificate handling and YouTube app traffic on the owner's iPad.
  Compare MP4 startup and rebuffering together when the engine is slow.

## Screen check prototype — 24 December 2026

Branch `feature/pureline-screen-check-20261224` checks the screen itself (ScreenCaptureKit, iOS 27) so apps that reject the certificate are also covered. It classifies on the device with the active filter policy and measures decision time and battery use.

- [x] Compile with the iOS 27.2 SDK (24 December 2026). `minimumFrameInterval` and `pixelFormat` are unavailable on iOS, so the app drops extra frames itself and accepts BGRA and 4:2:0 YCbCr frames.
- [ ] Measure on the physical iPad. Watch "Checks that did not finish": NudeNet loads with `.all` compute units, and iOS may refuse GPU work from a background app. A developer also reported background Neural Engine requests failing in iOS 27 Seed 1 ([Apple forum](https://developer.apple.com/forums/thread/832048)); neither is confirmed here. Check a known test picture, not only that checks finish.
- [ ] Screen check: a still screen may send no further frames, so never drop the newest one. Follow-up work is on `feature/pureline-screen-check-v2-20261224`. Measure whether the closer look at four parts costs too much time or battery on the iPad.
- [ ] `PurelineFilterConfigurationStore.loadActive()` never recovers when `last-good.json` itself fails today's rules, for example a policy saved by an older build. The screen check now falls back on its own, but on-device VPN filtering still refuses to connect until "Restore Default" is used.
- [ ] Apple's Family Controls distribution entitlement was requested on 24 December 2026. Once granted, build with `PURELINE_SCREEN_TIME` to shield apps instead of only notifying. Every build with that entitlement needs updated provisioning profiles.

## Filter examination by level — 27 December 2026

- [ ] The relay's in-memory answers and in-flight requests do not name the engine (the disk store does). After an engine change a running proxy can serve an old decision for up to an hour. Start a fresh proxy pool at every engine switch, or put the engine into the key. Reproduced offline by the review, not on the live server.
- [ ] Low and medium have no server policy. The `medium` and `light` presets only change how sure the engine must be, and look at no clothing. The owner has to define both levels first.
- [ ] Fix order from the examination: small and compressed pictures, nudity in art, groups of men hidden by mistake, then a clothing rule. NudeNet stays: without it strict caught 117 instead of 123 of 138 labelled nudity pictures.

## Browsing check of release v14 — 25 December 2026

36 real pages, directly and through the release (`server/pureline-smart-compat/serve_beside.py`). Nothing got worse than in v13. Found in both releases:

Fixed and live since release `20261225-v15-pages`, 26 December 2026 (`test_svg.py` covers the drawing):

- [x] National Geographic was unreadable: its scripts fetch SVG icons as text, the check refused them for harmless style settings, and the page printed the PNG they got instead. Those settings are accepted now, and a script that asked for SVG always gets SVG back.
- [x] Icon collections inside `<defs>` were judged as a blank picture and let through. Every icon is now drawn in a grid and judged. White parts were invisible to the model too, and are now drawn on grey.
- [x] The hidabroot.org logo and similar files with blend modes are shown as the drawing that was judged.
- [x] Fonts and scripts without a real type got a PNG when all image places were taken (ynet.co.il). They have 24 places of their own for being read.

- [x] A page could turn into our placeholder picture: ynet.co.il redirects its front page without a content type, and such an answer needed an image place. Seen once by Chrome in the Windows check. Redirects are never treated as pictures now.
- [x] Pictures sent with an error status (404 and others) were shown without being judged. They are judged now.
- [x] Windows got no security updates: 11 update and Defender addresses use Microsoft's private certificates and Windows accepts no other, so they pass unopened. Not yet tried on a Windows PC. Downloads run over plain HTTP and already worked.

Still open:

- [ ] winget's `msstore` source (`storeedgefd.dsx.mp.microsoft.com`) fails through the filter. Its log shows that it pins Microsoft's public root, so inspecting probably always breaks it (not tested directly). Before letting it pass, check whether the Store app also gets pictures or other content to filter from there. The `winget` source works.
- [ ] A collection that also uses its own icons (`<use>`) is drawn as before, so an icon it does not use itself is not judged.
- [ ] Refused as before: SVG with `@media` rules or animation (stackoverflow.com icon, one jpegxl.info picture), and the icon collection of cloudflare.com, which uses blend modes.
- [ ] The empty revocation list of mitmproxy 12.2.3 runs out five days after the proxy starts. Windows programs that check it may then refuse our certificates (read in the code, not reproduced).
- [ ] A device with level `blocked` cannot reach even the join address, so it does not hear that its level was raised.

## Development checkpoint — 14 December 2026

The isolated VPN resume patch on `52275c3` requires local filtering evidence to follow the first preference observation after monitoring resumes. It rejects pre-pause and during-pause heartbeats, while preserving current evidence on ordinary unchanged refreshes and retaining existing profile-change invalidation. Two focused XCTest source scenarios cover those boundaries. `git diff --check` passed; native XCTest remains **NOT_RUN** for Codex, including the four prior profile-change tests. No device, filtering-performance or release acceptance is inferred. See [the source validation note](docs/validation/PURELINE_VPN_RESUME_2026-12-14.md).

## VPN session-observation checkpoint — 14 December 2026

A further P1-06 source fix reads the system's `NEVPNConnection.connectedDate` into the profile snapshot and compares it as part of connection identity. A missed reconnect of the same saved profile now invalidates cached evidence and old callbacks; an ordinary refresh with the same date preserves the epoch. The default remains nil for existing callers. Three focused native test sources cover cached/late remote evidence and local heartbeat reuse; all are **NOT_RUN** for Codex. P1-08 source labels distinguish an IPv6 request and server-reported support, while physical IPv6 and Local/Remote acceptance stay open. See [the source validation note](docs/validation/PURELINE_VPN_SESSION_2026-12-14.md).

## Current checkpoint — 11 December 2026

**Pureline 1.0 (1001) is VALID / IN_BETA_TESTING in David Internal. Original signed CI succeeded; independent artifact inspection passed 45/45. Exact-source 802 simulator UI passed 10/10, and the merged Python decoder candidate passed the original 38-frame / 18-second CPU gate in 16.1617 seconds. Native launch measurement and a target-bound running-home CPU trace also completed. The first10 gallery passed, but cold25 failed 14.400s against 12s; higher tiers stopped. Full product acceptance remains open.**

- Signed CI run [48698061406](https://github.com/davidpovarsky/htrail/actions/runs/48698061406), source `9f3ae5c9297fc9159585a762321634775cb7cf2d`, one upload. App/PacketTunnel identity, signatures, model assets and all four dSYMs were independently verified. The retained CI ZIP is not a full xcarchive.
- [PR #12](https://github.com/davidpovarsky/htrail/pull/12) repaired missing generated dependency lock input. [PR #14](https://github.com/davidpovarsky/htrail/pull/14) carries its exact three files into this canonical lineage while retaining the stronger verifier and cache-expiry changes. No additional build was claimed for that port. Draft PR #3 remains open.
- Simulator acceptance is actual UI on the exact 802 binary, with explicit preview-backend state fixtures and separately inspected regular HE/EN launches. It is not physical VPN acceptance or a test of the 1001 IPA.
- Classifier PR #1 is merged at `3c5edba7e915b76f47f1c91651d7c69be94485b2`. Decoder parity 152/152 and focused tests 41/41 passed. The single full x86 capacity run preserved all 38 FP32 bindings, delivered the original GIF in 16.1617s and passed the positive blur control. No application pin or production runtime was changed; gallery/cache/burst and soak gates remain separate.
- Native XCTest launch: 1/1 PASS, five combined responsive-launch values, mean 4.134041 s; no original numeric launch SLA or separately labeled cold/warm values. One later CPU attachment yielded 21 running samples on exact 802. These are shared-simulator observations, not physical NE, GPU or leak acceptance.
- Proxy-only gallery 10 passed 5.4713 s / 5.5 s. Gallery 25 returned all 100 image and 12 critical responses correctly but failed cold 14.40028 s / 12 s. Fully primed 25 completed 337.24 ms with zero new forwards. Actual cleanup passed; 50/100/200 remain NOT_RUN. Offline diagnosis found native compute dominance without a proven safe source patch; thresholds/models/resources were preserved.
- Signed 1001 evidence passed encrypted restore at 03:11Z. Later gallery/native evidence separately passed encrypted Mac and native Linux restore at 04:29:42Z. A native metadata supplement corrects the retained original trace tar's rounded timestamps without rewriting historical evidence.
- The current Asana census is 54 project tasks (27 open), or 60 including six QL children (32 open). Only original signed-release task 1220441940127638 closed in this recovery.
- Relay PR #13 is merged but not deployed. Current Modal billing caps/credit are unverified. Oracle ARM isolation works, but its first measured attempt failed exact embedding parity; no ARM throughput PASS is claimed.
- Physical iPad browsing, effective OFF ACK, NE memory/lifecycle, IPv6, full provider connections and long stress/soak gates remain open. Historical failures are retained.

Detailed source identities, receipts and scope: [recovery report](docs/validation/PURELINE_RECOVERY_2026-12-11.md).

## Historical checkpoint — 2 December 2026

**Pureline 1.0 (702) is VALID and available to David Internal in TestFlight. The unified VPN UI task is complete. The single fresh 80-image quality run passed both class minimums with 38/40 ALLOW and 38/40 BLOCK. Full product acceptance remains open.**

- Signed 702 is bound to source 62efe474 / tree b286bba6; Apple validation, one upload, processing and internal group readback completed. There is no physical installation/VPN claim.
- The previous published integration a56c74b68bc00aba72cad2eefd03e63391ca3609 remains the exact input of its two failed hosted-CI attempts. The latest integrated candidate is 0eed26eae597e7dec8901fe72d2ceaeabb7513f5, tree 6ec21ceee7d19f6c09c12913442349c9f0df3cfc, adding the separately reviewed PR #4 repair. The new coordinated source publication updates the canonical branch and PR #3 together; later documentation does not broaden the source-specific validation.
- PR #4's shared-capture clear repair is integrated with all 24 original path/blob identities preserved. Root reused the exact 20 native cases and two iOS compiler checks after verifying inputs/logs; a separate caller/lock-order review found no new source blocker. One matched app/PacketTunnel build then passed in 169.907 seconds with 209 frozen inputs and both native-resource verifiers. Its unsigned Simulator 1.0(8) artifacts are separate from delivered 702 and the older installed r3 binaries. The full log and complete 123-file bundle manifest are retained. Successful persistent clear prevents stale-cache replay; best-effort failure and legitimate later terminal events retain their disclosed semantics. Keep the stable lock file through cleanup/rollback; physical suspension/file protection remain open. See [matched integration](docs/validation/MATCHED_APP_PACKETTUNNEL_0EED26EA_2026-12-02.md).
- Current integrated runtime source e9d5cf55 includes the default-off qualified bank selector and opt-in no-spin adapter. Immutable bank identity, startup-only selection, persistent cache separation and parent/worker recovery checks passed 11 zero-model control groups. Production and the delivered app were not switched to the new remote bank.
- The fresh 80-image run completed 80/80 with four retained errors and zero runtime/observer errors. The acquisition's inherited aggregate cap was exceeded; strict conformance remains FAILED/disclosed. The new 80 inputs were frozen before predictions. Known 386 class gates passed, while historical zero-new-regression still fails. A future-only acquisition guard passed five no-network controls.
- The standalone quality task's quantitative research and FP/FN analysis are complete under its approved scope. Its sole remaining existing condition is user acceptance of filtering quality and overblur. No perfect score, new sweep or unrelated product gate was added. The task remains open because the device is unavailable; [the exact criteria mapping](docs/validation/evidence/parallel-execution-20261202/quality-task-acceptance-mapping.json) preserves the historic limitations and Asana readback.
- Hebrew setup 1/1 iPad and 4/4 iPhone checks passed. Two additional UI criteria passed with the same cached binary and unchanged 168 source inputs. P1-05 was completed in Asana at 17:04 UTC.
- SVG mask support passed 37 controls and exact inspected-PNG delivery in two real WireGuard/WebKit Wikipedia visits. Their two remaining Pangea replacements were timeout failures.
- No-spin completed all 38 Pangea frames with exact original GIF delivery in 16.868 seconds through an actual managed-worker HTTP path at 2 CPUs / 1 worker / 1 GiB. Native cancellation and a known positive BLUR also passed. Prior 25/38 failure and slower batch4 experiment remain retained.
- The actual service budget is 1.5 CPUs / 2 workers / 2 GiB on ARM Neoverse-N1. Both matching-capacity Google attempts remain failures: attempt 01 exceeded its 20-second startup observer before any HTTP request; attempt 02 became ready in 11.790936 seconds but inspected only 28/38 Pangea frames. The client timed out after 18.017368745 seconds against the unchanged 18-second deadline, without receiving the GIF. The positive input passed in 2.646666 seconds. Attempt 02 recorded 96 ORT forwards (six warmups), 30 YuNet calls and 904,830,976 bytes peak memory; terminal verification at 18:03:59.081947 UTC found zero survivors. No stage 3/public-page run followed. Google x86 evidence cannot establish actual ARM production performance. See [the retained capacity failures](docs/validation/PURELINE_TWO_WORKER_CAPACITY_2026-12-02.md).
- The older unsigned run 46922112668 acquired a runner on its second attempt but failed strict model identity preparation before compilation; the exact failing file remains UNKNOWN. Conditional exact source composition is implemented and independently reviewed in 37a16abc: a fresh weight must match the original size/SHA before six exact qualified files can be composed into a separate output; the full source gate remains unchanged. Both attempts of a56c74b6 run 46940173997 failed hosted-runner acquisition with zero steps; attempt 2 ended at 19:19:14 UTC. No further retry of that source or relaxation of model acceptance occurred. The later paired Mac build reused qualified assets and does not qualify cold CI conversion. The verified full ZIP remains an unpublished fallback, unnecessary if the common-path weight guard passes. See [the terminal capacity failure](docs/validation/CI_UNSIGNED_A56C74B6_RETRY_CAPACITY_FAILURE_2026-12-02.md), [conditional repair](docs/validation/EXACT_MOBILECLIP_COMPOSITION_2026-12-02.md) and [runner constraints](docs/validation/CI_RUNNER_CAPACITY_FALLBACK_ASSESSMENT_2026-12-02.md).
- QL13 static source/coverage mapping and accepted-evidence reconciliation are complete: 39 surface families, 506 owned files, 114 selected Vendor files, 468 declared methods, 32 selectors and 144 exact evidence references. Its 52 predicates (24 PASS / 13 FAIL / 5 BLOCKED / 8 NOT_RUN / 2 NOT_APPLICABLE) are scoped evidence classifications, not new executions or a completion percentage. The designated simulator remains untouched under foreign ownership. MAP still needs its explicit encrypted archive/readback; ACCEPT additionally needs full campaign execution. No physical, signed-workflow or cold-CI prerequisite was added to static MAP. See [the mapping report](docs/validation/QL13_ACCEPTED_EVIDENCE_MAP_2026-12-02.md).
- Fresh Oracle liveness at 18:32:31 UTC found the service active at unchanged PID 2463669, NRestarts 0, current memory 706,064,384 bytes and no cgroup memory/OOM events. Production swap remained enabled, whereas the capacity lab used SwapMax 0; Google x86 quota matching is not full environmental or ARM performance equivalence. This point-in-time read is not a soak result.
- The user confirmed the physical iPad is unavailable. Physical VPN/OFF, crash/memory, pinning, IPv6/protocol and soak gates remain open. Modal caps/credits remain unverified; no GPU workload started.
- Earlier 702/UI encrypted archives were verified. Late exporter offload failed shared Drive minute quota on the initial and one recovery sequence. Source/results and exporter containers remain on Google and Mac; no cleanup followed an unverified archive. The quality envelope passed a complete local restore.
- The last retained Asana census after UI-task closure contained 53 tasks, 25 complete and 28 open. Four conversation-specific Heartbeat reporters track the scoped work; counts are not a product-completion percentage.

Details, exact source bindings, failed attempts and remaining acceptance are in [the parallel execution report](docs/validation/PURELINE_PARALLEL_PROGRESS_2026-12-02.md). The 30 November checkpoint below is retained as historical evidence, with its old current-state claims superseded here.

## Historical checkpoint — 30 November 2026

**The candidate is not ready for release. Native qualification and source improvements are complete within the scopes below; remote quality, public browsing, performance, physical-device and host-stability gates remain open.**

- **Native classification and compilation passed.** The one frozen native80 run produced 37/40 correct allows and 37/40 valid positive blocks, with all 80 observations, zero runtime errors/incomplete denials and no skips. Six wrong decisions remain visible. Exact native product source `8c8daa8b5d61d2c02e61696ccb58a80303f0df94` then passed a complete Debug arm64 iOS Simulator app/PacketTunnel build: zero errors, 48 retained warnings and both model-resource verifiers passed. These are not signed-device or physical Network Extension results. See [native80](docs/validation/FROZEN_NATIVE80_RESULT_2026-11-30.md) and [the complete build](docs/validation/FINAL_NATIVE_APP_COMPILE_2026-11-30.md).
- **SVG composition passed its focused qualification.** The adapter passed 32/32 new controls, 15/15 independently frozen WebKit comparisons and 31/31 known SVG rasterizations. Historical comparison failures remain retained. The bounded downstream adapter leaves Vendor unchanged. See [the SVG result](docs/validation/SVG_COMPOSITION_RESULT_2026-11-30.md).
- **Remote classification failed.** The fixed 80-image corpus produced 36/40 correct allows and 35/40 valid positive blocks against the unchanged 36/40 minimum per class. All 80 inputs completed without runtime or observer errors. The nine wrong decisions remain. An offline review found 77/80 native/remote decisions equal and no demonstrated rounding/dispatch bug explaining the differences. A changed candidate needs a new qualification plan; the consumed corpus cannot become unseen evidence. See [remote80](docs/validation/FIFTH80_REMOTE_RESULT_2026-11-30.md) and [source parity](docs/validation/REMOTE_NATIVE80_SOURCE_PARITY_REVIEW_2026-11-30.md).
- **Image delivery repairs passed; public browsing failed.** Actual WireGuard/WebKit delivered calibrated protected pixels for inline/misdeclared images, and all seven upstream stream cases passed with exact CSS/JavaScript preservation. The fixed public8 collection retained six operational image replacements and three failed page labels; its raw Google Search pass also lacked a visible search control. A two-visit Wikipedia diagnostic retained a timeout, worker failure and repeat-navigation failure. New failure-origin diagnostics passed 85 controls, 37 existing counter cases and 21 unchanged complete HTTP snapshots. They do not establish a retrospective cause or successful live repair. Search acceptance now requires a visible audited control. The lab uses its documented SSH/TCP carrier and does not qualify direct physical UDP/VPN behavior. See [public8](docs/validation/PUBLIC8_FULL_FILTER_COLLECTION_2026-11-30.md), [Wikipedia](docs/validation/WIKIPEDIA_FAILURE_REASON_DIAGNOSTIC_2026-11-30.md), [diagnostics](docs/validation/FAILURE_ORIGIN_DIAGNOSTICS_2026-11-30.md) and [search acceptance](docs/validation/SEARCH_FUNCTIONAL_PREDICATE_V1_2026-11-30.md).
- **Performance remains failed.** The gallery delivered 1,540 exact protected responses but missed all frozen cold-latency targets; Pangea remains failed. A six-input FP32 thread probe had bitwise-identical embeddings and about 1.50× lower median latency with more CPU work; it was not activated. FP16 is rejected and stopped: overflow and a later severely divergent embedding remain explicit. See [the performance conclusion](docs/validation/CPU_FP16_PERFORMANCE_CONCLUSION_2026-11-30.md).
- **Oracle suffered two global OOM incidents.** At 12:56:21 and 14:15:54 UTC, host-global OOM killed a Pureline production worker. Systemd recovered automatically; the later readback was active PID 452564/start_ticks 757523960/NRestarts 4. No operator restart or deployment occurred. Later active-cgroup memory is not incident-time memory evidence, and the allocation context does not identify the sole cause or owner. Nine exact inactive clean worktrees were retired with all branches/objects and a verified bundle preserved; shared disk headroom subsequently fell again. At 14:39:59 UTC root had 266,412,032 B free, below the 268,435,456 B reserve, so even the attempted Heartbeat update was held. At 15:03:51 UTC, production remained active at the same PID/NRestarts and host OOM count 11; root/development free space was 280,043,520 / 495,083,520 B. A small Heartbeat update then succeeded. This did not establish sustained headroom or memory isolation; Oracle workload admission remains blocked. See [first OOM](docs/validation/ORACLE_GLOBAL_OOM_2026-11-30.md), [second OOM](docs/validation/ORACLE_SECOND_GLOBAL_OOM_2026-11-30.md), [owned storage recovery](docs/validation/ORACLE_OWNED_WORKTREE_RETIREMENT_2026-11-30.md) and [containment proposal](docs/validation/SHARED_HOST_CONTAINMENT_PROPOSAL_2026-11-30.md).
- **Validation admission and cleanup:** The source now holds a stable advisory lock through terminal child cleanup, records launch intent before dispatch, checks exact slice membership/unit identity and resource budgets, and preserves unknown cleanup as blocked. The reviewed v3 source passed all 36 local synthetic groups in 0.919489 s, with 11 bounded dummy children and in-run terminal absence verified. Root independently checked exact receipts and source hashes. Root UID/GID metadata and systemd were simulated; flock, descriptors and child processes were real. Per-process address-space limits are not an aggregate cgroup/RSS cap. No Oracle slice or lease was installed; historical live plans retain their stale N3 binding and remain unexecuted. Both prior source reviews, the rejected first local runner and a corrected extra root PID-only verification assertion are retained. See [the admission implementation and local result](docs/validation/VALIDATION_ADMISSION_GUARD_2026-11-30.md).
- **Modal executable preparation is complete; no GPU run occurred.** The plan binds 100 deterministic reused JPEGs plus the existing Pangea animation, original FP32 models, fixed operation ceilings and one model worker. The fifth80 corpus is excluded. Controls passed 14 process/protocol groups, 7 atomic-claim groups, 9 initial static gates and 4 focused review groups. A durable one-time claim precedes model creation; automatic ORT recovery is disabled; late errors cannot turn completed rows into a passing report. Saved Usage/Spend caps, applicable remaining credits, the existing physical-browsing prerequisite and current host admission remain unverified. The 11:38 UTC workspace observation of $0.09002797 metered / $0 billed and no apps/containers does not establish current credit or saved caps. See [the plan](docs/validation/MODAL_FP32_DIAGNOSTIC_PLAN_2026-11-30.md), [executable preparation](docs/validation/MODAL_FP32_EXECUTABLE_PREPARATION_2026-11-30.md) and [review corrections](docs/validation/MODAL_FP32_ACCEPTANCE_CORRECTION_2026-11-30.md).
- **Fresh-checkout native asset preparation is repaired.** The common preparation script obtains the exact qualified 3.84 MB YOLOX package from same-repository asset 812873337, checks archive plus all three file hashes, and uses the existing atomic stager. Eleven dummy controls and an independent unauthenticated exact public download passed. No model conversion, native/model byte change or workflow edit occurred; no fresh CI/device build is claimed. See [qualified asset preparation](docs/validation/QUALIFIED_NATIVE_ASSET_PREPARATION_2026-11-30.md).
- **Release and integration status remain explicit.** Existing Build 602 is the verified VALID/READY_FOR_BETA_TESTING upload with David Internal association; unsigned CI on 45a7155 passed previously. Queued 701 was canceled before execution. Build 702 is reserved, not archived/signed/uploaded. Main 3080871 was merged with four conflicts reviewed, preserving Pureline identifiers, signing team and dependency pins. Draft PR #3 remains the integration review target; PR #1 is the product-to-main path, and PR #2 remains the separate experiment. No final merge or deployment occurred.

### Remaining release gates

| Gate | Current evidence / remaining requirement |
| --- | --- |
| Remote classification | 35/40 blocks fails 36/40; any candidate change requires a new qualification plan |
| Native classification | 37/40 in both classes passed; six errors and historical known 315 failures remain retained |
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
- Apple: full Pureline 1.0 (602), including PacketTunnel and both model resources, was signed, exported, verified, uploaded and processed VALID; internal state READY_FOR_BETA_TESTING. Source 129 Swift inputs and 4 dSYM UUIDs matched. Tester-group readback returned HTTP 403, so installation access is not claimed.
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
- [x] Independent frozen portrait/biographic-photo holdout: TP 121 / FN 1 / TN 115 / FP 3 across 240 images. Additional resized/format controls are reported separately and do not inflate that denominator.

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


## Pureline V4 — rewritten response metadata (2026-12-14)

- Preserved prior HTTP0b296 branch; isolated Erez fix removes stale origin digests from rewritten image headers/trailers and maintains Trailer announcements.
- Focused actual-addon synthetic regression: baseline 9 FAIL / 3 PASS, candidate 12 PASS; no network/model operations, original bounded supervisor retained.
- See docs/validation/pureline-http-digest-v4-20261214.md. Browser/device/performance acceptance and release remain separate; no production change.

## WireGuard qualification-test checkpoint — 14 December 2026

The lifecycle runtime test now corrupts the current platform dictionary binding instead of an obsolete scalar alias. On the exact approved Linux x86_64 runtime (mitmproxy 12.2.3, mitmproxy_rs / mitmproxy-linux 0.12.15), the original method failed its negative assertion and the corrected method passed: baseline **1 FAIL** → candidate **1 PASS**, no errors or skips. Production source and all pins are unchanged. The shared V4 environment was left intact; the test used a verified private overlay. See [the focused validation record](docs/validation/WIREGUARD_PIN_TEST_2026-12-14.md). Transport/device/release gates are not closed by this test.

## Pureline V5 native lifecycle checkpoint — 14 December 2026

The merged development candidate passed 33/33 native macOS tests, including all nine previously unexecuted V4 profile/resume/session regressions. Source hashes matched before and after transfer and integration. See [the validation record](docs/validation/PURELINE_V5_NATIVE_2026-12-14.md). Physical VPN, Combined50, model memory and release acceptance remain separate open gates.
