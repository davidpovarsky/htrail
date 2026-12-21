"""Pure topology controls; no ONNX Runtime import, model session or image call."""
import copy
import hashlib
import unittest

from gelu_fp32_groups import (
    discover_gelu_groups, float32_hex, verify_complete_fp32_groups, plan_internal_roundtrip_repair,
)


def scalar_node(name, value):
    return {"name": name, "op_type": "Constant", "domain": "", "inputs": [], "outputs": [name + ":0"],
            "attributes_sha256": "synthetic-constant", "has_subgraphs": False,
            "scalar": {"dtype": 1, "shape": [], "float32_hex": float32_hex(value), "tensor_sha256": "synthetic"}}


def node(name, kind, inputs):
    return {"name": name, "op_type": kind, "domain": "", "inputs": inputs, "outputs": [name + ":0"],
            "attributes_sha256": "synthetic-arithmetic", "has_subgraphs": False}


def fixture(layout="input-first", commuted=False):
    constants = [scalar_node("sqrt2", 2 ** .5), scalar_node("one", 1), scalar_node("half", .5)]
    arithmetic = [node("divide", "Div", ["x", "sqrt2:0"]), node("erf", "Erf", ["divide:0"]),
                  node("add", "Add", ["erf:0", "one:0"])]
    if layout == "input-first":
        arithmetic += [node("mul1", "Mul", ["x", "add:0"]), node("mul2", "Mul", ["mul1:0", "half:0"])]
    elif layout == "half-first":
        arithmetic += [node("mul1", "Mul", ["half:0", "add:0"]), node("mul2", "Mul", ["mul1:0", "x"])]
    elif layout == "prescale":
        arithmetic += [node("mul1", "Mul", ["half:0", "x"]), node("mul2", "Mul", ["mul1:0", "add:0"])]
    else:
        raise ValueError(layout)
    if commuted:
        for entry in arithmetic:
            if entry["op_type"] in ("Add", "Mul"):
                entry["inputs"].reverse()
    nodes = constants + arithmetic
    for index, entry in enumerate(nodes): entry["index"] = index
    return {"nodes": nodes, "scalar_initializers": {}, "tensor_types": {},
            "graph_inputs": ["x"], "graph_outputs": ["mul2:0"]}


def named(graph, name):
    return next(x for x in graph["nodes"] if x["name"] == name)


