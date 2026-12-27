# Changes

Every fix, addition or adjustment is written here in the same commit: what was, what changed, why, and what must not be
broken. Read the entries about an area before changing it. Nothing listed here is undone without the owner's approval.
Newest first. Bigger choices and rejected alternatives: `docs/DECISIONS.md`.

## 2026-12-27 — Keep UDP selection errors out of diagnostics tracebacks (NOT live)

- **Was** a second exception while reporting a UDP selection failure exposed the original error in the traceback.
- **Changed** `server/pureline-smart-compat/network_policy.py` keeps the local count and tolerates a failed report
  after installing the denial layer. Preserve the client close without forwarding or logging packet details.
- **Test** `test_quic_policy.py` makes selection and reporting fail together and checks the count and close.

## 2026-12-27 — Count HTTP fallback traffic by IP family and exclude unopened connections (NOT live)

- **Was** transport v3 grouped IPv4 and IPv6 HTTP traffic as unknown. Two local replies could also look
  like upstream reuse because mitmproxy assigns an ID before opening the connection.
- **Changed** use the client family for HTTP requests and responses and the actual peer family for upstream
  reuse in `server/pureline-smart-compat/transport_diagnostics_v3.py`. Skip reuse counts without a peer.
- **Must not break** keep connection IDs in memory only. Never persist addresses or request and response data.
- **Tests** `test_quic_policy.py` checks local replies, first and repeated responses, and anonymous H2 counts.

## 2026-12-27 — Keep QUIC refusal independent of diagnostics and stage the current helper (NOT live)

- **Was** an exception while preparing or recording the reply skipped the client close. Even a previous
  diagnostics file containing a JSON list stopped replies. Staging inherited the previous helper unchanged.
- **Changed** `pureline_quic_fallback.py` closes even on builder failure, sends a valid refusal before
  telemetry and records only fixed outcomes and IP family. Transport v3 recovers from a non-object snapshot.
  `stage_candidate.py` copies the reviewed helper alongside the WireGuard lifecycle code before hashing.
- **Must not break** at most one bounded reply, no upstream traffic or raw error data, newer epochs protected.
- **Tests** `test_quic_policy.py` injects both failures and a damaged snapshot. `test_stage_candidate.py`
  verifies stale helper replacement and its manifest digest.

## 2026-12-27 — Close UDP on transport selection failures (NOT live)

- **Was** mitmproxy continued after an addon exception with a partially selected layer, including raw UDP.
- **Changed** `server/pureline-smart-compat/network_policy.py` installs a denying layer before reporting an
  interrupted UDP selection, including failure to create the QUIC refusal layer.
- **Must not break** no origin open or forwarding on failure. Preserve normal DNS, TCP and QUIC selection.
- **Tests** `test_quic_policy.py` interrupts raw selection and refusal setup, then runs the built-in selector.

## 2026-12-27 — Judge the pictures of QuickTime movies (NOT live)

- **Was** every QuickTime movie, such as a .mov from an iPhone, passed the app video gate without a single check.
  An .mp4 written with the same inner format did too.
- **Changed** take a track's kind only from the label directly under its media box. Refuse a movie without a video
  track when one of its tracks has an unknown kind, holds a picture format or has a video header. Beside a video track,
  such a track doesn't stop the movie: players don't show it, and some iPhone movies have one.
- **Why** QuickTime has a second label of the same name that describes the data source. It overwrote "video", so the
  gate saw a file without pictures.
- **Now refused** QuickTime movies the gate can't filter, which used to pass unchecked: ProRes HQ, Motion JPEG, PNG,
  JPEG 2000, Animation, uncompressed, and movies with two video tracks.
- **Must not break** sound, timecode and allowed pictures stay byte for byte.
- **Still open** a jump inside a sound-only MP4 is refused once its start has played, as since v23. Three drafts that
  allowed it let some pictures through unchecked, so it is fixed separately.
- **Tests** H.264 and HEVC, table at the end, at the start and fragmented, under both names: all pictures hidden when
  denied, the file unchanged when allowed. Rotated pictures too. A movie whose video label is unknown, empty or
  says sound is refused, and a movie with sound only still plays.

## 2026-12-27 — Join app management to v26-family on live v24-muse (NOT live)

- **Was** the reviewed app changes used an older staging script and described a return to v23.
- **Changed** stage ten site files with both reviewed Caddy blocks and check ticket cancellation through Caddy.
  Size the interrupted-write fixture from the actual blocks to keep its 4096-byte boundary and torn neighbor.
  Exercise the signed-in household and both app scopes across a return to `cbc7861` and a second upgrade.
- **Why** the approval page, join service and public routes must switch together. The previous service ignores
  app permissions and leave rules but still applies `none`. Report affected person IDs to the owner before returning.
- **Known limit** a recent sign-in proves only that the browser was connected recently, not that the parent is there.
  The README, the app contract and `docs/DECISIONS.md` now say so. Do not describe it as proof of the parent.
- **Must not break** keep both databases, invited sign-in and the v24-muse to v26-family pair. Never use
  `5e83032` as a base or return target. A one-device session must never grant family access.

## 2026-12-27: Manage the family from the Pureline app (NOT live)

Area: `server/pureline-devices/`, the accounts Caddy block, release staging and the app contract.

- **Was:** family management required the website. The operator alone could change levels and per-person app choices.
- **Changed (version 2):** the first draft gave a child's device ten minutes of family access and
  started the clock at exchange. Limit it to that enrolled device and start all clocks at callback.
  Parents use a separate 30-day family session on their own device. Require a recent sign-in to
  switch filtering off, allow free removal or remove a device. Share the registry with the website.
  A separate handoff cookie supports checking, confirming and cancelling without signing out the website.
  Both buttons now name the permission shown so a second sign-in cannot replace it under an open page.
  Require recent sign-in for codes at `none` or `free` and changes to app `open` or `null`. Count
  connection sessions from callback using their ten-minute lifetime. Keep missing handoffs out of
  the shared approval budget and wait up to 250 ms for a proxy slot during bursts.
- **Why:** the owner approved management in the app. A short session alone did not protect the rest of
  the family. Isolate invalid exchanges and bound proxy waits so junk traffic cannot exhaust real
  exchanges or take device workers. Reserve capacity for family requests and preserve four device slots.
- **Must not break:** keep approvals on the website, recheck ownership, spend a ticket on bad proof,
  revoke sessions on closure and keep v23 (`104912a`) able to open both databases. Check levels at
  rollback because `none` stays unfiltered. Never roll back to `5e83032`, which gives one-device
  tokens family access. Ship the matching confirmation page with these routes.
- **Tests:** `test_accounts` covers iTorah, approval and expiry boundaries, scoped access, ownership
  changes, limits, worker admission, the Caddy block and a v23 upgrade and restart. Added stale
  buttons, strict JSON, 120 anonymous attempts, code and choice freshness, delayed callbacks,
  reversed clocks and five simultaneous lists. Checked PUT and DELETE bodies through Caddy. Also ran
  `test_devices`, `test_app_release` and local Caddy. All 23
  `check_site.cjs` checks passed. They cover the confirmation page with a second sign-in in the same browser,
  “כניסה מחדש” in the windows that remove a device, allow free removal or give a code, and the website's new
  “יציאה מכל המכשירים”, which the app points to when it cannot end its own sign-in.

## 2026-12-27 — Put the family accounts release on top of the live v24-muse (NOT live)

- **Was** the accounts release was prepared as `v24-family` on v23. The Muse fix went live first as v24-muse,
  since 21:05 UTC from `cbc7861`, so the Muse entry below that says "NOT live" is live.
- **Changed** the pair is now `20261227-v24-muse` to `20261227-v26-family`, and the switch tests build the previous
  release from `cbc7861`. The number 25 is kept for the app video fix, which goes out before this one.
  The README now lists two known limits of a return and a required copy of the shared Caddyfile before a switch.
- **Why** a return must restore what really serves. The independent review still says HOLD for the two limits. Both need
  a damaged private state file, and closing them would need another recovery mechanism with its own faults.
- **Must not break** keep both address lists and policy revision 2026122702, the account options, `--signups invited`
  and both databases. Do not drop the outside copy of the Caddyfile while the first limit exists.

## 2026-12-27 — Release pair v23-video to v24-muse

- **Was** v23-video, live since 19:42 UTC from `104912a`, so the app video entries below that say "NOT live" are live.
  **Changed** the release pair and the switch tests now start from v23. Nothing else in the release tools differs.
- **Why** the Muse fix must go out alone, with a return to v23.
- **Must not break** keep the account options, `--signups invited`, both databases, the engine and the address lists.
  The family accounts release comes after this one and must be put on top of it.

## 2026-12-27 — Let the Muse app connect (NOT live)

- **Was** Meta's Muse agent (`com.facebook.hatch`) never connected. It closes silently after our certificate on
  `hatch-api.meta.ai` (94 refusals in a day) and `hatch.metaaivm.com` (21). Neither was listed. `meta.ai` is also barred
  from the automatic rule and from owner approval.
- **Changed** list these two exact addresses as adaptive, under a new app `muse` with its own open and block choice.
- **Why** a listed address opens on the device that refused the certificate, and nowhere else.
- **Must not break** do not widen this to `meta.ai` or `metaaivm.com`. Meta's picture, video, web and chat addresses stay
  filtered. Pictures that Muse sends through these two addresses pass unfiltered. `hatch.metaaivm.com` must not
  also be in `/etc/pureline-approved-addresses.json`: an approval that repeats a listed rule makes the whole file invalid.
- **Reach** an opening belongs to the device, not to the app. The learning key is the address and the device only, as for
  every adaptive address, so a browser on that device also gets these two addresses unfiltered: for an hour after a first
  silent close, for a day after a repeat or a certificate alert, and always while the app's choice is "open".
