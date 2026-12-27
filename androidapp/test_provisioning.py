import base64
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as xml

from provisioning import PACKAGE, provisioning


class ProvisioningTest(unittest.TestCase):
    address = "https://example.invalid/Pureline.apk"

    def test_setup_actions_are_protected_and_the_receiver_matches_the_qr(self):
        manifest = xml.parse(Path(__file__).parent / "app/src/main/AndroidManifest.xml")
        android = "{http://schemas.android.com/apk/res/android}"
        components = {node.get(android + "name"): node for node in manifest.find("application")}
        for name in [".Provisioning", ".Administrator"]:
            self.assertEqual("true", components[name].get(android + "exported"))
            self.assertEqual("android.permission.BIND_DEVICE_ADMIN", components[name].get(android + "permission"))
        for name, action in [(".Provisioning", "GET_PROVISIONING_MODE"), (".Provisioning", "ADMIN_POLICY_COMPLIANCE"),
                             (".MainActivity", "PROVISIONING_SUCCESSFUL")]:
            filters = components[name].findall("intent-filter")
            self.assertTrue(any(f.find(f"action[@{android}name='android.app.action.{action}']") is not None
                                and f.find(f"category[@{android}name='android.intent.category.DEFAULT']") is not None
                                for f in filters))

    @patch("subprocess.check_output")
    def test_signing_certificate_from_the_verified_apk(self, run):
        digest = bytes(range(224, 256))
        run.side_effect = [f"package: name='{PACKAGE}' versionCode='1'",
                           f"Signer #1 certificate SHA-256 digest: {digest.hex()}\n"
                           f"Signer #1 public key SHA-256 digest: {'0' * 64}\n"]
        qr = provisioning("signed.apk", self.address)
        command = run.call_args.args[0]
        self.assertEqual(["apksigner", "verify", "--print-certs"], command[:3])
        self.assertTrue(command[3].endswith("/signed.apk"))
        self.assertEqual(PACKAGE + "/.Administrator", qr["android.app.extra.PROVISIONING_DEVICE_ADMIN_COMPONENT_NAME"])
        self.assertEqual(self.address, qr["android.app.extra.PROVISIONING_DEVICE_ADMIN_PACKAGE_DOWNLOAD_LOCATION"])
        encoded = qr["android.app.extra.PROVISIONING_DEVICE_ADMIN_SIGNATURE_CHECKSUM"]
        self.assertRegex(encoded, r"^[a-zA-Z0-9_-]{43}$")
        self.assertEqual(digest, base64.urlsafe_b64decode(encoded + "="))
        self.assertTrue(qr["android.app.extra.PROVISIONING_LEAVE_ALL_SYSTEM_APPS_ENABLED"])

    @patch("subprocess.check_output")
    def test_build_tools_37(self, run):
        run.side_effect = [f"package: name='{PACKAGE}'", "V2 Signer: certificate SHA-256 digest: " + "ff" * 32]
        qr = provisioning("signed.apk", self.address)
        self.assertEqual("_" * 42 + "8", qr["android.app.extra.PROVISIONING_DEVICE_ADMIN_SIGNATURE_CHECKSUM"])

    @patch("subprocess.check_output")
    def test_no_download_or_fallback_digest(self, run):
        for url in ["http://host/apk", "https:", "https://user@host/file", "https://bad host"]:
            with self.assertRaises(ValueError):
                provisioning("file", url)
        run.assert_not_called()
        run.side_effect = ["package: name='other'", f"package: name='{PACKAGE}'", "no digest",
                           f"package: name='{PACKAGE}'", subprocess.CalledProcessError(1, "apksigner")]
        for error in [ValueError, ValueError, subprocess.CalledProcessError]:
            with self.assertRaises(error):
                provisioning("file", self.address)
