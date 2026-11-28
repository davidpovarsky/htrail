# Pureline connection ownership and product home

## Scope

P1-05, P1-06 and P1-07 are implemented on
`codex/pureline-app-20261128`, based on
`2e5eeb99cc5a246fa7d65b2f2e7b78864396f377`.
The branch contains app-side Network Extension ownership, a unified product
screen, explicit local filtering evidence, remote server verification, and
focused XCTest/UI scenarios. The integration owner performs the authoritative
Scaleway compilation, simulator execution, screenshots, signing and TestFlight
delivery. This report alone does not claim those gates passed.

The first checkpoint is `8c1cad74b562b19fba16dac715207f59f408d50e`;
the product/UI-test checkpoint is
`705e7b46d13cee0db7da38e8764d24fe59aa0812`. SDK compilation exposed a
MainActor-isolated static value used as a nonisolated default argument. Commit
`c7ccc8f64d8a23b43d2b02f2fbf359c71f92bb9f` resolves defaults inside
the actor-isolated initializers instead. The integration log also contains a
separate x86_64 simulator-link failure against the pre-existing arm64-only
WireGuard bridge; the runner uses the actual Apple Silicon simulator
architecture for subsequent checks. Neither failure is a physical VPN result.

## Root causes and ownership

Previously `VPNController` and `PurelineWGController` independently loaded,
saved, started and stopped the same provider's two profiles. The local owner
could enable on-demand reconnect while the remote owner was trying to replace
it. Remote connection used a fixed three-second loop, ignored a local tunnel
already in `disconnecting`, and retained an obsolete error after later success.

`PurelineVPNCoordinator` is now the sole lifecycle owner. The existing
controllers are observation/compatibility adapters. `PurelineVPNSystem` owns
the actual `NETunnelProviderManager` objects and their preferences operations.
Both local and remote paths use the same serialized reconciliation loop.

Each explicit intent has a generation. A newer connect/disconnect intent
supersedes the old result; late errors cannot overwrite its state. The owner
disables old on-demand rules before stopping a competing route, handles an
already-disconnecting profile, waits for system events, reloads saved managers,
and starts the new target only after conflicting owned profiles are terminal.
Callbacks observe status changes without requiring an obsolete connection
object identity to survive a preferences reload.

On-demand is enabled only for the selected connection after competing profiles
have stopped. Both modes set `disconnectOnSleep = false`. A failed on-demand
preferences save prevents the competing start instead of silently proceeding.
Cancellation during asynchronous start preparation is fenced by the current
generation. If an OS save has already begun, the latest intent is reconciled
after it returns; no second independent writer is introduced.

A 45-second watchdog bounds an unresolved transition. It is not the switching
mechanism: progress is driven by status notifications and fresh preferences.
The watchdog leaves the actual status visible and never authorizes a new start
over an active/disconnecting connection. A later successful system event clears
the obsolete transition error. Foreground refresh adopts a tunnel started
outside the current app view without starting another one.

## Why two saved profiles remain

The extension already supports both modes, so a single mutable profile is
technically conceivable. The installed local VPN/CA profile and the remote
profile have different settings, provisioning histories and credential
references. Replacing them with one profile would require a migration of
existing user-approved configuration and would introduce a new failure surface
during this repair. The two profiles are therefore retained behind one owner
and one primary product control. No existing profile, CA, app-group setting,
bundle identifier or remote key is deleted as part of this UI/lifecycle change.
Replacing an explicitly imported remote profile preserves the existing
save/reload/key-reference ownership rule.

## Product flow and preserved Capture tools

The app opens on **Pureline**, with a native mode picker and one central
Connect/Cancel/Disconnect control. Changing the selected mode first stops the
old connection; after it reaches a terminal state the same control starts the
new mode through its own setup checks. Profile and certificate actions,
connection diagnostics, filtering status and coverage details are adjacent.

The original Capture, Compose, Rules, Realtime, Setup and Image Filter workspace
remains in **Advanced tools**, using the existing tab tags and AppModel. The
local adapter is shared with it, so advanced Capture cannot race an independent
remote controller.

An explicit product **Connect → On this device** performs the existing local
profile/CA checks, validates that the active policy enables filtering, opts in
through the existing `DirectImageFilterSettings` switch, selects `.thisDevice`,
and uses `AppModel.applyCaptureTargetForStart()` before connecting. It does not
change thresholds or the policy document, and it does not periodically turn a
user-disabled switch back on. Advanced Capture retains its previous opt-in
filter switch behavior.

The product connection does not automatically create a saved capture session.
If local filtering is already connected, Advanced Capture now provides an
explicit **Record session** action and shows its existing privacy disclosure.
The REC badge requires an actual active session. Existing extension capture
buffer retention is unchanged; this change does not claim to remove it.

## Filtering evidence is separate from the tunnel

### Local

The app reads the active policy, its extension acknowledgement, the existing
Direct switch, the applied proxy target, and `EngineStatus.updatedAt`.

The label **Local policy applied · engine responding** requires:

- Direct filtering and the validated policy are enabled.
- The applied route is the on-device proxy, not advanced forwarding to a Mac.
- The acknowledged content hash equals the active content hash.
- An acknowledgement timestamp exists and the engine heartbeat is at most six
  seconds old, with no future-dated heartbeat accepted.

Content hash is deliberate: restoring/importing an identical policy increments
its document sequence, while the existing extension reapplies only on a hash
change. Requiring equal sequence numbers would otherwise leave identical
already-applied policy content marked pending forever.

