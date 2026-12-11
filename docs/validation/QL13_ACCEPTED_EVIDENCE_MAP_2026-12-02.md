# QL-13 accepted evidence and static surface map — 2026-12-02

## Outcome and scope

**The source and coverage mapping deliverable is complete for coordinator review. The QL-13 campaign remains open.** This map inventories the exact candidate, its declared screens, controls, runtime modules, test methods and selectors, then links retained evidence only to the predicates it actually proves. Unobserved runtime behavior remains explicitly `NOT_RUN`; it is not inferred from a source declaration or a successful build.

The latest mapped candidate is `0eed26eae597e7dec8901fe72d2ceaeabb7513f5`, tree `6ec21ceee7d19f6c09c12913442349c9f0df3cfc`. The reviewed shared-store correction is integrated and a separately owned matched app/PacketTunnel compile has passed. The existing installed UI builds and delivered build 702 remain historical binaries without that correction. The new pair was not installed.

This mapping initiated **zero tests, inference calls, network workloads, builds, CI jobs, installations or Asana writes**. The native owner independently supplied the read-only installed-bundle identity receipt and the separately authorized paired-build receipt. No physical-device availability requirement has been invented for the static mapping task.

The [machine-readable companion](evidence/parallel-execution-20261202/ql13-accepted-evidence-map.json.gz) contains all exact source entries, receipt hashes, task snapshots, per-declaration IDs and full selector references. Its decoded JSON SHA-256 is `1ad74595e791637b747a77b151f4abd84c7e6332e1cf531dc61832ed575b353f`. It embeds the two native identity receipts byte-for-byte so they can be restored and hash-verified without relying on transient paths.

The companion is stored as standard gzip with modification time zero. Its decoded content remains exactly **2,210,880 bytes**, SHA-256 `1ad74595e791637b747a77b151f4abd84c7e6332e1cf531dc61832ed575b353f`. The original uncompressed Git object is retained in commit `634d9db36bf1e88d3730364d1503794998704c64`. From the repository root, decode and verify it without changing evidence:

```python
import gzip
import hashlib
from pathlib import Path

packed = Path("docs/validation/evidence/parallel-execution-20261202/ql13-accepted-evidence-map.json.gz")
raw = gzip.decompress(packed.read_bytes())
assert len(raw) == 2_210_880
assert hashlib.sha256(raw).hexdigest() == "1ad74595e791637b747a77b151f4abd84c7e6332e1cf531dc61832ed575b353f"
Path("/tmp/ql13-accepted-evidence-map.json").write_bytes(raw)
```

| Inventory | Count and meaning |
| --- | --- |
| Surface families | 39; dynamic rows and conditional branches are explicitly represented as families |
| Owned source/config/helper files | 506 exact file identities; 501 baseline entries, two identities replaced and five new PR4 files |
| Pinned classifier Vendor source files | 114 Swift/Python/config files; separate from the complete 180-file native build-input manifest |
| Declared test methods | 438 owned + 30 Vendor = 468 declarations; not 468 executed checks |
| Accessibility selector definitions | 32 exact definitions, including the UIKit browser assignment |
| Evidence/coverage predicates | 52 unique IDs: 24 PASS, 13 FAIL, 5 BLOCKED, 8 NOT_RUN, 2 NOT_APPLICABLE |
| Existing repository evidence references | 144 exact paths with source, byte count and SHA-256, including four new native build references; exact native terminal receipt also embedded |

The 52 predicates deliberately include historical failures and open coverage. Their totals are not an accuracy denominator, a test-run count or a completion percentage.

## Task criteria, ownership and completion boundaries

The exact current notes of all seven QL-13 tasks are retained in `task_snapshots`. The mapping and acceptance children had no separate active owner/comment claim in the bounded read; `/root` confirmed integration ownership for campaign `1221095598305399`. Work stayed in this lane’s isolated documentation worktree.

| Task / explicit condition | Deliverable here | Remaining boundary |
| --- | --- | --- |
| MAP `1221095796695165`: read AGENTS and owner claims; pin branch/full SHA, manifests, locks and installed executable/bundle identity | Exact candidate/submodule pins; full indexed files; lock/source manifests; two identified historical installations and the distinct new paired product | Designated simulator `2709CA8C-D112-46DD-8AE4-F5B58867EA8D` currently has no Pureline app. It belongs to an active foreign iTorah workflow and was untouched. No invented installed-702/0eed identity. |
| MAP: enumerate every screen, control, sheet, menu, editor, engine, persistence area, setting, integration and test | 39 semantic families plus the file/declaration/interaction index and nine target variants | The source index is lexical/AST documentation, not a compiled call graph or live accessibility tree. Runtime-generated states are listed as families. |
| MAP: match static selectors to actual runtime surfaces; retain NOT_RUN for unobserved items | All 32 definitions mapped; exact method names and retained receipt IDs recorded where assertions exist | Only named assertions are credited. A button being visible or disabled does not prove its action, storage or OS effect. |
| MAP: deduplicated IDs and accepted evidence equivalence table | 52 predicate IDs, 468 stable test-declaration IDs, exact source equivalence and documented exclusions | Ready for root review of the mapping deliverable. This file does not mutate the task or certify campaign execution. |
| ACCEPT `1221095674571231`: preserve/classify failures, source/binary/log bindings, focused fixes and consolidated verdict | Eleven-item defect queue, immutable historical failures, exact receipt links and scoped PR4/final paired-build evidence | Complete runtime campaign execution, original external gates and metadata-preserving encrypted upload/readback are still unmet. |
| Parent: applicable checks terminal; final source/binary/toolchain/performance/artifact report | Existing receipts are indexed and missing runtime coverage is explicit | FLOW, PERF, PARALLEL and STRESS child criteria remain open. Prepared or partial work is not marked complete. |

## Exact source and binary versions

| Role | Exact source / identity | Permitted interpretation |
| --- | --- | --- |
| Mapped candidate | `0eed26eae597e7dec8901fe72d2ceaeabb7513f5`; tree `6ec21ceee7d19f6c09c12913442349c9f0df3cfc`; branch `codex/pureline-completion-20261202-convcab85` | Current integrated source and new paired compile |
| Published earlier candidate | `a56c74b68bc00aba72cad2eefd03e63391ca3609`; tree `a05182f45d30d4c89b986d6aa591e4381b5900bf` | Both later hosted CI attempts failed before runner steps; not a source compile result |
| Delivered TestFlight 702 | `62efe47463c259e63f3df1f121f0e226ae2d6adb`; tree `b286bba6c44a505cc5a5478f5608647a740342fa` | Signed archive/export and internal delivery only; excludes the later shared-store repair |
| Installed UI witnesses | `44843bf9c56437d553c3dbaa07cebc8438824f97`; version 1.0 (8) | Two owned simulator installations, source-bound to retained UI results; not 702 and not the new pair |
| Remote runtime | `e9d5cf55d26b743a44a2da9edfffd9900beade6d` | Exact unchanged downstream source for scoped capacity evidence; production not activated |
| Classifier submodule | `5291eedb9b46fa978e36ccec4f5504b017afe809` | Pinned Vendor code/models; no upstream edits |
| WireGuard submodule | `2fec12a6e1f6e3460b6ee483aa00ad29cddadab1` | Pinned implementation; simulator compile does not prove physical routing |
| PR4 originator | `dc090e37b6575298e64a5424a4532a0d0325e745` | Twenty scoped checks and two extension-safe typechecks reused with exact reviewed blobs |

### Installed witnesses and new matched product

The native owner read the two already installed app containers without booting, installing, launching or changing simulator state. Both historical bundles contain 123 files / 305,734,620 bytes and have the same deterministic manifest `302a4e5f355ceb2f34d4d0b67e1e1b0fed28b89b45867a3892ff0fbf95c2198e`. The iPad is `44906CD2-5060-4DBA-B692-4A2D1099645F`; the iPhone is `1121CCCF-A6B0-47F4-88B1-E2C96F4D2CE9`. Receipt SHA `7759f0fc097d864bd090278288860bbb4d0112fda0ca8611264a36142b0c7577` is embedded in the companion.

| Component | Historical installed UI source 44843bf | New paired source 0eed |
| --- | --- | --- |
| App loader SHA-256 | `5035df89390d20a38ccb70a915c01dbcc0ed6ceccbfad1441c915fe8a95bee5a` | Same loader stub; it is not the full code identity |
| App Debug dylib SHA-256 | `69c6685f5cba8cb96eff6e0f99bc3e56279739daa89d0ceb1b89ebc0f6793916` | `fd2caa105d78a97dd84b67047cbb358857672cec9f2c3ed63d0b7eaea109421d` |
| New PacketTunnel Debug dylib | No equivalence claimed | `e5819cae2e27335a45126d1e1aa9e32d7f577f686ca02a557579c6393704f266` |
| Complete bundle manifest | `302a4e5f355ceb2f34d4d0b67e1e1b0fed28b89b45867a3892ff0fbf95c2198e` | `c2e1456e61ca5d5bf525f65c372e602970a0d4ee2d4e5a74bf5754e05f509e63` |
| Installation status | Already installed; unchanged after the new build | Retained build product only; 123 files / 258,641,644 bytes; not installed |

