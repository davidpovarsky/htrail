#!/usr/bin/env python3
"""Tiny dummy-file controls only; no model, network, build or conversion."""
import hashlib
import io
from pathlib import Path
import socket
import stat
import tempfile
import unittest
from unittest import mock
import urllib.request
import zipfile

import prepare_pureline_native_assets as prepare


class DummyResponse:
    def __init__(self, body, size=None):
        self.body = io.BytesIO(body)
        self.headers = {} if size is None else {"Content-Length": str(size)}
        self.status = 200

    def geturl(self):
        return "https://release-assets.githubusercontent.com/qualified-dummy"

    def read(self, count):
        return self.body.read(count)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class QualifiedArchiveControls(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="pureline-asset-dummy-")
        self.root = Path(self.temporary.name)
        self.payloads = {
            "Data/com.apple.CoreML/model.mlmodel": b"dummy model description",
            "Data/com.apple.CoreML/weights/weight.bin": b"dummy weights",
            "Manifest.json": b'{"dummy":true}',
        }
        self.rows = [{"path": name, "bytes": len(data),
                      "sha256": hashlib.sha256(data).hexdigest()}
                     for name, data in sorted(self.payloads.items())]
        self.no_network = mock.patch.object(socket, "socket", side_effect=AssertionError("network forbidden"))
        self.no_network.start()

    def tearDown(self):
        self.no_network.stop()
        self.temporary.cleanup()

    def zip_bytes(self, entries=None, *, compression=zipfile.ZIP_STORED, mode=stat.S_IFREG | 0o644):
        entries = list(self.payloads.items()) if entries is None else entries
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            for name, data in entries:
                info = zipfile.ZipInfo(prepare.MODEL_NAME + ".mlpackage/" + name, (1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = mode << 16
                info.compress_type = compression
                archive.writestr(info, data)
        return output.getvalue()

    def test_frozen_production_pins(self):
        self.assertEqual(prepare.RELEASE_ASSET_ID, "812873337")
        self.assertEqual(prepare.ARCHIVE_BYTES, 3843206)
        self.assertEqual(prepare.ARCHIVE_SHA256,
                         "8f467df5c62fa64633d4d11cc6b731c5bc7555a4879c798bc63968c1dcda58a0")
        actual_root = Path(prepare.__file__).resolve().parents[1]
        source = prepare.assets.source_at(actual_root / prepare.assets.RESOURCE_RELATIVE)
        model = next(row for row in source["models"] if row["resource"] == prepare.MODEL_NAME)
        self.assertEqual(len(model["files"]), 3)
        self.assertEqual(sum(row["bytes"] for row in model["files"]), 3842552)

    def test_valid_dummy_archive(self):
        data = self.zip_bytes()
        archive = self.root / "dummy.zip"
        archive.write_bytes(data)
        verified = prepare.read_exact_archive(archive, len(data), hashlib.sha256(data).hexdigest())
        target = self.root / "package"
        prepare.unpack_package(verified, target, self.rows)
        prepare.assets.verify_tree(target, self.rows)

    def test_outer_hash_length_limit_and_symlink(self):
        data = self.zip_bytes()
        archive = self.root / "dummy.zip"
        archive.write_bytes(data)
        for size, digest in [(len(data), "0" * 64), (len(data) + 1, hashlib.sha256(data).hexdigest()),
                             (prepare.MAX_ARCHIVE_BYTES + 1, hashlib.sha256(data).hexdigest())]:
            with self.subTest(size=size, digest=digest), self.assertRaises(prepare.PreparationError):
                prepare.read_exact_archive(archive, size, digest)
        linked = self.root / "alias.zip"
        linked.symlink_to(archive)
        with self.assertRaises(prepare.PreparationError):
            prepare.read_exact_archive(linked, len(data), hashlib.sha256(data).hexdigest())

    def test_inventory_traversal_missing_extra_and_duplicate(self):
        entries = list(self.payloads.items())
        cases = [
            entries[:2],
            entries + [("extra", b"x")],
            entries[:2] + [entries[0]],
            entries[:2] + [("../outside", b"x")],
            entries[:2] + [("/absolute", b"x")],
            entries[:2] + [("Data\\outside", b"x")],
        ]
        for index, items in enumerate(cases):
            target = self.root / f"case-{index}"
            with self.subTest(index=index), self.assertRaises(prepare.PreparationError):
                with mock.patch("warnings.warn"):
                    prepare.unpack_package(self.zip_bytes(items), target, self.rows)
            self.assertFalse(target.exists())

    def test_member_type_compression_length_and_hash(self):
        cases = [
            self.zip_bytes(mode=stat.S_IFLNK | 0o777),
            self.zip_bytes(compression=zipfile.ZIP_DEFLATED),
            self.zip_bytes([(name, value + b"x") for name, value in self.payloads.items()]),
            self.zip_bytes([(name, b"x" * len(value)) for name, value in self.payloads.items()]),
        ]
        for index, data in enumerate(cases):
            target = self.root / f"case-{index}"
            with self.subTest(index=index), self.assertRaises(prepare.PreparationError):
                prepare.unpack_package(data, target, self.rows)
            self.assertFalse(target.exists())

    def test_unrecognized_existing_package_is_not_replaced(self):
        source = {"models": [{"resource": prepare.MODEL_NAME,
                              "sourcePath": "iosapp/GeneratedNativeModels/" + prepare.MODEL_NAME + ".mlpackage",
                              "files": self.rows}], "identity": "dummy-control"}
        repo = self.root / "repo"
        repo.mkdir()
        archive = self.root / "dummy.zip"
        data = self.zip_bytes()
        archive.write_bytes(data)

        def verify_raw(root, manifest, *, supplemental=None):
            prepare.assets.verify_tree(supplemental, self.rows)

        with mock.patch.object(prepare.assets, "source_at", return_value=source), \
                mock.patch.object(prepare.assets, "verify_raw", side_effect=verify_raw), \
                mock.patch.object(prepare, "ARCHIVE_BYTES", len(data)), \
                mock.patch.object(prepare, "ARCHIVE_SHA256", hashlib.sha256(data).hexdigest()), \
                mock.patch.object(tempfile, "tempdir", str(self.root)):
            result = prepare.prepare(repo, archive=archive)
            installed = repo / source["models"][0]["sourcePath"]
            prepare.assets.verify_tree(installed, self.rows)
            self.assertFalse(result["reusedExactPackage"])
            self.assertEqual(result["modelInferenceCalls"], 0)
            self.assertTrue(prepare.prepare(repo)["reusedExactPackage"])
            damaged = installed / "Manifest.json"
            damaged.write_bytes(b"owned invalid destination")
            with self.assertRaises(prepare.assets.AssetError):
                prepare.prepare(repo, archive=archive)
            self.assertEqual(damaged.read_bytes(), b"owned invalid destination")
            self.assertFalse(list(installed.parent.glob(".pureline-native-stage-*")))
            self.assertFalse(list(self.root.glob("pureline-qualified-native-assets-*")))

    def test_numeric_same_repository_only(self):
        self.assertEqual(prepare.asset_endpoint("123", prepare.REPOSITORY),
                         "https://api.github.com/repos/davidpovarsky/htrail/releases/assets/123")
        for value in ["", "0", "-1", "01", "1/../../x", "https://example.org/x", "1\n", "1" * 21]:
            with self.subTest(value=value), self.assertRaises(prepare.PreparationError):
                prepare.asset_endpoint(value, prepare.REPOSITORY)
        with self.assertRaises(prepare.PreparationError):
            prepare.asset_endpoint("123", "another/repository")

    def test_redirect_hosts_and_authorization(self):
        for url in ["http://api.github.com/x", "https://example.org/x",
                    "https://api.github.com.evil.invalid/x", "https://user@api.github.com/x",
                    "https://api.github.com:444/x", "https://api.github.com/x#fragment"]:
            with self.subTest(url=url), self.assertRaises((ValueError, prepare.PreparationError)):
                prepare.checked_location(url)
        request = urllib.request.Request(prepare.asset_endpoint("123", prepare.REPOSITORY),
                                         headers={"Authorization": "Bearer dummy"})
        request.add_unredirected_header("Authorization", "Bearer dummy")
        redirected = prepare.AssetRedirect().redirect_request(
            request, None, 302, "Found", {}, "https://release-assets.githubusercontent.com/x?dummy=1")
        self.assertIsNotNone(redirected)
        self.assertFalse(any(key.lower() == "authorization" for mapping in
                             (redirected.headers, redirected.unredirected_hdrs) for key in mapping))

    def test_mocked_authenticated_bounded_download(self):
        body = b"dummy archive transport"
        opener = mock.Mock()
        opener.open.return_value = DummyResponse(body, len(body))
        with mock.patch.dict("os.environ", {"GH_TOKEN": "dummy_token", "GITHUB_REPOSITORY": prepare.REPOSITORY}), \
                mock.patch.object(prepare, "ARCHIVE_BYTES", len(body)), \
                mock.patch("urllib.request.build_opener", return_value=opener):
            destination = self.root / "download.zip"
            prepare.download_archive("123", destination)
        self.assertEqual(destination.read_bytes(), body)
        request = opener.open.call_args.args[0]
        self.assertEqual(request.unredirected_hdrs["Authorization"], "Bearer dummy_token")
        self.assertNotIn("dummy_token", request.full_url)
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 15)

    def test_mocked_incomplete_oversized_and_wrong_declared_size(self):
        for index, response in enumerate([DummyResponse(b"x" * 9), DummyResponse(b"x" * 11),
                                          DummyResponse(b"x" * 10, 11)]):
            opener = mock.Mock()
            opener.open.return_value = response
            with self.subTest(index=index), \
                    mock.patch.dict("os.environ", {"GH_TOKEN": "dummy_token", "GITHUB_REPOSITORY": prepare.REPOSITORY}), \
                    mock.patch.object(prepare, "ARCHIVE_BYTES", 10), \
                    mock.patch("urllib.request.build_opener", return_value=opener), \
                    self.assertRaises(prepare.PreparationError):
                prepare.download_archive("123", self.root / f"download-{index}.zip")

    def test_public_download_optional_token_and_cooperative_deadline(self):
        public_opener = mock.Mock()
        public_opener.open.return_value = DummyResponse(b"public", 6)
        with mock.patch.dict("os.environ", {"GH_TOKEN": "", "GITHUB_REPOSITORY": prepare.REPOSITORY}), \
                mock.patch.object(prepare, "ARCHIVE_BYTES", 6), \
                mock.patch("urllib.request.build_opener", return_value=public_opener):
            prepare.download_archive("123", self.root / "public.zip")
        self.assertEqual((self.root / "public.zip").read_bytes(), b"public")
        self.assertNotIn("Authorization", public_opener.open.call_args.args[0].unredirected_hdrs)
        with mock.patch.dict("os.environ", {"GH_TOKEN": "invalid\nheader", "GITHUB_REPOSITORY": prepare.REPOSITORY}), \
                self.assertRaises(prepare.PreparationError):
            prepare.download_archive("123", self.root / "none.zip")
        opener = mock.Mock()
        opener.open.return_value = DummyResponse(b"dummy")
        with mock.patch.dict("os.environ", {"GH_TOKEN": "dummy_token", "GITHUB_REPOSITORY": prepare.REPOSITORY}), \
                mock.patch("urllib.request.build_opener", return_value=opener), \
                mock.patch("time.monotonic", side_effect=[0, 61]), \
                self.assertRaises(prepare.PreparationError):
            prepare.download_archive("123", self.root / "late.zip")


if __name__ == "__main__":
    unittest.main(verbosity=2)
