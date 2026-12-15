import ast
from pathlib import Path
import unittest

from continue_fp16_zero_trace import (
    compatible_registry_guard, guard_metadata_delta, metadata_core_sha,
)
from test_fp16_zero_diagnosis import FakeGraph, FakeValue, FakeValues


def registry():
    schemas = [{"name": "GlobalAveragePool", "domain": "com.ms.internal.nhwc", "since_version": 1,
                "min_input": 1, "max_input": 1, "min_output": 1, "max_output": 1, "deprecated": False}]
    kernels = [{"op_name": "GlobalAveragePool", "domain": "com.ms.internal.nhwc",
                "provider": "CPUExecutionProvider", "version_range": [1, 2147483647],
                "type_constraints": {"T": ["tensor(float16)"]}}]
    return schemas, kernels


class RegistryTests(unittest.TestCase):
    def test_exact_unique_relevant_schema_supported(self):
        self.assertEqual(compatible_registry_guard(*registry()), 1)

    def test_no_schema_and_multiple_versions_rejected(self):
        schemas, kernels = registry()
        for rows in ([], schemas + [dict(schemas[0], since_version=2)], schemas * 2):
            with self.subTest(rows=rows), self.assertRaisesRegex(RuntimeError, "nonunique"):
                compatible_registry_guard(rows, kernels)

    def test_wrong_domain_operator_version_boolean_deprecated_rejected(self):
        schemas, kernels = registry()
        for change in ({"domain": "other"}, {"name": "Conv"}, {"since_version": 2},
                       {"since_version": True}, {"deprecated": True}, {"deprecated": 0}):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                compatible_registry_guard([dict(schemas[0], **change)], kernels)

    def test_arity_unknown_boolean_or_extra_rejected(self):
        schemas, kernels = registry()
        for value in (2, True, "1", 0, -1):
            with self.subTest(value=value), self.assertRaises(RuntimeError):
                compatible_registry_guard([dict(schemas[0], max_input=value)], kernels)

    def test_gpu_or_duplicate_cpu_kernel_not_substituted(self):
        schemas, kernels = registry()
        for rows in ([], [dict(kernels[0], provider="CUDAExecutionProvider")], kernels * 2):
            with self.subTest(rows=rows), self.assertRaises(RuntimeError):
                compatible_registry_guard(schemas, rows)

    def test_incompatible_version_range_or_dtype_rejected(self):
        schemas, kernels = registry()
        for change in ({"version_range": [2, 99]}, {"version_range": [True, 99]},
                       {"version_range": [1]}, {"type_constraints": {"T": ["tensor(float)"]}},
                       {"type_constraints": {"T": ["tensor(float16)", "tensor(float)"]}},
                       {"domain": "other"}, {"op_name": "Conv"}):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                compatible_registry_guard(schemas, [dict(kernels[0], **change)])


class FakeModel:
    def __init__(self):
        self.graph = FakeGraph()
        self.opset_import = FakeValues([FakeValue(b"default18"), FakeValue(b"microsoft1")])
        self.core = b"nodes-attributes-weights-inputs-metadata"
        self.fail = False

    def ClearField(self, name):
        assert name == "opset_import"
        self.opset_import.clear()

    def SerializeToString(self, deterministic=False):
        if self.fail:
            raise ValueError("serialization-failed")
        return b"|".join([self.core, b",".join(x.data for x in self.graph.output),
                          b",".join(x.data for x in self.graph.value_info),
                          b",".join(x.data for x in self.opset_import)])


class MetadataTests(unittest.TestCase):
    def test_normalized_hash_preserves_model_and_ignores_only_allowed_scopes(self):
        model = FakeModel(); before = model.SerializeToString()
        first = metadata_core_sha(model)
        self.assertEqual(model.SerializeToString(), before)
        model.opset_import.append(FakeValue(b"compatible1"))
        model.graph.output.append(FakeValue(b"trace"))
        self.assertEqual(metadata_core_sha(model), first)
        model.graph.value_info.append(FakeValue(b"forbidden-change"))
        self.assertNotEqual(metadata_core_sha(model), first)

    def test_computational_or_other_metadata_change_is_detected(self):
        model = FakeModel(); before = metadata_core_sha(model)
        model.core += b"changed-node-attribute"
        self.assertNotEqual(metadata_core_sha(model), before)

    def test_scopes_are_restored_after_serialization_failure(self):
        model = FakeModel(); original_imports = [x.data for x in model.opset_import]
        original_outputs = [x.data for x in model.graph.output]; model.fail = True
        with self.assertRaises(ValueError):
            metadata_core_sha(model)
        self.assertEqual([x.data for x in model.opset_import], original_imports)
        self.assertEqual([x.data for x in model.graph.output], original_outputs)

    def test_only_appended_compatible_import_and_unchanged_original_output_accepted(self):
        before = {"core": "same", "imports": [b"default18", b"microsoft1"]}
        after = {"core": "same", "imports": before["imports"] + [b"compatible1"], "original_outputs": [b"embedding"]}
        guard_metadata_delta(before, after, b"compatible1", [b"embedding"])

    def test_changed_import_order_value_extra_or_original_output_rejected(self):
        before = {"core": "same", "imports": [b"default18", b"microsoft1"]}
        after = {"core": "same", "imports": before["imports"] + [b"compatible1"], "original_outputs": [b"embedding"]}
        mutations = [dict(after, imports=[b"microsoft1", b"default18", b"compatible1"]),
                     dict(after, imports=[b"default19", b"microsoft1", b"compatible1"]),
                     dict(after, imports=after["imports"] + [b"extra"]),
                     dict(after, original_outputs=[b"changed-shape"]), dict(after, core="changed")]
        for changed in mutations:
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                guard_metadata_delta(before, changed, b"compatible1", [b"embedding"])


class FixedBudgetSourceTests(unittest.TestCase):
    def test_only_one_forward_and_one_session_constructor_call_site(self):
        path = Path(__file__).with_name("continue_fp16_zero_trace.py")
        tree = ast.parse(path.read_text())
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
        self.assertEqual(sum(isinstance(node.func, ast.Name) and node.func.id == "load_session" for node in calls), 1)
        self.assertEqual(sum(isinstance(node.func, ast.Attribute) and node.func.attr == "run" and
                             isinstance(node.func.value, ast.Name) and node.func.value.id == "session" for node in calls), 1)
        self.assertFalse(any(isinstance(node.func, ast.Attribute) and node.func.attr == "InferenceSession" for node in calls))


if __name__ == "__main__":
    unittest.main()
