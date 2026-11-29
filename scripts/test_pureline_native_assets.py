#!/usr/bin/env python3
"""No-model negative controls for the exact product resource/build guard."""
import importlib.util
import json
from pathlib import Path
import shutil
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

    def test_duplicate_inventory_and_traversal_fails(self):
        root = self.bundle / (self.models[0]["resource"] + ".mlmodelc")
        entry = self.models[0]["files"][0]
        with self.assertRaises(assets.AssetError): assets.verify_tree(root, [entry, entry])
        for path in ["../weights.bin", "/weights.bin", "a//b", "a/./b", "a\\b"]:
            with self.assertRaises(assets.AssetError): assets.verify_tree(root, [dict(entry, path=path)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