An acknowledgement proves policy application, not loaded model readiness. The
interface explicitly says that models load as images arrive and does not infer
successful inference or universal coverage from the ACK. No extension health
hook or model lifecycle logic was changed.

### Remote

Only while the current remote session is connected, an ephemeral URLSession
requests:

```text
GET http://192.0.2.2/.well-known/pureline/health?nonce=<32 lowercase hex>
Accept: application/json
Cache-Control: no-store
```

The request sends no cookie or credentials, uses no disk cache, has bounded
request/resource deadlines, and accepts at most 512 response bytes. A ready
response must be HTTP 200, `no-store`, from the requested URL, schema 1, echo
the exact fresh nonce, contain a non-null 64-character lowercase hex runtime
manifest, report `ready: true`, and have a timestamp within 15 seconds of the
device clock. IPv4 coverage must be `filtered`. IPv6 remains whatever the
server actually reports. Redirected, oversized, replayed, stale, future,
incomplete and unready responses cannot create a ready badge.

**Filter server ready** means that a recent nonce-bound response confirms the
configured server's workers are available. It does not claim Safari certificate
trust, successful inspection of every page, or universal filtering. The UI
shows when verification was last successful and keeps a connected tunnel
distinct from an unverified/unavailable filter server.

WireGuard counters have a receipt timestamp and a ten-second freshness label.
Connection epochs discard replies from a prior session, and per-request
sequence numbers discard an older provider reply arriving after a newer
sample. A delayed response is labelled delayed/stale, not rendered as current
zero traffic. Handshake timestamps must be finite, nonnegative and not beyond
the small accepted clock tolerance. No raw WireGuard configuration is exposed.

## Coverage and platform behavior

For remote protocols, `includeAllNetworks = true` and
`excludeLocalNetworks = false` are set on `NETunnelProviderProtocol`, including
when starting an existing profile. The local system-proxy mode does not set
packet containment: it is not an IP forwarding implementation.

Apple documents the protocol routing properties and their exceptions in
[Routing your VPN network traffic](https://developer.apple.com/documentation/networkextension/routing-your-vpn-network-traffic)
and [includeAllNetworks](https://developer.apple.com/documentation/networkextension/nevpnprotocol/includeallnetworks).
Installed SDK compilation is the authority for this build. No unsupported
`NEPacketTunnelNetworkSettings.includeAllNetworks` API is used.

The profile parser, WireGuard routes and extension IPv6 implementation are
outside this change. No `::/0` route is fabricated. The UI distinguishes a
profile requesting IPv6 from verified server support and explains that this
server has no verified IPv6 path. Physical dual-stack, IPv6-only, sleep/wake and
Wi-Fi/cellular containment remain explicit acceptance gates.

The existing app ATS setting already permits the synthetic HTTP health URL;
this change adds no ATS exception and does not disable upstream TLS validation.

## Test entry points and simulator previews

The existing `PurelineWireGuardTests` suite retains parser/statistics controls,
and its preference-failure case now targets the owning backend. New suites:

- `PurelineVPNLifecycleTests`: 18 cases for all NE states, both switch
  directions, existing disconnecting state, a hold longer than the former
  three-second limit, on-demand failure, repeated taps, asynchronous
  cancellation, foreground adoption, duplicate-start prevention, stale
  preference/counter data, watchdog recovery, filtering evidence, duplicate
  owned profiles, and a preview mutation refusal even with physical capability.
- `PurelineRemoteHealthTests`: two cases covering valid readiness and rejection
  of wrong nonce/schema/manifest, stale/future time, unready status, unsupported
  coverage and oversized data.
- `PurelineConnectionUITests`: five methods cover transition labels and one
  central control, stale-error cleanup after retry, connected-without-filter
  verification, stale counters and the local-policy qualification. Attachments
  explicitly identify UI previews.
- `PurelineFullAppConnectionUITests`: one integration case opens Advanced tools,
  verifies Capture/Compose remain available, returns to the product home, and
  checks that only one primary connection control is present. It explicitly
  skips if run in the small validation host instead of the full app.

The focused validation target uses `project.wireguard-validation.yml`; the
full app includes the same connection components through the existing source
directory declarations. `HTTrailUITests` explicitly includes the new UI test
file, allowing the integration owner to select those two classes against the
actual full app without rerunning unrelated legacy journeys. Root owns `xcodegen`, builds and XCTest execution so
there is no duplicate Mac build owner.

DEBUG-only launch arguments:

```text
-purelineConnectionPreview disconnected
-purelineConnectionPreview connecting
-purelineConnectionPreview connected
-purelineConnectionPreview disconnecting
-purelineConnectionPreview reconnecting
-purelineConnectionPreview failed
-purelineConnectionPreview filter-unavailable
-purelineConnectionPreview stale-statistics
-purelineConnectionPreview local-applied -purelinePreviewMode local
```

Each preview visibly says **UI preview · simulated data** and **No VPN is running
in this preview**. They issue no VPN mutations or health probes. Release builds
do not read the preview argument. Existing filtering-browser launch arguments
are unchanged. `-htInitialTab N` still opens the requested advanced workspace
for legacy UI checks.

Authoritative final build/test paths, screenshot attachments, resulting source
hashes and release receipt belong in the integration report after the Mac runs
complete. Simulator UI and fixture-driven lifecycle tests must not be recorded
as physical Network Extension acceptance.