- **On activation** revision 2026122702 ends every learned opening at once. Other apps that refuse the certificate may
  fail once and then reconnect.
- **Sources** checked 2026-12-27. Android `com.facebook.aura`: Meta names it in `https://muse.ai/.well-known/assetlinks.json`,
  and Google Play lists it as "Muse from Meta" by Meta Platforms, Inc. iPhone `com.facebook.hatch`: Apple's lookup
  (`https://itunes.apple.com/lookup?bundleId=com.facebook.hatch`) gives "Muse from Meta", Meta Platforms, Inc., App Store id 6760173601.
- **Tests** `test_muse_opens_only_its_two_addresses_on_the_device_that_refused` in `test_tls_catalog.py`.

## 2026-12-27 — v23 is live: app video

- **Was** v22-accounts. **Changed** v23-video serves since 19:42 UTC from `104912a`. The app video entries below that
  say "NOT live" are live with it. The Caddy rollback fix and v24-family are not.
- **Why** the owner approved it. It is meant to end the stalls on X, and it hides pictures v22 could return unchecked.
- **Must not break** the next release starts from `104912a` and keeps the account options, `--signups invited` and
  both databases. Read the gateway's `unsupported_` and `stopped_` counts before loosening what it refuses.

## 2026-12-27 — Assemble v24-family after v23-video (NOT live)

- **Was** the switch fixture created a household with the candidate's schema and sign-in behavior.
  It could not show whether the previous release would read both databases after migration.
- **Changed** pair `20261227-v24-family` with `20261227-v23-video`, refresh the five reviewed site
  and Caddy hashes, and build the household with v23 modules from `104912a`. Exercise each release's
  own account and registry code during upgrade, return and a second upgrade.
- **Why** v24 numbers waiting requests and adds leave rules. Existing people start free, new people
  require approval and an explicit choice must survive a return.
- **Must not break** preserve every previous column and row, both session types, waiting requests,
  choices, device addresses, video pairing and shared files with accounts enabled or disabled.
- **Tests** compare both databases across manual and automatic returns. Through the staged service,
  a connected supervised device gets HTTP 403 `needs_approval` and remains enrolled.

## 2026-12-27 — Restore a changed public Caddy block on a full disk (NOT live)

- **Was** rollback could restore all four services but leave the new accounts block in place when
  the disk had no room for another pair of Caddyfile backups.
- **Changed** read back and verify both complete images before the first stop. Reuse them in either
  direction by renaming the synced hash file. Record the written prefix when undoing a torn switch.
- **Why** a return can itself be interrupted. The next run needs to prove exactly which bytes belong
  to the switch without allocating new recovery files.
- **Must not break** preserve the bind-mounted inode, neighboring sites, foreign edits and unchanged
  blocks. Restore the filter and join first, then validate before reloading Caddy.
- **Tests** change the accounts block, exhaust space at each switch step, damage saved images, edit
  the shared file, interrupt both writes and retry recovery.
- **Recovery** publish a refreshed, verified pair through one atomic pointer change. Before compensating, verify the
  exact partial bytes and record the reversal by renaming the intent. Leave v22 and v23 attempts to their
  own saved helpers. Under the nonblocking Caddy lock, check the marked block and GET `/v1/account`
  (401 with accounts, 404 without) and keep the lock through the success record and active pointer change.
- **Free space** a release now refuses to begin with less than 500 MB free where it writes. Do not lower it to get
  a release through: a disk that fills up during the switch is what makes a return hard.
- **Regression tests** exit processes at refresh boundaries and partway through compensation, preserve
  an edit that ignores the lock, and race the manual installer against activation and both return paths.
- **Pending writes** a whole join block can hide a torn neighboring site. Accept only a complete saved
  image or an exact interrupted write. With unexplained bytes or missing or damaged evidence, stop and
  name the files. After manual review and repair of the entire file, `confirm-checked-file` checks the
  block and validates under lock, saves a private copy and retires the intent without editing the file.
  Test both sides of the block, interrupted growth, stale tails, damaged backups and explicit confirmation.
- **Pair selection** losing `caddy-current` could hide a pending write and lose a neighboring site.
  Select the original pair explicitly before starting the first refresh. One reader verifies the selector,
  marker and both images. Never fall back to the original after a refresh. Even if the helper fails, name
  the selector, shared file and candidate images and explain how to review, confirm and resume.
- **Completed return** once the active pointer moves, a failed directory sync needs only `sync`.
  The completed return cannot be replayed.

## 2026-12-27 — Serve fragmented app video only from a proven start (NOT live)

- **Was** an empty fragment map could make the gateway read compressed picture bytes as a box header.
  Even a judge denying every picture could then receive no calls while a player decoded 24 original frames.
- **Changed** cache only complete direct lists. Continue past a box ending exactly at the probe boundary.
  Widen listed ranges before judging. For unlisted ranges, walk the headers from the start up to a real fragment
  header before sending bytes, with at most eight extra reads of up to 24 bytes each.
- **Why** seeing initialization or a previous range does not identify a picture's boundaries. Only the start needs
  proof: from a real start the cleaner knows every picture and hides one that the end of the range cuts. Checking
  the end too refused safe requests: six fragments at once and the two-byte probe players send first.
- **Must not break** keep whole files, movie sample tables, exact HLS and DASH segments, several fragments in one
  range and short first probes working. Return an empty 502 for a start inside a picture without a list,
  including sequential unlisted reads that split a picture.
- **Tests** decode the middle fragment with all pictures denied, including retries, a nested list, no list,
  65,536 bytes of padding and a short read ending between boxes. Refuse a cut first picture without a list.
  Keep the first 1 KB readable when it ends inside a regular movie header.

## 2026-12-27 — Read long fragment lists in full (NOT live)

- **Was** the fix for cut index reads took every list over 64 KB for a cut one and refused it each time, so fragmented
  videos of about an hour and a half and more stopped playing. A large box before the list, or a list of lists, did the same.
- **Changed** fetch the whole declared list, up to the 32 MB limit of the movie header, and step over large boxes before it.
- **Why** a long direct list can be complete. A list of lists gives no usable media offsets on its own.
- **Must not break** a cut, nested or oversized list and an exhausted probe leave the address unmapped and retryable.
- **Tests** lists of 3, 5,458, 5,459 and 20,000 parts, with and without a 70 KB box before them, cut once and then whole.

## 2026-12-27 — Test the video switch from the live accounts release (NOT live)

- **Was** the switch tests still built v21, so they stopped before exercising the v22-accounts to v23-video switch.
- **Changed** pin the previous release to `LIVE_COMMIT` in `test_app_release.py`. Use its units, join service,
  Caddy blocks and active rollback attempt. Start with invited accounts enabled by default and also test accounts off.
- **Why** the live join unit and public block changed after activation. Returning must restore that installed mode.
- **Must not break** keep both databases, sessions, public key path, household choices and refused addresses.
  Each gate must load its own gateway and cleaner together.
- **Tests** check both modes after switching, after a manual return and after a timer failure forces automatic return.
  Check that the previous attempt stays intact and becomes active again.

## 2026-12-27 — v22 is live: parent accounts, invited only

- **Was** v21 with manual households only. **Changed** v22-accounts serves since 17:57 UTC, with iTorah a45e1c0. The account
  options are in the join unit and the accounts block is in the shared Caddyfile. Everything below marked "NOT live" that
  belongs to accounts, the website or the release tools is live with it. The video entries are not, until v23.
- **Why** the owner approved parent sign-in for people they approve.
- **Must not break** `--signups invited` stays until the owner decides otherwise. A release from here on must keep the
  account options and the accounts block, and a return must leave both databases in place.

## 2026-12-27 — Retry unresolved filter units during a return (NOT live)

- **Was** a single status timeout or a late systemd job could leave the proxy down until a manual retry.
  A proxy already checked could exit cleanly during a relay restart and stay down.
  Validating even an unchanged Caddyfile needed temporary disk space.
- **Changed** retry unreadable status and revisit each pending filter unit within the existing return budget.
  Recheck the whole filter until a full pass needs no restart. While waiting for choices, restart a missing
  proxy and let a running one finish loading. Pipe the proposed bytes directly to Caddy for validation.
- **Why** systemd leaves a clean exit alone with `Restart=on-failure`. A busy manager can still finish a job,
  and a full disk need not prevent validation.
- **Must not break** stop on a confirmed wrong owner. Keep healthy processes running and finish the filter
  before public work. Preserve the shared file checks and the 30-second validation limit.
- **Tests** time out each status query in turn on automatic and manual returns, finish a job at second 182,
  exhaust the reserve on repeated start failures and refuse temporary files during validation.
  Simulate a clean proxy exit during an eight-second relay restart and during enrollment, plus slow loading.

## 2026-12-27 — Bring the filter back before enrollment and refresh (NOT live)

- **Was** a pending catalogue job, a stuck join stop, a damaged spare copy or a full disk could leave
  the proxy down. The relay could answer from memory while the GPU slept. Slow starts multiplied across retries.
- **Changed** warm the engine with a checked image through the running relay. Give activation 180 seconds
  of a shared 600-second budget and retry a quick start failure once. Report elapsed time and account for
  each unit's own outstanding job. Restore the proxy, relay and gate first from any copy matching the plan.
  Reserve the recovery marker before switching and report failed progress writes at the end.
- **Why** the previous filter can serve while a separate repair is still needed.
- **Must not break** verify health, enrollment, both routes and the timer before finishing. Keep the active
  attempt available for a retry after any failed service or public step.
- **Tests** delay a failed proxy start for fourteen polls, hold catalogue and join jobs, lose a join
  executable, damage different unit copies, exhaust storage and simulate 115-second relay starts in both directions.