class GeluTopologyTests(unittest.TestCase):
    def test_all_exact_layouts_and_operand_orders_are_complete(self):
        for layout in ("input-first", "half-first", "prescale"):
            for commuted in (False, True):
                value = discover_gelu_groups(fixture(layout, commuted), expected_erf_count=1)
                self.assertEqual(value["arithmetic_node_count"], 5)
                self.assertEqual(len(value["node_block_list"]), 8)
                self.assertEqual(value["groups"][0]["source_tensor"], "x")
                self.assertEqual(value["groups"][0]["output_tensor"], "mul2:0")
                self.assertEqual(value["model_calls"], 0)

    def test_const_initializers_are_pinned_without_inventing_node_names(self):
        graph = fixture()
        half = named(graph, "half")
        graph["scalar_initializers"]["half:0"] = half["scalar"]
        graph["nodes"].remove(half)
        value = discover_gelu_groups(graph, 1)
        self.assertEqual(len(value["node_block_list"]), 7)
        self.assertIsNone(value["groups"][0]["constants"][2]["node"])

    def test_shared_constant_is_visible_but_internal_arithmetic_cannot_be_shared(self):
        graph = fixture()
        extra = node("outside", "Add", ["one:0", "x"])
        extra["index"] = len(graph["nodes"])
        graph["nodes"].append(extra)
        value = discover_gelu_groups(graph, 1)
        self.assertEqual(value["groups"][0]["constants"][1]["outside_consumer_nodes"], ["outside"])
        extra["inputs"] = ["erf:0", "x"]
        with self.assertRaisesRegex(ValueError, "branching"):
            discover_gelu_groups(graph, 1)

    def test_every_erf_count_must_match_and_bool_is_not_a_count(self):
        for count in (0, 2, 54, True):
            with self.assertRaisesRegex(ValueError, "erf-count"):
                discover_gelu_groups(fixture(), count)

    def test_exact_float32_scalars_are_required(self):
        for name, value in (("sqrt2", 1.414), ("one", 1.01), ("half", .49)):
            graph = fixture()
            named(graph, name)["scalar"]["float32_hex"] = float32_hex(value)
            with self.assertRaises(ValueError): discover_gelu_groups(graph, 1)
        graph = fixture()
        named(graph, "sqrt2")["scalar"]["dtype"] = 10
        with self.assertRaises(ValueError): discover_gelu_groups(graph, 1)

    def test_division_operand_order_is_not_commutative(self):
        graph = fixture()
        named(graph, "divide")["inputs"].reverse()
        with self.assertRaisesRegex(ValueError, "divisor"):
            discover_gelu_groups(graph, 1)

    def test_multiply_must_reuse_exact_original_input(self):
        graph = fixture()
        named(graph, "mul1")["inputs"] = ["different-x", "add:0"]
        with self.assertRaises(ValueError): discover_gelu_groups(graph, 1)

    def test_exporting_an_internal_value_fails(self):
        graph = fixture()
        graph["graph_outputs"].append("divide:0")
        with self.assertRaisesRegex(ValueError, "exported"):
            discover_gelu_groups(graph, 1)

    def test_duplicate_writers_names_and_subgraphs_fail(self):
        for mutation in ("output", "name", "subgraph"):
            graph = fixture()
            if mutation == "output": named(graph, "mul2")["outputs"] = ["mul1:0"]
            if mutation == "name": named(graph, "mul2")["name"] = "mul1"
            if mutation == "subgraph": named(graph, "mul2")["has_subgraphs"] = True
            with self.assertRaises(ValueError): discover_gelu_groups(graph, 1)

    def test_domain_or_arity_changes_fail(self):
        for mutation in ("domain", "arity"):
            graph = fixture()
            if mutation == "domain": named(graph, "erf")["domain"] = "custom.approximate"
            if mutation == "arity": named(graph, "erf")["inputs"].append("x")
            with self.assertRaises(ValueError): discover_gelu_groups(graph, 1)

    def test_node_names_do_not_define_pattern(self):
        graph = fixture()
        for index, entry in enumerate(graph["nodes"]): entry["name"] = "opaque-" + str(index)
        value = discover_gelu_groups(graph, 1)
        self.assertEqual(value["group_count"], 1)
        self.assertEqual(value["arithmetic_node_count"], 5)

    def test_proof_changes_when_original_attribute_identity_changes(self):
        graph = fixture()
        original = discover_gelu_groups(graph, 1)
        changed = copy.deepcopy(graph)
        named(changed, "erf")["attributes_sha256"] = "different-original-attribute-bytes"
        after = discover_gelu_groups(changed, 1)
        self.assertNotEqual(original["topology_sha256"], after["topology_sha256"])