The new matched Debug build used Xcode 27.0 (27A266a), Apple Swift 6.4, iPhoneSimulator 27.0 and arm64. One compile completed in 169.907 seconds. Both native-resource gates passed against manifest `5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db`, with zero inference calls. The 209 main input records, 180 classifier files and 228 WireGuard blobs were checked; the sole main-input post-generation difference is the documented generated `iosapp/Info.plist`. The exact terminal receipt SHA is `45e2ccf4afe6aa42ffb878b4a708542a0826ceeb81b6fbbd256a5ab3e28ab53a`; full log SHA is `ffca16d697abb5df4e511aee89db5e598f59e563f2613b182c5065d8b1d62baa` for 4,659,367 bytes. This is a compile result, not cold-CI composition, physical extension acceptance or a new signed release.

Build 702’s IPA remains 179,405,588 bytes, SHA `75bab653a733a01b8669646adfd73b0c0395bf8bbd75f73dc542c26e00ae5a1c`. Its app and tunnel binary hashes, signed-resource checks, source manifests and delivery readback are retained in `binary_pins` and the release/TestFlight receipts below.

## Evidence equivalence and deduplication

- Same input/model/policy/bank/configuration and representation meaning are required; exact source equivalence is not new execution.
- 501 baseline owned files plus 5 new PR4 source/test helpers are indexed; two changed files replace old identities.
- Keep the 20 originator tests and 2 typechecks as original source-bound results; do not repeat or describe them as a full app/NE validation.
- Do not pool known386, fifth80, native80, new remote80 or parity46 into new accuracy.
- No causal comparison between one worker/2 CPU and two workers/1.5 CPU; Google x86 and Oracle ARM/swap contracts are separate.
- Original failures/acquisition limits/oracle versions remain immutable.
- NOT_APPLICABLE is only target/fixture applicability, never a waiver of physical or complete campaign requirements.

At the published a56 baseline, exact Git path comparisons were empty for the native app/UI/product inputs against sources 62efe474 and 44843bf, and for downstream runtime paths against e9d5cf55. The later 0eed product delta changes only `SharedFlowStore.swift` and `PurelineBoundedFlowSink.swift`; the machine companion retains the full name-status delta. Presentation declarations, native classifier inputs and remote runtime remain unchanged. Full old-binary equivalence is therefore not asserted for the new shared-store behavior.

UI counting keeps the original scopes: four Hebrew methods produced five executions across iPhone/iPad; two further iPad cases cover the tunnel/filter distinction and Advanced separation. The retained transition method adds four displayed states, while two older English methods add retry/stale-statistics assertions. Repeated Hebrew coverage is not new independent coverage. The current source declares ten methods in the connection UI test file, but only nine have retained assertion links in this map.

## Deduplicated evidence and coverage predicates

`PASS` applies only to the stated predicate. `FAIL` preserves the original failed criterion even after a later correction. `BLOCKED` identifies an explicit unavailable requirement. `NOT_RUN` identifies unobserved execution. `NOT_APPLICABLE` applies only to a named target or fixture and does not waive another task’s requirement. All full source bindings, count details and receipt hashes are in `checks` and `evidence_catalog`.


### Source, UI and native boundaries

| ID | State | Actual result | Boundary and primary evidence |
| --- | --- | --- | --- |
| `QL13-E-SOURCE` | PASS | Complete declared-source index, target/variant map, stable interaction/test IDs and scoped receipt links. | Static declarations are not observed controls; generated/user-data rows retain NOT_RUN. [AGENTS.md](../../AGENTS.md) |
| `QL13-E-INSTALLED-UI` | PASS | Both already installed owned simulator apps are 1.0(8), with identical 123-file/305734620-byte manifest and executable/dylib hashes matching the retained 44843bf witness. | Neither installed witness is build 702 or the designated QL simulator; neither contains the later shared-store fix. [receipt.json](native-ui-criteria-20261202/receipt.json) |
| `QL13-E-INSTALLED-QL` | NOT_RUN | 2709CA8C-D112-46DD-8AE4-F5B58867EA8D currently belongs to iTorah QA; no Pureline app/source binding. It was left untouched. | This is an exact unavailable installation, not a claim that all static mapping needs a physical device. Exact source/task/installed observation in companion |
| `QL13-E-UI-HE` | PASS | iPhone 4/4 plus focused iPad setup 1/1; zero failed/skipped/runtime-warning results. | 4 unique methods, 5 test executions across 2 devices. Not physical VPN, landscape or VoiceOver. [NATIVE_HEBREW_UI_AND_RELEASE_READINESS_2026-12-02.md](NATIVE_HEBREW_UI_AND_RELEASE_READINESS_2026-12-02.md) |
| `QL13-E-UI-TWO` | PASS | Two current iPad UI cases passed using unchanged cached binaries and 168 unchanged staged source inputs. | Advanced Capture/Compose tab visibility is not capture traffic execution. [NATIVE_UI_TASK_ACCEPTANCE_2026-12-02.md](NATIVE_UI_TASK_ACCEPTANCE_2026-12-02.md) |
| `QL13-E-UI-TRANSITION` | PASS | One retained Nov 28 method verified disconnected/connecting/disconnecting/reconnecting, one primary control and four screenshots. | UI behavior reuse only; old full UI file is not byte-identical. [receipt.json](native-ui-criteria-20261202/receipt.json) |
| `QL13-E-UI-DEC1` | PASS | The original Dec 1 five-case result is preserved; only the two English methods add nonduplicated selector coverage here. | Original artifact path retained; not falsely placed in the later two-test archive. [receipt.json](native-ui-criteria-20261202/receipt.json) |
| `QL13-E-UI-SETUP-R1` | FAIL | r1 local setup failed; two other r1 tests passed. Product sheet payload defect fixed in 944f346 and retested narrowly. | Historical product failure retained; current r3 pass does not erase it. [receipt.json](native-hebrew-20261202/receipt.json) |
| `QL13-E-UI-SETUP-R2` | FAIL | Form rendered after product fix, but the harness expected the wrong existing title. Exact literal corrected in 44843bf; r3 passed. | Harness failure retained separately from the product defect. [receipt.json](native-hebrew-20261202/receipt.json) |
| `QL13-E-LIFECYCLE` | PASS | 20/20 actual simulator lifecycle checks, 0 failures/skips. | No claim these 20 ran on 0eed, or prove physical extension/network/sleep behavior. [NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md](NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md) |
| `QL13-E-NATIVE-FORMATS` | PASS | 64/64 synthetic controls under the separately versioned WebKit reference for exactly 2 corrected SVG controls; focused HTTP suites 37/37 plus 14 unchanged policy controls reused. | No model accuracy claim; no broad format/library substitution. [NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md](NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md) |
| `QL13-E-NATIVE-OLD-ORACLE` | FAIL | Original 52/56, 60/62 and 62/64 Cairo results remain failed under their original oracle. | Independent WK qualification is additive and does not relabel these failures. [NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md](NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md) |
| `QL13-E-NATIVE-SVG-LIMIT` | BLOCKED | Known format coverage 30/31; exact wiki-svg-00 remains safely rejected as unsupportedStyle. | Safe rejection is not complete format support; no style stripping or zero-denominator exclusion. [NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md](NATIVE_BOUNDARIES_AND_LIFECYCLE_2026-11-30.md) |
| `QL13-E-NATIVE80` | PASS | 37/40 ALLOW and 37/40 BLOCK, all 80, 0 runtime errors; six errors retained. | Separate from remote sixth80; no new run or total pooled accuracy. [FROZEN_NATIVE80_RESULT_2026-11-30.md](FROZEN_NATIVE80_RESULT_2026-11-30.md) |

### Quality and remote delivery

