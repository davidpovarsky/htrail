# Changes

Every fix, addition or adjustment is written here in the same commit: what was, what changed, why, and what must not be
broken. Read the entries about an area before changing it. Nothing listed here is undone without the owner's approval.
Newest first. Bigger choices and rejected alternatives: `docs/DECISIONS.md`.

## 2026-12-27 — Keep damaged verdict records within the memory limit (not live)

- Lookup and eviction trusted a damaged byte count or raised on a truncated record. The resulting
  undercount let the cache exceed its byte limit.
- `server/pureline-image-speed/downstream/process_pool.py` discards malformed records and recounts
  remaining payload bytes on damage. Preserve oldest-first eviction and all existing limits.
- `test_image_queue.py` checks damaged sizes, missing fields, expiry and payload on lookup and eviction.

## 2026-12-27 — Keep eviction working with the verdict integrity field (not live)

- The preceding in-memory check added a fourth field. Eviction in
  `server/pureline-image-speed/downstream/process_pool.py` still unpacked three, so a full cache
  dropped its oldest entry without crediting its bytes or inserting the next verdict.
- Read the size from the updated record. Preserve oldest-first eviction and accurate byte counts.
- `test_image_queue.py` fills a one-entry cache and checks eviction, reuse and byte accounting.

## 2026-12-27 — Recheck in-memory verdicts before delivery (not live)

- A swapped entry or damaged JSON that still parsed could return an allow for a hidden picture.
  A verdict could also expire while being decoded.
- In `server/pureline-image-speed/downstream/process_pool.py` check the original key, expiry,
  payload size and checksum and recheck age after decoding. Treat a mismatch as a miss.
  Preserve the configured byte, entry and lifetime limits and charge a replacement only once.
- `test_image_queue.py` changes a verdict without changing its length, swaps two entries and
  advances the clock to the expiry boundary during decoding. All three require reinspection.

## 2026-12-27 — Enforce the image subscriber deadline through delivery (not live)

- Hashing ran before the subscriber clock started. A cache decode or a copy of a shared verdict
  could finish after the deadline because the event loop could not interrupt synchronous work.
- `server/pureline-image-speed/downstream/process_pool.py` uses one deadline from before hashing
  through delivery. A late subscriber must not invalidate a timely verdict for others.
- `test_image_queue.py` advances the clock during both delivery paths and checks timely reuse.

## 2026-12-27 — Return untyped response places when a connection leaves (not live)

- `server/pureline-smart-compat/downstream/pureline_addon_candidate.py` removed the disconnected
  client's reservations but kept its untyped flow IDs. Without a later flow callback the extra
  body slots stayed occupied, so unrelated requests could get replacements under load.
- Discard those IDs on disconnect. Keep other connections' reservations and all existing bounds.
- `test_image_admission.py` fills the untyped slots across two connections and checks cleanup.
  It also checks that 10–200 requests across five connections wait before downloading.

## 2026-12-27 — Let new image requests survive a previous cancellation (not live)

- In `server/pureline-image-speed/downstream/process_pool.py` new subscribers could join an inspection
  already being cancelled, so they all received the previous client's cancellation.
- Wait for cleanup within the new subscriber's original deadline and look up shared work again.
  The worker must stay owned during cleanup and one new inspection must serve matching requests.
- `test_image_queue.py` pauses cleanup in a single-slot pool, times out one arrival and checks that
  ten others share one fresh verdict and return the slot.

## 2026-12-27 — Keep the oldest image moving across relay batches (not live)

- A second image too large for the batch spent a turn and moved to the front. With one image per
  batch the oldest could miss every fourth turn until all newer requests finished.
- In `server/pureline-relay-recovery/modal_relay.py` count only jobs accepted into a batch.
  Keep deferred requests in arrival order, newest-wave priority and both batch limits.
- `test_scroll_order.py` checks the first four grants with ten images that fit only one at a time.

## 2026-12-27 — Reuse exact image work and isolate SigLIP speed experiments (not live)

Area covers `server/pureline-siglip2/` and `server/pureline-image-speed/downstream/strong_blur.py`.

- **Was** — A blur or replacement decoded the same image twice. Each detector made extra RGB copies.
  NudeNet could inspect the full frame again as a body crop. The SigLIP export only accepted one crop.
- **Changed** — Reuse the decoded frame for output and successful full-frame NudeNet boxes for identical
  crops within that frame. Build the same detector tensors with fewer copies. Keep the original single-crop FP32
  graph by default. Separate test builds can batch all crops of one picture or use FP16. A comparison tool
  checks two named test copies against the same picture manifest and estimates the cost before any calls.
- **Why** — Extra crops account for most of the measured increase. Batching and FP16 changed scores in
  local trials, so both require an explicit test build and switch. Include the selected files in the engine
  fingerprint to isolate remembered answers. Ignore experimental build directories in Git.
- **Must not break** — Keep crop order, all body and helper scores including `womanBefore` and `nude`,
  distinct per-crop detections, the original policy, failure handling, replacement bytes and the CUDA lock.
  Never share frame data between requests or let an experiment replace the default artifacts.
- **Tests** — `test_exact_inputs.py` compares pinned tensors, rewrite reuse, crop evidence, failure and cache paths,
  packaging and fingerprints. `test_batch.py` checks alignment, isolation, invalid outputs, copy removal and
  export selection. `test_compare_test_copies.py` checks input identity, test-only names, mock transport and
  detection of score, evidence and action changes. Existing SigLIP, fast decode and blur tests also apply.

