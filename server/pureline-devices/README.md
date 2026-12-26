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
the proxy. The registry creates the two choice tables on first use. The proxy can start before that upgrade.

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
