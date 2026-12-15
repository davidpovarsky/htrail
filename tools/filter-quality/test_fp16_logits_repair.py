#!/usr/bin/env python3
"""Pure graph/number controls. No runtime session or source-image access."""
import copy
import unittest
import numpy as np
import onnx
from onnx import TensorProto as T, helper
from repair_fp16_logits import repair, find_cuts, prove_only_declared_changes


def fixture():
    nodes, info, outputs, weights = [], [], [], []
    for i in range(4):
        prefix = f"opaque{i}"
        weight = helper.make_tensor(prefix+"w", T.FLOAT, [2, 2], [1, 0, 0, 1])
        weights.append(weight)
        for name, dtype in (("dot", T.FLOAT), ("half", T.FLOAT16), ("up", T.FLOAT)):
            info.append(helper.make_tensor_value_info(prefix+name, dtype, [1, 2]))
        output = helper.make_tensor_value_info(prefix+"out", T.FLOAT, [1, 2])
        outputs.append(output)
        nodes.extend([
            helper.make_node("MatMul", ["x", weight.name], [prefix+"dot"], name=prefix+"m"),
            helper.make_node("Cast", [prefix+"dot"], [prefix+"half"], name=prefix+"d", to=T.FLOAT16),
            helper.make_node("Cast", [prefix+"half"], [prefix+"up"], name=prefix+"u", to=T.FLOAT),
            helper.make_node("Softmax", [prefix+"up"], [output.name], name=prefix+"s", axis=-1),
        ])
    return helper.make_model(helper.make_graph(nodes, "fixture",
        [helper.make_tensor_value_info("x", T.FLOAT, [1, 2])], outputs,
        initializer=weights, value_info=info), opset_imports=[helper.make_opsetid("", 17)])


class Controls(unittest.TestCase):
    def test_exact_four_with_opaque_names(self):
        source = fixture()
        original = source.SerializeToString()
        fixed, proof = repair(source)
        self.assertEqual(original, source.SerializeToString())
        self.assertEqual(len(fixed.graph.node), 8)
        self.assertEqual(proof["removed_generated_casts"], 8)
        onnx.checker.check_model(fixed)
        self.assertTrue(all(node.input[0].endswith("dot") for node in fixed.graph.node if node.op_type == "Softmax"))

    def test_other_consumer_rejected(self):
        model = fixture()
        model.graph.node.append(helper.make_node("Identity", ["opaque0half"], ["extra"], name="extra"))
        with self.assertRaisesRegex(ValueError, "other-consumers"):
            repair(model)

    def test_exported_narrow_edge_rejected(self):
        model = fixture()
        model.graph.output.append(helper.make_tensor_value_info("opaque0half", T.FLOAT16, [1, 2]))
        with self.assertRaisesRegex(ValueError, "exported"):
            repair(model)

    def test_wrong_downcast_target_rejected(self):
        model = fixture()
        model.graph.node[1].attribute[0].i = T.FLOAT
        with self.assertRaisesRegex(ValueError, "nonexact"):
            repair(model)

    def test_unknown_cast_attribute_rejected(self):
        model = fixture()
        model.graph.node[1].attribute.append(helper.make_attribute("saturate", 1))
        with self.assertRaisesRegex(ValueError, "nonexact"):
            repair(model)

    def test_missing_metadata_rejected(self):
        model = fixture()
        del model.graph.value_info[0]
        with self.assertRaisesRegex(ValueError, "metadata"):
            repair(model)

    def test_shape_disagreement_rejected(self):
        model = fixture()
        model.graph.value_info[1].type.tensor_type.shape.dim[-1].dim_value = 3
        with self.assertRaisesRegex(ValueError, "shape"):
            repair(model)

    def test_changed_domain_rejected(self):
        model = fixture()
        model.graph.node[0].domain = "untrusted"
        with self.assertRaisesRegex(ValueError, "domain"):
            repair(model)

    def test_count_not_four_rejected(self):
        model = fixture()
        del model.graph.node[12:]
        with self.assertRaises(ValueError):
            repair(model)

    def test_duplicate_writer_rejected(self):
        model = fixture()
        model.graph.node.append(helper.make_node("Identity", ["x"], ["opaque0dot"], name="duplicate"))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            repair(model)

    def test_independent_proof_rejects_weight_change(self):
        model = fixture()
        fixed, _ = repair(model)
        fixed.graph.initializer[0].float_data[0] = 2
        with self.assertRaisesRegex(ValueError, "weights"):
            prove_only_declared_changes(model, fixed, find_cuts(model))

    def test_independent_proof_rejects_operator_attribute_change(self):
        model = fixture()
        fixed, _ = repair(model)
        fixed.graph.node[1].attribute[0].i = 0
        with self.assertRaisesRegex(ValueError, "attribute"):
            prove_only_declared_changes(model, fixed, find_cuts(model))

    def test_independent_proof_rejects_graph_output_change(self):
        model = fixture()
        fixed, _ = repair(model)
        fixed.graph.output[0].name = "changed"
        with self.assertRaisesRegex(ValueError, "other-model-fields"):
            prove_only_declared_changes(model, fixed, find_cuts(model))

    def test_narrowing_can_destroy_finite_stable_softmax(self):
        # Generic arithmetic witness only; no model, weights or public input.
        values = np.asarray([70000.0, 0.0], dtype=np.float32)
        direct = np.exp(values - np.max(values))
        direct /= np.sum(direct)
        with np.errstate(over="ignore", invalid="ignore"):
            narrowed = values.astype(np.float16).astype(np.float32)
            broken = np.exp(narrowed - np.max(narrowed))
            broken /= np.sum(broken)
        self.assertTrue(np.isfinite(direct).all())
        self.assertFalse(np.isfinite(narrowed).all())
        self.assertFalse(np.isfinite(broken).all())


if __name__ == "__main__":
    unittest.main()
