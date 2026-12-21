#!/usr/bin/env python3
"""Focused dummy-file import controls. No model inference, conversion or network."""
import hashlib
import io
import json
from pathlib import Path
import socket
import stat
import tempfile
import unittest
from unittest import mock
import zipfile

import prepare_qualified_mobileclip_assets as prepare


class MobileCLIPImportControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pureline-mobileclip-control-")
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.payloads = {row["path"]: ("dummy:" + row["path"]).encode() for row in prepare.FILES}
        self.rows = [{"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                     for name, data in sorted(self.payloads.items())]
        self.source = {
            "identity": "dummy-control",
            "models": [{"resource": prepare.MODEL_NAME,
                        "files": [dict(row, path=row["path"][len(prepare.PACKAGE_NAME) + 1:])
                                  for row in self.rows if row["path"].startswith(prepare.PACKAGE_NAME + "/")]}],
            "originalVendorPromptSHA256": next(row["sha256"] for row in self.rows if row["path"] == "MobileCLIP2S2PromptEmbeddings.json"),
            "originalVendorManifestSHA256": next(row["sha256"] for row in self.rows if row["path"] == "MobileCLIP2S2ModelManifest.json"),
        }
        self.no_network = mock.patch.object(socket, "socket", side_effect=AssertionError("network forbidden"))
        self.no_network.start()

    def tearDown(self):
        self.no_network.stop()
        self.temp.cleanup()

    def archive_bytes(self, entries=None, *, mode=stat.S_IFREG | 0o644, compression=zipfile.ZIP_STORED):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            for name, data in (self.payloads.items() if entries is None else entries):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = mode << 16
                info.compress_type = compression
                archive.writestr(info, data)
        return output.getvalue()

    def stage_archive(self):
        data = self.archive_bytes()
        archive = self.root / "dummy.zip"
        archive.write_bytes(data)
        with mock.patch.object(prepare, "FILES", self.rows), \
                mock.patch.object(prepare, "ARCHIVE_BYTES", len(data)), \
                mock.patch.object(prepare, "ARCHIVE_SHA256", hashlib.sha256(data).hexdigest()), \
                mock.patch.object(prepare.assets, "source_at", return_value=self.source), \
                mock.patch.object(tempfile, "tempdir", str(self.root)):
            return prepare.prepare(self.repo, archive=archive)

    def test_production_inputs_match_frozen_manifest_without_publication_default(self):
        repo = Path(prepare.__file__).resolve().parents[1]
        source, files = prepare.qualified_files(repo)
        self.assertEqual(source["identity"], "pureline-native-balanced-yolox-v2-20261128")
        self.assertEqual(len(files), 7)
        self.assertEqual(prepare.ARCHIVE_BYTES, 71802694)
        self.assertEqual(prepare.ARCHIVE_SHA256,
                         "250b0879d18f23813641244ec37d69ef69d3f4c408f4098eca192ef3ad4fa0bb")
        self.assertFalse(hasattr(prepare, "RELEASE_ASSET_ID"))

    def test_valid_import_reuse_and_no_model_calls(self):
        result = self.stage_archive()
        self.assertTrue(result["passed"])
        self.assertEqual(result["modelInferenceCalls"], 0)
        self.assertEqual(result["modelConversions"], 0)
        self.assertEqual(len(result["installedTargets"]), 5)
        target = self.repo / prepare.MODELS_RELATIVE
        before = {row["path"]: (target / row["path"]).stat().st_mtime_ns for row in self.rows}
        self.assertTrue(self.stage_archive()["reusedAllInputs"])
        self.assertEqual(before, {row["path"]: (target / row["path"]).stat().st_mtime_ns for row in self.rows})
        self.assertFalse(list(target.glob(".pureline-mobileclip-stage-*")))
        self.assertFalse(list(self.root.glob("pureline-qualified-mobileclip-*")))

    def test_bad_existing_sidecar_prevents_any_install(self):
        target = self.repo / prepare.MODELS_RELATIVE
        target.mkdir(parents=True)
        bad = target / "MobileCLIP2S2PromptEmbeddings.json"
        bad.write_bytes(b"foreign data")
        with self.assertRaises((prepare.assets.AssetError, prepare.releases.PreparationError)):
            self.stage_archive()
        self.assertEqual(bad.read_bytes(), b"foreign data")
        self.assertEqual([p.name for p in target.iterdir()], [bad.name])

    def test_partial_exact_sidecar_is_preserved(self):
        target = self.repo / prepare.MODELS_RELATIVE
        target.mkdir(parents=True)
        name = "MobileCLIP2S2PromptEmbeddings.json"
        (target / name).write_bytes(self.payloads[name])
        stamp = (target / name).stat().st_mtime_ns
        result = self.stage_archive()
        self.assertEqual(result["reusedTargets"], [name])
        self.assertEqual(len(result["installedTargets"]), 4)
        self.assertEqual(stamp, (target / name).stat().st_mtime_ns)

    def test_symlink_destination_parent_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.repo / "Vendor").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(prepare.releases.PreparationError):
            self.stage_archive()
        self.assertEqual(list(outside.iterdir()), [])

    def test_exact_members_reject_extra_missing_duplicate_traversal(self):
        entries = list(self.payloads.items())
        cases = [entries[:-1], entries + [("extra", b"x")],
                 entries[:-1] + [entries[0]], entries[:-1] + [("../outside", b"x")]]
        for entries in cases:
            with self.subTest(entries=[name for name, _ in entries]), \
                    mock.patch("warnings.warn"), \
                    self.assertRaises(prepare.releases.PreparationError):
                prepare.read_members(self.archive_bytes(entries), self.rows)

    def test_member_type_encoding_size_and_hash_rejected(self):
        cases = [self.archive_bytes(mode=stat.S_IFLNK | 0o777),
                 self.archive_bytes(compression=zipfile.ZIP_DEFLATED),
                 self.archive_bytes([(name, data + b"x") for name, data in self.payloads.items()]),
                 self.archive_bytes([(name, b"x" * len(data)) for name, data in self.payloads.items()])]
        for data in cases:
            with self.assertRaises(prepare.releases.PreparationError):
                prepare.read_members(data, self.rows)

    def test_no_input_does_not_guess_or_download_asset(self):
        with mock.patch.object(prepare, "FILES", self.rows), \
                mock.patch.object(prepare.assets, "source_at", return_value=self.source), \
                mock.patch.object(prepare.releases, "download_archive") as download, \
                self.assertRaises(prepare.releases.PreparationError):
            prepare.prepare(self.repo)
        download.assert_not_called()

    def test_explicit_download_passes_exact_bound_to_shared_transport(self):
        data = self.archive_bytes()
        def download(asset_id, destination, **kwargs):
            self.assertEqual(asset_id, "123")
            self.assertEqual(kwargs, {"expected_bytes": len(data), "deadline_seconds": 120})
            destination.write_bytes(data)
        with mock.patch.object(prepare, "FILES", self.rows), \
                mock.patch.object(prepare, "ARCHIVE_BYTES", len(data)), \
                mock.patch.object(prepare, "ARCHIVE_SHA256", hashlib.sha256(data).hexdigest()), \
                mock.patch.object(prepare.assets, "source_at", return_value=self.source), \
                mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": prepare.releases.REPOSITORY}), \
                mock.patch.object(prepare.releases, "download_archive", side_effect=download):
            result = prepare.prepare(self.repo, asset_id="123")
        self.assertEqual(result["releaseAssetID"], "123")
        self.assertEqual(result["inputKind"], "qualified-release-archive")


if __name__ == "__main__":
    unittest.main(verbosity=2)