## 2026-12-27 — Check persistent paths and reviewed website bytes (NOT live)

- **Was** the saved and loaded proxy could agree on a different state path. Staging accepted stale pages
  and empty scripts or blocks. The manual installer tried to import a helper missing from a v21 backup.
- **Changed** require the openings and refused-list paths under `tls-state`. Check the account site's eight
  files and both Caddy blocks against `site.sha256` before replacing a staged tree and again before sealing it.
  Explain why a v21 attempt must keep its plain block.
- **Why** preserve existing address decisions and publish only the reviewed pages and routes.
- **Must not break** keep the plain block unchanged and allow releases without accounts to stage as before.
- **Tests** change each state path, remove or alter assets, empty an optional block and run the installer
  against both generations of rollback folder.

## 2026-12-27 — Check both releases before stopping enrollment (NOT live)

- **Was** receipts and a release name in a drop-in could hide an unusable fallback, pending unit edits or a
  join unit that would enable accounts or write to a different registry.
- **Changed** check disk, loaded units, jobs, running commands, executables, both file maps and both verifiers.
  Use the tested environment for the candidate and the previous unit's interpreter for the return. Check the
  relay app and engine, join arguments, registry and marked block. Validate the complete proposed file through Docker.
- **Why** the first failed check must leave the working services alone.
- **Must not break** keep v21 plain. A manual account switch on v22 still permits a direct return.
- **Tests** inject stale commands, overrides, missing binaries, changed files, bad receipts or verifiers,
  mismatched relay apps, join options, registry, port and Caddy failures before the first stop.

## 2026-12-27 — Recheck the running filter on every return (NOT live)

- **Was** a late stop could outlive its client, start limits could block a recovery and saved progress could
  outlast the process, unit file or timer it described.
- **Changed** require a dedicated transient switch unit. Bound manager calls, wait for queued jobs, reset
  failed starts and retry with a pause. Sync installed files and directories before recording progress.
  Reconcile the plan with the machine on every retry. Check full proxy health, engine, gate and timer before completion.
  Staging, environment changes and environment undo take the same nonblocking lock and refuse unfinished switches.
- **Why** choices alone can remain available during a picture outage. A progress report cannot establish readiness.
- **Must not break** keep enrollment available with its matching proxy and recover public routing independently.
  The device README gives the command to resume through `rollback/active` after a lost terminal.
- **Tests** inject a delayed job, lost PID, failed starts, bad health, lost timer flags, missing or broken
  progress, a reverted unit, lock contention and unfinished attempts.

## 2026-12-27 — Repair only a proven interrupted Caddy write (NOT live)

- **Was** interruption after an in-place write and before truncate could leave duplicate markers and a neighbor's
  old suffix. The manual installer could replace unknown marked bytes.
- **Changed** save the complete private before and after images and their hashes in the attempt before writing.
  Accept a torn write only when the new prefix and old suffix reproduce every byte. Recheck the inode and bytes
  around validation and reload. The manual installer refuses foreign marked content.
- **Why** the single-file bind mount has to retain its inode.
- **Must not break** a foreign edit stops the public step alone. Never guess which bytes belong to another site.
- **Tests** interrupt a prefix and a full write before truncate, change a neighboring byte, damage a saved image
  and edit the file during validation.

## 2026-12-27 — Restore the filter before the public address (NOT live)

- **Was** a changed Caddy block, a held lock or a damaged saved block could leave the failed release running.
- **Changed** restore the gate, relay, proxy and join first. Check the saved block and shared file in the separate
  `restore public` step. Record failure in `recovery.json` and resume with the same rollback command after repair.
  Standalone `close` also restores join before it reads the saved block or takes the shared lock.
- **Why** v21 can serve enrollment behind either block while the account pages are unavailable.
- **Must not break** refuse unknown bytes, keep activation preflight and avoid restarting healthy services on retry.
- **Tests** inject each fault during automatic rollback, manual rollback and close. Check local service recovery,
  saved progress and unchanged process IDs when the public step resumes.

## 2026-12-27 — Give Caddy time to validate and reload (NOT live)

- **Was** a loaded host could exceed the 12 second Docker limit. The manual installer had no Docker deadline.
- **Changed** allow 30 seconds per Docker call in both installers, 75 per public restore and 1,300 for opening
  choices, including both sets of route checks. Bound daemon reload at 30 seconds and join restart at 90.
- **Why** an outer timeout must leave time for all wrapped operations and retry sleeps.
- **Must not break** keep lock acquisition nonblocking and verify the previous bytes before a manual recovery reload.
- **Tests** check the Docker limits and both enclosing budgets. Allow 105 seconds for the manual installer test
  including its possible third Docker call.

## 2026-12-27 — Assemble v22 accounts after v21 refused addresses (NOT live)

- **Was** the release tools still targeted v21 and allowed a stale join unit from before v20.
- **Changed** set the release pair in `release_names.py`, require the previous join path and stage the account site
  and both Caddy blocks together. An ordinary v21 upgrade keeps the plain block and leaves accounts off.
- **Why** the owner can enable accounts later and return to v21 from either mode without editing the rollback unit.
- **Must not break** keep the same picture engine, filter and video code, address lists, persisted openings and
  refused addresses. Keep both databases when returning to v21.
- **Tests** use the v21 parser and block from `38ae8e5` and the assembled account files. Enable accounts by hand,
  roll back with them on or after switching them off, and check the previous proxy's address state.

## 2026-12-27 — Prepare enrollment for a return to v21 (NOT live)

- **Was** activation changed the join path but kept arguments that could prevent the previous service from starting.
- **Changed** read both releases' argument declarations before stopping services. Keep compatible options and prepare
  a checked rollback unit. For each unit select its release's accounts block only when the accounts database,
  public origin and client ID all have values. Stop on unreadable parser declarations and recheck recovery inputs.
- **Why** accounts can be enabled by hand after the first switch. Editing the active unit cannot repair a saved unit.
- **Must not break** keep enrollment paired with its proxy, retain supported settings and leave both databases in place.
- **Tests** use the actual parsers and blocks at `38ae8e5` and `6871f1d`, enable accounts by hand, upgrade,
  disable them and roll back twice. Also cover partial options, unreadable declarations and damaged backups.

## 2026-12-27 — Preserve neighboring Caddy sites during a switch (NOT live)

- **Was** text conversion changed other sites' line endings and an edit during service checks could be overwritten.
- **Changed** splice the marked bytes, lock the open file and compare its contents and inode immediately before writing.
  Accept only the plain and accounts blocks shipped by either release. Refuse an unknown block before switching
  services. Take the same nonblocking lock as the manual installer and hold it through validation and reload.
- **Why** several projects share the bind-mounted file. A manual change of account mode is a normal operation.
- **Must not break** keep every byte outside the markers and restore the original bytes after a short write.
- **Tests** cover mixed line endings, non-text bytes, concurrent edits, both directions of lock contention with
  `open_join.sh`, all four recognized blocks, a foreign edit and a short write.

## 2026-12-27 — Stage the website and release paths from source (NOT live)

- **Was** staging inherited the previous website and release names were repeated across scripts, units and configuration.
- **Changed** require all three account modules, eight public assets and `Caddyfile.accounts.block` together.
  Never inherit the optional block, even on a release without accounts. Render the staged configuration,
  catalogue unit and checks from the pair in `server/pureline-smart-compat/release_names.py`. Environment switches use the staged checks.
- **Why** a partial checkout must fail instead of shipping stale files or using another release's paths.
- **Must not break** releases without accounts need no website. Recovery uses the names saved with each attempt.
- **Tests** change the release name, drop each required file, exclude stale and private files and verify manifest hashes.

## 2026-12-27: Restarts stay within iTorah's limit, and a refused question is asked again (NOT live)

Area: `server/pureline-devices/` (`service.py`, `account_http.py`, `provider.py`).

- **Was:** every start asked iTorah about deleted accounts at once, with a fresh budget of 28 questions. With about
  5,000 accounts, three starts in a minute passed iTorah's 60 per minute. The refused batch waited for a later pass,
  because the saved place had already moved behind it.
- **Changed:** the first round starts 60 seconds after the service does. A question answered with 429, or not sent because
  three requests were already running, puts the saved place back, so the next round starts with it.
- **Why:** a new process can't know how many questions the one before it asked in the last minute.
- **Must not break:** wait a minute before every round, the first included. Any other failure still moves on, so a
  batch that always fails can't keep the others waiting. Putting the place back must not write down a deleted account.
- **Tests:** `test_accounts` restarts five times over 5,017 accounts, and covers the refused batch and the 429 answer.
  `test_devices` now also checks that a removed device is cut off when reading the handshakes fails; that code was right.

## 2026-12-27: The iTorah test follows the sign-in page's host

Area: `server/pureline-devices/test_accounts.py`. Test only.

- **Was:** `test_itorah_loopback` expected iTorah's sign-in page on `api.itorah.pp.ua`. iTorah f5c2e9d moved it to
  `mcp.itorah.pp.ua`, because Google returns only there, and the test failed.
- **Changed:** the test stays on the host iTorah answers with. It passes before and after that change.
- **Must not break:** Pureline still starts sign-in, checks tokens and asks about deleted accounts on `api.itorah.pp.ua`.

## 2026-12-27: Let the family set device removal per person (NOT released)

Area: `server/pureline-devices/` and `deploy/pureline-devices-join/Caddyfile.accounts.block`.

- **Was:** only the server operator could change the rule.
- **Changed:** the family website asks before turning on “הסרת מכשירים בלי אישור”. `GET /v1/account` shows
  each person's `leave`. `PUT /v1/account/people/ID` sets it to `free` or `approval` immediately.
