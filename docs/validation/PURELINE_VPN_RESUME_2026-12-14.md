# Local VPN readiness after resuming observation

Date: 2026-12-14 (Asia/Hebron). Source owner: Noam, under Erez's Pureline DEVELOPMENT-ONLY-V4 lane.

## Source defect and change

Baseline `52275c3b27db2997316ca0ba76ea1836959f17da` correctly invalidates readiness when an observed profile changes. Its `pauseMonitoring()` also clears displayed evidence, but retains the previous `minimumLocalHeartbeat`. When the next preference read returns the same selected local profile and connected status, the coordinator retains that old cutoff. A view can then reread a still-recent pre-pause heartbeat from the App Group and restore readiness, although the tunnel could have restarted during the unobserved interval. This is a source-demonstrated execution path; native reproduction has not been run in this lane.

The patch marks the local observation boundary absent at pause. The first subsequent successful preference publication creates a boundary using that observation's timestamp, including when the profile appears unchanged. Local readiness is rejected while the boundary is absent. An ordinary refresh of the same observed profile preserves the boundary; the existing profile/status/endpoint/reference change comparison still creates a new boundary.

The patch changes coordinator evidence freshness only. It preserves network policy, persisted profiles, keychain handling, transport settings, privacy restrictions and original load/acceptance gates.

## Focused regression coverage

Two source scenarios exercise the behavior:

- `testPausedLocalMonitoringRequiresFreshEvidenceAfterResume`: pre-pause evidence is initially valid, pause/resume clears it, republishing the old heartbeat remains pending, a new heartbeat restores readiness, and an ordinary unchanged refresh preserves that new readiness.
- `testPausedLocalMonitoringRejectsEvidenceUntilPreferenceRead`: a heartbeat published while paused cannot establish readiness before a preference read, remains too old after the new observation, and is replaced successfully by a heartbeat after that observation.

Both cases assert no backend starts or stops. Existing profile-change coverage is unchanged, including:

- `testConnectedRemoteProfileChangeRejectsPreviousTrafficSample`
- `testConnectedRemoteEndpointChangeInvalidatesVerifiedFilteringEvidence`
- `testConnectedRemoteReferenceChangeInvalidatesSameEndpointEvidence`
- `testConnectedLocalProfileChangeRequiresNewHeartbeat`

## Validation status

`git diff --check` passed. Source review verifies that the cutoff resets only for an absent observation boundary or a change detected by the existing profile comparator.

The two focused scenarios and four prior profile-change tests are **NOT_RUN** in this lane. The authorized Linux environments have no available Swift compiler. No toolchain was installed, no Mac/native job was started, and no baseline/candidate runtime result is claimed. Native compilation and XCTest remain in the coordinated Codex lane with the original resource and execution gates. Physical VPN, device browsing, sleep/wake, filtering, PacketTunnel execution and distribution acceptance remain open.

A source-pinned baseline/candidate fixture can be prepared with the repository's existing `scripts/prepare_local_readiness_host_validation.py`, copying it into evidence and changing only its baseline constant to `52275c3b27db2997316ca0ba76ea1836959f17da`. That source preparation is not test execution. The fixture uses the exact production coordinator and existing injected backend, preserving the test assertions.

## Lineage and preservation

The isolated branch starts at the published `fix/pureline-profile-telemetry-f7fcb128` head above. Its parent `ae3e34baa1c01cf0349dd218a9a3b5fba86e36d5` remains the canonical integration lineage. PR6, PR8, PR14 and PR15 commits are verified ancestors. Current `CODE_ATLAS.md` describes upstream main `3080871a39489ce7f2c0ca4d6356991640788a90`; it does not map this downstream native implementation. No upstream-main merge is required for this scoped patch.

The original source worktree and its untracked `.validation-profile-telemetry-f7fcb128/` fixture are retained. Remote profile identity still uses the existing opaque persistent reference when present and the existing ordinal fallback otherwise; this patch does not claim to solve every unobserved in-place profile mutation.

No PR or workflow dispatch accompanies the source push. The inspected branch push triggers do not match this isolated branch. Release integration remains owned by Codex.
