# VPN session identity across unobserved reconnects

Date: 2026-12-14 (Asia/Hebron). Noam / Pureline DEVELOPMENT-ONLY-V4.

## Source defect

The profile comparator inherited from `52275c3b27db2997316ca0ba76ea1836959f17da` identifies a saved configuration using its opaque reference when available, together with mode, status, endpoint and IPv6 request metadata. It does not distinguish two connections using that same saved configuration when intermediate disconnect/reconnect statuses were not observed.

Consequently, a preference reload can see connected before and after a reconnect and retain the same coordinator epoch. Cached remote health and traffic samples can remain current, a delayed prior-session callback can be accepted, and local readiness can accept a still-recent prior-session heartbeat. The separate pause/resume patch `ccc5823448c37aa2eb9209258ecfa629eef55426` protects explicit monitoring pauses, but this path can occur between ordinary observations.

## Change

`PurelineVPNProfileState.connectedAt` is an optional `Date` with a source-compatible default of nil. The real backend reads it directly from the selected manager's `NEVPNConnection.connectedDate`; it is not the time at which the app reads its snapshot.

[Apple documents connectedDate](https://developer.apple.com/documentation/networkextension/nevpnconnection/connecteddate.md) as the connection time after a disconnected-to-connected transition and documents that it becomes nil when disconnected. The property is available on the project's iOS and macOS targets.

The existing comparator also compares this observed date. A changed date invalidates the existing coordinator epoch, so its existing cancellation and callback-generation guards apply to the new session. An unchanged date preserves current evidence on an ordinary preference refresh. Two missing dates keep the existing identity behavior; missing data is not replaced with a random or inferred session identifier.

The field stays in app memory. It is not logged, serialized, persisted or used to read key material. Routes, network policy, containment flags, profiles, model settings and production services are unchanged. The coordinator's pause/resume fix and existing callback guards are retained verbatim.

## Focused test sources

Three scenarios were added to the existing injected-backend lifecycle suite:

- `testConnectedRemoteSessionChangeInvalidatesCachedEvidenceAndOldReply` retains health and traffic on an unchanged session, changes only the system session date with the same opaque profile reference, rejects the old traffic callback, and accepts new-session evidence.
- `testConnectedRemoteSessionChangeRejectsLateHealthReply` resumes a delayed old-session health response after the new session was observed and verifies that its capability claim is not published.
- `testConnectedLocalSessionChangeRequiresNewHeartbeat` rejects old local evidence after a session-date change and preserves new evidence on the next unchanged refresh.

Every new case checks that the source observation does not start or stop a tunnel. The fixture preserves the observed date on same-session status updates and clears it on a disconnected update.

All three new scenarios are **NOT_RUN** in this development lane. The four prior profile-change cases and two pause/resume cases retain that status. `git diff --check` passed. No Swift compiler or native build was started here. A candidate-only source fixture is appropriate for Codex: the change is in the profile model/comparator as well as the real mapper, so a paired fixture varying only the coordinator would not reproduce this baseline defect.

## P1-06 and P1-08 scope

P1-06 `1220968970800318`: source review covered mode selection, serialized reconciliation, generation checks around start/save, cancellation of remote health tasks, and the provider-reply epoch/sequence guard. This new session-date comparison fills the missing same-configuration observation boundary. Actual Local/Remote transitions, sleep/wake, Wi-Fi/cellular, on-demand and physical cancellation remain in Codex's native/device lane.

P1-08 `1220968866526596`: the parser's `routesIPv6` describes an explicitly imported `::/0` request. The UI separately labels that request and the server's reported support. An unsupported/unknown server response is shown as unverified, with the existing IPv6-only limitation and device-coverage caveat; local mode explicitly describes its system-proxy scope. The source does not infer IPv6 filtering from a handshake or an IPv4-ready health response. The new session boundary also prevents a delayed previous-session capability response from becoming current.

The task's prior unsupported server observation was not rerun. Dual-stack, IPv6-only, DNS/Network Extension behavior and physical fallback remain unaccepted; no route was added to try to close those gates.

## Lineage and retained evidence

This isolated change is based on `ccc5823448c37aa2eb9209258ecfa629eef55426`, which retains `52275c3b27db2997316ca0ba76ea1836959f17da` and the canonical `ae3e34baa1c01cf0349dd218a9a3b5fba86e36d5` ancestry. Earlier source worktrees, fixtures and native NOT_RUN evidence remain intact.

Evidence root on the authorized development host:

`/mnt/development/projects/agent-evidence/pureline-noam-vpn-v4-449e7f70-20261214/vpn-session`

This delivery supplies source, focused test cases and the observation boundary. It does not claim native compilation, device VPN operation or distribution acceptance.
