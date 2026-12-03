import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from diagnose_fp16_zero import (
    MAX_OUTPUT_BYTES, bounded_outputs, choose_boundaries, computation_sha_without_intermediate_info,
    dependency_inventory, exact_broadcast_shape, graph_core_sha, output_summary,
)


def descriptor(name, shape=None, dtype=1):
    shape = [1, 512] if shape is None else shape
    return {"name": name, "shape": shape, "dtype": dtype,
            "bytes": int(np.prod(shape)) * (4 if dtype == 1 else 2)}


def normalization_fixture():
    specification = [
        ("stem", "Conv", ["image"], "stem_out", "/visual/trunk/stem/conv"),
        ("gemm", "Gemm", ["stem_out", "weights"], "g", "linear"),
        ("numerator", "Cast", ["g"], "gh", "to_half"),
        ("norm", "ReduceL2", ["g"], "n", "norm"),
        ("denominator", "Cast", ["n"], "nh", "norm_to_half"),
        ("epsilon", "Constant", [], "epsilon", "epsilon"),
        ("clip", "Clip", ["nh", "epsilon"], "clipped", "clip"),
        ("shape", "Shape", ["gh"], "shape", "shape"),
        ("expand", "Expand", ["clipped", "shape"], "expanded", "expand"),
        ("divide", "Div", ["gh", "expanded"], "normalized", "divide"),
        ("output", "Cast", ["normalized"], "embedding", "to_float"),
    ]
    nodes = [{"name": name, "op_type": op, "inputs": inputs, "outputs": [output]}
             for _, op, inputs, output, name in specification]
    values = {name: descriptor(name, dtype=10 if name in {"gh", "nh", "clipped", "expanded", "normalized"} else 1)
              for name in ["stem_out", "g", "gh", "n", "nh", "clipped", "expanded", "normalized", "embedding"]}
    for name in ["n", "nh", "clipped"]:
        values[name] = descriptor(name, [1, 1], values[name]["dtype"])
    return nodes, values


class SummaryTests(unittest.TestCase):
    def test_finite_nonzero(self):
        value = output_summary(np.asarray([[3, 4]], dtype=np.float32))
        self.assertEqual(value["norm_l2_float64"], 5.0)
        self.assertTrue(value["finite_positive_norm"])
        self.assertEqual(value["finite_count"], 2)

    def test_finite_zero_is_distinct(self):
        value = output_summary(np.zeros((1, 512), dtype=np.float32))
        self.assertTrue(value["all_finite"])
        self.assertTrue(value["zero_norm"])
        self.assertFalse(value["finite_positive_norm"])
        self.assertEqual(value["finite_zero_count"], 512)

    def test_nonfinite_categories_are_separate_and_json_finite(self):
        value = output_summary(np.asarray([[np.nan, np.inf, -np.inf, 0, 2]], dtype=np.float32))
        self.assertEqual((value["nan_count"], value["positive_infinity_count"], value["negative_infinity_count"]), (1, 1, 1))
        self.assertIsNone(value["norm_l2_float64"])
        self.assertFalse(value["zero_norm"])
        self.assertEqual(value["finite_zero_count"], 1)
        json.dumps(value, allow_nan=False)

    def test_integer_observation_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "non-floating"):
            output_summary(np.asarray([0], dtype=np.int64))


