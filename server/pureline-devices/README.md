# Devices and levels

The shared base for the apps on every system, live since release `20261225-v13-devices`. What an app must do: `docs/PLATFORM_APPS.md`. Reasons: `docs/DECISIONS.md`.

- `registry.py`: customers, people, devices and one-time codes (SQLite).
- `tunnel.py`: the WireGuard interface for all devices and its only path, into the proxy.
- `device_addon.py`: applies the level of the device's person; load it before the other proxy add-ons.
- `service.py`: what an app calls, on loopback only.
  - `POST /v1/enroll` with `code`, `public_key`, `name`, `platform` returns the tunnel settings, the public certificate and a `token`.
    The optional boolean `app_choices` sets the device's default at enrollment. True means `block`. False, omission
    and existing devices mean `today`. Other values return 400.
  - `GET /v1/device` and `DELETE /v1/device` with `Authorization: Bearer TOKEN` read the device or request removal.
    GET adds `leave` (NOT live). New people require `approval`. Use `python -B manage.py DATABASE leave PERSON free`
    for an adult's own devices or `leave PERSON approval` for supervision. `list` shows the rule last.
    After a handshake, a supervised device gets 403 `needs_approval` and stays connected. The parent removes it
    with `DELETE /v1/account/devices/ID`. The operator can use `manage.py DATABASE remove DEVICE`.
    The next device request gets 401.
  - `GET /v1/apps` with the same token returns `undecided` and an `apps` array with each effective choice and managed
    flag. A null choice uses `undecided`.
  - `PUT /v1/apps/{id}` with that token and `{"choice":"block"}`, `{"choice":"open"}` or `{"choice":null}` updates
    or clears this device's choice. Returns 200 with the choice, 400 for invalid input, 401 for invalid credentials,
    404 for an unknown app or 409 `managed` when the person has a setting.

For operator-managed app settings use `python -B manage.py DATABASE app PERSON APP block|open|clear`.
Clearing it restores individual device settings. Use the same validated catalog for the join service and
the proxy. The first upgrade creates the choice tables, version counters and triggers in one transaction.
An incomplete marked database requires recovery from an intact backup. Never reset its version or create empty
replacement tables. The proxy can read the original database before that upgrade.

## Parent sign-in

Without any one of `--accounts-db`, `--public` and `--client-id`, account routes and household limits
are off even for previously linked customers. Device removal rules still apply. Unknown routes
return 404 `refused` on loopback for GET, DELETE and PUT, and 400 `bad_request` for POST.
The default public block answers unknown paths with 404. Only account responses add
`Referrer-Policy` and `X-Content-Type-Options`. Keep the registry and accounts file together on
local storage, with separate filenames, default SQLite rollback journals and private permissions.
Back up both while writes are paused. The proxy only needs the registry.

### Enable on an authorized release

1. Stage a new release with both `Caddyfile.block` and `Caddyfile.accounts.block`. Verify it includes
   `accounts.py`, `account_http.py`, `provider.py` and all ten files in `site/` beside `service.py`.
   The switch from `20261227-v24-muse` to `20261227-v26-family` preserves the installed mode.
   With invited sign-in already enabled, keep the existing options, including `--signups invited`.
   Activation selects the accounts block from the new release so the approval page and ticket routes match.
   The join and proxy releases must match. Save the original join unit and Caddy block.
2. In the approved iTorah account release, as its service user with its existing `STATE_DIRECTORY`,
   run `python3 server.py owner-register-pureline https://pureline-130-110-238-163.nip.io/account/callback`.
   Set `ITORAH_PURELINE_CLIENT` to the returned public ID in that service and restart it.
   Use the exact same HTTPS origin below with no trailing slash. There is no client secret.
3. After normal activation, append these arguments to the existing `ExecStart` in
   `/etc/systemd/system/pureline-devices-join.service`. Keep all existing arguments and the one-line
   executable format used by activation. Replace `CLIENT_ID` with the registered public ID.

   ```text
   --accounts-db /srv/pureline-poc/devices/accounts.sqlite3 --public https://pureline-130-110-238-163.nip.io --client-id CLIENT_ID --public-key /etc/pureline/itorah-public.pem --signups invited
   ```

   The file holds iTorah's verified Ed25519 public key (public, not a secret). The service does not
   start without it, and its interpreter needs `cryptography`. Only use `--signups open` to allow
   self-registration.