| ID | State | Actual result | Boundary and primary evidence |
| --- | --- | --- | --- |
| `QL13-E-KNOWN386` | PASS | All 386 rows completed; per-suite floors passed. Original 240=237/240 against 236 floor. | Old zero-new-regression gate is a separate FAIL. [BALANCED_KNOWN_RESULT_2026-12-02.md](BALANCED_KNOWN_RESULT_2026-12-02.md) |
| `QL13-E-ZERO-REGRESSION` | FAIL | postfix-29 became a false negative under the balanced-bank continuation. | Retained historical criterion failure; revised prospectively accepted floors do not erase or retroactively pass it. [BALANCED_KNOWN_RESULT_2026-12-02.md](BALANCED_KNOWN_RESULT_2026-12-02.md) |
| `QL13-E-REMOTE80` | PASS | 38/40 ALLOW and 38/40 BLOCK, 4 errors retained, 0 runtime/observer/fatal/incomplete outcomes. | Strict acquisition conformance FAIL is separate. No universal 95%, no per-stratum gate invented, no embedding replay. [SIXTH80_REMOTE_RESULT_2026-12-02.md](SIXTH80_REMOTE_RESULT_2026-12-02.md) |
| `QL13-E-ACQUISITION-V3` | FAIL | 1048 metadata entries exceeded stale 408 aggregate; 172 choices, 174 files, 44165379 bytes stayed below 64 MiB. Root accepted disclosed continuation before predictions; original protocol unchanged. | v1/v2 acquisition shortfalls, 30 failed 128 px responses and supported 120 px amendment remain. No conforming-acquisition claim. [SIXTH80_SOURCE_FREEZE_2026-12-02.md](SIXTH80_SOURCE_FREEZE_2026-12-02.md) |
| `QL13-E-ACQUISITION-GUARD` | PASS | Five no-network/no-model controls verify inconsistent capacity rejected before output/network, pending overflow and immutable resume checks. | No new collection; no retroactive v3 repair. [SIXTH80_ACQUISITION_BOUND_FIX_2026-12-02.md](SIXTH80_ACQUISITION_BOUND_FIX_2026-12-02.md) |
| `QL13-E-BANK-STARTUP` | PASS | 11 fake-session/control groups; exact NPZ/spec/order/float32 4x512 matrix, startup token, fresh-pool and persistent-cache separation. | Default original remains; no activation or 80-vector replay; no real model call. [QUALIFIED_PROMPT_BANK_STARTUP_2026-12-02.md](QUALIFIED_PROMPT_BANK_STARTUP_2026-12-02.md) |
| `QL13-E-SVG-MASK` | PASS | 37 controls=8 independent pixels+26 rejection+3 delivery; exact inspected PNG delivery. | Not universal SVG support or new classifier qualification. [README.md](../../tools/wireguard-lab/evidence/network-20261202-convcab85/README.md) |
| `QL13-E-WIKIPEDIA` | FAIL | Both candidate DOM/display predicates passed, but 2 operational Pangea timeout replacements remain; SVG issue resolved in 2 visits. | Local x86 WireGuard and Mac WKWebView via loopback SSH carrier; not physical iPad/direct public UDP/H3. DOM PASS is not complete-filter PASS. [README.md](../../tools/wireguard-lab/evidence/network-20261202-convcab85/README.md) |
| `QL13-E-SPINNING-FP32` | FAIL | 25/38 Pangea frames by 18.44468 s; 3 sessions, 3 warmups+75 image forwards; no promotion. | Not a paired benchmark with no-spin; YuNet separate from ORT counts. [result.json](../../tools/wireguard-lab/evidence/network-20261202-convcab85/pangea/result.json) |
| `QL13-E-BATCH4-PARITY` | PASS | 46/46 fixed rows met numerical/ranking/policy limits in original and balanced banks. | No speedup: 12.196849 s original 46 calls versus 13.325806 s for 12 batches/48 slots. Not promoted, not a new accuracy corpus; outer session count is not a native-count audit. [README.md](../../tools/filter-quality/evidence/batch4-20261202-convcab85/README.md) |
| `QL13-E-NO-SPIN` | PASS | Pangea 38/38 unchanged GIF in 14.128885 s; known BLUR in 0.783556 s, bitwise original embeddings. | Synchronous one-worker/2 CPU/1 GiB, not managed HTTP/public/production envelope. [plan.json](../../tools/filter-quality/no_spin_candidate/plan.json) |
| `QL13-E-MANAGED-HTTP` | PASS | Same worker delivered full Pangea 38 in 16.868031 s and exact known BLUR in 0.901618 s after proved native-CLIP cancellation. | one worker/2 CPU/1 GiB; exact 3 origin requests; observed application bytes are not packet proof. No respawn/fallback/retry; not two-worker production acceptance. [plan.json](../../tools/filter-quality/managed_http_candidate/plan.json) |
| `QL13-E-CAPACITY01` | FAIL | 20 s outer observation expired; product ready at 20.314121 s. Both workers initialized, no HTTP/image frames. | Harness readiness clock, not proved product 60 s startup failure. Preserved separately from attempt 02. [receipt.json](../../tools/filter-quality/evidence/capacity-http-20261202-convcab85-01/result/receipt.json) |
| `QL13-E-CAPACITY02` | FAIL | Ready 11.790936 s. Pangea 28/38 at 18.017368745 s client deadline; no GIF. Exact positive BLUR in 2.646666 s passed. | Real two-slot overlap, not a successful full workload. x86_64 lab SwapMax0 differs from ARM production swap.max=max. Stage 3 not run. [PURELINE_TWO_WORKER_CAPACITY_2026-12-02.md](PURELINE_TWO_WORKER_CAPACITY_2026-12-02.md) |
| `QL13-E-PRODUCTION-LIVE` | PASS | Oracle retained PID 2463669, active/running since 07:00:01 UTC, NRestarts 0 at 18:32:31 UTC. | No request qualification or throughput/soak inference; production code/config unchanged; exact source inside active process is not re-attested by liveness. [receipt.json](../../tools/filter-quality/evidence/production-liveness-20261202-convcab85/receipt.json) |

### Build, release, repair and retention

| ID | State | Actual result | Boundary and primary evidence |
| --- | --- | --- | --- |
| `QL13-E-CI-OLD-IDENTITY` | FAIL | Run 46922112668 attempt 2 failed strict identity before compile; exact mismatching file remains UNKNOWN. | No invented weight/descriptor cause. [CI_UNSIGNED_ATTEMPT2_MODEL_IDENTITY_FAILURE_2026-12-02.md](CI_UNSIGNED_ATTEMPT2_MODEL_IDENTITY_FAILURE_2026-12-02.md) |
| `QL13-E-COMPOSITION` | PASS | 10 dummy controls, negative production-pin CLI and local known-weight/full-gate composition passed; independent source review accepted. | No conversion/inference/build/new CI; whole ZIP fallback unpublished, unnecessary if fresh guard succeeds. [EXACT_MOBILECLIP_COMPOSITION_2026-12-02.md](EXACT_MOBILECLIP_COMPOSITION_2026-12-02.md) |
| `QL13-E-CI-A56-01` | FAIL | Run 46940173997 attempt 1/job 143672283691: runner 0, zero steps, cancelled; no checkout/guard/compile. | Hosted arm64 capacity failure, not source failure or compile PASS. [CI_UNSIGNED_A56C74B6_CAPACITY_FAILURE_2026-12-02.md](CI_UNSIGNED_A56C74B6_CAPACITY_FAILURE_2026-12-02.md) |
| `QL13-E-CI-A56-02` | FAIL | Same run attempt 2/job 143697794173: runner 0, zero steps, cancelled; log 404 and artifacts[] retained. | Retry exhausted. Source-composition guard still unobserved in cold CI; watcher gaps documented. [CI_UNSIGNED_A56C74B6_RETRY_CAPACITY_FAILURE_2026-12-02.md](CI_UNSIGNED_A56C74B6_RETRY_CAPACITY_FAILURE_2026-12-02.md) |
| `QL13-E-RELEASE702` | PASS | One managed Release archive and IPA export; 198 main+180 classifier+228 WireGuard inputs match, strict signing/arm64/assets/dSYM pass. | Historical binary excludes 0eed shared-flow repair; no physical install/acceptance claim. [NATIVE_SIGNED_RELEASE702_CANDIDATE_2026-12-02.md](NATIVE_SIGNED_RELEASE702_CANDIDATE_2026-12-02.md) |
| `QL13-E-TESTFLIGHT702` | PASS | One validation/upload; ASC VALID/unexpired/IN_BETA_TESTING and existing DavidInternal membership readback. | No public release, physical acceptance or requested signed GitHub workflow execution. [TESTFLIGHT702_INTERNAL_DELIVERY_2026-12-02.md](TESTFLIGHT702_INTERNAL_DELIVERY_2026-12-02.md) |
| `QL13-E-FLOW-BASELINE` | FAIL | Both separate writer/clearer baseline process cases restored cleared old rows. | Original expected failures and first macOS fixture compile failure remain. [SOURCE_INTEGRITY_SHARED_FLOW_CLEAR_2026-12-02.md](SOURCE_INTEGRITY_SHARED_FLOW_CLEAR_2026-12-02.md) |
| `QL13-E-FLOW-FIX` | PASS | 20 focused native checks and 2 iOS extension-safe compiler checks passed; 80/80 independent-writer records retained. | Four unchanged runtime-policy constants substituted only in macOS fixture; complete policy iOS typechecked. No full app/physical/performance result. [SOURCE_INTEGRITY_SHARED_FLOW_CLEAR_2026-12-02.md](SOURCE_INTEGRITY_SHARED_FLOW_CLEAR_2026-12-02.md) |
| `QL13-E-MATCHED-PAIR` | PASS | One matched app/PacketTunnel arm64 Simulator compile passed in 169.907 s. Both full native-resource gates passed. The retained complete bundle contains 123 files and 258,641,644 bytes. | No new tests, model conversion/inference, install, launch, signing, archive/export/upload or CI. The generated Info.plist difference is disclosed. Existing installed r3 apps and build 702 remain unchanged. [MATCHED_APP_PACKETTUNNEL_0EED26EA_2026-12-02.md](MATCHED_APP_PACKETTUNNEL_0EED26EA_2026-12-02.md) |
| `QL13-E-RETENTION-NATIVE` | PASS | Existing encrypted upload/readback and fresh metadata/content restore receipts retained. | Each object retains its original contents/version; no new campaign archive implied. [receipt.json](native-release702-20261202/receipt.json) |
| `QL13-E-RETENTION-QUALITY` | BLOCKED | Exact 18,223,535-byte envelope locally restored and mirrored on Mac/Google; encrypted offload blocked by shared provider 403. | No root put attempt after known quota; no remote readback/restore claim; original metadata sidecar retained, no deletion. [root-integration-quality-retention-checkpoint.json](evidence/parallel-execution-20261202/root-integration-quality-retention-checkpoint.json) |
| `QL13-E-RETENTION-BATCH` | BLOCKED | Google/Mac retained copies; existing two bounded Drive 403 failures prevent complete encrypted offload/readback. | No more archive writes; no cleanup of unverified local originals. [PURELINE_PARALLEL_PROGRESS_2026-12-02.md](PURELINE_PARALLEL_PROGRESS_2026-12-02.md) |

