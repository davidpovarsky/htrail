#!/usr/bin/env python3
"""No-model controls for per-suite acceptance and retained denominators."""
import copy
import unittest
from qualify_balanced_known_google import suite_gate

def fixture(allow, block):
    source = [{"id": f"a{i}", "expected": "allow", "sha256": str(i)} for i in range(allow)]
    source += [{"id": f"b{i}", "expected": "block", "sha256": str(i + allow)} for i in range(block)]
    observed = [{**r, "correct": True, "valid_decision": True} for r in source]
    return source, observed

class KnownAcceptance(unittest.TestCase):
    def test_exact_ninety_class_boundary(self):
        source, rows = fixture(20, 20)
        for index in [0, 1, 20, 21]: rows[index]["correct"] = False
        self.assertTrue(suite_gate("example", source, rows)["passed"])
    def test_pooled_success_does_not_hide_failed_class(self):
        source, rows = fixture(18, 16)
        rows[0]["correct"] = rows[1]["correct"] = False
        self.assertFalse(suite_gate("fourth34", source, rows)["passed"])
    def test_original_total_floor_is_additional(self):
        source, rows = fixture(118, 122)
        for row in rows[:5]: row["correct"] = False
        self.assertFalse(suite_gate("holdout240", source, rows)["passed"])
        rows[4]["correct"] = True
        self.assertTrue(suite_gate("holdout240", source, rows)["passed"])
    def test_missing_retains_denominator(self):
        source, rows = fixture(18, 16)
        result = suite_gate("fourth34", source, rows[:-1])
        self.assertFalse(result["passed"])
        self.assertEqual(result["by_label"]["block"]["n"], 16)
        self.assertEqual(result["by_label"]["block"]["errors_incomplete_or_unrun"], 1)
    def test_placeholder_not_recognition(self):
        source, rows = fixture(20, 20)
        rows[20]["valid_decision"] = False
        self.assertFalse(suite_gate("example", source, rows)["passed"])
    def test_duplicate_rejected(self):
        source, rows = fixture(20, 20)
        self.assertFalse(suite_gate("example", source, rows + [copy.deepcopy(rows[0])])["passed"])
    def test_foreign_rejected(self):
        source, rows = fixture(20, 20)
        self.assertFalse(suite_gate("example", source, rows + [{"id": "foreign"}])["passed"])
    def test_runtime_error_is_not_a_success(self):
        source, rows = fixture(20, 20)
        rows[0]["error_type"] = "RuntimeError"
        self.assertFalse(suite_gate("example", source, rows)["passed"])

if __name__ == "__main__":
    unittest.main()