class CompleteFP32RegionTests(unittest.TestCase):
    def setUp(self):
        self.original = fixture()
        self.proof = discover_gelu_groups(self.original, 1)
        self.converted = copy.deepcopy(self.original)
        self.converted["tensor_types"] = {value: 1 for entry in self.converted["nodes"] for value in entry["outputs"]}
        self.converted["tensor_types"]["x"] = 1

    def audit(self):
        return verify_complete_fp32_groups(self.original, self.converted, self.proof)

    def add_cast(self, name, input_name, target):
        item = node(name, "Cast", [input_name])
        item.update(index=len(self.converted["nodes"]), cast_to=target)
        self.converted["nodes"].append(item)
        self.converted["tensor_types"][name + ":0"] = target
        return name + ":0"

    def test_complete_original_float32_group_passes(self):
        self.assertTrue(self.audit()["all_original_gelu_activations_float32"])

    def test_any_missing_or_half_arithmetic_type_fails(self):
        for value in (None, 10):
            self.converted["tensor_types"]["erf:0"] = value
            with self.assertRaisesRegex(ValueError, "not-completely-float32"):
                self.audit()

    def test_internal_half_round_trip_is_rejected_even_when_each_operator_is_float32(self):
        half = self.add_cast("internal-half", "divide:0", 10)
        restored = self.add_cast("internal-float", half, 1)
        named(self.converted, "erf")["inputs"] = [restored]
        with self.assertRaisesRegex(ValueError, "internal-cast"):
            self.audit()

    def test_boundary_half_to_float_is_allowed_for_both_uses(self):
        self.converted["tensor_types"]["x"] = 10
        restored = self.add_cast("boundary-float", "x", 1)
        named(self.converted, "divide")["inputs"][0] = restored
        named(self.converted, "mul1")["inputs"][0] = restored
        value = self.audit()
        self.assertEqual(value["groups"][0]["source_boundary"]["casts"], [{"from": 10, "to": 1}])

    def test_boundary_paths_with_different_rounding_fail(self):
        self.converted["tensor_types"]["x"] = 10
        restored = self.add_cast("boundary-float", "x", 1)
        half_again = self.add_cast("unwanted-half", restored, 10)
        twice = self.add_cast("unwanted-float", half_again, 1)
        named(self.converted, "divide")["inputs"][0] = restored
        named(self.converted, "mul1")["inputs"][0] = twice
        with self.assertRaisesRegex(ValueError, "precision-paths-differ"):
            self.audit()

    def test_constant_half_round_trip_cannot_hide_behind_float32_operand(self):
        half = self.add_cast("constant-half", "one:0", 10)
        restored = self.add_cast("constant-float", half, 1)
        named(self.converted, "add")["inputs"][1] = restored
        with self.assertRaisesRegex(ValueError, "scalar-cast"):
            self.audit()

    def test_arithmetic_or_constant_attributes_cannot_change(self):
        for name in ("erf", "sqrt2"):
            entry = named(self.converted, name)
            old = entry["attributes_sha256"]
            entry["attributes_sha256"] = "modified"
            with self.assertRaises(ValueError): self.audit()
            entry["attributes_sha256"] = old


CAST_PINS = {dtype: hashlib.sha256(("synthetic-to-" + str(dtype)).encode()).hexdigest() for dtype in (1, 10)}


def individually_blocked_graph(original, proof):
    """Model the inspected pinned converter's per-node input/output casts."""
    candidate = copy.deepcopy(original)
    candidate["tensor_types"] = {value: 10 for entry in candidate["nodes"] for value in entry["outputs"]}
    candidate["tensor_types"].update({value: 10 for value in candidate["graph_inputs"]})
    existing = set()
    def add_cast(name, source, output, dtype):
        if name in existing:
            return
        existing.add(name)
        value = node(name, "Cast", [source])
        value.update(index=len(candidate["nodes"]), outputs=[output], cast_to=dtype,
                     attributes_sha256=CAST_PINS[dtype])
        candidate["nodes"].append(value)
        candidate["tensor_types"][output] = dtype
    blocked = set(proof["node_block_list"])
    for entry in list(candidate["nodes"]):
        if entry["name"] not in blocked:
            continue
        for index, value in enumerate(entry["inputs"]):
            output = value + "__to_float32"
            add_cast(value + "__up", value, output, 1)
            entry["inputs"][index] = output
        for index, value in enumerate(entry["outputs"]):
            source = value + "__float32_source"
            entry["outputs"][index] = source
            candidate["tensor_types"][source] = 1
            add_cast(value + "__down", source, value, 10)
    return candidate