- **Why:** the family can allow a person to remove their own devices without changing anyone else's rule.
- **Must not break:** existing people stay `free` on upgrade. New people start with `approval`. A connection
  session cannot see or change the rule. Keep both databases usable by `e56239b`.
- **Tests:** `test_accounts` covers the API, connected devices in the local trial, family boundaries, routes
  and rollback. `check_site.cjs` walks the switch: cancelling and a refusal move nothing. `test_devices` and `test_app_release` cover removal and release checks.

## 2026-12-27: The owner approves new accounts on the website (NOT live)

Area: `server/pureline-devices/site/`, `account_http.py`, `check_site.cjs`, `deploy/pureline-devices-join/Caddyfile.accounts.block`.

- **Was:** somebody had to run a command on the server for every new account, and could not tell who was asking.
- **Changed:** a person who waits sees the number of the request. The owner's page lists the waiting requests, and approves or refuses each after a question.
  When the sign-in is older than ten minutes the page asks to sign in again. The proxy lets `POST /v1/account/requests/NUMBER` through.
- **Must not break:** the page takes the number only from the server's cookie, never from the address. A link with a number could make somebody pass on a
  stranger's request. Another account's earlier number is cleared. Nobody but the owner gets the list.
- **Tests:** the walk `a stranger's request is approved by its number`, `test_login_binding_replay_failure_and_cancellation`,
  `test_exact_proxy_routes_and_staging`.

## 2026-12-27: Let the family owner answer account requests (NOT live)

Area: `server/pureline-devices/` (accounts, HTTP, management, local trial and tests).

- **Was:** only the command line could approve a request. A full waiting list evicted the oldest entry.
- **Changed:** give each request a stable four-digit number and 30 days. Refuse new entries at 256 so
  later arrivals cannot displace earlier ones. The command line selects one owner. An ordinary owner
  session can list requests and, within ten minutes of sign-in, approve a new empty family or dismiss.
- **Must not break:** recheck ownership and session age in the transaction that consumes the unique row
  ID. Disabling or closing clears ownership. Numbers grant nothing. Keep other replies and v21 behavior
  unchanged. Upgrade the accounts file in place and keep it writable by `e56239b`.
- **Tests:** `test_accounts` covers expiry, collisions, competing decisions, ownership changes, deletion,
  rollback through the old program and accounts-off replies. `check_accounts.py --identity PATH` supports
  separate browser sessions for the owner and a waiting stranger.

## 2026-12-27: Make the family browser walks independent of machine speed (NOT live)

Area: `server/pureline-devices/` (`check_site.cjs`, `check_accounts.py`).

- **Was:** all 17 walks started together. Short codes could expire before enrollment, and fixed sleeps
  could end before a response was handled, a device was marked as joined or keyboard focus returned.
- **Changed:** run up to three walks at once. Control the browser and trial registry clocks, hold replies
  and tunnel completion until released, and wait for refresh, registration and focus events.
- **Must not break:** use browser requests confined to the trial origin. Check real code lifetimes, device
  references and enrollment results, including a tunnel failure after the page has shown “connecting”.
- **Tests:** `check_site.cjs` checks the delayed six-second code just before and at expiry, enrollment in
  the last second of a three-second code, and the one-minute wait with successful and failed refreshes.

## 2026-12-27: Resume deletion checks before iTorah's limit (NOT live)

Area: `server/pureline-devices/` (`account_http.py`, `accounts.py`, `test_accounts.py`, `README.md`).

- **Was:** iTorah could reject question 61 on every pass, leaving the last of 3,001 accounts open indefinitely.
- **Changed:** stop normally after 28 questions of up to 50 accounts, counting both sides of the wrap together.
  Two rounds and a repeated question after a restart fit within 60 per rolling minute. When the last subject
  is deleted, save its predecessor so the next round still starts at the right place.
- **Must not break:** keep the saved position across restarts and advance past a failing batch. Only real errors
  start failure logging. A deleted identity must still be forgotten.
- **Tests:** `test_deleted_account_beyond_the_provider_limit` checks all 3,001 subjects and the last session
  against a rolling limit across unaligned minutes. `test_a_batch_that_fails_keeps_nobody_else_waiting` checks failure fairness.

## 2026-12-27: Deleting an iTorah account closes the family's management (NOT live)

Area: `server/pureline-devices/` (`provider.py`, `accounts.py`, `account_http.py`, `service.py`, `manage.py`, `README.md`).

- **Was:** after an iTorah account was deleted, a browser that was already signed in could manage the family for up to 30 days, also add people.
- **Changed:** every minute the join service asks iTorah which accounts were deleted. It then ends their sessions, cancels unused codes and forgets the identity.
  `manage.py ... accounts ... reopen CUSTOMER WAITING` gives a closed or disabled family to an account that waits for approval. `--public-key` is now required,
  because this answer and every sign-in are checked against iTorah's signature.
- **Why:** the owner decided to fix this before the first activation. Asking, instead of iTorah calling here and retrying, needs no secret, no queue, and can't
  slow or stop a deletion there.
- **Must not break:** the family's people, levels, app settings and devices don't change, so filtering goes on. No new account gets an old family by itself. Only a
  complete, signed answer to this very question closes anything; an error, a 404 or silence changes nothing. iTorah reports recorded deletions, never
  accounts that are only missing (a restored backup), and a sign-in or approval during the question postpones closing. A batch that keeps failing must not
  keep other accounts from being asked about, also after a restart (table `asked` in the accounts file).
- **Tests:** `test_deleted_account_closes_the_family_until_reopened`, `test_a_batch_that_fails_keeps_nobody_else_waiting`,
  `test_a_change_since_the_question_closes_nothing`, `test_gone_accounts`, `test_itorah_loopback` (the real iTorah program, a real deletion).

## 2026-12-27: Nothing after the code is spent can end in a false "connected" (NOT live)

Area: `server/pureline-devices/` (`service.py`, `registry.py`, `site/`, `check_accounts.py`, `check_site.cjs`).

- **Was:** the server's own key was read after the device had joined and was marked as joined. If that failed, the app got an error, the website said
  "connected", and the device's key stayed taken. An expired code stayed on the screen when refreshes failed or the computer slept. A join of about 11 seconds
  made the website offer a new code. The marks were kept forever.
- **Changed:** the server's key is read and checked before a code is spent, and kept. If that fails, only joining fails and the code stays good; everything
  else keeps working, also with accounts off. A device is marked only after its answer was sent, and removed again if the
  answer couldn't be sent. The page hides the code at its end by itself, counting from before the question was sent and with the larger of two clocks. While
  the server is still connecting a device it says so, for up to a minute. A mark is deleted a day after its device joined.
- **Why:** the fourth and fifth reviews before release.
- **Must not break:** no step that can fail may come between spending the code and the answer, except the tunnel, whose failure removes the device.
  With accounts off the replies stay those of v21.
- **Tests:** `test_nothing_can_fail_silently_after_the_code_is_spent`, `test_marks_of_finished_joining_are_forgotten`, and walks for a slow join, a failed one, one
  that never ends, a lost connection and a sleeping computer. `test_service_runs_without_the_servers_key` starts the real program.

## 2026-12-27: Only a device that finished joining counts as connected (NOT live)

Area: `server/pureline-devices/` (`registry.py`, `service.py`, `accounts.py`, `site/account.js`, `check_accounts.py`, `check_site.cjs`).

- **Was:** the website concluded success from a code that was gone and a new device. If the shown code failed on the server while another one worked, it
  still said "connected". The countdown used the visitor's clock, so a wrong clock hid a good code or showed a wrong time.
- **Changed:** after a device has joined completely, the server notes which code it used, as the non-secret `ref`. The website reports success only for a
  device with the shown code's `ref`; otherwise it shows the updated list and offers a new code. The server sends the seconds left (`left`) and the page
  counts them without the clock. This replaces the server time (`now`) of the entry below.
- **Why:** the third review before release.
- **Must not break:** the note is a separate table, `joined`, made only when accounts are turned on. Version 1 of the file stays, and v21 opens it, joins and
  removes devices as before. The note is written after the tunnel accepted the device, and a failure to write it never undoes the joining.
- **Tests:** `test_device_names_the_code_that_finished_joining`, `test_registry_file_is_untouched_until_accounts_are_on`, the v21 test, and walks with real short
  codes, a failing tunnel and clocks a day off. The walks read the real server's answers.

## 2026-12-27: A full queue keeps waiting devices, and an expired code is not called used (NOT live)

Area: `server/pureline-devices/` (`service.py`, `accounts.py`, `site/account.js`, `README.md`).

- **Was:** with 32 requests waiting, any newcomer pushed out the oldest one, even a complete device request, and a visitor was then refused as well. A code
  that expired between two refreshes was reported as used if another device had joined. After a refresh, closing a window lost the keyboard's place.
- **Changed:** expired requests leave first. Only an unfinished request makes room, and never for a visitor. The family list carries the server's time (`now`),
  so a missing code counts as used only before its expiry. The keyboard returns to the same person's button, or to "add" when that button is gone.
- **Why:** the second review before release.
- **Must not break:** a complete device request that was accepted is never dropped for a newcomer. The shipped numbers are 16 places, 4 of them for devices, and
  32 waiting.
- **Tests:** `test_shipped_places_and_full_queue` with the real numbers, and two more walks in `check_site.cjs`.

## 2026-12-27: A late answer cannot show one person's code under another's name (NOT live)

Area: `server/pureline-devices/site/`, `server/pureline-devices/check_site.cjs`.

- **Was:** the website checked only that some window was open. After moving quickly from one person to another, the first person's code could appear under
  the second one's name. Any new device counted as success, long names widened the page, and the removal window started on the confirm button.
