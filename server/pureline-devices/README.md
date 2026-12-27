# Devices and levels

The shared base for the apps on every system, live since release `20261225-v13-devices`. What an app must do: `docs/PLATFORM_APPS.md`. Reasons: `docs/DECISIONS.md`.

- `registry.py`: customers, people, devices and one-time codes (SQLite).
- `tunnel.py`: the WireGuard interface for all devices and its only path, into the proxy.
  `--parts N` divides the devices between N proxy processes, one for each processor core. Default 1, as live now.
- `device_addon.py`: applies the level of the device's person; load it before the other proxy add-ons.
- `service.py`: what an app calls, on loopback only.
  - `POST /v1/enroll` with `code`, `public_key`, `name`, `platform` returns the tunnel settings, the public certificate and a `token`.
    The optional boolean `app_choices` sets the device's default at enrollment. True means `block`. False, omission
    and existing devices mean `today`. Other values return 400.
  - `GET /v1/device` and `DELETE /v1/device` with `Authorization: Bearer TOKEN` read the device or remove it.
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

Keep the previous proxy, enrollment unit and Caddy block. Back up the registry consistently before migration.
Run the following read-only checks from the **new immutable release** on the host. Stop at the first failure.
They compare the running proxy's manifest and capabilities with this release, then check the expected 401
responses without credentials or a choice body.

1. Activate the **proxy first**. As before, `activate_smart_compat.py` leaves both device units alone. Run
   `python3 -B check_app_release.py proxy`. At this stage the original registry schema is allowed.
2. Point **pureline-devices-join.service** at this same release's `service.py`, preserving its settings and
   database. Restart only that enrollment service. Once the proxy reads the upgrade, run
   `python3 -B check_app_release.py service`. The network unit stays unchanged.
3. Install the **public HTTPS routes last**. Replace just the marked block with
   `deploy/pureline-devices-join/Caddyfile.block`. The first-install script skips a block that already exists.
   Validate and reload Caddy, then run `python3 -B check_app_release.py public --host JOIN_HOSTNAME`.
   Offer the choice screen and capable enrollment only after this passes.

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

## Several proxy processes (NOT live)

The first process stays the main service with all its entrances. Every further one, number K from 1, is a second service
with the same files and only `--mode tun:pltunK`, and with its own values for:

- `PURELINE_PART=K`, for its own summary file.
- `PURELINE_TRANSPORT_DIAGNOSTICS_PATH` and `PURELINE_TRANSPORT_LIFECYCLE_PATH`, one file for each process.

`PURELINE_PARTS=N` belongs in the relay's service, otherwise it turns pictures away as if there were one proxy.
`tunnel.py up` needs the same `--parts N`. The services themselves are not written yet, and the release scripts know
only one proxy. With N parts, one that stops takes only its own devices offline; nothing passes unfiltered.

Tests: `python -m unittest test_devices`, and as root on the server, in separate network namespaces:
`python3 -B check_devices.py RELEASE_DIR [path to wg]`. Copy the edited `wireguard_lifecycle.py` to `../changed/` first
when the release does not have it yet.

With the whole release and the real image engine, also in its own network, and only small numbers of pictures because the
GPU is shared with the live service: `python3 -B check_images.py RELEASE_DIR WG LABELLED_FOLDER RESULTS_JSON`.
