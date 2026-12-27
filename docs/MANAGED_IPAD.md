# Can a parent keep Pureline on?

**Both choices can block app deletion. Neither gives today's Pureline a parent-only VPN switch.**
[Manual supervision erases the device](https://support.apple.com/guide/deployment/dep1d89f0bff/web). A full wipe can remove these protections.
The [filtering code](../CHANGES.md) in this branch is unreleased.

iOS/iPadOS 26 and 27 without a device management service (MDM). **Confirmed** steps and effects come from Apple or the linked source. **Inferred** conclusions and **unknowns** need device tests.

| Family choice | Confirmed protection when configured | Outside that protection |
|---|---|---|
| Ordinary, [Screen Time](https://support.apple.com/en-us/126807) | Blocks deleting Pureline and other apps. No wipe. | No documented lock on VPN settings, certificate trust or profile installation. |
| Supervised, [Configurator](https://support.apple.com/guide/deployment/depc0aadd3fe/web) profile below | Blocks app removal and Settings erase. Password protects this profile. | Allows new VPNs and profiles. Separate VPN and certificate remain unprotected. |

## Ordinary setup

1. Install Pureline. If available, use [this branch's lock](../iosapp/WireGuardIntegration/App/Join/PurelineDevice.swift). **Join with a code**, allow the remote VPN, then download the Pureline certificate and install it via Settings → Profile Downloaded. [Enable trust](https://support.apple.com/en-us/102390) under General → About → Certificate Trust Settings. Connect, verify filtering, then choose **Lock with a code** and enter a separate code twice. A file import alone is insufficient.
2. Use Family Sharing or set Screen Time locally. Pick a private four-digit passcode distinct from device unlock. Keep recovery with the parent.
   - [26](https://support.apple.com/guide/iphone/iph272b4c4bd/26/ios/26) — Settings → Screen Time → (for family, child → Manage Screen Time) → Lock Screen Time Settings.
   - [27](https://support.apple.com/en-us/126533) — Settings → Family → child (locally, Settings → Screen Time) → Passcode & Management → Lock Screen Time Settings.
3. Return to the child's settings and block **Deleting Apps**.
   - [26](https://support.apple.com/guide/iphone/iph3ff83f3b1/26/ios/26) — Screen Time → child if applicable → Content & Privacy Restrictions → turn on → iTunes & App Store Purchases → Deleting Apps → Don't Allow.
   - [27](https://support.apple.com/guide/child-safety/jymj24zqwaek/27/web/1.0) — Family → child or [local Screen Time](https://support.apple.com/en-us/126807) → Apps & Websites → Restrictions → Deleting Apps → Blocked.
4. Verify Delete App is unavailable and changing the rule requires the passcode.

**Inferred** — Neither Apple’s [change controls](https://support.apple.com/guide/child-safety/block-or-allow-access-and-changes-to-features-nzglr8yl0hwv/web) nor [ManagedSettingsStore](https://developer.apple.com/documentation/managedsettings/managedsettingsstore) documents a lock on VPN edits, disconnect, On Demand changes, VPN deletion or adding certificates/profiles.

**Confirmed** — [Family Controls](https://developer.apple.com/documentation/familycontrols) requires the entitlement and authorization. Child authorization (15+) requires a Family Sharing parent/guardian and protects the authorized app itself. [Explicit .child and .individual](https://developer.apple.com/documentation/familycontrols/authorizationcenter/requestauthorization%28for%3A%29) arrived in [16](https://developer.apple.com/videos/play/wwdc2022/110336/). `.individual` is revocable self-approval with no implicit deletion protection. [denyAppRemoval](https://developer.apple.com/documentation/managedsettings/applicationsettings/denyappremoval-swift.property) (15+) covers all apps. **Unknown** — Apple specifies no child-only requirement for that rule. Verify its effect under `.individual`.

**Confirmed in source** — Under `PURELINE_SCREEN_TIME`, locking and restoring request `.child` and set that rule in `pureline.removal`. Unlock clears the rule without revoking authorization. [Screen Check](../iosapp/ScreenCheck/ScreenCheckCover.swift) uses a separate store, requesting `.child` while locked and `.individual` otherwise. The [test target](../iosapp/project.screentime.yml) lacks the VPN extension.

## Supervised setup

1. **Back up and separately sync/export important data.** Prepare a new or erased device [before activation](https://support.apple.com/guide/apple-configurator-mac/apd9e4f64088/mac). [Configurator backups](https://support.apple.com/guide/apple-configurator-mac/cadeb2baa11/mac) from unsupervised devices require an unsupervised target. Set up as new. A [supervised backup restored to the original device](https://support.apple.com/guide/apple-configurator-mac/cadbf9b585/mac) retains supervision and [profiles](https://support.apple.com/guide/apple-configurator-mac/cadbf9b61c/mac).
2. [Turn off Find My](https://support.apple.com/guide/icloud/remove-devices-and-items-from-find-my-mmdc23b125f6/1.0) with the owning account before erasing. Erasure alone doesn't clear [Activation Lock](https://support.apple.com/en-us/108794). Under supervision Apple [disallows it by default](https://support.apple.com/guide/deployment/depf4ab94ef1/web). No MDM bypass code here.
3. Connect by USB to a parent-controlled [Mac](https://support.apple.com/guide/apple-configurator-mac/cadbf9a73b/mac) (Configurator 2.21 needs macOS 15.7+). The [iPhone app](https://apps.apple.com/us/app/apple-configurator/id1588794674) adds devices to school/business organizations. **Inferred** — it cannot replace the Mac here.
4. Select the device → [Actions → Prepare](https://support.apple.com/guide/apple-configurator-mac/cad99bc2a859/mac) → Manual Configuration → Supervise devices. Skip school/business and Shared iPad. Choose **Do not enroll in Device Management**, skip account sign-in, name the organization, choose and safeguard a supervision identity. Prepare, finish setup and verify supervision in Settings → General → About.
5. Complete ordinary step 1. Screen Time is optional. In Mac Terminal, run `python3 iosapp/managed_profile.py` from this checkout. Approve the Mac administrator prompt for a temporary RAM volume and enter a unique removal password twice. **The temporary unsigned profile contains the plaintext password.** Never copy or share it. The script neither prints nor persists it. Configurator and device backups may keep copies.
6. In Configurator select only this device → [Actions → Add → Profiles](https://support.apple.com/guide/apple-configurator-mac/cadb67fcd4f/mac). Use Command-Shift-G with the displayed path. Add the profile. After success press Return in Terminal to discard it. Check deletion and Settings erase are blocked. Start profile removal, verify the password prompt and cancel.

### What Configurator can install

**Confirmed** — Apple's [Restrictions payload](https://developer.apple.com/documentation/devicemanagement/restrictions) (`com.apple.applicationaccess`) allows manual installation. [Apple's schema](https://github.com/apple/device-management/blob/release/mdm/profiles/com.apple.applicationaccess.yaml) confirms all five restrictions require supervision. Apple permits all seven settings below on a supervised single-user device without MDM.

| Setting | Effect | Generated |
|---|---|---|
| `allowAppRemoval=false` | Disables removal of apps device-wide | Yes |
| `allowEraseContentAndSettings=false` | Disables the Settings erase command only | Yes |
| `allowUIConfigurationProfileInstallation=false` | Blocks interactive profile and certificate installs, including certificate repair | No |
| `allowEnablingRestrictions=false` | Turns off existing Screen Time and prevents enabling it | No |
| `allowVPNCreation=false` | On 18+, blocks creation by users and unmanaged apps. Managed apps can still create VPNs | No |
| [Top-level PayloadRemovalDisallowed=true](https://developer.apple.com/documentation/devicemanagement/toplevel) | Prevents user removal without the password exception | Yes |
| [com.apple.profileRemovalPassword](https://developer.apple.com/documentation/devicemanagement/profileremovalpassword) | Supplies that exception via `RemovalPassword` for this profile only | Yes |

**Inferred** — Treat a user-installed Pureline as [unmanaged](https://support.apple.com/guide/deployment/dep575bfed86/web) even under supervision. Blocking creation risks join and recreation. **Unknown** — For a pre-existing app VPN, Apple leaves disconnect, On Demand edits, deletion and Pureline repair saves unspecified.

**Confirmed in source** — [PurelineVPNCoordinator](../iosapp/WireGuardIntegration/App/PurelineVPNCoordinator.swift) blocks in-app disconnect and replacement while locked. While running, the lock checks every five seconds. [PurelineVPNSystem](../iosapp/WireGuardIntegration/App/PurelineVPNSystem.swift) attempts repair via preference saves and reloads (Connect on any interface). A deleted VPN stays missing.

## Parent recovery

- **Pureline** — Unlock with the [filtering code](../iosapp/WireGuardIntegration/App/Join/PurelineCodeLock.swift). After five failures, waits start at one minute and double up to one hour. If forgotten, have the account manager remove this device. Reopen online. Only verified removal (matching HTTPS 401) unlocks without the code.
- **Screen Time** — Set Deleting Apps back to Allow/Allowed. [Reset a forgotten passcode](https://support.apple.com/en-us/102677) using the original recovery account or the family organizer's/guardian's device. Child authorization may separately protect Pureline.
- **Profile** — Settings → General → VPN & Device Management → Pureline Restrictions → [Remove Profile](https://support.apple.com/guide/personal-safety/ips327569a75/web) → enter its password. If forgotten, select the device on the supervising Mac → [Actions → Remove → Profiles](https://support.apple.com/guide/apple-configurator-mac/cadb67fcd4f/mac). Supervision stays.
- **End supervision (erases data)** — Back up and export first. In Configurator choose [Actions → Advanced → Erase All Content and Settings](https://support.apple.com/guide/apple-configurator-mac/cad8cb745a89/mac). Set up as new to avoid restoring supervision.

## VPN proposal only

**Confirmed** — A manually installable [VPN payload](https://developer.apple.com/documentation/devicemanagement/vpn) can lock [Connect On Demand](https://developer.apple.com/documentation/devicemanagement/vpn/vpn-data.dictionary) for its own configuration (14+). [Always On](https://support.apple.com/guide/deployment/depae3d361d0/web) requires IKEv2. WireGuard has no such guarantee.
[Apple's schema](https://github.com/apple/device-management/blob/release/mdm/profiles/com.apple.vpn.managed.yaml) allows manual installation of the VPN payload, without supervision,
and says `OnDemandUserOverrideDisabled` disables the Connect On Demand toggle for its configuration. **Inferred** — with On Demand fixed on and a catch-all
Connect rule, a VPN switched off by hand should come back with the next traffic. **Unknown** — whether it really does; this is the first thing to test,
because it would make a managed iPad worth recommending.

### [Proposed integration](DECISIONS.md#2026-12-27-open-proposal--protecting-pureline-outside-the-app) · inferred, unimplemented

1. Add `com.apple.vpn.managed` to a protected profile with `UserDefinedName=Pureline`, `VPNType=VPN`, `VPNSubType=com.davidpovarsky.pureline`. In its `VPN` dictionary set `ProviderBundleIdentifier=com.davidpovarsky.pureline.PacketTunnel`, `ProviderType=packet-tunnel`, `RemoteAddress` to the peer host, `IncludeAllNetworks=1`, `ExcludeLocalNetworks=0`, `OnDemandEnabled=1`, `OnDemandUserOverrideDisabled=1`, [catch-all](https://developer.apple.com/documentation/devicemanagement/vpn/vpn-data.dictionary/ondemandruleselement) `OnDemandRules=[{"Action":"Connect"}]`. Routing flags do not lock switches.
2. Put `purelineTransport=wireguardRemote`, Boolean `routesIPv6` and a new opaque `purelineProfileID` in the payload’s `VendorConfig`. Change join to bind that ID to the validated WireGuard source in the [shared Keychain](../iosapp/WireGuardIntegration/Shared/PurelineWGKeychain.swift) before activation. Omit `AuthPassword`, keys, tokens and persistent references.
3. Match the [profile manager](https://developer.apple.com/documentation/networkextension/netunnelprovidermanager) by provider, mode and ID. Retire the app-created duplicate. Leave profile writes, On Demand and deletion to Configurator. In [the tunnel](../iosapp/WireGuardIntegration/Extension/PurelineWireGuardTunnel.swift), resolve the ID from `providerConfiguration` for this path. Keep `passwordReference` for ordinary installs. Verify mode, peer, routes and containment before starting. Reject missing credentials. Coordinate profile removal with unlock, key rotation and verified account removal to avoid reconnect loops.

**Unknown — test on spare 26 and 27 devices.** Check generation, install, wrong/right password, recovery, updates, offload, child authorization after unlock and certificate removal/trust. Separately try the VPN creation restriction after joining, then edit, disconnect, delete, save and rejoin. For the proposal verify VendorConfig mapping, unattended start without an auth prompt, switches, competing VPNs, reboot before first unlock and filtering across network changes with the app closed.
