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
    with `manage.py DATABASE remove DEVICE` or the accounts branch's `DELETE /v1/account/devices/ID`.
    The next device request gets 401.
  - `GET /v1/apps` with the same token returns `undecided` and an `apps` array with each effective choice and managed
    flag. A null choice uses `undecided`.
  - `PUT /v1/apps/{id}` with that token and `{"choice":"block"}`, `{"choice":"open"}` or `{"choice":null}` updates
    or clears this device's choice. Returns 200 with the choice, 400 for invalid input, 401 for invalid credentials,
    404 for an unknown app or 409 `managed` when the person has a setting.

Until customer login exists, use `python -B manage.py DATABASE app PERSON APP block|open|clear` for a person's
setting. Clearing it restores individual device settings. Use the same validated catalog for the join service and
the proxy. The first upgrade creates the choice tables, version counters and triggers in one transaction.
An incomplete marked database requires recovery from an intact backup. Never reset its version or create empty
replacement tables. The proxy can read the original database before that upgrade.

## Releasing app choices

For `20261227-v21-refused`, activation first saves the units, scheduling state, marked Caddy
block and a checked registry backup under `/srv/pureline-poc/rollback/20261227-v21-refused/attempt-*`.
`complete.json` marks a prepared backup. Only the attempt named by `/srv/pureline-poc/rollback/active`
can recover under the shared lock. Activation pauses enrollment and refresh, validates
the proxy against the staged engine, then runs the release's `open_choices.py`. The network unit stays up.
Loopback and public HTTPS must return 401 for unauthenticated app requests and the service's
400 `bad_public_key` for an invalid enrollment. Recheck with
`python3 -B check_app_release.py public --host JOIN_HOSTNAME` from the release.

The previous proxy must run from `20261227-v20-gateway`. A stale `20261227-v19-renewal` join unit
is saved for diagnosis. Automatic and manual recovery both restore v20 enrollment only after
checking the running v20 proxy and its choice snapshot. Public routing is recovered separately.
Use the exact `python3 -B …/rollback.py` command printed for an incomplete attempt. Its
`recovery.json` lists the results. A retry checks the running releases and skips completed work.
Catalogue recovery can remain pending while enrollment is available. Never copy the registry backup over new enrollments.

Activation creates `/srv/pureline-poc/tls-state/` for the proxy user with mode 0700. The private
`openings.json`, `openings.json.key` and `refused.json` files remain there across release changes.
Run `refused_addresses.py list` as root from the active release. Both rollback paths leave the
directory alone. Returning to a compatible release restores only unexpired, policy-matching openings.

The enrollment service checks the local proxy on port 18530 for each app route and capable enrollment.
Its loopback probe verifies the release, choice support and a readable choice snapshot independently
of the image workers and relay. All three release checks still require full proxy health.
An absent, stale or mismatched proxy hides the routes with 404 and rejects capable enrollment with 503
before consuming a code. A regular device read or removal still works.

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
people explicitly. Both changes commit together. Keep registry version 1 for the proxy and v21 rollback.
While v21 runs, it allows self-removal and cannot track handshakes. Its new devices count as connected on return.

The service remembers handshakes every minute and at DELETE. A failed join can be undone before the first
handshake. If WireGuard cannot report the peer, DELETE refuses removal. Run `test_devices` and `test_app_release`
locally. The two network checks verify refusal, continued filtering and removal after switching to `free`.
