#!/usr/bin/env python3
"""No-model negative controls for the exact product resource/build guard."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("assets", Path(__file__).with_name("pureline_native_assets.py"))
assets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assets)


class ProductAssetControls(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pureline-native-assets-control-")
        self.bundle = Path(self.temporary.name)
        resource = Path(__file__).resolve().parents[1] / assets.RESOURCE_RELATIVE
        for name in [assets.SOURCE_NAME, assets.BANK_NAME]:
            shutil.copyfile(resource / name, self.bundle / name)
        self.source = assets.source_at(self.bundle)
        self.models = []
        for entry in self.source["models"]:
            root = self.bundle / (entry["resource"] + ".mlmodelc")
            root.mkdir()
            (root / "weights.bin").write_bytes(b"owned test bytes")
            self.models.append({"resource": entry["resource"], "files": assets.inventory(root)})
        self.manifest = {"schema": 1, "identity": self.source["identity"], "sourceManifestSHA256": assets.SOURCE_SHA, "models": self.models}
        self.write_manifest()

    def tearDown(self):
        self.temporary.cleanup()

    def write_manifest(self):
        (self.bundle / assets.COMPILED_NAME).write_text(json.dumps(self.manifest))

    def test_valid_identity_does_not_run_model(self):
        result = assets.verify_bundle(self.bundle)
        self.assertTrue(result["passed"])
        self.assertEqual(result["modelInferenceCalls"], 0)
        self.assertEqual(result["modelCount"], 3)

    def test_mutated_bank_fails(self):
        path = self.bundle / assets.BANK_NAME
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)

    def test_mutated_source_identity_fails(self):
        path = self.bundle / assets.SOURCE_NAME
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)

    def test_mutated_compiled_resource_fails(self):
        path = self.bundle / (self.models[0]["resource"] + ".mlmodelc") / "weights.bin"
        path.write_bytes(b"owned test byteZ")
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)

    def test_extra_or_missing_resource_fails(self):
        root = self.bundle / (self.models[0]["resource"] + ".mlmodelc")
        extra = root / "extra.bin"
        extra.write_bytes(b"0")
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)
        extra.unlink()
        (root / "weights.bin").unlink()
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)

    def test_symlink_fails_without_following(self):
        root = self.bundle / (self.models[0]["resource"] + ".mlmodelc")
        (root / "alias").symlink_to(self.bundle, target_is_directory=True)
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)

    def test_duplicate_or_wrong_model_set_fails(self):
        self.manifest["models"] = self.models[:2] + [self.models[0]]
        self.write_manifest()
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)

    def test_stale_compiler_manifest_source_fails(self):
        self.manifest["sourceManifestSHA256"] = "0" * 64
        self.write_manifest()
        with self.assertRaises(assets.AssetError): assets.verify_bundle(self.bundle)

    def test_changed_identity_error_identifies_exact_file(self):
        root = self.bundle / (self.models[0]["resource"] + ".mlmodelc")
        expected = self.models[0]["files"]
        (root / "weights.bin").write_bytes(b"changed bytes")
        with self.assertRaises(assets.AssetError) as caught:
            assets.verify_tree(root, expected)
        prefix = "Model file identity mismatch: "
        self.assertTrue(str(caught.exception).startswith(prefix))
        detail = json.loads(str(caught.exception)[len(prefix):])
        self.assertEqual(detail["resource"], root.name)
        self.assertEqual(detail["omittedDifferences"], 0)
        row = detail["differences"][0]
        self.assertEqual(row["status"], "changed")
        self.assertEqual(row["path"], "weights.bin")
        self.assertEqual(row["expected"], expected[0])
        self.assertEqual(row["actual"], assets.inventory(root)[0])

    def test_inventory_difference_distinguishes_missing_and_extra(self):
        expected = [{"path": "missing", "bytes": 1, "sha256": "a" * 64}]
        actual = [{"path": "extra", "bytes": 2, "sha256": "b" * 64}]
        rows = assets.inventory_differences(expected, actual)
        self.assertEqual([(row["path"], row["status"]) for row in rows],
                         [("extra", "extra"), ("missing", "missing")])

    def test_inspection_collects_all_models_without_staging(self):
        resource = self.bundle / assets.RESOURCE_RELATIVE
        resource.mkdir(parents=True)
        for name in [assets.SOURCE_NAME, assets.BANK_NAME]:
            shutil.copyfile(self.bundle / name, resource / name)
        before = {path.relative_to(self.bundle).as_posix()
                  for path in self.bundle.rglob("*")}
        result = assets.inspect_raw(self.bundle)
        self.assertFalse(result["passed"])
        self.assertEqual(result["modelInferenceCalls"], 0)
        self.assertEqual(len(result["models"]), 3)
        self.assertTrue(all(not row["passed"] for row in result["models"]))
        self.assertTrue(result["metadata"][0]["passed"])
        self.assertFalse(result["metadata"][1]["passed"])
        self.assertFalse(result["metadata"][2]["passed"])
        after = {path.relative_to(self.bundle).as_posix()
                 for path in self.bundle.rglob("*")}
        self.assertEqual(before, after)

    def test_inspection_cli_reports_nonzero_on_invalid_source(self):
        command = [sys.executable, str(Path(__file__).with_name("pureline_native_assets.py")),
                   "inspect-raw", "--repo-root", str(self.bundle)]
        process = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(process.returncode, 1)
        result = json.loads(process.stdout)
        self.assertFalse(result["passed"])
        self.assertEqual(result["modelInferenceCalls"], 0)
        self.assertEqual(result["sourceManifestSHA256"], assets.SOURCE_SHA)

    def test_duplicate_inventory_and_traversal_fails(self):
        root = self.bundle / (self.models[0]["resource"] + ".mlmodelc")
        entry = self.models[0]["files"][0]
        with self.assertRaises(assets.AssetError): assets.verify_tree(root, [entry, entry])
        for path in ["../weights.bin", "/weights.bin", "a//b", "a/./b", "a\\b"]:
            with self.assertRaises(assets.AssetError): assets.verify_tree(root, [dict(entry, path=path)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
