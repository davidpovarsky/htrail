# IPv6 containment profile guard

Source baseline: integrated commit `905263d1e4c9aa6a5ae173668929bea03fb65608` (2026-11-28). This patch changes remote-profile admission only. It does not create public IPv6 egress, add `::/0`, change OCI, alter advanced/local capture, or claim physical-device acceptance.

## Exact existing behavior and gap

`PurelineVPNSystem.installRemote` and app-initiated `start(.remote)` already write `includeAllNetworks=true`, `excludeLocalNetworks=false`, and `disconnectOnSleep=false`. These are real system configuration flags, not merely warning text. Apple's `NEVPNProtocol.includeAllNetworks` documentation describes routing most device traffic through the tunnel, with system-service exceptions. This is the intended containment mechanism while public IPv6 filtering is unavailable. An IPv4 default route alone does not supply that mechanism.

Exact Build602 `d89d53106d5db87aaa4c9356c9114dbe76daa839` has no `includeAllNetworks` or `excludeLocalNetworks` assignment in its remote controller. Updating the binary does not itself rewrite existing saved preferences. Before this patch, `PurelineWireGuardTunnel.start` read the stored profile and started the WireGuard adapter without checking the saved containment flags. A Settings/on-demand start can therefore avoid the app's migration path. The app also did not verify the flag values returned after save/reload.

## Change

The shared `PurelineWGContainment.validate` accepts exactly `includeAllNetworks=true` and `excludeLocalNetworks=false`. The remote extension calls it before reading the profile key and before `adapter.start`. An unsafe stored profile fails with a fixed, nonsecret instruction to open Pureline, select Remote, and connect again to update its settings.

After remote install and after each app-initiated remote-start preference save/reload, the controller verifies the **returned** protocol: expected extension identifier, remote mode discriminator, and both containment flags. Local/advanced proxy installation is unchanged and is not subjected to this remote-only guard. The extension check is independently necessary because enabling on-demand can trigger startup before the controller finishes its post-save validation.

Files changed:

- `iosapp/WireGuardIntegration/Shared/PurelineWGProfile.swift`
- `iosapp/WireGuardIntegration/App/PurelineVPNSystem.swift`
- `iosapp/WireGuardIntegration/Extension/PurelineWireGuardTunnel.swift`
- `iosapp/WireGuardTests/PurelineWireGuardTests.swift`

Five focused XCTest cases cover the valid state, legacy false/false state, excluded-local true/true state, both unsafe false/true state, and wrong/missing provider/mode. They exercise both the shared gate and the controller's persisted-protocol verification. **Native XCTest execution belongs to the root Mac staging owner and is pending at this commit.** `git diff --check` passes. No physical network claim follows from these unit tests.

## Remaining coverage limits, with source evidence

`PurelineWGProfile.parse` still requires exactly one peer and IPv4 `0.0.0.0/0`; it adds no IPv6 route. `routesIPv6` merely reports whether the imported profile contains `::/0`. It is not a server reachability or filtering test.

The installed WireGuardKit `PacketTunnelSettingsGenerator` constructs both address families from the supplied Interface addresses and peer AllowedIPs. With an IPv4-only profile, its IPv6 address/route arrays are empty. It provides no invented IPv6 exit route. The selected extension delegates to this generator through `WireGuardAdapter`.

Installed source hashes, read from the existing Mac vendor checkout without modifying it:

| Source | SHA256 |
|---|---|
| `PacketTunnelSettingsGenerator.swift` | `815aefb42925006ab60785a5c178e98b99e34e2d5f62fe0af36e3a99e308805b` |
| `DNSResolver.swift` | `ac9e8b3d57819f1d5efeca5b7058a8807be11c66c393efe662edb9dcb834e8c7` |
| `WireGuardAdapter.swift` | `58db1ee2e256aeddfaa1c021acae7995e4f3152e1dcdaab16389cecf91e61177` |

The iOS resolver has a DNS64-aware `Endpoint.withReresolvedIP` path: it re-resolves a name or numeric endpoint using `AF_UNSPEC`, UDP and `ai_flags=0`, and the configuration generator uses that result. It is therefore incorrect to claim IPv6-only outer transport is impossible solely because the endpoint is initially IPv4. Successful physical NAT64 transport is nevertheless unproved. Inner IPv6 networking previously passed isolated real-WireGuard namespace controls; this does not prove Oracle public egress or iPad containment.

The actual iPhoneOS27.0 SDK headers confirm `includeAllNetworks` and `excludeLocalNetworks` semantics and the iOS default local exclusion. APNs/cellular-service/device-communication exclusions and mandatory system exceptions also exist. This patch does not promise universal capture of those system services or change their defaults. Apple's route enforcement property is not an additional substitute: it is ignored when includeAllNetworks is enabled.

Oracle currently has no verified public IPv6 route. The read-only OCI feasibility report found no VCN/subnet IPv6 prefixes; enabling them is a shared irreversible infrastructure change and was not performed. Current remote UI/health must continue to say IPv6 support is unverified/unsupported, with possible IPv6-only connectivity loss. The flags plus extension admission guard are a safe system-policy request, **not physical proof that this iPad/OS/network actually contains every non-exempt IPv6 flow**.

## Required physical gate

On the newly signed build, verify migrated and deliberately stale saved-profile behavior through both the app and Settings/on-demand. On dual-stack Wi-Fi and an IPv6-only/NAT64 network, test public IPv4 and IPv6 literals, A/AAAA DNS behavior, reconnect, Wi-Fi/cellular change and device lock. Record the filtering route/counters and external test endpoint observations without user browsing history or private keys. A failed/unsupported IPv6 destination must not succeed directly outside the required filter route. Confirm IPv4 fallback remains usable where available. Until these observations exist, leave physical IPv6 containment/NAT64 acceptance open.

## Primary references

- Apple [includeAllNetworks](https://developer.apple.com/documentation/networkextension/nevpnprotocol/includeallnetworks): system routing scope and mandatory exceptions.
- Apple [Routing your VPN network traffic](https://developer.apple.com/documentation/networkextension/routing-your-vpn-network-traffic): included routes, scoping, enforceRoutes and the relationship to includeAllNetworks.
- Apple [NEIPv6Settings](https://developer.apple.com/documentation/networkextension/neipv6settings): tunnel IPv6 addresses and included/excluded routes.
- Installed SDK: `iPhoneOS27.0.sdk/System/Library/Frameworks/NetworkExtension.framework/Headers/NEVPNProtocol.h`, inspected read-only on2026-11-28.
