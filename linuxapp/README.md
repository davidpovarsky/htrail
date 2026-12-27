# Pureline for Linux

A small GNOME window (GTK 4 and libadwaita, in Python) for Fedora. What it must do is in `docs/PLATFORM_APPS.md`.
Pictures are filtered on the server; the computer only sends its traffic there.

- `pureline/network.py`: the tunnel, a WireGuard connection that NetworkManager keeps. Closing the window does not end it.
- `pureline/device.py`: joining, the true state, leaving. `join.py` talks to the join service, `health.py` asks the filter itself.
- `pureline/outside.py`: the way beside the tunnel, only to ask about this computer's membership; a blocked or removed one hears nothing through it.
- `pureline/sentence.py` and `texts/`: the one sentence on screen, in Hebrew and English. `window.py` only draws it.
- `pureline/vault.py`: the membership in the person's keyring while unlocked.
- `data/pureline-certificate` trusts or removes one certificate as administrator, for websites only.
- `pureline/guard.py` runs as the system service `pureline-guard`. The window asks it about the lock over `/run/pureline/guard`.

`JOIN_URL` in `pureline/__init__.py` is the join address the app is built with.

Package: `./build_rpm.sh OUTPUT_FOLDER` on Fedora (needs `rpm-build python3-devel desktop-file-utils`), then `sudo dnf install ./pureline-*.rpm`.

## Locking this computer

Once the tunnel is up and the certificate is trusted, the parent can set a code of 4 to 64 characters.
The lock applies to everyone, even after signing out or restarting. Five wrong guesses mean a one-minute wait.
Each further wrong guess doubles it, up to an hour. Restarting keeps the wait.

The guard saves the membership before the app clears it from the keyring and drops its copy. If clearing fails,
the app reports an error. Open the app again after an interruption to finish the transfer. Everyone sees the lock.
The login that joined sees the name and level from the guard. The list of apps that cannot be filtered is unavailable
while locked. Pureline refuses changes to that list.

The server does not know about this lock. **A token copied before locking still works.** A program running under
the same login could have copied it while unlocked and could still change choices or remove this computer from the
account. The server cannot replace a token in place. If you suspect a copy, remove the computer from the account
and join again from a trusted login. Keep the code private and use a separate login for the child when possible.

Fedora lets a signed-in user disconnect the tunnel. The guard starts it again, so there can be a short gap in filtering.
The guard restores the approved certificate and any deleted or changed Pureline connection. It leaves Wi-Fi alone.

If the code is forgotten, remove the computer from the account. While locked, the guard asks the join service
about every 30 seconds, outside the tunnel. Only an HTTPS 401 with a verified certificate opens the lock.
Only root can read `/var/lib/pureline/lock`, which holds the membership, approved certificate, WireGuard profile,
salted code hash and wait. After account removal the guard keeps only the original user ID, name, level and public
certificate in `/var/lib/pureline/removed` so that user can finish removing the connection and certificate.

The correct code returns the membership to the login that entered it. The guard waits for that login to confirm
the keyring saved it. If the app closed before saving, enter the code again. If it closed after saving, reopening
the app finishes the confirmation. The guard checks the user ID supplied by Linux and a one-time receipt.

Unlock before uninstalling. Upgrades keep the lock. Leave the account in the app first to clear the keyring
and the server's record. Uninstalling removes the connection, the certificate and the guard.

### Administrator controls

While locked, RPM refuses ordinary removal, including requests from DNF or a graphical package manager.
`pureline-guard-generator` makes the guard a dependency of normal startup while the lock file is present.
systemd refuses a manual stop. It can accept `disable` or `mask`, but the generated unit still runs and takes
precedence while locked. Those commands can take effect once the lock opens. To restore normal startup then,
run `sudo systemctl unmask pureline-guard` and `sudo systemctl enable --now pureline-guard`.
System tools choose their own messages. NetworkManager can accept an edit or deletion before the guard repairs it.

**Root can override the lock.** Root can read the membership, change the installed files, or boot into recovery.
For forced local removal, move `/var/lib/pureline/lock` into a private directory under `/root` (it contains secrets),
run `systemctl daemon-reload`, then `systemctl stop pureline-guard` and `rpm -e pureline` as root.
This leaves the account record on the server. Remove that record separately and protect the saved file.
RPM's `--noscripts` option also skips the uninstall check and all normal cleanup.

## Tests

Tests, on any computer with podman (`podman build -t pureline-test tests` once):

- `podman run --rm -v "$(git rev-parse --show-toplevel)":/src:z -w /src/linuxapp -e GSK_RENDERER=cairo pureline-test xvfb-run -a dbus-run-session python3 -B -m pytest -p no:cacheprovider tests/test_app.py`
  runs the app against the real join service. With a folder `.pictures` it also saves pictures of every screen.
- `tests/run_system.sh PACKAGE.rpm </dev/null` runs the system checks in separate throwaway Fedora containers with no outside network.
  They use the real NetworkManager, certificate store and keyring, a second user, a local HTTPS service and a real tunnel.
  Set `IMAGE` to use an existing test image with another name.
  A join code on standard input adds one real connection to the live server. Never run `check_system.py` outside that container.