## 2026-12-27: One script opens the app choices and closes them again (live since 2026-12-27, v18)

Area: `server/pureline-devices/open_choices.py`, `server/pureline-smart-compat/`, `server/pureline-image-speed/`.

- **Was:** the join service and the public address had to be changed by hand after the proxy, and undone by hand before
  a rollback. The live picture worker pool (`process_pool.py`) existed only on the server.
- **Changed:** the script saves the registry, the service unit and our part of the shared web server file, opens the
  service and then the address, checks each step and puts both back on failure. The release's `rollback.py` closes the
  choices first. The worker pool is now in Git, unchanged from the live file, and staged from there.
- **Why:** an older proxy ignores blocks, so a half-open or wrongly ordered change would show a block that does nothing.
- **Must not break:** other projects' parts of the shared web server file, and the order: close first, then roll back.
- **Tests:** `Opening` in `server/pureline-devices/test_app_release.py`.

## 2026-12-27: Keep app choices effective through restores and temporary failures (live since 2026-12-27, v18)

Area: `server/pureline-devices/` and `server/pureline-smart-compat/`.

- **Was:** Gemini backends could learn exceptions despite a block. Replacing the registry left the proxy on
  the old file. Image outages refused app operations, and mail history overflow could deny unrelated providers indefinitely.
- **Changed:** blocked Gemini backends stay inspected. The reader checks the file device and inode and discards
  cached versions on replacement. The join service checks choice readiness on loopback independently of image
  health. Mail overflow remembers addresses, expires after a gap and moves back when space opens. The rollback
  instructions pause enrollment and list devices joined during v16 for owner review.
- **Why:** an acknowledged choice must take effect even during recovery. V16 silently gives new devices the
  `today` default, including those requesting `app_choices`.
- **Must not break:** shared Google services, sign-in, push, installs, updates, captive portals, per-device learning,
  the last readable snapshot, full release checks or blocks on shared mail addresses.
- **Tests:** `test_tls_catalog` covers cached and new exceptions, shared hosts and bounded mail history.
  `test_devices` covers replacement, read failure, recovery and all three app operations. `test_app_connections`
  checks the loopback probe and full release health during a simulated relay outage.

## 2026-12-27: Keep app choices in force with the TestFlight and Gemini rules (live since 2026-12-27, v18)

- **Changed:** the proxy checks the app choice before counting refusals. It keeps the anonymous counters and
  the five-drop rule for eligible hosts. The catalog rejects system entries, including app installation.
- **Why:** repeated drops must never open a blocked app, and a blocked default must never disable system services.
- **Tests:** `AppChoices` in `server/pureline-smart-compat/test_tls_catalog.py` checks both defaults, explicit
  blocks, previously learned exceptions and system routes.

## 2026-12-27: Per-device and family choices for apps that cannot be filtered (live since 2026-12-27, v18)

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

## 2026-12-27: The first pictures in Google Images were visible until the filtered ones arrived (live since 2026-12-27, v17)

Area: `server/pureline-video/image_guard.js`, `video_addon.py`.

- **Was:** Google writes its first 12 pictures into the page and then replaces each with a file. The hiding rule covers
  only pictures written into the page, so it ended at the replacement, while the browser still painted the old picture.
  Seen in Safari on an iPad simulator with a file that arrives late.
- **Changed:** a hidden picture that a file replaces keeps the grey (`data-pureline-waiting`) until the file is loaded,
  decoded, and still the one the page asks for.
- **Must not break:**
  - The mark is set by the page's observer, before the next paint. Setting it later shows the picture again.
  - A file that fails to load removes the mark, so nothing stays grey for ever.
- **Tests:** `handover` and `handover-missing` in `server/pureline-video/e2e_images.py`. Both look at the pixels.

## 2026-12-27: Apps that refuse our certificate were not recognised: TestFlight and Gemini (live since 2026-12-27, v17)

Area: `server/pureline-smart-compat/tls_compatibility.py`, `tls-compatibility.json`, `network_policy.py`.

- **Was:** an app that only drops the connection was ignored for a day if anything on the device, such as Safari, had
  opened the same address. TestFlight's addresses were not listed at all. In the minute TestFlight failed the server
  counted 37 dropped connections and opened none of them. The exact addresses are not known, because none are recorded.
- **Changed:** for one exactly named app address, 5 drops in a row within two minutes count, also after an earlier
  success. TestFlight and app installation pass unopened, and the rest of Apple's store passes after the app refuses.
  The anonymous counters now say why a refusal opened nothing, and whether it was Apple, Google or another company.
- **Why:** Apple's list for networks says that its services fail when inspected. Our owner saw both failures.
- **Must not break:**
  - A whole family of addresses, which may carry pictures, still never opens by drops after a success.
  - Store pictures, film previews and iCloud photos stay filtered.
  - The counters never hold a host name.
- **Tests:** `test_testflight_and_the_app_store_can_install`, `test_an_app_is_recognised_although_the_browser_opened_the_same_address`,
  `test_a_working_browser_that_drops_spare_connections_opens_nothing`, `test_refusals_are_counted_without_host_names`.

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