4. Run `systemctl daemon-reload` and `systemctl restart pureline-devices-join.service`. Check
   `python3 -B check_app_release.py service` in the release and expect 401 `signed_out` on an
   anonymous loopback GET of `/v1/account`. Release activation must select the staged block by
   the join unit's options. Use `Caddyfile.accounts.block` only with `--accounts-db`, `--public`
   and `--client-id` together. Otherwise use the plain `Caddyfile.block`. Both keep the same device
   paths and methods. For manual installation as root, run
   `bash deploy/pureline-devices-join/open_join.sh accounts` for accounts or omit `accounts`
   for the plain block. The installer backs up the shared file and replaces only the marked block.
   It locks the shared file and validates through stdin before writing in place. On failure it
   verifies and reloads the previous bytes. An intervening edit stops the operation. On a
   conflict or failed recovery, check the shared file and active configuration against the
   reported backup before retrying.
   The lock works only with programs that also take it. An edit by any other program at the exact
   moment of writing can be lost, so nobody else may change the shared file during the installation.
   Keep request tracing and debug logging off on every proxy in front of this origin.
5. Check `python3 -B check_app_release.py public --host pureline-130-110-238-163.nip.io` and open
   the HTTPS site. A first invited-mode attempt returns `not_invited`. Confirm the waiting identity
   independently before approving it. The parent signs in again after approval.
6. To close access, install the default block, remove the new arguments, reload systemd and
   restart join. Automatic and manual rollback restore the mode saved before activation.
   Keep both databases. Stored sessions can remain valid on
   reactivation until expiry, so disable an account first if access must be revoked.

### Manage from the release directory

```sh
D=/srv/pureline-poc/devices/devices.sqlite3
A=/srv/pureline-poc/devices/accounts.sqlite3
python3 -B manage.py "$D" accounts "$A" list
python3 -B manage.py "$D" accounts "$A" approve WAITING_ID
python3 -B manage.py "$D" accounts "$A" owner CUSTOMER_ID
python3 -B manage.py "$D" accounts "$A" owner none
python3 -B manage.py "$D" list
python3 -B manage.py "$D" accounts "$A" move PERSON_ID CUSTOMER_ID
python3 -B manage.py "$D" accounts "$A" disable CUSTOMER_ID
python3 -B manage.py "$D" accounts "$A" reopen CUSTOMER_ID WAITING_ID
```

The account listing gives a waiting or customer number, provider and first 12 hex characters
of SHA-256 of the subject. Approval prints the new customer number. Move accepts only a person
from a manual household. It cancels unused join codes for that person and preserves enrolled
devices, levels and app settings. Disable ends all sessions, cancels pending join codes and
blocks further sign-in. Existing devices stay filtered. Manual households remain unlimited.
Accounts allow 12 people and 30 devices, checked again when a device enrolls.

### Account requests (NOT live)

Only the command line can select an active family as owner. Selecting another replaces the mark.
`owner none` removes it. Disabling or closing the family clears the mark, even if the family reopens.

In invited mode a waiting sign-in redirects to `/?error=not_invited`, `/connect?error=not_invited` or `/app?error=not_invited` and
sets the ten-minute cookie `__Host-pureline-request=4821`, which only the page reads. The number is not in
the address, where a link could make somebody pass on another person's number. The four-digit number identifies a request for discussion
and grants no access. Verify the applicant independently. Repeat sign-ins keep the number and time.
At 256 waiting accounts, newcomers get `not_invited` without a number and can try again later.
Refusing new entries at capacity keeps memory and storage bounded without evicting earlier requests.
Requests expire exactly 30 days after the first attempt. The service deletes expired rows before
each provider round and before admitting a request.

Opening an `e56239b` accounts file upgrades it in place. Existing waiting rows have no recorded
time, so their 30 days start at upgrade. IDs and sessions survive. The old program can still read
and write the file. After a rollback, rows added by the old program get numbers and times on return.

The new accounts Caddy block forwards POST for `/v1/account/requests/ID` and PUT for `/v1/account/people/ID`.