### Remaining campaign gates and applicability

| ID | State | Actual result | Boundary and primary evidence |
| --- | --- | --- | --- |
| `QL13-E-PHYSICAL` | BLOCKED | User reported iPad unavailable; no physical PacketTunnel/Safari reconnect, Wi-Fi/cellular/sleep or matched-pair acceptance. | Separate product gate; not prerequisite to static source mapping. [quality-task-acceptance-mapping.json](evidence/parallel-execution-20261202/quality-task-acceptance-mapping.json) |
| `QL13-E-USER-QUALITY` | BLOCKED | Explicit quality task requires user test; retained task/comment 1221107082156269 confirms it remains. | No additional classifier sweep invented. 38/40 per class does not supply user acceptance. [quality-task-acceptance-mapping.json](evidence/parallel-execution-20261202/quality-task-acceptance-mapping.json) |
| `QL13-E-QL-FLOW` | NOT_RUN | Existing partial receipts indexed; full route/error/empty/large/storage/accessibility scenario matrix remains unexecuted. | A declared control or source test is never proof of interaction. Exact source/task/installed observation in companion |
| `QL13-E-QL-PERF` | NOT_RUN | Cold/warm visible readiness, typing/gesture/scroll, CPU/GPU/allocations/leaks/hitches, large dataset traces not supplied for complete campaign. | Backend quota runs are observations, not UI startup or device benchmark. Exact source/task/installed observation in companion |
| `QL13-E-QL-PARALLEL` | NOT_RUN | One two-worker service overlap and focused writer/clearer proofs are reusable; no complete 2/3/4 OS scene IDs/state/save/reopen matrix. | Do not count XCUI overlays as scenes; shared store20 tests are scoped evidence, not full cross-app qualification. Exact source/task/installed observation in companion |
| `QL13-E-QL-STRESS` | NOT_RUN | No >=5,000 actual-event receipt, hundreds of lifecycle cycles, 2 h/8 h/24h terminal soaks or separate ASan/TSan/UBSan receipts supplied. | No soak inferred from active PID uptime; no sanitizer result inferred from ordinary binary. Exact source/task/installed observation in companion |
| `QL13-E-QL-A11Y` | NOT_RUN | Hebrew RTL/large-text selected routes covered; VoiceOver, landscape, all keyboard/pointer/gesture states and all locales remain unobserved. |  Exact source/task/installed observation in companion |
| `QL13-E-SIGNED-WORKFLOW` | NOT_RUN | build-ios-testflight.yml upload_to_testflight=true not executed by Mac 702 delivery or unsigned CI. | Historical task predicate retained, not silently substituted. [TESTFLIGHT702_INTERNAL_DELIVERY_2026-12-02.md](TESTFLIGHT702_INTERNAL_DELIVERY_2026-12-02.md) |
| `QL13-E-PUBLIC-STAGE3` | NOT_RUN | Not run after actual two-worker 18 s failure. | No further workload/production activation authorized by this map. [PURELINE_TWO_WORKER_CAPACITY_2026-12-02.md](PURELINE_TWO_WORKER_CAPACITY_2026-12-02.md) |
| `QL13-E-NA-PHYSICAL-FROM-PREVIEW` | NOT_APPLICABLE | The preview explicitly has no running VPN; physical VPN throughput is inapplicable to this test fixture. | The real physical requirement remains BLOCKED, not waived. [receipt.json](native-ui-criteria-20261202/receipt.json) |
| `QL13-E-NA-REMOTE-LOCAL-MODELS` | NOT_APPLICABLE | The remote-only target substitutes its server/profile status view and excludes the local classifier UI/model targets. | Applies only to the remote-only variant; local and mixed product flows remain mapped and NOT_RUN where unobserved. Exact source/task/installed observation in companion |

### Quality and capacity details that must remain visible

The known 386-row result is consumed regression evidence: fourth 33/34, third 33/36, postfix 36/38, challenge 36/38 and original 237/240. The prospectively accepted suite floors passed. The earlier zero-new-regression criterion failed at `postfix-29` and remains a separate failed predicate.

The new remote cohort passed its unchanged 36-of-40-per-class gate with 38/40 ALLOW and 38/40 BLOCK. All 80 inputs and all four errors remain in the denominator. Both false negatives had person detections. In `sixth-56`, woman score 0.349260 exceeds the 0.20 threshold, but man score 0.477658 makes the margin −0.128398, below the required 0.10; the 0.70 override is also unmet. It is not explained as a missing detection or merely a low woman score. Full error traces and the exact 4×512 bank identity are retained.

Strict acquisition v3 conformance failed because 1,048 metadata entries exceeded the inherited 408 aggregate bound. The prospective 140-seed / 14-per-seed order and 64 MiB byte limit were preserved; 172 asset choices, 174 files and 44,165,379 aggregate bytes were retained. Root approved the explicit deviation before any prediction. No replacement, threshold change or relabeling followed the evaluation. The future aggregate-bound guard is a separate no-network/no-model correction and does not retroactively pass acquisition.

Capacity attempt 01 failed the 20-second observation before HTTP work; the product became ready at 20.314121 seconds under its separate later-starting 60-second warm-up contract. Attempt 02 used the disclosed 60-second outer observation and became ready in 11.790936 seconds. Actual two-worker delivery then failed: Pangea completed 28/38 frames by the unchanged 18-second client deadline (observed 18.017368745 seconds), and no GIF was delivered. The positive control delivered exact BLUR in 2.646666 seconds. Native counts were six ORT constructors, 96 forwards including six warm-ups, two YuNet constructors and 30 detections; peak memory was 904,830,976 bytes, swap zero, with zero survivors at 18:03:59.081947 UTC. No Stage 3/public rerun followed. The earlier one-worker/two-CPU 16.868031-second managed HTTP pass is not substituted for this two-worker/1.5-CPU failure.

## Static screen and runtime surface enumeration

Each row below is a semantic family. Its exact source paths, file hashes, declaration line IDs, interaction IDs and integration routes are retained in `surface_families` and `source_inventory`. Swift indexing is lexical and Python indexing uses AST declarations; neither executes the project. Generated list rows, loaded web content, condition-dependent alerts and OS-owned dialogs remain families with explicitly unobserved states. The first entry path is shown here; the companion retains every referenced path.


### iOS primary and advanced screens

