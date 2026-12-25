# Pureline for Linux

A small GNOME window (GTK 4 and libadwaita, in Python) for Fedora. What it must do is in `docs/PLATFORM_APPS.md`.
Pictures are filtered on the server; the computer only sends its traffic there.

- `pureline/network.py`: the tunnel, a WireGuard connection that NetworkManager keeps. Closing the window does not end it.
- `pureline/device.py`: joining, the true state, leaving. `join.py` talks to the join service, `health.py` asks the filter itself.
- `pureline/outside.py`: the way beside the tunnel, only to ask about this computer's membership; a blocked or removed one hears nothing through it.
- `pureline/sentence.py` and `texts/`: the one sentence on screen, in Hebrew and English. `window.py` only draws it.
- `pureline/vault.py`: the membership, in the person's keyring.
- `data/pureline-certificate`: the only part that runs as administrator; trusts or removes one certificate, for websites only.

`JOIN_URL` in `pureline/__init__.py` is the join address the app is built with.

Package: `./build_rpm.sh OUTPUT_FOLDER` on Fedora (needs `rpm-build python3-devel desktop-file-utils`), then `sudo dnf install ./pureline-*.rpm`.
Uninstalling also removes the connection and the certificate; leave the account in the app first, or the server still lists the computer.

Tests, on any computer with podman (`podman build -t pureline-test tests` once):

- `podman run --rm -v "$(git rev-parse --show-toplevel)":/src:z -w /src/linuxapp -e GSK_RENDERER=cairo pureline-test xvfb-run -a dbus-run-session python3 -B -m pytest -p no:cacheprovider tests/test_app.py`
  runs the app against the real join service. With a folder `.pictures` it also saves pictures of every screen.
- `tests/run_system.sh PACKAGE.rpm </dev/null` installs the package in a throwaway Fedora with a network of its own, with the real
  NetworkManager, certificate store and keyring, and a small server on the far side of a real tunnel.
  A join code on standard input adds one real connection to the live server. Never run `check_system.py` outside that container.