### When an iTorah account is deleted

The service asks iTorah which accounts were deleted (`POST /oauth/pureline/accounts`, up to 50 at a
time), 60 seconds after it starts and 60 seconds after each round ends. Each round stops normally
after at most 28 questions and resumes from its saved place next time. Because of the wait after
starting, any number of restarts stays within iTorah's limit of 60 per rolling minute. A service that
never runs for a whole minute asks nothing. Allow three rounds per 3,000 accounts (about three
minutes plus request time).

iTorah reports only deletions it recorded.
An account that is merely missing there, for example after restoring a backup, is not reported. The
answer is signed with the key above and carries the question's random number. If someone signed in or was
approved while iTorah answered, that account waits for the next pass. A question that fails ends the
round, and the next round goes on behind it. If iTorah only answers 429 (try later), the next round
starts with the same question. For a deleted account Pureline ends all sessions, cancels unused
codes and forgets the iTorah identity. People, levels, app settings and devices stay exactly as they
are, so filtering goes on. The listing shows the family as `closed`.

A new iTorah account of the same person is a stranger: it waits for approval like any other. After
checking independently who it is, `reopen CUSTOMER_ID WAITING_ID` gives it the closed family. Don't
`approve` it first, since that creates a new, empty family. Reopen also hands over a disabled family,
never an open one.

If iTorah doesn't answer, answers with an error or is back on a version without this question, nothing
is closed. The log says `account check fails, deleted accounts stay open` once, and `account check works
again` later. Look for the first line after every change on either side.

### Browser and API

The iTorah public client uses S256 and `pureline:signin` at `https://api.itorah.pp.ua/oauth/pureline`.
The resource is `https://api.itorah.pp.ua/pureline/v1`. A successful token response supplies
`access_token`, `token_type` (Bearer), `scope` and `expires_in`. A `refresh_token` field is an error.
The service discards the access token after verifying the identity. There is no revoke request.

`GET /account/signin` starts a ten-minute browser-bound login. The callback consumes the state
before contacting iTorah. Both cookies use `__Host-`, Path=/, Secure, HttpOnly and SameSite=Lax.
The site gets a 30-day session at `/`. With `?for=device` it gets a ten-minute session at
`/connect` instead. A new website or connection login replaces that browser session. Neither lifetime slides.
Cookie changes require the exact public Origin. All changes require `Content-Type: application/json`,
including DELETE. Times are Unix seconds.

