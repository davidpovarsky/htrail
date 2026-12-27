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
Each further wrong guess doubles it, up to an hour. The wait uses time since boot, including sleep.
Changing the date or restarting the guard cannot skip it. After a reboot an outstanding wait counts from boot.
Upgrading a lock that used the date can start its last wait once more, for at most an hour.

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
Only root can read `/var/lib/pureline/lock` and its second copy `lock.bak`. Each holds the membership, approved
certificate, WireGuard profile, salted code hash and wait. After account removal the guard keeps only the
original user ID, name, level and public certificate in `/var/lib/pureline/removed` so that user can finish
removing the connection and certificate.

The correct code returns the membership to the login that entered it. The guard waits for that login to confirm
the keyring saved it. If the app closed before saving, enter the code again. If it closed after saving, reopening
the app finishes the confirmation. The guard checks the user ID supplied by Linux and a one-time receipt.
Another login can use the code even if the first app closed before clearing its keyring. That keyring may
still have the old token. To invalidate it, remove the computer from the account and join again.

If the guard's disk fills up, it can hold the receipt and new guesses in memory. A restart can lose those
updates. Enter the code again if necessary. The receiving keyring still needs space to save the membership.
On verified account removal the guard releases the lock even if it cannot save the cleanup details. It tries
again with the freed space. If the details are lost, uninstalling removes the connection and certificate.

Unlock before uninstalling. Upgrades keep the lock. Leave the account in the app first to clear the keyring
and the server's record. Uninstalling removes the connection, the certificate and the guard.

### Administrator controls

While locked, RPM refuses ordinary removal, including requests from DNF or a graphical package manager.
`pureline-guard-generator` makes the guard a dependency of normal startup while either copy is present.
systemd refuses a manual stop. It can accept `disable` or `mask`, but the generated unit still runs and takes
precedence while locked. Those commands can take effect once the lock opens. To restore normal startup then,
run `sudo systemctl unmask pureline-guard` and `sudo systemctl enable --now pureline-guard`.
System tools choose their own messages. NetworkManager can accept an edit or deletion before the guard repairs it.

### Recovery as administrator

At startup the guard checks the saved lock and uses the second copy if the first is missing or damaged.
It repairs the other copy when possible. If an old lock had no saved profile and NetworkManager lost its
own copy, the code and account check still work. Leave and join again to make a new connection.

If a file remains but neither copy is usable, the app stays locked. The guard tries to restart the existing
connection but cannot check the code or ask about a membership it cannot read. If both files are gone,
the next start looks like an unlocked installation. The guard cannot recover the lost membership.

**Root can override the lock.** Boot into recovery with the guard stopped. Move both `/var/lib/pureline/lock`
and `/var/lib/pureline/lock.bak`, whichever exist, to a private directory under `/root`. Protect them as secrets.
To restore a known good copy for this computer, install it as `/var/lib/pureline/lock` owned by root with
mode 0600 in the root-only directory (0700). Boot normally. If the unit was masked or disabled, run
`sudo systemctl unmask pureline-guard` and `sudo systemctl enable --now pureline-guard` after recovery.

Without a good copy, leave both paths empty, boot normally and run `sudo rpm -e pureline` for local cleanup.
Remove the old computer from the account separately before reinstalling and joining again.
RPM's `--noscripts` option skips the uninstall check and all normal cleanup.

## Tests

Tests, on any computer with podman (`podman build -t pureline-test tests` once):

- `podman run --rm -v "$(git rev-parse --show-toplevel)":/src:z -w /src/linuxapp -e GSK_RENDERER=cairo pureline-test xvfb-run -a dbus-run-session python3 -B -m pytest -p no:cacheprovider tests/test_app.py`
  runs the app against the real join service. With a folder `.pictures` it also saves pictures of every screen.
- `tests/run_system.sh PACKAGE.rpm </dev/null` runs the system checks in separate throwaway Fedora containers with no outside network.
  They use the real NetworkManager, certificate store and keyring, a second user, a local HTTPS service and a real tunnel.
  The upgrade check builds the first lock from Git commit `6c54c88` and upgrades it to the supplied package.
  Set `IMAGE` for a different image name. For Docker use `ENGINE=docker IMAGE=pureline-lock-test` before the command.
  A join code on standard input adds one real connection to the live server. Never run `check_system.py` outside that container.
