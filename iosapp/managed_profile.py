"""Make a temporary, unsigned restrictions profile for Apple Configurator on Mac."""

import getpass
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import uuid
import warnings


def payload(kind, suffix="", **settings):
    return dict(PayloadType=kind, PayloadVersion=1, PayloadUUID=str(uuid.uuid4()).upper(),
                PayloadIdentifier="com.davidpovarsky.pureline.restrictions" + suffix, **settings)


def profile():
    # getpass otherwise falls back to echoing input on an unsuitable terminal.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("Profile removal password: ")
        if not password.strip() or not password.isprintable():
            raise SystemExit("Use a nonblank password without control characters.")
        if password != getpass.getpass("Repeat removal password: "):
            raise SystemExit("Passwords did not match.")

    return plistlib.dumps(payload(
        "Configuration", PayloadDisplayName="Pureline Restrictions",
        PayloadRemovalDisallowed=True, PayloadContent=[
            payload("com.apple.applicationaccess", ".limits",
                    allowAppRemoval=False, allowEraseContentAndSettings=False),
            payload("com.apple.profileRemovalPassword", ".removal", RemovalPassword=password),
        ]))


def offer_profile(folder):
    # Apple requires the actual password inside the plist. Never fall back to disk.
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".mobileconfig", prefix="Pureline-") as file:
        if os.fstat(file.fileno()).st_dev == folder.parent.stat().st_dev:
            raise SystemExit("Missing RAM volume.")
        file.write(profile())
        file.flush()
        print("In Configurator choose Actions > Add > Profiles, then press Command-Shift-G.")
        print(file.name)
        input("Press Return after installation to discard the profile. ")


def main():
    if sys.platform != "darwin" or len(sys.argv) != 1 or not sys.stdin.isatty():
        raise SystemExit("Run python3 managed_profile.py in Terminal on the supervising Mac.")

    with tempfile.TemporaryDirectory(dir="/private/tmp") as private:
        folder = Path(private) / "ram"
        folder.mkdir()
        subprocess.run(["/usr/bin/sudo", "/sbin/mount_tmpfs", "-s", "4m", folder], check=True)
        try:
            subprocess.run(["/usr/bin/sudo", "/usr/sbin/chown", str(os.getuid()), folder], check=True)
            offer_profile(folder)
        finally:
            subprocess.run(["/usr/bin/sudo", "/sbin/umount", folder], check=True)


if __name__ == "__main__":
    try:
        main()
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        raise SystemExit("Password entry or installation interrupted.") from None