class BoundaryTests(unittest.TestCase):
    def test_scalar_and_exact_byte_limit(self):
        self.assertEqual(bounded_outputs([descriptor("s", [])]), 4)
        self.assertEqual(bounded_outputs([descriptor("full", [MAX_OUTPUT_BYTES // 4])]), MAX_OUTPUT_BYTES)

    def test_over_budget_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "byte-cap"):
            bounded_outputs([descriptor("full", [MAX_OUTPUT_BYTES // 4 + 1])])
        with self.assertRaisesRegex(RuntimeError, "output-count"):
            bounded_outputs([descriptor(str(i), [1]) for i in range(17)])

    def test_duplicate_wrong_size_and_bool_rejected(self):
        cases = [
            [descriptor("a"), descriptor("a")],
            [dict(descriptor("a"), bytes=1)],
            [dict(descriptor("a"), dtype=True)],
            [dict(descriptor("a"), shape=[True, 512])],
            [dict(descriptor("a"), shape=[-1, 512])],
        ]
        for rows in cases:
            with self.subTest(rows=rows), self.assertRaises(RuntimeError):
                bounded_outputs(rows)

    def test_entire_normalization_chain_includes_downcasts(self):
        nodes, values = normalization_fixture()
        result = choose_boundaries(nodes, values, "embedding")
        names = {x["name"] for x in result}
        self.assertEqual(names, set(values))
        self.assertTrue({"g", "gh", "n", "nh", "clipped", "expanded", "normalized", "embedding"} <= names)
        self.assertNotIn("shape", names)
        self.assertNotIn("epsilon", names)

    def test_missing_norm_type_rejected_before_any_session(self):
        nodes, values = normalization_fixture()
        del values["nh"]
        with self.assertRaisesRegex(RuntimeError, "unknown-terminal"):
            choose_boundaries(nodes, values, "embedding")

    def test_unexpected_terminal_architecture_rejected(self):
        nodes, values = normalization_fixture()
        nodes[1]["op_type"] = "MatMul"
        with self.assertRaisesRegex(RuntimeError, "terminal-gemm"):
            choose_boundaries(nodes, values, "embedding")

    def test_shared_gemm_is_selected_once(self):
        nodes, values = normalization_fixture()
        result = choose_boundaries(nodes, values, "embedding")
        self.assertEqual(sum(x["name"] == "g" for x in result), 1)

    def test_terminal_chain_wins_over_large_stage(self):
        nodes, values = normalization_fixture()
        values["stem_out"] = descriptor("stem_out", [MAX_OUTPUT_BYTES // 4])
        result = choose_boundaries(nodes, values, "embedding")
        self.assertNotIn("stem_out", {x["name"] for x in result})
        self.assertIn("nh", {x["name"] for x in result})


class FakeValue:
    def __init__(self, data=b""):
        self.data = data

    def SerializeToString(self, deterministic=False):
        return self.data

    def ParseFromString(self, data):
        self.data = data


class FakeValues(list):
    def add(self):
        item = FakeValue()
        self.append(item)
        return item


class FakeGraph:
    def __init__(self):
        self.output = FakeValues([FakeValue(b"embedding")])
        self.value_info = FakeValues([FakeValue(b"symbolic-intermediate")])

    def ClearField(self, name):
        assert name in ("output", "value_info")
        getattr(self, name).clear()


class FakeModel:
    def __init__(self):
        self.graph = FakeGraph()
        self.core = b"fixed-nodes-and-weights"
        self.fail = False

    def SerializeToString(self, deterministic=False):
        if self.fail:
            raise ValueError("serialization-failed")
        return self.core + b"|" + b",".join(x.data for x in self.graph.output) + b"|" + b",".join(x.data for x in self.graph.value_info)


class CoreIdentityTests(unittest.TestCase):
    def test_only_output_declarations_are_ignored_and_restored(self):
        model = FakeModel()
        original = model.SerializeToString()
        first = graph_core_sha(model)
        self.assertEqual(original, model.SerializeToString())
        model.graph.output.append(FakeValue(b"norm"))
        self.assertEqual(first, graph_core_sha(model))
        self.assertEqual([x.data for x in model.graph.output], [b"embedding", b"norm"])
        model.core += b"changed"
        self.assertNotEqual(first, graph_core_sha(model))

    def test_restore_on_serialization_exception(self):
        model = FakeModel()
        model.fail = True
        with self.assertRaises(ValueError):
            graph_core_sha(model)
        self.assertEqual([x.data for x in model.graph.output], [b"embedding"])


class DependencyInventoryTests(unittest.TestCase):
    def test_code_and_metadata_pinned_bundled_test_models_excluded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = ["onnx/__init__.py", "onnx/native.so", "onnx/__pycache__/cache.pyc",
                     "onnx-1.17.0.dist-info/METADATA", "onnx-1.17.0.dist-info/RECORD",
                     "onnx/backend/test/data/irrelevant.py", "onnx/backend/test/data/fixture.onnx"]
            for name in paths:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            actual = dependency_inventory(root)
            self.assertEqual({x["path"] for x in actual}, set(paths[:5]))
            self.assertEqual(actual, sorted(actual, key=lambda x: x["path"]))

    def test_importable_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "onnx").mkdir()
            (root / "source").write_text("test")
            (root / "onnx/alias.py").symlink_to(root / "source")
            with self.assertRaisesRegex(RuntimeError, "dependency-symlink"):
                dependency_inventory(root)


class ExactShapeProofTests(unittest.TestCase):
    def test_fixed_shape_broadcasts_and_scalar(self):
        self.assertEqual(exact_broadcast_shape([1, 1], [1, 512]), [1, 512])
        self.assertEqual(exact_broadcast_shape([1], [2, 3]), [2, 3])
        self.assertEqual(exact_broadcast_shape([], [1, 512]), [1, 512])
        self.assertEqual(exact_broadcast_shape([2, 1], [1, 3]), [2, 3])

    def test_unknown_boolean_nonpositive_and_conflict_rejected(self):
        for left, right in [([True], [1]), ([0], [1]), ([-1], [1]), (["N"], [1]), ([2, 2], [1, 512])]:
            with self.subTest(left=left, right=right), self.assertRaises(RuntimeError):
                exact_broadcast_shape(left, right)

    def test_metadata_hash_preserves_every_other_model_field(self):
        model = FakeModel()
        original = model.SerializeToString()
        digest = computation_sha_without_intermediate_info(model)
        self.assertEqual(original, model.SerializeToString())
        model.graph.value_info[0].data = b"proved-intermediate"
        self.assertEqual(digest, computation_sha_without_intermediate_info(model))
        model.graph.output[0].data = b"changed-output-contract"
        self.assertNotEqual(digest, computation_sha_without_intermediate_info(model))

    def test_metadata_restored_after_hash_error(self):
        model = FakeModel()
        model.fail = True
        with self.assertRaises(ValueError):
            computation_sha_without_intermediate_info(model)
        self.assertEqual([x.data for x in model.graph.value_info], [b"symbolic-intermediate"])


if __name__ == "__main__":
    unittest.main()