class TargetedRoundTripRepairTests(unittest.TestCase):
    def setUp(self):
        self.original = fixture()
        self.proof = discover_gelu_groups(self.original, 1)
        self.converted = individually_blocked_graph(self.original, self.proof)

    def plan(self):
        return plan_internal_roundtrip_repair(self.original, self.converted, self.proof, CAST_PINS)

    def test_repairs_all_seven_internal_edges_and_keeps_both_boundaries(self):
        with self.assertRaises(ValueError):
            verify_complete_fp32_groups(self.original, self.converted, self.proof)
        before = copy.deepcopy(self.converted)
        repair, after = self.plan()
        self.assertEqual(self.converted, before)
        self.assertEqual(len(repair["rewires"]), 7)
        self.assertEqual(len(repair["removed_cast_nodes"]), 14)
        self.assertEqual(repair["retained_shared_cast_names"], [])
        casts = {entry["name"] for entry in after["nodes"] if entry["op_type"] == "Cast"}
        self.assertEqual(casts, {"x__up", "mul2:0__down"})
        self.assertTrue(verify_complete_fp32_groups(self.original, after, self.proof)["all_original_gelu_activations_float32"])

    def test_shared_external_half_consumer_keeps_its_required_downcast(self):
        outside = node("outside", "Add", ["one:0", "x"])
        outside["index"] = len(self.original["nodes"])
        self.original["nodes"].append(outside)
        self.original["graph_outputs"].append("outside:0")
        self.proof = discover_gelu_groups(self.original, 1)
        self.converted = individually_blocked_graph(self.original, self.proof)
        outside_before = copy.deepcopy(named(self.converted, "outside"))
        repair, after = self.plan()
        self.assertEqual(repair["retained_shared_cast_names"], ["one:0__down"])
        self.assertEqual(len(repair["removed_cast_nodes"]), 13)
        self.assertEqual(named(after, "outside"), outside_before)
        self.assertEqual(named(after, "one:0__down")["outputs"], ["one:0"])

    def test_wrong_cast_target_attributes_and_domain_are_not_removed(self):
        for field, bad in (("cast_to", 10), ("attributes_sha256", "different-attributes"), ("domain", "custom.domain")):
            entry = named(self.converted, "divide:0__up")
            old = entry[field]
            entry[field] = bad
            with self.assertRaisesRegex(ValueError, "exact-converter-cast"):
                self.plan()
            entry[field] = old

    def test_original_cast_cannot_be_removed_as_a_generated_cast(self):
        original_cast = node("divide:0__up", "Cast", ["unused-original-input"])
        original_cast["index"] = len(self.original["nodes"])
        self.original["nodes"].append(original_cast)
        with self.assertRaisesRegex(ValueError, "exact-converter-cast"):
            self.plan()

    def test_wrong_parent_tensor_cannot_be_rewired_to_the_expected_one(self):
        named(self.converted, "divide:0__down")["inputs"] = ["one:0__float32_source"]
        with self.assertRaisesRegex(ValueError, "original-internal-edge"):
            self.plan()

    def test_no_cast_repair_is_needed_for_an_already_complete_region(self):
        self.converted = copy.deepcopy(self.original)
        self.converted["tensor_types"] = {value: 1 for entry in self.converted["nodes"] for value in entry["outputs"]}
        self.converted["tensor_types"]["x"] = 1
        repair, after = self.plan()
        self.assertEqual(repair["rewires"], [])
        self.assertEqual(repair["removed_cast_nodes"], [])
        self.assertEqual(after, self.converted)

    def test_unrelated_dead_cast_is_not_removed(self):
        extra = node("unrelated-dead", "Cast", ["x"])
        extra.update(index=len(self.converted["nodes"]), cast_to=1, attributes_sha256=CAST_PINS[1])
        self.converted["nodes"].append(extra)
        self.converted["tensor_types"]["unrelated-dead:0"] = 1
        repair, after = self.plan()
        self.assertEqual(named(after, "unrelated-dead"), extra)
        self.assertNotIn("unrelated-dead", {entry["name"] for entry in repair["removed_cast_nodes"]})


if __name__ == "__main__":
    unittest.main()