- **Changed:** every window has its own mark, and an answer for an earlier window changes nothing. Success is shown only when this very code was used: the
  server lists a non-secret `ref` for each open code. Names wrap and keep their own direction. Removal starts on "Cancel".
- **Why:** a review before release. A wrong code joins a child's device with another person's level.
- **Must not break:** check the mark after every wait, also on failure and before touching buttons.
- **Tests:** `node check_site.cjs` with `PLAYWRIGHT` set. Six deliberate faults were each caught.

## 2026-12-27: Reserve device workers and bound sign-in waits (NOT live)

- Slow visitors and callbacks could tie up unbounded join threads. The listener caps workers before dispatch, keeps four slots for complete device requests and gives each incoming request ten seconds from acceptance.
- Socket inactivity timeouts allowed slow token replies to run indefinitely. Limit iTorah exchanges to three and stop and reap the exchange process after five seconds including lookup, connection and reads.
- Preserve v21 device responses, local-only binding, the fixed provider endpoint and the no-logging rule. Loopback tests cover stalled visitors, concurrent device operations, worker admission and elapsed deadlines.

## 2026-12-27: Recover failed join block installations (NOT live)

- A failed Docker command could leave rejected bytes in the shared file. The installer locks the existing inode, validates through stdin, checks for edits and explicitly verifies and reloads the prior bytes on failure.
- Preserve neighboring sites and edits by other writers. Recovery must never hide an installation failure. Local shell tests inspect reload inputs, file bytes, inode and exit status with a Docker stand-in.

## 2026-12-27: Keep v21 behavior by default and identify outstanding account codes (NOT live)

- The disabled join service changed replies and limited existing customers. It now uses v21 routing, headers and unlimited enrollment until accounts are enabled. Stage both blocks and opt in to account routes with `open_join.sh accounts`.
- A different enrollment could appear to spend the displayed code. The account API now returns a reference and lists unspent, unexpired references per person for parents.
- Preserve the v21 block byte for byte, manual households, the transactional last-slot check, device session privacy, registry version 1 and the 4,096-byte JSON boundary. Tests load the deployed v21 reader and writer.

## 2026-12-27: The family's website for the account sign-in (NOT live)

Area: `server/pureline-devices/site/`.

- **Was:** no Pureline website existed. People and codes were made by hand on the server.
- **Changed:** `/` signs in with an iTorah account, shows the family, adds a person, connects a device with a QR code or a short code, and removes a
  device. `/connect` is opened by an app and asks whose device it is. `/join` is what a scanned QR code opens.
- **Why:** owner request: connect with iTorah accounts, end to end.
- **Must not break:** the code in a QR link stays after the `#`, so it never reaches a server log, and `/join` clears it from the address. A device never
  stays signed in to the parent's account. No outside scripts, fonts or pictures. A child's device needs no account.
- **Tests:** walked in Chromium with the real iTorah server code and the real join service, both local with made-up accounts: sign-in, waiting for approval,
  QR joining, joining through the account, cancelling, two separate families, removal and sign-out. The QR drawing was read back by an independent reader.

## 2026-12-27: Stage the sign-in service and restrict public join routes (NOT live)

Area: `deploy/pureline-devices-join/`, `server/pureline-smart-compat/stage_candidate.py` and device release tests.

- **Was:** staging copied only the v21 join modules. The public block lacked the website and account routes and the installer could only append.
- **Changed:** stage the account modules and available website, restrict forwarding by method and path, replace the marked block with backup and validation, and suppress access and upstream error logging of callback queries.
- **Why:** the join service needs the right files and a private callback on its existing origin.
- **Must not break:** preserve other sites and activation rollback. Enabling accounts still requires explicit join arguments.
- **Tests:** `RoutingTest`, `test_app_release`, local Caddy validation, loopback route and outage checks and shell syntax. The installer was not run.

## 2026-12-27: Accept the identity-only iTorah token response (NOT live)

Area: `server/pureline-devices/`.

- **Was:** the first integration expected a refresh grant and revocation endpoint, which would reject every valid iTorah Pureline response.
- **Changed:** accept one identity token response, require matching scope and lifetime, reject any refresh token and make no revocation request. Document the owner registration and browser flow.
- **Why:** the Pureline service at iTorah commit `90aa9f5` grants sign-in only. This supersedes the refresh handling in the initial provider entry below.
- **Must not break:** keep the real issuer, resource, subject forms, S256 and optional Ed25519 verification.
- **Tests:** `ProviderTest` and the opt-in `BrowserTest.test_itorah_loopback` exercise the response rules and a real local approval through session creation.

## 2026-12-27: Add cookie-only parent and device sign-in (NOT live)

Area: `server/pureline-devices/` and `docs/PLATFORM_APPS.md`.

- **Was:** a new device required a manually supplied code.
- **Changed:** add opt-in parent and one-device browser sign-in, family JSON routes, an allowlist for the three pages and their assets, and a temporary loopback trial.
- **Why:** a parent can choose a person and hand the app one join code. A child can receive a QR without a parent login.
- **Must not break:** accounts stay off by default. Only a cookie authorizes family operations. A device session cannot list or remove devices, sign out others or create a second code.
- **Tests:** `BrowserTest` covers both paths, origin, isolation, expiry, failures, replay, races, rollback and static paths. Chromium exercised the website in a separate worktree.

## 2026-12-27: Link Pureline accounts to existing households (NOT live)

Area: `server/pureline-devices/`.

- **Was:** a person and their devices could only be managed by hand.
- **Changed:** link an opaque customer account to identities and expiring cookie sessions in separate SQLite storage. Add invitations, moves, disabling and transactional limits for account households.
- **Why:** a parent can connect one device without leaving family management access behind.
- **Must not break:** keep manual households unlimited, preserve existing filtering and leave the v21 registry schema alone.
- **Tests:** `StoreTest` checks concurrent limits, invitation and session handling, moves and the original v21 reader and writer.

## 2026-12-27: Verify iTorah sign-in for Pureline (NOT live)

Area: `server/pureline-devices/provider.py`.

- **Was:** Pureline had no way to verify a parent's iTorah sign-in.
- **Changed:** exchange the one-use code directly with iTorah, revoke its refresh grant and validate the access claims. Check Ed25519 too when configured.
- **Why:** only a verified provider and subject belong in the account mapping.
- **Must not break:** keep the destination fixed and never keep a provider token.
- **Tests:** `ProviderTest` covers the forms, response limits, refusal, claims and optional signature.

## 2026-12-27: A child's device cannot leave Pureline by itself (NOT live)

Area: `server/pureline-devices/` (`registry.py`, `service.py`, `tunnel.py`, `manage.py`), `docs/PLATFORM_APPS.md`.

- **Was:** any device could remove itself from the account with its own token, also a child's.
- **Changed:** each person has a rule, `approval` or `free`. With `approval` the server answers 403 `needs_approval`, and only removal from the
  account counts as the parent's approval. New people start with `approval`. People who already exist stay `free` until
  `manage.py leave PERSON approval`. `GET /v1/device` tells the app the rule in `leave`.
- **Why:** owner's decision that removal needs the parent's password.
- **Must not break:** an app that could not finish joining may still remove itself, as long as its tunnel never connected. A `free` device leaves
  also when WireGuard cannot be read. The registry stays at version 1, so v21 can open it after going back. Joining answers as before.
- **Tests:** `test_devices.py`. `check_devices.py` and `check_live.py` check both rules on a real tunnel; not run yet.

## 2026-12-27: Know the addresses before taking the first connection (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/network_policy.py`.

- **Was:** while preparing v21 the start-up work moved to a thread. Connections then arrived before the first DNS answers,
  and hosts that pass unopened, ChatGPT's among them, were refused right after every restart. Never live.
- **Changed:** start-up holds the event loop again until the first answers are in, as in v20.
- **Must not break:** do not move `start()` off the loop unless connections are held some other way.
- **Tests:** `StartUp` in `test_app_connections.py`; the staged suite's ChatGPT probes found it.

## 2026-12-27 — Recover the v21 services together (live since 2026-12-27, v21)

- **Was** a failed join or catalogue stop could leave the proxy and relay on different releases.
- **Changed** pause enrollment before switching the set. Verify running processes and the proxy manifest before reopening enrollment. Recover scheduling separately.
- **Why** the relay must serve the engine the proxy expects. Catalogue availability is independent of enrollment.
- **Must not break** leave a working set alone if join cannot pause. Report unfinished scheduling work.
- **Tests** fail individual activation and recovery steps, including failed stops before and after taking effect, and check running versions before retry.

## 2026-12-27 — Resume only the active v21 attempt (live since 2026-12-27, v21)

- **Was** an obsolete rollback could stop a later release. Retrying a failed public probe interrupted local enrollment.
- **Changed** serialize both paths, publish one active attempt before switching services, verify restore inputs and reuse completed steps.
- **Why** a saved backup can outlive the release it recovered.
- **Must not break** a partial attempt remains resumable with its printed command. Healthy processes keep their PIDs.
- **Tests** cover lock contention, damaged backups, reactivation, a later release, completed attempts, retry after a relay exit and public-only retry.

## 2026-12-27 — Retry removal of resolved refusals (live since 2026-12-27, v21)

- **Was** a failed file replacement could leave a resolved host listed after the suppression window ended.
- **Changed** keep outstanding deletions in bounded memory until the private file is updated.
- **Why** a successful handshake resolves a pending report even during a disk outage.
- **Must not break** retain unrelated refusals and keep successful visits off disk.
- **Tests** fail replacement, advance more than a day and verify only the unrelated row survives.

## 2026-12-27 — Recheck verdict cache disk space during bursts (live since 2026-12-27, v21)