| Family | Declared controls / states | Source and route | Scoped evidence | Uncovered execution |
| --- | --- | --- | --- | --- |
| `QL13-S-IOS-HOME` — iOS primary connection | WindowGroup; root NavigationStack; local/remote selector; phase, error, one Connect/Disconnect/Retry control; filter-health/coverage/verified date; traffic freshness; profiles, diagnostics, local settings, Advanced. | [App.swift](../../iosapp/Sources/App.swift); RootTabView → PurelineConnectionView → serialized PurelineVPNCoordinator. | `PASS_SCOPED_PREVIEW`; `QL13-E-UI-HE`, `QL13-E-UI-TWO`, `QL13-E-UI-TRANSITION`, `QL13-E-UI-DEC1` | Actual NE and live state reconciliation remain physical gate; newest storage code has no installed witness. |
| `QL13-S-IOS-PROFILES` — Profiles/certificates and importer | Remote profile state/config import/clear; local profile/CA instructions; native file importer; local setup navigation. | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift); profiles NavigationLink; PurelineWireGuardView is an alias to primary view. | `PASS_SCOPED_NAVIGATION`; `QL13-E-UI-HE` | Import/clear/system approval/keychain and real profile effects NOT_RUN. |
| `QL13-S-IOS-DIAG` — Connection diagnostics | Mode/profile/system NE state/filter-health/last transition/error; native navigation and refresh action. | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift); diagnostics NavigationLink → PurelineConnectionDiagnosticsView. | `PASS_SCOPED_NAVIGATION`; `QL13-E-UI-HE` | Actual system state/diagnostic refresh under network change NOT_RUN. |
| `QL13-S-IOS-LOCAL-SETUP` — Local prerequisite sheet and alert | Atomic .sheet(item:) payload; VPN profile and CA requirements; install/openSettings/recheck; disabled preview actions; Done; setup-error alert; privacy disclosure. | [PurelineRootConnectionView.swift](../../iosapp/Sources/PurelineRootConnectionView.swift); RootTabView destination.localSetup(CaptureStartReadiness); connectLocal prerequisite flow. | `PASS_SCOPED_PREVIEW`; `QL13-E-UI-HE`, `QL13-E-UI-SETUP-R1`, `QL13-E-UI-SETUP-R2` | Physical profile install/trust/recheck effects BLOCKED. |
| `QL13-S-IOS-ADVANCED` — Advanced tools presentation | Native sheet +Done; six tabs Capture/Compose/Rules/Realtime/Setup/ImageFilter. | [PurelineRootConnectionView.swift](../../iosapp/Sources/PurelineRootConnectionView.swift); onAdvanced → PurelineAdvancedToolsSheet → AdvancedToolsTabView. | `PASS_SCOPED_PRESENTATION`; `QL13-E-UI-TWO` | Only opening/closing and named tabs observed; functionality of six tabs remains separately mapped. |
| `QL13-S-IOS-CAPTURE` — Capture sessions and target controls | Record/stop/resume; target/discovered Mac/manual proxy; health banners; session list/open/rename/delete/HAR/share; resource/host filters; selection/multi-delete; swipe actions. | [CaptureView.swift](../../iosapp/Sources/CaptureView.swift); Capture tab → AppModel+VPNController; session destination. | `NOT_RUN`; No accepted runtime receipt | No accepted new full capture interaction/storage assertion; PR4 scopes the shared store only. |
| `QL13-S-IOS-CAPTURE-GATES` — Capture permission, manual proxy and privacy | LocalNetworkInfoSheet cancel/continue; ManualProxySheet host/port/use/cancel; CaptureSetupGateSheet install/openSettings/recheck; privacy details. | [CaptureView.swift](../../iosapp/Sources/CaptureView.swift); Capture startGateBinding; local/remote capture target. | `NOT_RUN`; No accepted runtime receipt | Real Bonjour/permission/manual target/CA/VPN effects and error variants unobserved. |
| `QL13-S-IOS-INSPECT` — Captured flow inspector | Request/response/messages; headers/body/preview; HTML/image/hex representations; copy cURL; Edit&Resend; share sheet. | [CaptureView.swift](../../iosapp/Sources/CaptureView.swift); session/flow NavigationLink → FlowInspector/MessageView → shared viewers. | `NOT_RUN`; No accepted runtime receipt | Response variants, WebSocket messages, copy/replay/share and storage effects unobserved. |
| `QL13-S-IOS-COMPOSE` — Request/response editor | HTTP method/URL+cURL paste/send; params/headers/auth/body/GraphQL/scripts/code; none/raw/JSON/form/multipart/GraphQL bodies; bearer/basic/APIkey auth; format; code copy; response headers/request/body/preview/tests; drag-resize split. | [ComposeView.swift](../../iosapp/Sources/ComposeView.swift); Compose tab → RequestEditor → AppModel.RequestRunner/ScriptRunner. | `NOT_RUN`; No accepted runtime receipt | Actual requests/scripts/storage results, empty/error/large inputs and drag/keyboard behavior NOT_RUN. |
| `QL13-S-IOS-LIBRARY` — Library/history/environments/import | LibrarySheet open requests/collections/folders/history; HistorySheet replay/clear; environment selector/add; import cURL sheet and JSON file importer. | [ComposeView.swift](../../iosapp/Sources/ComposeView.swift); Compose toolbar/menu → native sheets → AppModel persistence/importers. | `NOT_RUN`; No accepted runtime receipt | Create/save/reopen/import error/conflict behavior unobserved. |
| `QL13-S-IOS-RULES` — Rules, SSL allowlist and pinning | Rule list add/delete/enable; editor name/pattern/action; block, mapLocal, mapRemote, rewriteRequest/Response, throttle, breakpoint; allowlist add/delete; pinning detect/force/retry; globalBreakpointSheet continue unchanged/apply. | [RulesView.swift](../../iosapp/Sources/RulesView.swift); Rules tab → InterceptEngine config; app-global pendingBreakpoint sheet. | `NOT_RUN`; No accepted runtime receipt | All rule engine UI integration and TLS/pinning effects NOT_RUN at the mapped candidate. |
| `QL13-S-IOS-SETUP` — Advanced setup and device capture | Root CA/export profile/share; proxy port/apply; on-device install/start/stop and readiness; health status; other devices; device info; clear/export capture; remote navigation. | [SetupView.swift](../../iosapp/Sources/SetupView.swift); Setup tab → AppModel/VPNController/CATrustProbe/ProfileHTTPServer. | `NOT_RUN`; No accepted runtime receipt | App/OS dialogs, install/trust/port change/other devices and full setup journey NOT_RUN. |
| `QL13-S-IOS-REALTIME` — Realtime clients | WebSocket, SSE, Socket.IO, MQTT protocol selector; URL/event/broker/port/topic; connect/disconnect; send; receive/system messages; local test server toggle/endpoints. | [RealtimeView.swift](../../iosapp/Sources/RealtimeView.swift); Realtime tab → AppModel → protocol client. | `NOT_RUN`; No accepted runtime receipt | Protocol/error/reconnect/multiclient/storage scenarios NOT_RUN. |
| `QL13-S-IOS-FILTER-CONFIG` — Local image-filter settings | Direct VPN filter toggle; configuration summary/revision/error; JSON import/export; restore default; embedded classifier entry. | [ImageFilterTabHostView.swift](../../iosapp/Sources/ImageFilterTabHostView.swift); ImageFilter tab → owned configuration store +EmbeddedImageFilterRootView. | `NOT_RUN`; No accepted runtime receipt | Settings roundtrip/ACK/restart/errors under the actual extension NOT_RUN. |
| `QL13-S-IOS-LAB` — Filtering lab/browser | Debug route/client selector, address/Go, status, loaded-image count, native four-image button, status; WKWebView. | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift); DEBUG lab launch argument or connection lab navigation; not release production flow. | `NOT_RUN`; No accepted runtime receipt | Public lab UI flow and actual route on device NOT_RUN; backend Wiki evidence uses a separate WK runner. |
| `QL13-S-IOS-CHROME` — App-wide keyboard/appearance | Dark/tint/native bar appearance; FloatingKeyboardDismiss; interactive scroll dismissal; animated show/hide; shared header/brand. | [App.swift](../../iosapp/Sources/App.swift); WindowGroup modifiers across all tabs. | `NOT_RUN`; No accepted runtime receipt | Keyboard types, pointer, all orientation/DynamicType cases and gesture latency NOT_RUN. |

### Embedded classifier screens

