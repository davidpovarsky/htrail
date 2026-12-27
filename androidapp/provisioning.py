"""Print the JSON to encode as a setup QR. Put Android SDK Build Tools on PATH."""
import argparse
import base64
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

PACKAGE = "com.davidpovarsky.pureline"


def provisioning(apk, address):
    url = urlsplit(address)
    if (url.scheme != "https" or not url.hostname or url.username is not None or url.fragment
            or any(c.isspace() for c in address)):
        raise ValueError("Use a direct HTTPS download address")
    apk = str(Path(apk).resolve())
    manifest = subprocess.check_output(["aapt2", "dump", "badging", apk], text=True)
    if not manifest.startswith(f"package: name='{PACKAGE}'"):
        raise ValueError("Expected a Pureline APK")
    verified = subprocess.check_output(["apksigner", "verify", "--print-certs", apk], text=True)
    match = re.search(r"^(?:Signer #1|V[1-4](?:\.1)? Signer:) certificate SHA-256 digest: ([0-9a-fA-F]{64})$", verified, re.M)
    if not match:
        raise ValueError("Missing signing certificate digest")
    digest = base64.urlsafe_b64encode(bytes.fromhex(match[1])).decode().rstrip("=")
    return {
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_COMPONENT_NAME": PACKAGE + "/.Administrator",
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_PACKAGE_DOWNLOAD_LOCATION": address,
        "android.app.extra.PROVISIONING_DEVICE_ADMIN_SIGNATURE_CHECKSUM": digest,
        "android.app.extra.PROVISIONING_LEAVE_ALL_SYSTEM_APPS_ENABLED": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk")
    parser.add_argument("address")
    args = parser.parse_args()
    try:
        print(json.dumps(provisioning(args.apk, args.address), separators=(",", ":")))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
