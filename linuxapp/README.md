# Pureline for Linux

A small GNOME window (GTK 4 and libadwaita, in Python) for Fedora. What it must do is in `docs/PLATFORM_APPS.md`.
Pictures are filtered on the server; the computer only sends its traffic there.

- `pureline/network.py`: the tunnel, a WireGuard connection that NetworkManager keeps. Closing the window does not end it.
- `pureline/device.py`: joining, the true state, leaving. `join.py` talks to the join service, `health.py` asks the filter itself.
- `pureline/outside.py`: the way beside the tunnel, only to ask about this computer's membership; a blocked or removed one hears nothing through it.
- `pureline/sentence.py` and `texts/`: the one sentence on screen, in Hebrew and English. `window.py` only draws it.
- `pureline/vault.py`: the membership, in the person's keyring.
- `data/pureline-certificate` trusts or removes one certificate as administrator, for websites only.
- `pureline/guard.py` runs as the system service `pureline-guard`. The window asks it about the lock over `/run/pureline/guard`.

`JOIN_URL` in `pureline/__init__.py` is the join address the app is built with.

Package: `./build_rpm.sh OUTPUT_FOLDER` on Fedora (needs `rpm-build python3-devel desktop-file-utils`), then `sudo dnf install ./pureline-*.rpm`.

## Locking this computer

Join and lock from the parent's own Linux login. Give the child a separate login without administrator rights.
Anyone who can read the parent's keyring can use the membership token to remove the computer from the account.

Once the tunnel is up and the certificate is trusted, the parent can set a code of 4 to 64 characters.
The lock applies to everyone, even after signing out or restarting. Five wrong guesses mean a one-minute wait.
Each further wrong guess doubles it, up to an hour. Restarting keeps the wait.

While locked, you can still read the list of apps that cannot be filtered. You cannot change their settings in Pureline.
This restriction on app choices holds only in the app. The server does not know about the lock, so anyone with the
membership token can still change choices directly on the server.

Fedora lets a signed-in user disconnect the tunnel. The guard starts it again, so there can be a short gap in filtering.
It also puts back the approved certificate if it is removed. When unlocked, the guard leaves both alone.
An administrator can always force removal or stop the service. The guard never recreates a deleted connection.

If the code is forgotten, remove the computer from the account. While locked, the guard asks the join service
about every 30 seconds, outside the tunnel. Only an HTTPS 401 with a verified certificate opens the lock.
It keeps the membership token, the last server address, the certificate, a salted hash and the wait in
`/var/lib/pureline/lock`. Only root can read it. Unlocking removes it.

Unlock before uninstalling. Upgrades keep the lock. Leave the account in the app first to clear the keyring
and the server's record. Uninstalling removes the connection, the certificate and the guard.

## Tests

Tests, on any computer with podman (`podman build -t pureline-test tests` once):

- `podman run --rm -v "$(git rev-parse --show-toplevel)":/src:z -w /src/linuxapp -e GSK_RENDERER=cairo pureline-test xvfb-run -a dbus-run-session python3 -B -m pytest -p no:cacheprovider tests/test_app.py`
  runs the app against the real join service. With a folder `.pictures` it also saves pictures of every screen.
- `tests/run_system.sh PACKAGE.rpm </dev/null` runs the system checks in separate throwaway Fedora containers with no outside network.
  They use the real NetworkManager, certificate store and keyring, a second user, a local HTTPS service and a real tunnel.
  Set `IMAGE` to use an existing test image with another name.
  A join code on standard input adds one real connection to the live server. Never run `check_system.py` outside that container.