| Family | Declared controls / states | Source and route | Scoped evidence | Uncovered execution |
| --- | --- | --- | --- | --- |
| `QL13-S-VENDOR-ROOT` — Embedded classifier navigation | AnalyzeImage, VoiceAssistant, LiveCameraScanner, LocalServer, Diagnostics, recent empty state; scene/memory/thermal diagnostic hooks. | [EmbeddedImageFilterRootView.swift](../../iosapp/ImageFilterIntegration/EmbeddedImageFilterRootView.swift); ImageFilter tab → pinned Vendor ContentView; upstream @main excluded. | `NOT_RUN`; No accepted runtime receipt | All embedded menu navigation and lifecycle hooks remain NOT_RUN in this receipt map. |
| `QL13-S-VENDOR-IMAGE` — Photo selection and classification | SelectImage native picker; AnalyzeImage; source/result/decision/evidence/error display. | [ImageRecognitionView.swift](../../Vendor/AI-Image-Classifier/AI-Image-Classifier/Views/ImageRecognitionView.swift); Embedded AnalyzeImage → ViewModel/Pipeline; selector/view code at Vendor 5291. | `NOT_RUN`; No accepted runtime receipt | UI path not inferred from direct native80 corpus harness; picker permissions and visible classification NOT_RUN. |
| `QL13-S-VENDOR-CAMERA` — Live camera scanner | Native camera preview/session and live detection state. | [CameraView.swift](../../Vendor/AI-Image-Classifier/AI-Image-Classifier/Views/CameraView.swift); Embedded LiveCameraScanner → camera view model. | `NOT_RUN`; No accepted runtime receipt | Camera permission/device capture/performance NOT_RUN; availability must be checked on target device. |
| `QL13-S-VENDOR-VOICE` — Voice assistant | Start/stop listening; transcript/response/error. | [VoiceView.swift](../../Vendor/AI-Image-Classifier/AI-Image-Classifier/Views/VoiceView.swift); Embedded VoiceAssistant → voice view model. | `NOT_RUN`; No accepted runtime receipt | Microphone/speech permissions and voice flows NOT_RUN; no account or provider interaction. |
| `QL13-S-VENDOR-SERVER` — Embedded local server | Server status/URL/token copy; Start/Stop; Retry Model Load; diagnostics; copy error. | [LocalServerView.swift](../../Vendor/AI-Image-Classifier/AI-Image-Classifier/LocalServer/LocalServerView.swift); Embedded LocalServer → pinned LocalServerController. | `NOT_RUN`; No accepted runtime receipt | Server auth/request/stop/reload behavior unobserved; no secret values captured. |
| `QL13-S-VENDOR-DIAG` — Embedded diagnostic controls | Session/model status; open folder alert; export bundle; delete old logs; reload/smoke/image-safety checks; copy error. | [DiagnosticsView.swift](../../Vendor/AI-Image-Classifier/AI-Image-Classifier/Views/DiagnosticsView.swift); Embedded Diagnostics → DiagnosticLogService/PersonInferenceCoordinator. | `NOT_RUN`; No accepted runtime receipt | Diagnostic actions and model invocations NOT_RUN; no controls activated by this mapping. |

### macOS screens

| Family | Declared controls / states | Source and route | Scoped evidence | Uncovered execution |
| --- | --- | --- | --- | --- |
| `QL13-S-MAC-ROOT` — macOS window/navigation/commands | WindowGroup, title bar/activity rail/sidebar/status; drag width; command palette; New Request; proxy/system proxy; CA/profile/export; imports; Bonjour sheet; settings sheet; global breakpoint. | [HTTrailApp.swift](../../Sources/HTTrail/HTTrailApp.swift); HTTrailApp → RootView/AppModel; Cmd-N/K/P and Proxy menu. | `NOT_RUN`; No accepted runtime receipt | 2/3/4 actual windows, geometry/state, commands, focus and runtime UI NOT_RUN. |
| `QL13-S-MAC-CAPTURE` — macOS sessions/flow inspector | Session open/resume/rename/notes/delete/export context menu; native EditTextSheet; filter/select flow; Request/Response/Messages and Headers/Body/Preview; copy/edit-resend. | [CaptureView.swift](../../Sources/HTTrail/Views/CaptureView.swift); Root.capture sidebar/detail → FlowListView/FlowInspector. | `NOT_RUN`; No accepted runtime receipt | Capture UI storage/cross-window/full response variants NOT_RUN. |
| `QL13-S-MAC-COMPOSE` — macOS API client and libraries | Request tabs/list/environment/collections/history; cURL import; new/duplicate/save; method/URL/send; params/headers/auth/body/GraphQL/scripts/code; response preview/results. | [ComposeView.swift](../../Sources/HTTrail/Views/ComposeView.swift); Root.compose → ComposeSidebar/RequestEditorView/AppModel. | `NOT_RUN`; No accepted runtime receipt | Actual user/storage/network/editor/keyboard and large-body performance NOT_RUN. |
| `QL13-S-MAC-RULES` — macOS rules/pinning/breakpoints | Rule list/editor/enable/delete; allowlist/pinned hosts/force/retry; all 7 rule kinds; custom toggle/stepper; global BreakpointSheet. | [RulesView.swift](../../Sources/HTTrail/Views/RulesView.swift); Root.rules → RulesListView/RuleEditorView/InterceptEngine. | `NOT_RUN`; No accepted runtime receipt | All actual UI rule effects/host state/edge cases NOT_RUN. |
| `QL13-S-MAC-REALTIME` — macOS realtime | Protocol sidebar/settings, test server; stream log/send/connect/disconnect; event/broker/topic; import cURL and breakpoint sheets. | [RealtimeView.swift](../../Sources/HTTrail/Views/RealtimeView.swift); Root.realtime → shared AppModel realtime clients. | `NOT_RUN`; No accepted runtime receipt | Actual protocol/load/cancel/reconnect/multiwindow behavior NOT_RUN. |
| `QL13-S-MAC-SETUP` — macOS CA/proxy/connectivity/import-export | Four SetupSections CertificateAuthority/Proxy/Connectivity/ImportExport; CA install/remove/recheck/reveal; system proxy; port settings; Bonjour Enable; profile/HAR/cURL/OpenAPI/Postman flows. | [RootView.swift](../../Sources/HTTrail/Views/RootView.swift); Root.setup → SetupDetailView/ProxySettingsSheet/BonjourInfoSheet. | `NOT_RUN`; No accepted runtime receipt | Admin prompt/system proxy/CA trust/Finder/file dialogs and actual storage outcomes NOT_RUN. |

### Shared modules, runtime services and targets