For app sign-in, ticket exchange, bearer headers and per-person app choices see
[the app contract](../../docs/PLATFORM_APPS.md#family-management-in-the-app-not-live).
Version 2 reserves `for=app` for the parent's device (30 days). On a child's device use only
`for=app-once` (600 seconds). All lifetimes and freshness start at the provider callback.
The separate `__Host-pureline-app` handoff cookie lasts ten minutes and leaves the website signed in.
GET `/v1/account/ticket` reports the kind, seconds of app access left and a public 43-character
`handoff` name derived from the cookie with a separate digest prefix. Send exactly
`{"handoff":"…"}` from that display on POST for a single-use ticket or DELETE to cancel.
Success clears that cookie. Bad fields give 400 `bad_request`. A stale button with a newer
cookie gets 409 `changed` and leaves that sign-in intact. Ask again. A ticket lasts at most
60 seconds and cannot extend the session. POST `/v1/account/token` exchanges ticket and verifier.
Only `app-once` requires the enrolled device token as `device`. Exchange checks ownership in
the same transaction. A wrong verifier or unrelated device spends the ticket.

The new `app_pending` and `app_sessions` tables leave the original pending and session layouts intact.
Each handoff cookie, ticket and app token has a distinct digest prefix before hashing, so the
previous release cannot read one as a browser cookie. Its sign-out everywhere and disable commands
still clear them. Keep the accounts file through rollback. Restore the matching site and Caddy block.

A scoped session permits only GET the account (one person and one device, no codes), removal of
that device and sign-out here. Other actions return 403 `not_allowed`. A missing device or one
that moved to another family returns 404 `not_found` for reads and removal. All management
sessions report `fresh` seconds left on GET. Like approvals, these actions require a callback
0 to 600 seconds ago inclusive. Otherwise they return 403 `sign_in_again` without changing anything.

- Change to level `none`, change to `leave=free` or remove a device.
- Issue a code when either `none` or `free` applies.
- Change the person's stored app choice to `open` or `null` (no choice).

**A recent sign-in does not prove that the parent is there.** It only proves that this browser was connected recently.
See [what a recent sign-in proves](../../docs/DECISIONS.md#2026-12-27--what-a-recent-sign-in-proves).

Unchanged settings, `block` and moving from `blocked` to `high` remain available. The
connection-only browser session omits `fresh` and expires 600 seconds after callback.

- `GET /v1/account` returns people with id, name, level, leave and devices (id, name, platform, joined, ref).
  A device's `ref` names the code it finished joining with, also when that code was made by hand while
  accounts were on. It is null while the device is still joining, if it joined before accounts were on,
  if the mark couldn't be written, and about a day after joining, when the mark is deleted. Each person also has `codes`: `ref` and `left` (seconds) of every unused,
  unexpired code. Device sessions omit `leave` and always see empty `devices` and `codes` lists.
  Only the owner's ordinary session also gets `"requests":[{"id":7,"number":4821,"asked":1800000000}]`,
  oldest first. All three fields are integers. An empty list is `"requests":[]`.
- `POST /v1/account/requests/7` with `{"approve":true}` creates an empty family and returns
  `{"approved":true}`. With `{"approve":false}` it deletes only the request and returns
  `{"approved":false}`. Use the permanent row ID in the path. The number can be reused.
  The owner must have signed in to this ordinary session within 600 seconds, inclusive.
  An older session gets 403 `{"error":"sign_in_again"}`. Other callers, except scoped tokens,
  gets 404 `{"error":"not_found"}`, as does a missing, answered or expired ID.
- `POST /v1/account/people` with `{"name":"Sam"}` adds a person at level `high` with `leave` set to `approval`.
- `PUT /v1/account/people/1` sets either `leave` or `level`. Ordinary family cookies and app sessions
  can also GET `/v1/account/people/1/apps` and PUT `/v1/account/people/1/apps/telegram`.
  Device sessions cannot read or change these choices.
- `POST /v1/account/codes` with `{"person":1}` returns `code`, `expires`, `left` (seconds) and a
  non-secret `ref`. Report success only when a device carries this `ref`. A code that is gone was
  used, expired or failed on the way. Count down from `left`, not by the visitor's clock.
  Only the one-use code authorizes enrollment. In a device
  session this atomically ends the session and clears the cookie on success.
- `DELETE /v1/account/devices/1` removes a device. `DELETE /v1/account/session` signs out here.
  `DELETE /v1/account/sessions` signs out everywhere. Device sessions can only sign out here.

One process limits sign-in starts, ticket creation and live ticket exchanges each to 12 per address
and 120 total per minute. Only a matching live handoff counts toward ticket creation. Missing
or expired handoffs and invalid ticket guesses use a separate 12 per address, tracking up to
256 addresses. Excess calls return 429 `slow_down`. Code requests allow 30 and 600 respectively.
Caddy overwrites X-Real-IP. At most 512 sign-ins are pending.

The join listener allows 16 request threads. With accounts enabled, after ten are busy only
complete device or selected family requests can start (account GET, person PUT, current
session DELETE, app page and script, tickets, token and per-person app routes). At most two
family requests can probe the proxy at once. Others wait up to 250 ms for a place before
getting 503 `unavailable`. The final four slots
always belong to device requests. Up to 32 sockets can wait for more data or a device
slot. When that queue is full, an unfinished request makes room for a new one that may be a
device. A complete device request is never dropped for a newcomer. Excess visitors can be
disconnected. The ten-second receive deadline starts at
acceptance and includes the request line, headers and body. JSON bodies allow 4,096 bytes.
At most three iTorah exchanges can run together. Each has five seconds in total, including
name lookup, connection and response. A busy or timed-out exchange ends in a failed sign-in.

### Local trial

Run `python3 -B check_accounts.py` from this directory, optionally with `--site PATH_TO_SITE` for
a separate website worktree. Open `http://127.0.0.1:18261/` in Chromium. Only this trial accepts
a loopback HTTP origin. It uses a temporary open account, automatic stand-in approval and a fake
tunnel. Never install its settings. For a browser-only walk, add a person, display a code and
run this in that tab's developer console while the code is visible. It reports only the level.

```js
(async () => {
  const code = document.getElementById("code").textContent.replace(/\s/g, "")
  const public_key = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32))))
  const joined = await fetch("/v1/enroll", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({code, public_key, name: "Trial", platform: "ios"})})
  const {token} = await joined.json()
  const result = await fetch("/v1/device", {headers: {Authorization: "Bearer " + token}})
  return (await result.json()).level
})()
```

Reload, remove the device and sign out. Also try `/account/signin?for=device`. Once a code is
issued, refreshing `/connect` requires another login. Stop the trial with Ctrl-C.
For approval walks, start the trial with `--identity PATH`. Put `owner` or `stranger` in that file
before each sign-in. Use separate browser contexts to keep the owner signed in while the stranger
applies and signs in again after approval. Keep the default trial mode for the existing walks.

Run `python3 -B -m unittest test_accounts` with commits `38ae8e5`, `e56239b` and `104912a` available locally.
For switch tests, set `LIVE_COMMIT` in `test_app_release.py` to the commit serving `PREVIOUS` (here `cbc7861`).
Put Caddy on `PATH` for the loopback ticket test (tested with 2.10.2).

For the real provider check, set `ITORAH_CHECKOUT` to a read-only checkout containing iTorah's
`server.py` and `token_auth.py` (tested at `90aa9f5`). The check needs `cryptography` and skips
without the checkout setting. It creates temporary iTorah and Pureline stores, a made-up parent
and a fresh signing key, runs both handlers on loopback and redirects only the provider connection.

```sh
ITORAH_CHECKOUT=~/projects/pureline-accounts/itorah-signin python3 -B -m unittest test_accounts.BrowserTest.test_itorah_loopback
```

## Releasing app choices

Keep `release_names.py` and `release_ops.py` beside the release tools. Use the rendered files from staging.
For an accounts release, include `server/pureline-devices/site.sha256` in the source archive.
It pins the ten pages and assets and both Caddy blocks. Regenerate it only after reviewing changes
to those files, from the root of a clean checkout of the reviewed source commit.

```sh
( cd server/pureline-devices && sha256sum site/* &&
  cd ../../deploy/pureline-devices-join && sha256sum Caddyfile*.block ) > server/pureline-devices/site.sha256
```

Before activation (which can return automatically) and before a manual return,
[list unfiltered person IDs and notify the owner](#returning-family-management-to-v24-muse).

**Required before every switch:** save a copy of the whole shared Caddyfile and its SHA-256 on another machine that may
hold the other sites' settings, and note the time. After any interrupted return, also one that reports success, compare
the whole live file with that copy and account for every difference before calling the return finished.

From the smart-compat tools directory, run as root in a dedicated transient unit so a killed switch takes its helpers with it.

```sh
systemd-run --unit=pureline-switch --collect --wait --pipe --service-type=exec --property=KillMode=control-group /usr/bin/python3 -B "$PWD/activate_smart_compat.py"
```

Use `NAME` and `PREVIOUS` from `../pureline-smart-compat/release_names.py`. Activation first saves the units,
scheduling state, marked Caddy block and a checked registry backup under `/srv/pureline-poc/rollback/<NAME>/attempt-*`.
`complete.json` marks a prepared backup. Only the attempt named by `/srv/pureline-poc/rollback/active`
can recover under the shared lock. Activation pauses enrollment and refresh, validates
the proxy against the staged engine, then runs the release's `open_choices.py`. The network unit stays up.
Loopback and public HTTPS must return 401 for unauthenticated app requests and the service's
400 `bad_public_key` for an invalid enrollment. Recheck with
`python3 -B check_app_release.py public --host JOIN_HOSTNAME` from the release.

Before the first stop, allow up to 65 seconds for a test picture through the running relay and a gate check.
A failed warm-up leaves services running. From the first stop the worst-case wait budget is **600 seconds**.
Activation gets at most 180 seconds, leaving at least 420 for automatic return. A separate manual return
gets 420 seconds. All waits and retries share the clock. A start that fails in under 5 seconds gets one
retry after 1 second, with a 10-second client limit on the second candidate start. A slow failure or timeout
starts the return immediately. Each unit waits only for its own job within its systemd start or stop timeout
(both for restart), including time already spent waiting for that command. Elapsed seconds appear on stderr.
Disk stalls, manager jobs that outlive clients and a failed return can extend the actual interruption.

The proxy, relay and join units must point to `PREVIOUS`. Both return paths restore the proxy, relay and
gate before waiting on enrollment, refresh or Caddy. For each unit, any installed, staged or saved copy
matching the plan suffices. The proxy must load its choices before enrollment resumes.
If the shared file is locked, the marked bytes are unknown or the saved block changed, only the public
step needs repair. Account pages may fail until the block matches the restored join unit.
If nothing was printed, wait for the switch unit to exit. Read `/srv/pureline-poc/rollback/active` as root.
Check that it names the intended `rollback/<NAME>/attempt-*` and that `complete.json` lists the right old and new releases.
Run the following for that attempt, even if `recovery.json` is missing.

```sh
attempt=$(cat /srv/pureline-poc/rollback/active) && test -f "$attempt/complete.json" &&
systemd-run --unit=pureline-switch --collect --wait --pipe --service-type=exec --property=KillMode=control-group /usr/bin/python3 -B "$attempt/rollback.py"
```

Check `recovery.json` for full filter health, both join routes and the timer. If the disk is full, read the
terminal result. A failed report write does not cancel a verified return. If the return is complete and
only the directory sync failed, run `sync`. The previous release is running and the old command will
refuse to run again. Check the active attempt before any retry. Never copy the registry backup over new enrollments.

### When the shared Caddyfile needs review

A complete join block can hide a torn site farther down the file. With a pending write, recovery accepts
only a byte-for-byte match to a verified image or the recorded interrupted write. If the bytes cannot be
accounted for or the saved images or hashes are damaged or missing, wait for the switch unit to exit.

1. Compare **the entire shared file** with `caddy-before` and `caddy-after` at the paths printed by recovery.
   Check sites before and after the join block, including the end of the file. If evidence is missing,
   verify the intended configuration with the other site owners before continuing.
2. Repair anything torn by hand, keeping newer edits of other sites. Never copy an old shared file wholesale.
   Validate the whole file with `docker exec caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`.
   Validation alone cannot detect a missing site.
3. Only after checking the file, run the printed `open_choices.py confirm-checked-file` command as root.
   It requires the active attempt, takes the locks without waiting, checks for exactly one known block and
   validates again. It saves a private copy and retires the pending write without editing or reloading Caddy.
4. Once confirmation succeeds, run the printed resume command for that same attempt. Recovery prepares a
   fresh pair if the block must change, validates the full file and reloads Caddy.

Known limits, both only after a private state file was damaged separately:

- If a write was interrupted and `caddy-current` then holds an older name that is still valid, or `original`, a return
  can report success with another site missing. The copy on the other machine is what shows it. Put the missing
  part back by hand, validate the whole file and reload Caddy.
- If `rollback-join.caddy` is damaged, the printed steps are not enough. The return stops and changes nothing, and keeps
  stopping after confirmation. Restore that file first: it is the marked join block, markers included, from the copy
  saved before the switch. Its SHA-256 must equal `block` in `complete.json`. Then run the resume command.

Activation creates `/srv/pureline-poc/tls-state/` for the proxy user with mode 0700. The private
`openings.json`, `openings.json.key` and `refused.json` files remain there across release changes.
Run `refused_addresses.py list` as root from the active release. Both rollback paths leave the
directory alone. Returning to a compatible release restores only unexpired, policy-matching openings.

The enrollment service checks the local proxy on port 18530 for each app route and capable enrollment.
Its loopback probe verifies the release, choice support and a readable choice snapshot independently
of the image workers and relay. All three release checks still require full proxy health.
An absent, stale or mismatched proxy hides the routes with 404 and rejects capable enrollment with 503
before consuming a code. A regular device read or removal still works.

## Returning family management to v24-muse

Return only to `20261227-v24-muse` (`cbc7861`). Never use `5e83032` as a base or return target.
That draft gives a one-device token access to the whole family. Keep both databases and restore
the matching join service, site and Caddy block together using the switch procedure above.

**Anyone at `none` stays unfiltered. The parent cannot change that level in v24-muse.**
Before returning, run this read-only query on the retained registry. It prints only person IDs,
including people without devices. Tell the owner which IDs will stay unfiltered. Never report names.

```sh
python3 -B - <<'PYTHON'
import sqlite3
db = sqlite3.connect("file:/srv/pureline-poc/devices/devices.sqlite3?mode=ro", uri=True)
for (person_id,) in db.execute("SELECT id FROM people WHERE level='none' ORDER BY id"):
    print(person_id)
db.close()
PYTHON
```

Ask the owner which IDs should return to filtering. Leave the others unchanged. For each approved
ID, run the following from the active release directory, replacing `PERSON_ID` with the number.
Rerun the read-only query to verify the change. After an automatic return, repeat the check and
notify the owner of any changes.

```sh
python3 -B manage.py /srv/pureline-poc/devices/devices.sqlite3 level PERSON_ID high
```

V24-muse still serves browser sessions, people, devices and unused codes. It reads waiting
requests by ID and ignores their numbers and timestamps. It ignores the owner mark, leave
rules and connection history, so even supervised devices can leave. It leaves `app_pending`
and `app_sessions` unread. Neither bearer headers nor browser cookies grant access with an app
token. Expiration, account disablement or signing out everywhere can still delete the underlying
sessions and their linked grants.

V26-family keeps the old browser sessions, numbers any waiting requests added during the return
and reads the saved leave rules again. It resumes only unexpired, unrevoked app sessions with
their original scope. A one-device session still sees only its own device and no join codes.

## Rolling back to v16

**V16 does not enforce app blocks, including manager blocks and blocked defaults.** Stop offering the feature.
**Do not join new devices during rollback.** V16 ignores `app_choices` and stores every new device as
`today`. That default survives the return to the new release. Pause enrollment before switching the join
service and resume only after the forward release passes the public check.
Restore the earlier public block first. Restore and restart the earlier enrollment service too. Confirm both
public app routes return 404 and the loopback service returns 404 for `GET /v1/apps` before restoring the proxy.
Do not run a proxy-only rollback while advertising choices. Keep the upgraded database and its saved choices
for a later forward release. V16 ignores those settings.

Record the rollback window in UTC. On the retained registry, bind `:start_epoch` and `:end_epoch` to the
first second of rollback and the first second after rollback, respectively, as integer Unix seconds.
This read-only query lists devices still registered from that window.

```sql
SELECT id, person, name, platform, address, datetime(created, 'unixepoch') AS joined_utc, undecided
FROM devices
WHERE created >= :start_epoch AND created < :end_epoch
ORDER BY created, id;
```

The owner decides what to do with each listed device. Do not change its default automatically.

Shutdown reporting for the TUN mode is in `deploy/pureline-wireguard-20261128/wireguard_lifecycle.py`.

Tests: `python -m unittest test_devices`, and as root on the server, in separate network namespaces:
`python3 -B check_devices.py RELEASE_DIR [path to wg]`. Copy the edited `wireguard_lifecycle.py` to `../changed/` first
when the release does not have it yet.

With the whole release and the real image engine, also in its own network, and only small numbers of pictures because the
GPU is shared with the live service: `python3 -B check_images.py RELEASE_DIR WG LABELLED_FOLDER RESULTS_JSON`.

## Upgrading device removal (NOT live)

The first upgrade keeps existing people `free` and treats existing devices as connected. Mark supervised
people explicitly. Both changes commit together. Keep registry version 1 for the proxy and v24-muse.
Follow the [family return steps](#returning-family-management-to-v24-muse) above. V24-muse allows
self-removal and cannot track handshakes. On upgrade again, the saved rules still apply and devices
added during rollback count as connected.

The service remembers handshakes every minute and at DELETE. A failed join can be undone before the first
handshake. If WireGuard cannot report the peer, a supervised device cannot remove itself. Run `test_accounts`, `test_devices` and `test_app_release`
locally. The two network checks verify refusal, continued filtering and removal after switching to `free`.
