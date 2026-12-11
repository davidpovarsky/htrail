#!/usr/bin/env python3
"""Fail-closed conditional composition controls using small dummy bytes."""
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

import compose_qualified_mobileclip_source as compose


class CompositionControls(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pureline-composition-control-")
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.input = self.root / "converted"
        self.input.mkdir()
        self.output = self.root / "composed"
        self.templates = self.repo / compose.TEMPLATE_RELATIVE
        self.payloads = {row["path"]: ("qualified:" + row["path"]).encode()
                         for row in compose.qualified.FILES}
        self.expected = [{"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                         for name, data in sorted(self.payloads.items())]
        for name, data in self.payloads.items():
            path = self.input / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if name == compose.WEIGHT_PATH else b"synthetic fresh metadata")
            if name != compose.WEIGHT_PATH:
                path = self.templates / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        self.pins = mock.patch.object(compose.qualified, "qualified_files",
                                      return_value=({"identity": "dummy-control"}, self.expected))
        self.pins.start()

    def tearDown(self):
        self.pins.stop()
        self.temp.cleanup()

    def run_composition(self):
        return compose.compose(self.repo, self.input, self.output)

    def test_valid_weight_restores_exact_source_without_changing_inputs(self):
        before = compose.assets.inventory(self.input)
        result = self.run_composition()
        self.assertTrue(result["passed"], result)
        self.assertTrue(result["weightGuard"]["passed"])
        self.assertTrue(result["outputModelFilesWritten"])
        self.assertEqual(result["modelConversions"], 0)
        self.assertEqual(result["modelInferenceCalls"], 0)
        self.assertEqual(result["sourceBefore"], before)
        self.assertEqual(result["sourceAfter"], before)
        compose.assets.verify_tree(self.output, self.expected)

    def test_wrong_weight_size_or_hash_never_writes_output(self):
        weight = self.input / compose.WEIGHT_PATH
        original = weight.read_bytes()
        for data in [original + b"x", b"x" * len(original)]:
            weight.write_bytes(data)
            before = compose.assets.inventory(self.input)
            result = self.run_composition()
            self.assertFalse(result["passed"])
            self.assertFalse(result["weightGuard"]["passed"])
            self.assertFalse(result["temporaryCompositionAttempted"])
            self.assertFalse(result["outputModelFilesWritten"])
            self.assertFalse(self.output.exists())
            self.assertEqual(compose.assets.inventory(self.input), before)
            self.assertFalse(list(self.root.glob(".pureline-exact-compose-*")))

    def test_missing_weight_fails_before_materialization(self):
        (self.input / compose.WEIGHT_PATH).unlink()
        result = self.run_composition()
        self.assertFalse(result["passed"])
        self.assertIsNone(result["weightGuard"]["observed"])
        self.assertFalse(result["temporaryCompositionAttempted"])
        self.assertFalse(self.output.exists())

    def test_unexpected_file_directory_or_symlink_is_rejected(self):
        extra = self.input / "unexpected"
        for kind in ["file", "directory", "symlink"]:
            if kind == "file":
                extra.write_bytes(b"x")
            elif kind == "directory":
                extra.mkdir()
            else:
                extra.symlink_to(self.root, target_is_directory=True)
            result = self.run_composition()
            self.assertFalse(result["passed"])
            self.assertFalse(self.output.exists())
            if kind == "directory":
                extra.rmdir()
            else:
                extra.unlink()

    def test_modified_template_fails_without_output(self):
        target = self.templates / "MobileCLIP2S2ModelManifest.json"
        target.write_bytes(b"unqualified")
        result = self.run_composition()
        self.assertFalse(result["passed"])
        self.assertTrue(result["weightGuard"]["passed"])
        self.assertFalse(result["temporaryCompositionAttempted"])
        self.assertFalse(self.output.exists())

    def test_unknown_existing_output_is_never_replaced(self):
        self.output.mkdir()
        marker = self.output / "foreign"
        marker.write_bytes(b"preserve")
        result = self.run_composition()
        self.assertFalse(result["passed"])
        self.assertEqual(marker.read_bytes(), b"preserve")
        self.assertEqual([path.name for path in self.output.iterdir()], ["foreign"])

    def test_exact_output_reuse_preserves_mtimes_but_still_checks_new_weight(self):
        self.assertTrue(self.run_composition()["passed"])
        times = {row["path"]: (self.output / row["path"]).stat().st_mtime_ns for row in self.expected}
        result = self.run_composition()
        self.assertTrue(result["passed"])
        self.assertTrue(result["reusedExactOutput"])
        self.assertFalse(result["outputModelFilesWritten"])
        self.assertEqual(times, {row["path"]: (self.output / row["path"]).stat().st_mtime_ns for row in self.expected})
        (self.input / compose.WEIGHT_PATH).write_bytes(b"wrong new weight")
        self.assertFalse(self.run_composition()["passed"])
        compose.assets.verify_tree(self.output, self.expected)

    def test_output_inside_source_is_rejected(self):
        self.output = self.input / "nested"
        before = compose.assets.inventory(self.input)
        result = self.run_composition()
        self.assertFalse(result["passed"])
        self.assertFalse(self.output.exists())
        self.assertEqual(compose.assets.inventory(self.input), before)

    def test_input_change_during_copy_never_publishes_output(self):
        real_copy = shutil.copyfile
        mutated = False
        def copy_then_mutate(source, target):
            nonlocal mutated
            result = real_copy(source, target)
            if Path(source) == self.input / compose.WEIGHT_PATH and not mutated:
                (self.input / compose.WEIGHT_PATH).write_bytes(b"changed after read")
                mutated = True
            return result
        with mock.patch.object(compose.shutil, "copyfile", side_effect=copy_then_mutate):
            result = self.run_composition()
        self.assertFalse(result["passed"])
        self.assertFalse(result["outputModelFilesWritten"])
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".pureline-exact-compose-*")))


class ProductionTemplateControl(unittest.TestCase):
    def test_six_original_files_are_exact_and_weights_remain_external(self):
        repo = Path(compose.__file__).resolve().parents[1]
        source, expected = compose.qualified.qualified_files(repo)
        small = [row for row in expected if row["path"] != compose.WEIGHT_PATH]
        self.assertEqual(len(small), 6)
        self.assertEqual(sum(row["bytes"] for row in small), 403858)
        compose.assets.verify_tree(repo / compose.TEMPLATE_RELATIVE, small)
        self.assertFalse((repo / compose.TEMPLATE_RELATIVE / compose.WEIGHT_PATH).exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