| Family | Declared controls / states | Source and route | Scoped evidence | Uncovered execution |
| --- | --- | --- | --- | --- |
| `QL13-S-SHARED-VIEWERS` — Shared editors/viewers and animation | Key/value and form-field editors; JSON status/syntax/code/header/raw request/body/image/hex viewers; resource filters; WebSocket message rows; connection dot/blink; HTML WK preview. | [SharedComponents.swift](../../Sources/HTTrailCore/UI/SharedComponents.swift); Shared native components used by both platforms; dynamic rows mapped as families. | `NOT_RUN`; No accepted runtime receipt | All formats/selections/accessibility/animations and render hitches NOT_RUN; unsafe content reference fixtures qualify only named paths. |
| `QL13-S-CORE-STATE` — Shared app model and persistence | Requests, collections, history, environments and session persistence; AppGroup config/flows; capture budgets; clear/upsert/trim/errors. | [AppModel.swift](../../Sources/HTTrailCore/UI/AppModel.swift); AppModel UI↔shared store↔PacketTunnel; PR4 stable sibling lock transaction. | `PASS_SCOPED_PROCESS_FIX`; `QL13-E-FLOW-BASELINE`, `QL13-E-FLOW-FIX`, `QL13-E-MATCHED-PAIR` | Matched app/extension compile passed. Physical protection/suspension/power loss, save-error UI and full workspace conflicts remain NOT_RUN. |
| `QL13-S-CORE-PROXY` — MITM/API/rules/realtime engines | HTTP/CONNECT/TLS streaming/connection pool/WebSocket; seven rule actions; HTTP bodies/auth/import/code/scripts; four realtime clients. | [ProxyServer.swift](../../Sources/HTTrailCore/Proxy/ProxyServer.swift); Shared core modules; full function/import inventory included; exact native HTTP prefix controls only part. | `PASS_NAMED_BOUNDARY_CONTROLS_ONLY`; `QL13-E-NATIVE-FORMATS` | Full protocol/rules/API/storage/security surface and all UI integration NOT_RUN. |
| `QL13-S-CORE-TRUST` — CA/discovery/pairing/profile/system proxy | CA creation/leaf cache/trust; profile server; Bonjour publish/browser/pairing; system proxy; local network checks. | [CertificateAuthority.swift](../../Sources/HTTrailCore/CertificateAuthority.swift); AppModel/Setup/Capture entrypoints; platform conditional AppKit/UIKit. | `NOT_RUN`; No accepted runtime receipt | Actual trust/pairing/admin/network interactions NOT_RUN at the candidate. |
| `QL13-S-IOS-VPN` — Native VPN/coordinator/WireGuard | Serialized local/remote intents, reconciliation, load/install/start/stop, onDemand, stats/health nonce/freshness, profile parser/keychain, WG bridge. | [VPNController.swift](../../iosapp/Sources/VPNController.swift); Root connection/Setup→system profile manager→PacketTunnel/WireGuardKit pin. | `PASS_NAMED_SIMULATED_STATES_ONLY`; `QL13-E-LIFECYCLE`, `QL13-E-UI-HE` | Physical NE, IPv6/QUIC/DNS, network switch/sleep/reconnect routes BLOCKED; no broad gate closed. |
| `QL13-S-IOS-EXTENSION` — PacketTunnel and filtering response policy | Local MITM/remote WG paths; current policy ACK; bounded capture; inspection admission; required image prefix/failure policy; TLS compatibility and diagnostics. | [PacketTunnelProvider.swift](../../iosapp/PacketTunnel/PacketTunnelProvider.swift); AppGroup/NE two-process boundary; 702 includes the older store, 0eed contains the new pair source. | `PASS_EXACT_RETAINED_SCOPES_ONLY`; `QL13-E-RELEASE702`, `QL13-E-NATIVE-FORMATS`, `QL13-E-FLOW-FIX`, `QL13-E-MATCHED-PAIR` | Matched 0eed compile passed without installation. Physical extension memory/Jetsam/recovery and full routing remain unobserved. |
| `QL13-S-NATIVE-ML` — Native classifier/assets/representations | Input canvas/complete animation; person/crop/face/YOLOX; MobileCLIP/NudeNet policy; native asset identity; SVG grammar/raster; diagnostic provenance. | [DirectImageSafetyAnalyzer.swift](../../iosapp/ImageFilterIntegration/Core/DirectImageSafetyAnalyzer.swift); ImageFilterCore owned wrappers +pinned Vendor services/models. | `PASS_NAMED_ACCURACY_AND_FORMAT_GATES`; `QL13-E-NATIVE80`, `QL13-E-NATIVE-FORMATS`, `QL13-E-COMPOSITION` | Exact unsupported SVG retained; not remote80, universal accuracy or physical memory proof. |
| `QL13-S-REMOTE-HTTP` — Remote HTTP/image routing and representation | Bounded body/MIME/header handling; embedded images; complete animation/SVG; exact inspected output; safe operational placeholder. | [pureline_http_addon.py](../../tools/filter-quality/downstream/pureline_http_addon.py); mitmproxy addon→owned pipeline→response headers/body. | `MIXED_PASS_AND_FAIL_BY_RECEIPT`; `QL13-E-SVG-MASK`, `QL13-E-WIKIPEDIA`, `QL13-E-MANAGED-HTTP`, `QL13-E-CAPACITY02` | Public full-page and production-capacity acceptance failed; all 304/206/redirect/CSS/data/blob/pinning/HTTP3/IPv6 matrix not fully covered. |
| `QL13-S-REMOTE-WORKERS` — Remote pool/cancel/cache/admission | Pool startup/recovery; native cancel ACK; request ownership; timeouts/fair admission; memory/persistent cache; CPU options. | [process_pool.py](../../tools/filter-quality/downstream/process_pool.py); mitmproxy parent↔private worker IPC/native ORT; exact original selector in the actual capacity run. | `MIXED_PASS_AND_FAIL_BY_RECEIPT`; `QL13-E-MANAGED-HTTP`, `QL13-E-CAPACITY01`, `QL13-E-CAPACITY02` | one worker/2 CPU PASS cannot replace two workers/1.5 CPU FAIL; 3/4 clients/full gallery/soaks NOT_RUN. |
| `QL13-S-REMOTE-ML` — Remote classifier and qualified bank | Original FP32 detectors/CLIP/NudeNet/YuNet; crop/scene evidence; default-off balanced bank loader/token/cache binding. | [runtime_factory.py](../../tools/filter-quality/downstream/runtime_factory.py); Pinned Vendor 5291 settings/models; bank 43e76… exact matrix 35581… only on explicit startup. | `PASS_CURRENT_GATES_WITH_PRESERVED_ERRORS`; `QL13-E-KNOWN386`, `QL13-E-REMOTE80`, `QL13-E-BANK-STARTUP`, `QL13-E-ZERO-REGRESSION` | No activation; 4 new80 errors and historical regression remain; no 80-image embedding replay. |
| `QL13-S-TARGETS` — Target/build/deploy/test variants | SPM core/macOS; main iOS+PacketTunnel; embedded UI/core frameworks; RuntimeHost+unit/UI tests; WireGuard validation host; remote-only source overrides; manual CI/deploy helpers. | [Package.swift](../../Package.swift); Target source entries in the exact project/manifests; unused test hosts are not production entry points. | `MIXED_SOURCE_AND_BUILD_EVIDENCE`; `QL13-E-RELEASE702`, `QL13-E-CI-A56-01`, `QL13-E-CI-A56-02`, `QL13-E-MATCHED-PAIR` | The new matched compile passed. The requested signed workflow and cold CI source-composition guard remain unobserved. Test-host UI is not counted as a product screen. |

## Selector-to-runtime mapping

These are all 32 exact accessibility-identifier definitions found in the indexed product sources. The companion records source file and line, exact expression, test class/method/line and original receipt IDs for every linked assertion. `PASS_SCOPED_UI_ASSERTION_REUSED` means a retained test asserted that exact identifier under its stated preview/environment. It does not mean every action reachable from the control was exercised. Unnamed controls remain mapped by their source declaration and displayed label family above.