- **Was** optional writes could continue for a minute after disk space ran low.
- **Changed** also sample before the next write after 64 MiB of records or allocation growth and after a disk-full error.
- **Why** a burst can consume the remaining headroom between timed samples.
- **Must not break** continue reads and keep space checks on the disk worker.
- **Tests** cross the volume threshold and simulate both OS and SQLite disk-full errors with a readable cached verdict.

## 2026-12-27 — Apply the outer name policy to TLS connections with ECH (live since 2026-12-27, v21)

- **Was** the presence of ECH forced inspection even after a listed app refused the certificate.
- **Changed** v21 uses the visible name with or without ECH. This supersedes the earlier inspection rule below.
- **Why** ordinary clients can send a dummy GREASE extension that looks like real ECH.
- **Must not break** keep per-device refusal learning, DNS binding, app blocks and deny rules.
- **Tests** use a GREASE ClientHello before and after refusal, on another device and at an unrelated address.

## 2026-12-27 — Exclude shared ECH cover names from approvals (live since 2026-12-27, v21)

- **Was** an owner could approve `cloudflare-ech.com` as a company.
- **Changed** reserve that domain and ECH-labelled names across approvals, family rules, suffixes and catalogue updates.
- **Why** many unrelated sites may share one public cover name.
- **Must not break** deny rules still win. Ordinary names such as `tech` remain eligible.
- **Tests** check direct and inherited rules, subdomains, case, a final dot and the TLS routing hook.

## 2026-12-27 — Keep encrypted client names on the inspection path (live since 2026-12-27, v21)

- **Was** an ECH outer name could reuse an opening for that name.
- **Changed** send ECH ClientHello messages through normal TLS inspection even for a known outer name.
- **Why** the visible name cannot establish which inner host the connection requests.
- **Must not break** keep deny rules, per-device learning, DNS binding and UDP 443 rejection.
- **Tests** real TLS and QUIC inputs, synthetic ECH extension, missing and mismatched SNI, case, final dot and HTTP/2.

## 2026-12-27 — Prepare a complete rollback point for each v21 attempt (live since 2026-12-27, v21)

- **Was** retries reused the first join backup and recovery allocated files after stopping services.
- **Changed** save a fresh checked database copy, Caddy block and units, stage restores beside their targets and sync the completion marker last.
- **Why** an interrupted preparation or intervening configuration edit could leave an unusable rollback.
- **Must not break** keep the last complete attempt, the Caddy bind mount, other sites and current enrollment data.
- **Tests** failed staging, missing marker, short Caddy write, intervening edit and repeated activation.

## 2026-12-27 — Recover v20 services independently (live since 2026-12-27, v21)

- **Was** one failed restart or public check could skip other local work and leave v21 scheduling active.
- **Changed** pause enrollment and refresh first, restore unit files and flags, reload systemd and verify running releases. Record each result and print a resume command on incomplete recovery.
- **Why** local recovery must continue through independent failures.
- **Must not break** only start v20 enrollment beside the matching v20 proxy, including when the original join unit was stale.
- **Tests** fake loaded and running services, disabled and absent gates, individual failures, manifest mismatch and resumed rollback.

## 2026-12-27 — Check enrollment on both sides of the switch (live since 2026-12-27, v21)

- **Was** app routes could pass with the public enrollment route missing.
- **Changed** check the shipped Caddy expression and require the service's 400 bad_public_key response locally and publicly after both switches.
- **Why** the app route alone cannot prove a new device can reach the join handler.
- **Must not break** the probe cannot consume a code or change peers.
- **Tests** missing routes, wrong error bodies, loopback service and fake activation and rollback.

## 2026-12-27 — Verify every picture engine answer (live since 2026-12-27, v21)

- **Was** an uncached video frame could observe a changed engine while the pool kept an old allow.
- **Changed** check the release app and staged fingerprint, observe each reply in its own slot, invalidate remembered decisions and reject stale work.
- **Why** the first picture after a change must use the current engine.
- **Must not break** frames stay uncached and independent of image slots. Preserve the strict relay health response.
- **Tests** frame between picture requests, late reply, app and fingerprint mismatches, relay identity and activation.

## 2026-12-27 — Keep only unresolved refusals for fourteen days (live since 2026-12-27, v21)

- **Was** the private queue kept names and successful-use flags for thirty days. Failed writes lost pending changes.
- **Changed** remove successful hosts and legacy flags, suppress all devices for a day in memory, retry bounded batches and expire idle rows. Remove explicit probe names from receipts.
- **Why** the owner needs candidates for app review without a record of successful visits.
- **Must not break** no device identifiers on disk and no automatic approvals.
- **Tests** cross-device success, legacy cleanup, idle expiry, failed replacement and retry.

## 2026-12-27 — Bound saved openings across clock changes and concurrent writes (live since 2026-12-27, v21)

- **Was** absolute expiry could extend a short opening and a stale process could overwrite a newer snapshot.
- **Changed** authenticate the save time and remaining seconds, reject reversed clocks and excess lifetimes, and compare snapshots under the directory lock.
- **Why** an opening must never gain time on reload or erase newer learning.
- **Must not break** preserve per-device identity, authenticated policy binding and safe handling of unknown formats.
- **Tests** independent wall changes, both lifetime ceilings, same-format writers and tampered files.

## 2026-12-27 — Reject incomplete reviewed catalogue answers (live since 2026-12-27, v21)

- **Was** one application could disappear behind an apparently healthy aggregate count.
- **Changed** validate DNS syntax before exclusions and reject loss of any previously represented application.
- **Why** malformed answers must leave the last good file intact.
- **Must not break** keep the reviewed-only feed, intentional exclusions and global change limits.
- **Tests** whitespace and excluded-only replacements, byte-for-byte fallback and owner status.

## 2026-12-27 — Repair obsolete approvals from the owner tool (live since 2026-12-27, v21)

- **Was** a policy conflict disabled list and withdraw, and equivalent DNS spellings failed.
- **Changed** validate file structure independently for repair, show conflicts and normalize ASCII case and one root dot.
- **Why** owners need to remove obsolete entries after upgrades.
- **Must not break** the proxy rejects the entire conflicting file. Use ASCII IDN labels and reject malformed input.
- **Tests** mixed approvals, conflicting rules, withdrawal, case, dots and IDN input.

## 2026-12-27 — Narrow reviewed company families (live since 2026-12-27, v21)

- **Was** sixteen broad company rules could include public pages, shared material or shops, or lacked sufficient confidence.
- **Changed** keep family expansion only for Apple, Anthropic, Tailscale, Capital One, myQ and Kolide. Exclude the removed domains from blanket approval.
- **Why** reviewed service endpoints do not justify trusting every new subdomain.
- **Must not break** preserve individual reviewed rules, app blocks and media exclusions.
- **Tests** check each removed family and per-device isolation for the retained families.

## 2026-12-27 — Reuse unchanged enrollment identities (live since 2026-12-27, v21)

- **Was** every registry change recomputed identities for all devices.
- **Changed** reuse the identity for an unchanged row and token digest in both registry layouts.
- **Why** reduce work during synchronous refreshes.
- **Must not break** an address or row reused by another device cannot inherit an opening.
- **Tests** count identity calculations across choice changes and test address reuse.

## 2026-12-27 — Reserve free space while reading cached verdicts (live since 2026-12-27, v21)

- **Was** row totals omitted SQLite allocation and optional writes continued under disk pressure.
- **Changed** count allocated database, WAL and shared memory bytes, set a journal size limit and sample free space on the worker at most once per minute.
- **Why** below 700 MiB free, keep reads available and skip optional writes.
- **Must not break** avoid blocking proxy requests or reviving expired verdicts.
- **Tests** measured files, low-space startup, suppressed inserts and touches, continued reads and recovery.

## 2026-12-27: Ask again for every failed picture of a looping video (live since 2026-12-27, v21)

Area: `server/pureline-video/video_guard.js`.

- **Was:** one player kept only one failed picture for a later try. When a second one failed meanwhile, or the loop was at
  another moment at the time of the check, it was forgotten and the video stayed covered.
- **Changed:** up to eight failed pictures wait their turn, one request at a time, five seconds apart, only while the video
  is near the screen. A new source or removal clears them. With more than eight failures the rest stays covered, as before.
- **Do not break:** a missing answer never opens a picture, and no later picture answers for a failed one. `e2e_loop.py`.

## 2026-12-27: Keep TLS learning and owner review across releases (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/` and `server/pureline-devices/`.

- **Was:** the proxy paths for openings, their key and pending refusals included the release name.
- **Changed:** activation creates a proxy-owned 0700 directory at `/srv/pureline-poc/tls-state`.
  The proxy and owner tool share versioned 0600 files there. Flush pending reports on orderly shutdown.
- **Why:** installing a new release should spare devices repeated failures and preserve the owner's queue.
- **Must not break:** rollback leaves all three files untouched. Ignore unknown formats without replacing
  them. Keep expiry, device identity, policy and approval checks.
- **Tests:** activate v21, learn, activate a later release, roll back through v21 and v20, then reactivate.
  Check symlink refusal, incompatible formats and a newer writer replacing the file before shutdown.

## 2026-12-27: Pair v21 with its picture engine and verify the rollback relay (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/`, `server/pureline-devices/` and `server/pureline-siglip2/`.

- **Was:** the joined release had stale documentation and activation did not verify the saved relay path.
- **Changed:** check the previous relay runs from `20261227-v20-gateway` before activation. Document
  the v21 engine `pureline-siglip2-private-t4-svg-20261227` and clear experimental runtime flags.
- **Why:** rollback must select the previous engine through the previous release's own relay.
- **Must not break:** keep production on single-crop FP32 and keep both engine apps separate.
- **Tests:** release identity and rollback fixtures, SigLIP build and input tests, SVG and video suites.

