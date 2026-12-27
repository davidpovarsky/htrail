# Changes

Every fix, addition or adjustment is written here in the same commit: what was, what changed, why, and what must not be
broken. Read the entries about an area before changing it. Nothing listed here is undone without the owner's approval.
Newest first. Bigger choices and rejected alternatives: `docs/DECISIONS.md`.

## 2026-12-27: Per-device and family choices for apps that cannot be filtered (NOT live)

Area: `server/pureline-devices/`, `server/pureline-smart-compat/` and `deploy/pureline-devices-join/`.

- **Was:** the same compatibility rules opened unreadable traffic for everyone, either immediately or after
  certificate failures.
- **Changed:** a bilingual catalog links apps to reviewed rules. The device token can list apps and set or clear
  that device's choice. Only enrollment with `"app_choices": true` starts unanswered apps blocked. Clearing a choice
  restores the stored device default. A person's choice through `manage.py` takes priority. The proxy ends affected connections
  and keeps the last complete settings if the registry cannot be read.
- **Installed apps:** the catalog now supplies verified Android packages and iOS bundle IDs through `GET /v1/apps`
  so Android can offer to open a matching installed app with the screen check. Omit unverified platforms and
  keep each identifier under one app per platform. These lists do not change traffic rules or choices.
- **Review fixes:** Caddy forwards only the two app operations with the existing body limit. The enrollment
  service checks proxy capability and release identity. A read-only check covers proxy, service and public routes.
  Marked databases refuse missing choice data. Unchanged choices skip writes and only changed owners' choices
  are reread. Shared sign-in hosts stay outside app control. Mail blocks survive DNS rotation and shared bindings.
- **Why:** households can refuse unfiltered traffic while older clients without a choice screen remain usable.
- **Must not break:** existing devices and imported WireGuard routing, level precedence, DNS binding, system services and
  explicit denials. A block must override cached exceptions while keeping adaptive websites filtered.
  V16 cannot enforce blocks. Restore the public routes and enrollment service before rolling the proxy back.
- **Tests:** `test_devices` covers migration, enrollment flags, read failures, isolation, HTTP status codes and
  both identifier lists in the apps response. `test_tls_catalog` covers identifier uniqueness, reviewed rules,
  system services, binding, cache and streams. `test_app_connections`
  checks two defaults in one family, manager precedence, resets, disconnects, mail and levels.
  `test_app_release` checks the public block, mismatched components and credential-free release probes.

## 2026-12-26: Devices divided between several proxy processes (NOT live)

Area: `server/pureline-devices/tunnel.py`, `server/pureline-relay-recovery/modal_relay.py`,
`server/pureline-smart-compat/downstream/pureline_addon_v2.py`.

- **Was:** one proxy process on one processor core for all devices. It was full at 20-25 active readers.
- **Changed:** `tunnel.py --parts N` gives each device, by its address, to one of N processes. The relay's places grow
  with `PURELINE_PARTS`, and `PURELINE_PART` gives each process its own summary file.
- **Why:** more cores did not help as long as there was one process.
- **Must not break:**
  - With one part the network, the relay's limits and the file names are those that run live.
  - A device always stays with the same process. Its level and its closed connections are kept there.
  - Answers carry their part's mark. Without it the kernel drops all of them when `rp_filter` is on.
  - `tear_down` removes every possible part, also after N was changed.
- **Tests:** `PartsTest` in `server/pureline-devices/test_devices.py`; the whole path with `RIG_CHECK=1` in
  `server/pureline-load/rig.py`.

## 2026-12-26: Two proxies starting together kept different keys (NOT live)

Area: `server/pureline-verdict-cache/downstream/verdict_store.py`.

- **Was:** the key file got its name before its content. A second process read it empty, deleted it and made its own, so
  the two could not read each other's saved answers.
- **Changed:** the key is complete before it gets its name, and opening the store is tried again for up to two seconds.
- **Must not break:** a damaged store is still replaced, and a locked or full one still raises an error.
- **Test:** `test_two_proxy_processes_start_together` in `server/pureline-verdict-cache/test_verdict_store.py`. It fails
  on the old code.