| Exact selector | Definition source | Runtime assertion scope |
| --- | --- | --- |
| `pureline.remote.edition` | [ImageFilterTabHostView.swift](../../iosapp/RemoteIntegration/App/ImageFilterTabHostView.swift) | `NOT_RUN` |
| `pureline.remote.capture-link` | [CaptureView.swift](../../iosapp/Sources/CaptureView.swift) | `NOT_RUN` |
| `pureline.capture.record-session` | [CaptureView.swift](../../iosapp/Sources/CaptureView.swift) | `NOT_RUN` |
| `pureline.advanced.done` | [PurelineRootConnectionView.swift](../../iosapp/Sources/PurelineRootConnectionView.swift) | `QL13-E-UI-TWO` |
| `pureline.local-setup.install` | [PurelineRootConnectionView.swift](../../iosapp/Sources/PurelineRootConnectionView.swift) | `QL13-E-UI-HE` |
| `pureline.local-setup.settings` | [PurelineRootConnectionView.swift](../../iosapp/Sources/PurelineRootConnectionView.swift) | `NOT_RUN` |
| `pureline.local-setup.recheck` | [PurelineRootConnectionView.swift](../../iosapp/Sources/PurelineRootConnectionView.swift) | `QL13-E-UI-HE` |
| `pureline.wg.open` | [SetupView.swift](../../iosapp/Sources/SetupView.swift) | `NOT_RUN` |
| `pureline.connection.preview` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-HE`, `QL13-E-UI-TWO` |
| `pureline.connection.simulator` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `NOT_RUN` |
| `pureline.connection.mode` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `NOT_RUN` |
| `pureline.connection.error` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-DEC1`, `QL13-E-UI-HE`, `QL13-E-UI-TRANSITION` |
| `pureline.connection.profiles` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-HE` |
| `pureline.connection.diagnostics` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-HE` |
| `pureline.connection.local-settings` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `NOT_RUN` |
| `pureline.connection.advanced` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-TWO` |
| `pureline.wg.lab` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `NOT_RUN` |
| `pureline.connection.phase` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-DEC1`, `QL13-E-UI-HE`, `QL13-E-UI-TRANSITION`, `QL13-E-UI-TWO` |
| `pureline.connection.toggle` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-DEC1`, `QL13-E-UI-HE`, `QL13-E-UI-TRANSITION`, `QL13-E-UI-TWO` |
| `pureline.connection.filter` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-DEC1`, `QL13-E-UI-HE`, `QL13-E-UI-TWO` |
| `pureline.connection.verified` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `NOT_RUN` |
| `pureline.wg.import` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `NOT_RUN` |
| `pureline.connection.local-setup` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-HE` |
| `pureline.connection.traffic-freshness` | [PurelineConnectionView.swift](../../iosapp/WireGuardIntegration/App/PurelineConnectionView.swift) | `QL13-E-UI-DEC1` |
| `pureline.lab.route` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |
| `pureline.lab.client` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |
| `pureline.lab.address` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |
| `pureline.lab.go` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |
| `pureline.lab.status` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |
| `pureline.lab.native.load` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |
| `pureline.lab.native.status` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |
| `pureline.lab.web` | [PurelineFilteringLabView.swift](../../iosapp/WireGuardIntegration/App/PurelineFilteringLabView.swift) | `NOT_RUN` |

The installed identity witness does not change a selector’s execution state. In particular, the import action, capture controls, local-settings action, live verification label, lab controls and remote-edition selectors remain unobserved here. The local-setup install/recheck preview assertions establish presentation/disabled state only, not actual VPN or certificate installation.

## Target and variant applicability

| Target | Entry / surface | Runtime state |
| --- | --- | --- |
| HTTrail macOS | `Sources/HTTrail/HTTrailApp.swift`; QL13-S-MAC-* and shared core/viewers | NOT_RUN current macOS UI |
| HTTrailiOS main /build 702 lineage | `iosapp/Sources/App.swift`; QL13-S-IOS-* /VENDOR-* /sharedcore | Selected retained UI assertions; the 0eed store change is absent from old binaries |
| PacketTunnel | `iosapp/PacketTunnel/PacketTunnelProvider.swift`; QL13-S-IOS-EXTENSION /IOS-VPN /NATIVE-ML | 702 signed build PASS; separate 0eed matched Simulator compile PASS; physical runtime BLOCKED. |
| EmbeddedImageFilter | `iosapp/ImageFilterIntegration/EmbeddedImageFilterRootView.swift`; QL13-S-VENDOR-* | Source-only UI; native80 does not exercise these UI routes |
| ImageFilterCore | `iosapp/ImageFilterIntegration/Core`; QL13-S-NATIVE-ML | Named native corpus/representation receipts only |
| Remote-only edition | `iosapp/RemoteIntegration/App/ImageFilterTabHostView.swift +RemoteIntegration/Extension/PacketTunnelProvider.swift`; Remote profile/server status; local model UI inapplicable | NOT_RUN for this variant |
| RuntimeHost/WireGuardValidation | `iosapp/RuntimeHost/RuntimeHostApp.swift andWireGuardValidation/ValidationApp.swift`; Test host/validation entry, not release UI | Only named retained test receipts; other declared tests NOT_RUN |
| Remote filtering service | `tools/filter-quality/downstream/pureline_http_addon.py andpipeline_worker.py`; QL13-S-REMOTE-* | Scoped quality/HTTP passes and capacity/public failures; production not activated |
| Build/CI/deploy | `scripts /deploy /.github`; Identity preparation, source staging, compile/export/deploy/retention | Exact 702 release PASS; later hosted CI capacity FAIL; separate 0eed matched compile PASS. |

Local classifier views are not applicable to the remote-only target, which supplies its own profile/server-status view. They remain applicable and unobserved where present in the local/mixed app. A synthetic connection preview cannot establish physical VPN throughput; the real physical requirement remains blocked rather than waived.

## Concrete defect and uncovered-coverage queue

| ID / owner | State and classification | Next exact predicate |
| --- | --- | --- |
| `QL13-D-CAPACITY`; /root/network | OPEN — product/workload latency acceptance failure | Reviewed remediation followed by exactly scoped all 38 frames original delivery within the unchanged 18 s at appropriate production capacity; not authorized by this map. |
| `QL13-D-STARTUP-OBSERVER`; /root/network | CORRECTED_WITH_FAILURE_PRESERVED — harness contract mismatch | None for the observer fix: attempt 02 startup 11.790936 s passed separate 60 s outer observation; product's later 60 s clock unchanged. |
| `QL13-D-QUALITY-ERRORS`; /root/quality_ai and root acceptance | RETAINED_UNRESOLVED_ERRORS_WITH_CURRENT_GATE_PASS — classification false positives/false negatives | User quality/overblur acceptance. No new tuning or holdout replacement authorized. |
| `QL13-D-ACQUISITION`; /root/quality_ai | HISTORICAL_FAILURE_PRESERVED; FUTURE_GUARD_FIXED — protocol-conformance failure | No acquisition replay; a future separate protocol must declare consistent explicit bounds. |
| `QL13-D-UI-SHEET`; /root/native_release | FIXED_FOCUSED_RETEST_PASS — product presentation then harness assertion | No additional UI rerun needed for these fixed scopes. |
| `QL13-D-STORE-CLEAR`; SOURCE-05 originator; root integration; native pair build | SOURCE_INTEGRATED; FOCUSED_REUSED_PASS; MATCHED_COMPILE_PASS — cross-process stale data replay | No remaining paired-compilation gap. Physical protection/suspension, full app interactions and performance remain separate unexecuted predicates. |
| `QL13-D-CI`; /root/native_release | COLD_CI_GUARD_UNOBSERVED — earlier strict identity failure +later hosted capacity failures | Root-managed build routing decision; no new retry from this map. Exact old mismatch file UNKNOWN. |
| `QL13-D-NATIVE-SVG`; /root/native_release | OPEN_EXPLICIT_LIMIT — unsupported safe representation | If product scope changes, separately reviewed grammar+independent references; no style stripping. |
| `QL13-D-ARCHIVE`; /root | BLOCKED — external storage quota | Existing provider recovery and verified encrypted upload/readback; preserve both local copies. |
| `QL13-D-DEVICE`; /root and user | BLOCKED — external device availability | Physical device available for the original task's named user/NE checks; not needed to finish the static map. |
| `QL13-D-QL-INSTALL`; /root integration coordinator | NOT_RUN — campaign installation absent/foreign ownership | Resolve the original single-simulator ownership before any future installation; current iTorah workflow untouched. |

The remaining child-task execution surfaces are explicit:

- All runtime entries without a scoped receipt remain NOT_RUN; declared test method presence is not PASS.
- Designated QL simulator installation absent/foreign owned; no new device activity.
- Complete functional/editor/storage/rules/realtime/embedded camera/voice/local server flows.
- Full UI startup/performance/leaks/SwiftUI hitches/GPU traces; all locales/VoiceOver/landscape/keyboard/pointer.
- Real 2/3/4 OS scenes, state conflicts, save/reopen; services have scoped two-client proof only.
- Seeded >=5000 events, hundreds of lifecycle/orientation cycles, kill during save, and 2 h/8 h/24 h terminal soaks.
- Separate ASan/TSan/UBSan exact source/toolchain binaries and results.
- Actual full path/large gallery 10/25/50/100/200, production ARM and public WireGuard follow-up after capacity remediation.
- Physical NE/VPN/IPv6/QUIC/TLS compatibility/CA/user quality acceptance.
- Explicit signed GitHub workflow and fresh cold CI weight guard; the separate matched 0eed compile is now PASS.
- Encrypted external offload/readback for blocked quality/batch objects; no aggregate QL campaign archive yet.

The designated QL simulator’s absence is an exact installation/ownership gap, not a reason to leave source enumeration unfinished. No current Pureline installed bundle exists there to hash. The two other owned UI installations provide honest historical identity witnesses; substituting them as if they were the designated campaign device would be false.

## Retention and report integrity

Repository references are identified by full SHA-256 and byte count in `evidence_catalog`. The source index binds Git blob IDs, modes and SHA-256 for the exact mapped candidate and pinned Vendor source. Raw task wording and original evidence bytes are retained without editorial rewriting. This document verifies only its mapping graph, source/reference identity and duplicate-ID accounting; it runs no product tests.

Existing native UI/release/delivery encrypted archives have their own accepted readback/restore receipts. Quality and batch-exporter objects remain locally preserved and mirrored where recorded, but external encrypted offload/readback is blocked by the retained Drive 403 quota failures. This map does not claim a new complete campaign archive, delete originals or substitute a Git document for an archive acceptance criterion.

## Draft additive Asana notes — not sent

### Task `1221095796695165`

Source/coverage map is complete and ready for coordinator review at 0eed26eae597e7dec8901fe72d2ceaeabb7513f5 (tree 6ec21ceee7d19f6c09c12913442349c9f0df3cfc). Additive report and machine map enumerate 39 surface families, 506 owned files, 114 pinned Vendor source files, 468 declared test methods and 32 selector definitions, with exact source/binary/lock identities, deduplicated check IDs and scoped reuse. Two historical installed UI builds and the separate new matched app/PacketTunnel compile are identified; the designated QL simulator has no Pureline app and remains untouched under foreign ownership. Unobserved runtime items are explicitly NOT_RUN. No tests/models/workloads were initiated for this mapping, and the campaign is not claimed complete.

### Task `1221095674571231`

Accepted evidence has been reconciled into the QL-13 map with 52 unique predicate rows: 24 PASS, 13 FAIL, 5 BLOCKED, 8 NOT_RUN and 2 NOT_APPLICABLE. These are evidence rows, not new test executions. Original failures are preserved, including acquisition and zero-regression failures, both capacity attempts and hosted CI capacity failures. PR4 focused evidence and the new matched compile pass are bound separately from old installed UI/702 binaries. Concrete defect owners and uncovered runtime surfaces are listed. Full campaign execution, physical/user acceptance, requested signed workflow/cold CI and blocked encrypted external archive readback remain open; no task completion or archive claim is made.

No Asana mutation was performed by this mapping task. Root owns final task reconciliation and publication.