## 2026-12-27: Review company domains once and learn each address separately (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/`.

- **Was:** a new App Store Connect address could only enter the private owner queue. Each address
  required a separate approval.
- **Changed:** add 22 reviewed companies in `company-families.json`. Allow the owner to approve or
  withdraw a two-label company domain. Inspect each eligible subdomain until the same device refuses
  its certificate. Keep existing exact approvals exact.
- **Why:** apps add and rotate service addresses without changing who operates them.
- **Must not break:** filter media, bare company domains and www. Keep shared domains and excluded
  companies out of expansion. Keep app blocks, system services, explicit rules, destination checks
  and per-device learning. Only ChatGPT file addresses share a refusal across hosts.
- **Tests:** `test_tls_catalog.py` covers both App Store Connect names, all reviewed domains, exclusions,
  device isolation, choices and withdrawal. `test_app_connections.py` retains the unlisted privacy check.

## 2026-12-27: Refresh reviewed Cloudflare addresses daily (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/`.

- **Was:** a new service address in the Cloudflare list waited for another shipped snapshot.
- **Changed:** the root updater checks each page and publishes a bounded runtime file atomically.
  The proxy reloads eligible exact hosts in the background. The owner list reports the result and
  new, unreviewed applications. Keep the shipped snapshot as fallback.
- **Why:** follow changes to reviewed apps without giving the proxy the API token.
- **Must not break:** never add a new app or suffix from the feed. Retain the last good file on a
  failed, empty or oversized response, a loss over one third or more than 100 new hosts.
- **Tests:** fake paginated HTTPS responses cover validation, thresholds, unreviewed names, app
  blocks, live reload, removals, unsafe files and fallback. No live API calls.

## 2026-12-27: Install the catalog timer after release checks (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/` and `server/pureline-devices/test_app_release.py`.

- **Was:** activation had no scheduled updater or rollback for its units.
- **Changed:** stage the updater, company data and systemd units. Install and enable the daily timer
  after the proxy and both app-choice probes pass. Save previous units and their active and enabled states.
- **Why:** failed releases must leave the previous installation in control of scheduled work.
- **Must not break:** preserve enrollment recovery and restore or remove both catalog units on rollback.
- **Tests:** fake systemctl and curl cover both previous join releases, absent and existing units,
  early failures, timer failure and standalone rollback. Both units pass local systemd verification.

## 2026-12-27: Keep learned TLS openings across proxy restarts (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/` and `server/pureline-devices/`.

- **Was:** restarting the proxy lost every learned opening. A tunnel address alone could identify a
  different enrollment after a registry restore.
- **Changed:** save up to 512 authenticated, expiring HMAC entries at `PURELINE_OPENINGS_PATH` with a
  separate random key. Bind registered clients to their enrollment as well as their address. Load and
  replace private files off the event loop. Stage the store and set the path in the proxy unit.
- **Why:** a restart should spare the same device another failed request without writing a readable list.
- **Must not break:** current policy, destination and app checks, withdrawal, isolation after removal and
  address reuse. Store no successes or pending refusals. Unsafe or broken files grant nothing.
- **Tests:** `LearnedOpenings`, `Connections` and the activation suite cover restarts, expiry, privacy,
  corruption, file limits, slow storage, enrollment reuse, blocks, changed approvals and unit configuration.

## 2026-12-27: Learn an adaptive TLS refusal on the first clear signal (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/`.

- **Was:** even a certificate alert needed a second failure. A silent close usually needed three.
- **Changed:** a clear client certificate alert opens the route for that device for a day. A first silent
  close after the certificate was sent gives one hour if the device has no recent success. A qualifying
  repeat after that hour can give a day. Count successes even before background DNS returns.
- **Why:** most observed app refusals closed the handshake silently and some apps never retried.
- **Must not break:** a pre-certificate close opens nothing. Keep the stronger rule after success, the
  existing unlisted reporting thresholds, app blocks, destination checks and certificate validation.
- **Tests:** real TLS 1.2 and 1.3 client failure hooks, simulated time, family and device isolation,
  success resets, the protected host catalog and the staged unit checks.

## 2026-12-27: Keep Apple sign-in working with a different cached address (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/`.

- **Was:** v19 closed sign-in connections to `gsa.apple.com` and `gsas.apple.com` when the device
  used an Apple address missing from the proxy's current DNS answers.
- **Changed:** on a DNS miss, only an opaque rule belonging to `apple-private-root` can also pass
  over TCP/443 to a public destination in 17.0.0.0/8. A connected peer must also be in that block
  on port 443. Keep requesting background resolution.
- **Why:** devices can retain an earlier address or receive a different answer from another resolver.
- **Must not break:** Private Relay denials, app choices, other hosts' DNS checks and certificate validation.
  Never add a fallback address to DNS or the learned exception cache.
- **Tests:** `ApplePrivateRoot` in `test_tls_catalog.py` and the staged unit checks cover both reported
  addresses, the service's suffixes, outside peers, transport, other services and Private Relay.

## 2026-12-27: Recognise ChatGPT file refusals across changing upload names (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/tls_compatibility.py` and the staged compatibility checks.

- **Was:** each upload name started over. A successful browser connection could also prevent silent
  refusals from counting on a suffix host for a day. An iPad upload failed certificate verification.
- **Changed:** only the reviewed `oaiusercontent.com` family shares pending refusals, recent successes and
  the one-day exception per device. A success anywhere in the family clears the streak. After a success,
  require five consecutive drops within two minutes. Two certificate alerts still qualify separately.
- **Why:** an app can retry an upload on a different address while a working browser drops spare connections.
- **Must not break:** check each destination against its own DNS binding. Keep ChatGPT blocks, device
  isolation, the normal three-drop threshold before success and all other suffix rules intact.
- **Tests:** `ChatGPTFiles`, `Catalog` and `AppChoices` in `test_tls_catalog.py` cover rotating hosts,
  duplicate connections, browser successes, expiry, DNS, shared domains and blocked devices.

## 2026-12-27: Bound address writes and keep terminal output printable (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/refusal_store.py` and `refused_addresses.py`.

- **Was:** the reader checked file size but writes relied on row limits alone. Command parsing and error
  output could echo input before the host validation used by the listing.
- **Changed:** check encoded size before creating a temporary file. Reject nonprinting command arguments
  before parsing and escape errors before printing them.
- **Why:** keep all writes within the reader's size limit and prevent terminal control characters in output.
- **Must not break:** private atomic replacement, background writes, explicit approval and plain owner output.
- **Tests:** `RefusedAddresses` checks the byte limit, rejected names, output, disk errors and approval isolation.

## 2026-12-27: Keep a private summary of repeated unlisted certificate refusals (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/`.

- **Was:** anonymous totals could identify the company but left the owner unable to review a failing host.
- **Changed:** with `PURELINE_REFUSED_ADDRESSES_PATH` set, save up to 256 date-only host summaries for 30 days.
  Require repeated certificate alerts or five silent drops from one device in two minutes. A successful handshake
  suppresses silent reports from that device for a day. Count distinct devices in memory only.
- **Why:** find possible app failures without collecting routine browsing, identifiers or individual events.
- **Must not break:** listed hosts and blocked choices stay out. Writes are private, atomic and off the connection
  path. Keep names out of health and diagnostics counters. A refusal alone grants nothing.
- **Tests:** `RefusedAddresses` in `test_tls_catalog.py` and the health and diagnostics test in `test_app_connections.py`.

## 2026-12-27: Let the owner approve or withdraw one exact address (live since 2026-12-27, v21)

Area: `server/pureline-smart-compat/refused_addresses.py`, `tls_compatibility.py` and `network_policy.py`.

- **Was:** adding a new adaptive address required a policy release.
- **Changed:** root can list, dismiss, approve or withdraw. The proxy rereads up to 128 trusted approvals and
  forgets learned exceptions on withdrawal. Reject shared domains, protected media and webmail, and existing rules.
- **Why:** let the owner review a name while keeping inspection as the starting point for every device.
- **Must not break:** require the usual DNS binding and each device's own refusals. Devices blocking undecided
  apps stay inspected. A missing or invalid approval file leaves only the reviewed base policy.
- **Tests:** `Catalog` and `RefusedAddresses` exercise protected names, file trust, reload, expiry and isolation.

## 2026-12-27: Keep remembered picture answers valid through engine changes and disk faults (live since 2026-12-27, v21)

Area: `server/pureline-verdict-cache/`, `server/pureline-image-speed/`, and the embedded-picture cache
in `server/pureline-video/video_addon.py`.

- **Was:** after observing a new engine the proxy could still use the previous engine's answer in memory or join
  its unfinished request. Embedded pictures had a separate hour of answers, including incomplete hides. Twenty
  overlapping uploads could make twenty calls. The disk store could revive an expired answer between sweeps,
  keep an unreadable row instead of a fresh answer, or retain a write lock after eviction failed.
- **Changed:** separate ordinary and embedded answers by the engine currently known to the proxy. Ignore a late disk
  hit across a switch and prevent a late worker from restoring the prior engine. Remember only complete decisions with
  a known engine. Serialize simultaneous requests for the same embedded JPEG and check again after waiting.
  Check age on every lookup, discard only the same expired or damaged row and roll back failed trims.
- **Why:** an obsolete allow can show a picture the current engine hides. Repeated work and stuck writes waste
  inspection capacity. An unannounced remote change remains invisible until the proxy learns about it.
- **Must not break:** exact content, MIME and engine separation, encrypted disk format, day 90 hits, failure retries,
  per-device routing, cancellation or the separate uncached video frame path. No likeness matching or level changes.
  The separate two-process startup fix is still on the parts branch.
- **Tests:** `Store` in `test_verdict_store.py`, `Pool` in `test_image_speed.py` and the embedded-picture checks
  in `test_video_addon.py`.

