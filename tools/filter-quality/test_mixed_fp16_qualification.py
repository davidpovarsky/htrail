"""Synthetic evidence-gate controls. No ONNX sessions, downloads or image models."""
import unittest

import numpy as np

from qualify_mixed_fp16 import CLASSES, ReplaySession, compare_vectors, meets_comparison, tensor_sha, timing_gate


def row():
    scores = dict(zip(CLASSES, (0.7, 0.1, 0.15, 0.05)))
    return {"id": "test", "input_sha256": "exact-input", "banks": {
        name: {"winner": "woman", "scores": scores.copy()} for name in ("original", "experimental")}}


class NumericGateTests(unittest.TestCase):
    def setUp(self):
        self.vector = np.arange(1, 513, dtype=np.float32)

    def test_identical_outputs_pass_and_preserve_raw_equality(self):
        value = compare_vectors(self.vector, self.vector.copy(), row(), row())
        self.assertTrue(value["raw_embedding_bitwise_equal"])
        self.assertTrue(meets_comparison(value, .999999, 1e-6))

    def test_probability_drift_in_either_bank_fails(self):
        other = row()
        other["banks"]["experimental"]["scores"].update(woman=.68, man=.12)
        value = compare_vectors(self.vector, self.vector, row(), other)
        self.assertFalse(meets_comparison(value, .9999, .01))

    def test_winner_flip_fails_despite_small_probability_difference(self):
        a, b = row(), row()
        a["banks"]["original"] = {"winner": "woman", "scores": dict(zip(CLASSES, (.451, .449, .05, .05)))}
        b["banks"]["original"] = {"winner": "man", "scores": dict(zip(CLASSES, (.449, .451, .05, .05)))}
        self.assertFalse(meets_comparison(compare_vectors(self.vector, self.vector, a, b), .9999, .01))

    def test_nan_zero_shape_and_input_mismatch_cannot_pass(self):
        for vector in (np.full(512, np.nan), np.zeros(512), np.ones(511)):
            with self.assertRaises(RuntimeError):
                compare_vectors(self.vector, vector, row(), row())
        other = row()
        other["input_sha256"] = "different-input"
        with self.assertRaises(RuntimeError):
            compare_vectors(self.vector, self.vector, row(), other)

    def test_wrong_or_missing_probabilities_cannot_pass(self):
        for mutation in ("missing", "nonfinite", "sum", "winner"):
            other = row()
            target = other["banks"]["original"]
            if mutation == "missing": del target["scores"]["uncertain"]
            if mutation == "nonfinite": target["scores"]["woman"] = float("nan")
            if mutation == "sum": target["scores"]["woman"] = .8
            if mutation == "winner": target["winner"] = "man"
            with self.assertRaises(RuntimeError):
                compare_vectors(self.vector, self.vector, row(), other)

    def test_cosine_failure_is_separate_from_score_match(self):
        self.assertFalse(meets_comparison(compare_vectors(self.vector, -self.vector, row(), row()), .9999, .01))


class TimingAndReplayTests(unittest.TestCase):
    def test_stable_baseline_uses_conservative_speedup(self):
        result = timing_gate({"fp32_before": 900, "mixed_fp16": 600, "fp32_after": 1000})
        self.assertEqual(result["conservative_speedup"], 1.5)
        self.assertTrue(result["timing_qualified"])

    def test_drift_or_insufficient_speed_rejects_timing(self):
        self.assertFalse(timing_gate({"fp32_before": 900, "mixed_fp16": 500, "fp32_after": 1100})["timing_qualified"])
        self.assertFalse(timing_gate({"fp32_before": 900, "mixed_fp16": 650, "fp32_after": 1000})["timing_qualified"])
        with self.assertRaises(RuntimeError):
            timing_gate({"fp32_before": 900, "mixed_fp16": 0, "fp32_after": 900})

    def test_replay_requires_identical_tensor_and_returns_clone(self):
        replay = ReplaySession({"inputs": [{"name": "image"}], "outputs": [{"name": "embedding"}]})
        tensor = np.ones((1, 3, 256, 256), dtype=np.float32)
        replay.output = np.ones((1, 512), dtype=np.float32)
        replay.input_sha = tensor_sha(tensor)
        output = replay.run({"image": tensor}, ["embedding"])[0]
        output[:] = 0
        self.assertTrue(np.all(replay.output == 1))
        with self.assertRaises(RuntimeError):
            replay.run({"image": tensor * 2}, ["embedding"])
        self.assertEqual(replay.calls, 1)


if __name__ == "__main__":
    unittest.main()
