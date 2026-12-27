import contextlib
import io
import os
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch
import uuid
import warnings

import managed_profile as generator


class ManagedProfileTests(unittest.TestCase):
    def test_exact_restrictions_and_removal_password(self):
        sample = str(uuid.uuid4()) + "<&>"
        with patch.object(generator.getpass, "getpass", side_effect=[sample, sample]):
            root = plistlib.loads(generator.profile())
        self.assertEqual(root["PayloadType"], "Configuration")
        self.assertIs(root["PayloadRemovalDisallowed"], True)
        limits, removal = root["PayloadContent"]
        self.assertEqual(limits["PayloadType"], "com.apple.applicationaccess")
        self.assertEqual({k for k in limits if not k.startswith("Payload")},
                         {"allowAppRemoval", "allowEraseContentAndSettings"})
        self.assertIs(limits["allowAppRemoval"], False)
        self.assertIs(limits["allowEraseContentAndSettings"], False)
        self.assertEqual(removal["PayloadType"], "com.apple.profileRemovalPassword")
        self.assertEqual(removal["RemovalPassword"], sample)
        entries = [root, limits, removal]
        self.assertEqual(len({uuid.UUID(p["PayloadUUID"]) for p in entries}), 3)
        self.assertEqual(len({p["PayloadIdentifier"] for p in entries}), 3)
        self.assertTrue(all(p["PayloadVersion"] == 1 for p in entries))

    def test_rejects_blank_mismatch_and_echo(self):
        for answers in [["  "], ["a", "b"], ["a\rb"]]:
            with patch.object(generator.getpass, "getpass", side_effect=answers):
                with self.assertRaises(SystemExit):
                    generator.profile()
        with patch.object(generator.getpass, "getpass", side_effect=generator.getpass.fallback_getpass):
            with self.assertRaises(generator.getpass.GetPassWarning):
                generator.profile()

    def test_no_disk_fallback(self):
        with tempfile.TemporaryDirectory() as private, patch.object(generator, "profile") as prompt:
            folder = Path(private) / "empty"
            folder.mkdir()
            with self.assertRaises(SystemExit):
                generator.offer_profile(folder)
            prompt.assert_not_called()
            self.assertEqual(list(folder.iterdir()), [])

    @unittest.skipUnless(os.path.ismount("/dev/shm"), "requires Linux shared memory")
    def test_private_file_discarded_even_on_interrupt(self):
        folder = Path("/dev/shm")
        output = io.StringIO()
        sample = str(uuid.uuid4())

        def interrupt(_):
            self.path = Path(output.getvalue().splitlines()[-1])
            self.assertEqual(self.path.suffix, ".mobileconfig")
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
            self.assertIn(sample.encode(), self.path.read_bytes())
            raise KeyboardInterrupt

        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output), \
                patch.object(generator.getpass, "getpass", return_value=sample), \
                patch("builtins.input", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            generator.offer_profile(folder)
        self.assertNotIn(sample, output.getvalue())
        self.assertFalse(self.path.exists())