## 2026-12-27: Recover a stalled video check and release decided MP4 pictures sooner (live since 2026-12-27, v21)

Area: `server/pureline-video/` and `server/pureline-video-apps/`.

- A lost frame response could hold a browser slot and a previous live approval indefinitely. Bound the request
  and body read to 25 seconds, resolve canvas errors as unknown and expire a live allow after two refresh intervals.
  An active loop stuck after four failures retries the same snapshot after five seconds. Keep only one delayed
  retry per player. Never clear an unknown group or use a later picture for that retry.
- A short MP4 could wait for the final verdict before sending its first approved picture. At EOF drain only
  prefixes the existing gate has finalized, through the same range writer. Preserve the whole-video path,
  ordering, length, offsets, keyframe and failure rules. A slow engine can still starve an unbuffered player.
- Hidden H.265 slices could carry motion forward. Disable temporal motion prediction in replacements and remove
  its associated fields. Refuse a replacement that cannot fit instead of returning an original slice.
  Preserve visible pictures and keep every successful rewrite the same size.
- Tests include `e2e_check.py` (recovery), `test_gateway.py` (delayed tail), and `test_blank.py` (H.265
  multi-slice motion and size failure). No change to models, levels, cover appearance or the default whole-video rule.

## 2026-12-27: Never read a video header by halves (live since 2026-12-27, v20)

Area: `server/pureline-video-apps/gateway.py`.

- **Was:** the gateway read a segment's header with one read. When the network delivered it in pieces, the video track was
  not recognised, and that segment and those after it went out without a check.
- **Changed:** it reads to the end of the range and refuses an incomplete header.
- **Must not break:** never go back to a single `content.read(n)`. It returns what has arrived, not `n` bytes.
- **Tests:** `test_header_arriving_in_pieces_still_hides` fails on the old code.

## 2026-12-27: Activation moves the join service too (live since 2026-12-27, v20)

Area: `server/pureline-smart-compat/activate_smart_compat.py`.

- **Was:** activating v19 left the join service on v18. It works only beside a proxy of its own release, so new devices
  could not join and the app choices were closed until it was moved by hand.
- **Changed:** `20261227-v20-gateway` introduced moving enrollment with the proxy using `open_choices.py`.
  `20261227-v21-refused` (NOT live) replaces that mechanism with explicit local and public 401 checks and a saved
  rollback unit matching the v20 proxy, even when the original join unit still pointed to v19.
- **Why:** the join service requires the same manifest as the proxy to expose app choices.
- **Must not break:** validate the proxy before switching enrollment. Close choices and pause enrollment
  before restoring the previous proxy. Preserve the registry, network unit and unrelated Caddy sites.
- **Tests:** fake systemctl and curl cover both starting units, failure recovery and standalone rollback.

## 2026-12-27 — Verify the private SigLIP T4 comparison before sending pictures

- **Was** — A same-sized archive with its own matching manifest and two unrelated test app builds could pass. The comparison discarded the model manifest fingerprint and accepted incomplete CUDA provider lists. Its default hourly price was illustrative.
- **Changed** — Pin both input files. Require approved archive positions, an explicit test environment and distinct expected engine hashes for a run. Verify each copy before sending pictures to it, validate row identity, provider consistency and timings, compare the model manifest and typed JSON evidence, and report rejection classes by original position. Use the published T4, two-core and 4 GiB rates with broad EU placement.
- **Why** — A matching result from the wrong builds, data or provider cannot establish parity or throughput.
- **Must not break** — Budget-only mode stays offline. Keep the test-only names, alternating order, original tar positions, score and replacement comparisons, and a nonzero exit even on matching errors. No deployment, relay, cache or filter policy changes.
- **Tests** — Nine offline checks in `test_compare_test_copies.py`, including an end-to-end fake Modal client, wrong builds, evidence identity, selection and pricing. No real GPU calls.

## 2026-12-27 — Keep SigLIP test exports separate and tied to the baseline

- **Was** — A linked experiment directory or reused temporary path could overwrite default files. Prompt refresh could relabel a substituted graph as FP32 and pair retained weights with another revision. Selection accepted experiments with stale prompts or revisions.
- **Changed** — Reject linked build directories, write via fresh temporary files that keep the normal 0644 mode, verify the retained graph against the default manifest, export prompts from its revision and match experimental provenance to the baseline before packaging.
- **Why** — Prevent testing or deploying a different model by mistake.
- **Must not break** — Keep the single-image FP32 default, distinct opt-in experiments, shared hard-linked artifacts, class order, policy and original graph on a prompt refresh.
- **Tests** — `test_batch.ExportTests` covers aliases, retained graph identity and pinned refresh. `test_exact_inputs.Speed` rejects stale exports.

## 2026-12-27 — Check the actual JPEG returned by the blur pipeline

- **Was** — A cache hit was compared with output from the same rewrite path. Returning the original pixels or changing JPEG quality escaped the test.
- **Changed** — Check the MIME and bytes from a nonuniform input against an independently encoded blur.
- **Why** — A correct block decision must still conceal the picture.
- **Must not break** — Keep the existing size-relative blur and quality 80 output.
- **Tests** — `test_blur_encodes_the_filtered_pixels_at_original_quality` fails with either mutation.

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

## 2026-12-27: A photo inside an SVG file could be shown without being judged (NOT live)

Area: `server/pureline-siglip2/downstream/svg_worker.py`.

- **Was:** an allowed SVG is passed on as the original file. Our renderer applies masks by opacity only and skips most filters, so
  it drew a cover that a browser leaves out. Our check saw the cover, and the browser showed the photo beneath it. Seen offline with
  colour squares in four of seven test files, with v18 and v19 code alike. No real page doing this is known.
- **Changed:** a file that holds an embedded photo is always replaced by the drawing that was judged, as blended files already are.
  An icon collection with a photo and a mask or filter is refused.
- **Why:** only what was judged may be shown.
- **Must not break:** drawings without photos stay SVG files. Scripts that ask for SVG still get SVG around the picture. Collections
  without masks and filters are judged as before.
- **Tests:** `test_a_photo_under_a_cover_is_never_passed_on` in `test_svg.py`.

## 2026-12-27: Renew the proxy's revocation list while it runs (live since 2026-12-27, v19)

Area: `server/pureline-smart-compat/pureline_health.py`, `downstream/pureline_addon_candidate.py`.

- **Was:** mitmdump kept serving its startup CRL after it expired five days later.
- **Changed:** on a matching request each process renews its own list with half its lifetime left, before
  mitmproxy answers. Signing runs off the event loop, for two seconds at most, and never twice at once. On failure the old list
  stays in use until a later retry. The list also no longer waits for an image place: in a busy moment a PNG was sent instead of it.
- **Why:** Windows clients that require a current list can refuse every page once it expires.
- **Must not break:** keep the same CA, serial, URL and DER signature format. Windows must see a later
  `thisUpdate` even though mitmproxy keeps CRL number 1000.
- **Tests:** the staged `smart_compat_test_suite.py` runs `test_crl_renewal.py`, which moves the clock,
  checks failure and retry, and fetches the renewed list twice from one loopback mitmdump with a temporary CA.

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

## 2026-12-27 — App video inspection places and anonymous piece timings (NOT live)

- Three gateway checks could hold up playback, and a disconnected request could keep its queued checks alive.
  Admit four across all app videos. Set `PURELINE_VIDEO_PLACES=3` and restart the gateway to restore three.
  Other unrecognized values also select three.
- Keep FIFO. On disconnect, drop queued checks only after the last caller leaves. Sent calls keep their place
  until they finish. Pace the one retry by 500 ms inside that place and skip it when nobody needs the answer.
- Authenticated, origin-free `/health?pieces=1` returns the last 256 media response timings in memory.
  Preserve the ordinary health response, process-local labels and absence of addresses, images and timing logs.
- Keep page ordering, relay limits, idle policy, sample selection, verdict checks, byte order and concealment intact.
  Cover shared work, actual disconnects, timing privacy, restart, missing evidence, partial replies and deadlines
  in `test_gateway.py` and `test_places.py`.

## 2026-12-27 — Keep interrupted reads and denials consistent (NOT live)

- Publish a fragment index only after the read succeeds. Interrupting the probe used to leave a
  cached initialization header marked complete, so a later range could miss the picture check.
  Reject tiny unmapped fragment ranges and retry after an origin error.
- Keep v21 request completion when the optional whole-video rule is enabled. A late denial must
  affect later sections even if the first viewer disconnects. Keep ordinary disconnect cleanup.
- Regression tests in `test_places.py` cover interrupted and failed index reads and a denial after disconnect.

## 2026-12-27 — Count late app-video answers after request cleanup (NOT live)

- With the optional whole-video rule on, the cleaner could lose a refusal when the client left
  before headers, a write failed, the origin reset or cleaning stopped. The next piece could
  then play in full. The gateway now records each sent answer for every distinct video and
  moment waiting on that picture, even after cleanup. Cached answers still count. The rule
  stays off by default. Keep last-viewer cancellation of queued work and the bound on sent calls.
- Added generated MP4, TS and UMP regressions and shared-picture coverage. Relay ordering tests
  now wait for dispatch and queue state. The restart fixture fails one call regardless of pairing.
  Relay scheduling and production retries are unchanged.
- A successful four-byte fragment probe could cache an incomplete header as an empty index.
  Leave it retryable. A follow-up range must still go through the picture check.
- Follow-up kept separate: failed checks retain tasks and tracebacks until replacement or eviction.
  The local probe retained about 3.95 MB after 32 distinct 120 KB failures, below 5 KB after
  clearing the test cache. Future cleanup must preserve a newer check for the same picture.
