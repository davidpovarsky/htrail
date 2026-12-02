# Pureline parallel execution report — 2 December 2026

## Current outcome

The verified native setup and SVG fixes have been integrated and published. Full product acceptance remains open: the independent quality cohort is being acquired, animation latency still fails, physical iPad acceptance is unavailable, and the signed device candidate has passed verification and Apple validation, with internal upload in progress.

This report belongs to conversation `conv-cab85dc4595447eb8efc17881a36b56b`. One coordinator and three built-in agents own separate quality, network and native worktrees. Development Heartbeat reports each run independently. Results below are source-specific; a later documentation commit does not imply a rerun.

## Published source and integration

- Canonical branch: `codex/pureline-integration-20261128`.
- Published checkpoint: [62efe47463c259e63f3df1f121f0e226ae2d6adb](https://github.com/davidpovarsky/htrail/commit/62efe47463c259e63f3df1f121f0e226ae2d6adb).
- Exact Git tree: `b286bba6c44a505cc5a5478f5608647a740342fa`.
- Original local integration: `0f31f9cfff7dd0dfb4e83edf8d72b59f7a4f131f`.
- GitHub blob identities and the full tree were checked. A fresh fetch on Google verified the published commit and an empty content diff against the local integration. The local merge history remains retained.
- Publication advanced the expected old head `9fd1a981b18921276a40e4ba6cfbbcdce5976563` without force. No credentials were copied or new Git authentication configured.
- [Draft PR #3](https://github.com/davidpovarsky/htrail/pull/3) remains the integration review target. The review branch is being advanced to the documented checkpoint for applicable unsigned CI. No new CI pass is claimed.
- Network experiment/evidence commit `8c7e8e81f0db9d92a7a574c3fa7f6245111df43f` was subsequently merged locally. It adds retained diagnostics and fixtures, without changing the app or promoting the rejected runtime setting.

## Quality results

Seventeen missing source files were recovered by their exact hashes, enabling the complete known-corpus run. The original 6,010,880-byte recovery archive was encrypted, uploaded, read back and verified; no local source was deleted.

The frozen balanced-bank known386 run completed on Google at 14:54:10 UTC. Every input completed with zero invalid observations, runtime errors or observer errors. The terminal receipt records no owned surviving process.

| Named suite | Correct ALLOW | Valid positive BLOCK | Result under its fixed thresholds |
| --- | ---: | ---: | --- |
| Original 240 | 115/118 | 122/122 | PASS; 237/240, minimum 236/240 |
| Fourth34 | 18/18 | 15/16 | PASS |
| Third36 | 15/16 | 18/20 | PASS |
| Postfix38 | 19/20 | 17/18 | PASS |
| Challenge38 | 19/20 | 17/18 | PASS |

These are reused, partially overlapping suites. Their counts must not be pooled into an independent accuracy estimate. The original stricter zero-new-regression condition still fails: postfix29 remains a new false negative relative to the retained ARM64 reference. The corrected fourth01 and men03 observations do not establish that the prompt bank alone caused the difference.

The run used three ORT sessions, 1,783 forwards including three warmups, and 384 YuNet calls. Peak cgroup memory was 520,359,936 bytes; memory event counters were zero. The complete report SHA-256 is `f253bf8fa843ecf35a1ad1b192dcf8299f455a0b6ea5eccd913115174fde5c95`.

See [the known-corpus report](BALANCED_KNOWN_RESULT_2026-12-02.md) and its frozen protocol. The consumed fifth80 balanced-bank result remains regression evidence, not a new holdout.

### Independent cohort in progress

The prospective cohort retains eleven strata and a 40 ALLOW / 40 BLOCK target. Prior source provenance and image/source-family checks exclude previously consumed subjects, works and alternative scans before predictions. Ambiguous labels are excluded from the primary denominator before model execution.

Acquisition v3 was frozen at `a5b44b73016e72483c1bf7fc6b3becde0e9e2bd6`, protocol SHA-256 `15c1f56068c96cf068b5f6acb6ca4811abd11c9dacd441af35955af9e3368425`. The bounded pool contains 140 fixed seeds. All 140 metadata requests completed at 15:17:06 UTC, with 5,195,806 cumulative payload bytes and zero new HTTP failures. No model predictions had been made.

Earlier metadata 429s, unrelated hits and the unexecuted v2 feasibility failure remain retained. The publisher rejects the proposed 128-pixel thumbnails with HTTP 400; a same-source, publisher-supported small-size amendment is being recorded before fetching those small inputs. Successful 960-pixel downloads are retained. The final exact 80-input manifest, labels, deduplication record and candidate binding must be frozen before inference. Root independently reviewed28 full-body candidates; original observations and subsequent written-source/higher-resolution resolutions are retained in the parallel-execution evidence directory. No prediction was used for those decisions.

## Native iOS fix and qualification

The setup sheet previously could appear empty because its readiness payload and destination changed independently. The destination now carries the readiness value atomically. The final test assertion also uses the actual existing Hebrew setup title.

The exact tested source was `44843bf9c56437d553c3dbaa07cebc8438824f97`:

- iPad setup regression: 1/1 PASS.
- Missing Hebrew iPhone suite: 4/4 PASS.
- Final completion: 14:59:05 UTC, zero failures, skips or runtime warnings.
- Source attestations matched 168 selected inputs before and after; generated Info.plist was handled separately.
- The initial empty-sheet failure and the subsequent incorrect-title assertion failure remain retained. No timeout or safety assertion was weakened.
- Screenshots were reviewed for setup, RTL navigation and maximum accessibility text. This is not a landscape or VoiceOver qualification.

All r1/r2/r3 raw evidence was encrypted and verified off-host at 15:06:31 UTC. Archive SHA-256 `ab0e743f4f59671bc641974d858d7ee9a9d7509c23bda86e18e775530fe01188`, size 33,394,390 bytes. A fresh extraction compared 380 entries, including file contents, modes, owners, symlinks and xattrs.

See [the native report](NATIVE_HEBREW_UI_AND_RELEASE_READINESS_2026-12-02.md). Simulator UI does not prove physical Network Extension operation.

## SVG fix and actual WireGuard observations

The Wikimedia footer failed because the bounded renderer rejected every mask. The repair accepts an explicitly limited opaque-white vector-mask subset, for which alpha and luminance agree. Ambiguous, nonwhite, external, inherited-transparency or unsupported constructions remain rejected.

On an allowed masked SVG, delivery returns the exact inspected PNG. It does not substitute the original uninspected SVG. Existing protection takes precedence and the BLUR delivery contract passed.

- Eight independent fixtures were frozen before the implementation.
- Native WebKit produced sixteen reference renders before candidate comparison.
- All 37 controls passed: eight pixel comparisons, twenty-six negative controls and three delivery contracts.
- Two real WireGuard/WebKit Wikipedia visits then delivered the repaired SVG correctly. Output PNG SHA-256 `7924f974bfc8f98ccd941f1a60e36e1ff59f6c2ef7e6d16192c7b357e7911257` equals the classified fixture output.
- Operational replacements fell from four to two; both remaining replacements are the separate Pangea timeout. They are not successful positive classification blocks.

The network lab uses real WireGuard with the documented loopback SSH carrier. It does not establish physical iPad/Safari, direct public UDP or HTTP/3 behavior. Source-bound measurements, PNGs, failures and terminal cleanup are in [the network evidence](../../tools/wireguard-lab/evidence/network-20261202-convcab85/README.md).

## Animation performance remains failed

One preregistered candidate kept original FP32 model bytes, all thirty-eight distinct composited frames, the original eighteen-second deadline and unchanged filtering policy. It used one synchronous worker, intra-op two / inter-op one, a two-CPU quota and a 1 GiB memory cap.

It reached only 25/38 frames before the cooperative deadline raised at 18.44468 seconds. All twenty-five reached frames were ALLOW, but this is an incomplete animation and a failed acceptance result. Three ORT sessions, three warmups and seventy-five inspection forwards were observed. Peak memory was 524,468,224 bytes with no OOM. The unit and owned processes terminated.

MobileCLIP consumed 11.20666 seconds of the observed inspection wall time; NudeNet 2.02227 seconds and person detection 2.05689 seconds. The Google host exposes four logical CPUs backed by two physical cores. The fixed model exports use batch one; the retained animation has thirty-eight distinct CLIP tensors. There is no duplicate CLIP call per frame to remove.

The setting was not promoted. The prior optional-telemetry setup failure occurred before model import and is separately retained. Further work is checking whether an existing pinned exporter/checkpoint supports one independently qualified batch adapter. No blind graph edits, dropped frames, lower filtering thresholds or deadline increase is an accepted fix.

## Release and infrastructure observations

Complete Release preparation is bound to published source 62efe474. Before the archive, 198 main-repository source inputs matched (plus generated Info.plist), the classifier vendor pin matched 180/180 files, the WireGuard pin matched 228/228 files, and qualified model staging reused exact assets with zero inference, download or conversion calls.

One managed signed Release archive for build702 and local IPA export passed at15:33:29 UTC. Compilation ran once in141.406 seconds; export took10.712 seconds. The179,405,588-byte IPA has SHA-25675bab653a733a01b8669646adfd73b0c0395bf8bbd75f73dc542c26e00ae5a1c. Both bundles passed strict signing, entitlement, asset, arm64 and dSYM checks. Encrypted IPA/archive/evidence retention and restoration verification completed at15:43:30 UTC. Apple validation then passed at15:57:01 UTC. One authorized internal upload is in progress; final ASC processing, tester availability and physical acceptance are not yet claimed. See [the signed-candidate report](NATIVE_SIGNED_RELEASE702_CANDIDATE_2026-12-02.md).

Internal candidate delivery is permitted by the existing trusted-Mac distribution path and enables physical testing. The historical Asana requirement for a separate signed GitHub workflow remains open; managed-Mac success is not relabeled as that workflow. No App Store review/public release is authorized by this checkpoint.

Existing distribution identity and profiles are valid; both profiles expire on 7 September 2027. App Store Connect readback on 2 December returned build 602 VALID and IN_BETA_TESTING, and the internal group includes 602. No 702 was present in that observation.

Oracle production was observed active during 14:35–14:37 UTC, PID 2463669, NRestarts 0 since its current 07:00:01 UTC incarnation, on the retained v6 release. This is a point-in-time observation, not evidence of no historical OOM or an all-day health guarantee. No production change was made.

The temporary Sentinel connection outage was recovered using an existing verified read-only fallback route. Oracle's explicitly disabled Sentinel link was not re-enabled, and its command policy was not changed.

Modal CLI readback at 14:55:42 UTC showed December metered and billed cost zero, zero apps and zero containers. Saved Usage/Spend caps and applicable remaining credits remain unverified. The browser shows a normal sign-in page. No GPU workload, budget mutation or account change was performed.

## Acceptance work still open

| Area | Remaining evidence or action |
| --- | --- |
| Independent quality | Freeze and run the new 80-input cohort once; report every error and both class thresholds |
| Public browsing and latency | Resolve animation cost and complete the applicable final-source page/performance checks |
| Local/Remote lifecycle and status | Physical start/stop, effective-state ACK, Wi-Fi/cellular, lock/resume and stale-state behavior |
| Direct OFF and compatibility | Physical no-model baseline, per-profile restart, real pages and pinning/Realtime behavior |
| Memory and termination | Original iPad .ips/Jetsam evidence, actual extension high-water and both-model stability |
| IPv6 / QUIC / TLS | Real supported route/protocol coverage and correlated privacy-safe diagnostics |
| Sustained use | Original physical 30–60 minute soak and representative application use |
| GPU continuation | Verified caps/credits and the existing physical-browsing prerequisite |
| Distribution | Verified current signed archive/export, final release gates, upload/processing and device validation |

Asana's latest census contains 53 tasks: 24 complete and 29 open. The added QL-13 item registers a broader QA campaign and explicitly says NOT_RUN; it is not a new execution result. These counts are administrative and do not express a percentage of product completion.

The project status was updated successfully at 15:18:47 UTC, status ID `1221097695896296`, with the successful scopes and open conditions. A later read-only Asana request returned a temporary API network error. API availability subsequently recovered and MASTER comment1221098897526095 was created successfully at15:45:20 UTC with the signed-candidate outcome. No uncertain write is treated as completed.

[Asana project](https://app.asana.com/0/1220424906877685/list) · [Master task](https://app.asana.com/0/0/1220470755711164)
