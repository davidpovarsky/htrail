import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from verify_native_svg_dependency import verify


class SVGDependencyVerificationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "iosapp"
        self.packages = self.root / "SourcePackages"
        self.checkout = self.packages / "checkouts/SwiftDraw"
        self.checkout.mkdir(parents=True)
        self.git("init", "-q")
        (self.checkout / "Package.swift").write_text("// test fixture\n")
        self.git("add", "Package.swift")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Fixture")
        self.revision = self.git("rev-parse", "HEAD").strip()
        self.repository = "https://github.com/swhitty/SwiftDraw.git"
        self.pin = {
            "schema": 1, "identity": "swiftdraw", "revision": self.revision,
            "repository": self.repository, "sourceModified": False,
        }
        self.write_json(self.project / "DependencyPins/SwiftDraw.json", self.pin)
        self.entry = {
            "packageRef": {"identity": "swiftdraw", "location": self.repository},
            "state": {"name": "sourceControlCheckout", "checkoutState": {"revision": self.revision}},
            "subpath": "SwiftDraw",
        }
        self.write_state(self.entry)

    def git(self, *arguments):
        return subprocess.check_output(["git", "-C", str(self.checkout), *arguments], text=True)

    @staticmethod
    def write_json(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def write_state(self, *rows):
        self.write_json(self.packages / "workspace-state.json", {"object": {"dependencies": list(rows)}})

    def test_uses_exact_workspace_checkout_when_lock_is_missing(self):
        for name in ("checkout", "sourceControlCheckout"):
            with self.subTest(name=name):
                self.entry["state"]["name"] = name
                self.write_state(self.entry)
                result = verify(self.project, source_packages_directory=self.packages)
                self.assertTrue(result["verified"])
                self.assertEqual(result["revision"], self.revision)
                self.assertIn("workspaceStateSHA256", result)

    def test_existing_lock_mismatch_cannot_fall_back_to_workspace(self):
        lock = self.project / "HTTrailiOS.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved"
        row = {"identity": "swiftdraw", "location": self.repository, "state": {"revision": "0" * 40}}
        self.write_json(lock, {"pins": [row]})
        with self.assertRaisesRegex(ValueError, "revision differs"):
            verify(self.project, source_packages_directory=self.packages)
        row["state"]["revision"] = self.revision
        self.write_json(lock, {"pins": [row]})
        self.assertIn("resolvedSHA256", verify(self.project, source_packages_directory=self.packages))

    def test_rejects_workspace_with_wrong_repository_or_duplicate(self):
        self.entry["packageRef"]["location"] = "https://example.invalid/SwiftDraw.git"
        self.write_state(self.entry)
        with self.assertRaisesRegex(ValueError, "repository differs"):
            verify(self.project, source_packages_directory=self.packages)
        self.write_state(self.entry, self.entry)
        with self.assertRaisesRegex(ValueError, "exactly once"):
            verify(self.project, source_packages_directory=self.packages)

    def test_workspace_state_cannot_attest_a_modified_checkout(self):
        (self.checkout / "Package.swift").write_text("// modified fixture\n")
        with self.assertRaisesRegex(ValueError, "reviewed clean revision"):
            verify(self.project, source_packages_directory=self.packages)


if __name__ == "__main__":
    unittest.main()
