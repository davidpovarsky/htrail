"""Focused failure-path checks; no systemd mutation, provider call, or production file."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import deploy_restart_backoff as rollout


class RolloutTests(unittest.TestCase):
    def valid_guard(self):
        return {"verified": True, "workspace_name": rollout.WORKSPACE, "app_id": rollout.APP,
                "source": "Modal Usage & Billing", "evidence_reference": "test-observation-only",
                "observed_utc": datetime.now(timezone.utc).isoformat(),
                "net_spend_limit_usd": "0", "remaining_applicable_credit_usd": "1",
                "workspace_usage_limit_usd": "1"}

    def test_missing_verified_guard_rejects_before_mutation(self):
        data = self.valid_guard()
        data["verified"] = False
        with self.assertRaises(RuntimeError):
            rollout.verify_cost_guard(data)

    def test_nonzero_nan_or_infinite_cap_rejected(self):
        for cap in ["0.01", "-1", "NaN", "Infinity"]:
            with self.subTest(cap=cap):
                data = self.valid_guard()
                data["net_spend_limit_usd"] = cap
                with self.assertRaises(RuntimeError):
                    rollout.verify_cost_guard(data)

    def test_stale_future_or_wrong_workspace_guard_rejected(self):
        now = datetime.now(timezone.utc)
        for key, value in [("observed_utc", (now-timedelta(hours=2)).isoformat()),
                           ("observed_utc", (now+timedelta(hours=2)).isoformat()),
                           ("workspace_name", "different-workspace")]:
            data = self.valid_guard()
            data[key] = value
            with self.assertRaises(RuntimeError):
                rollout.verify_cost_guard(data, now=now)

    def test_valid_current_guard_accepted(self):
        rollout.verify_cost_guard(self.valid_guard())

    def test_exhausted_credit_or_usage_above_reviewed_limit_rejected(self):
        for key, value in [("remaining_applicable_credit_usd", "0"),
                           ("remaining_applicable_credit_usd", "-0.01"),
                           ("workspace_usage_limit_usd", "30.01"),
                           ("workspace_usage_limit_usd", "0")]:
            with self.subTest(key=key, value=value):
                data = self.valid_guard()
                data[key] = value
                with self.assertRaises(RuntimeError):
                    rollout.verify_cost_guard(data)

    def test_reviewed_30_dollar_usage_with_positive_credit_accepted(self):
        data = self.valid_guard()
        data["workspace_usage_limit_usd"] = "30"
        data["remaining_applicable_credit_usd"] = "0.01"
        rollout.verify_cost_guard(data)

    def test_atomic_no_clobber_and_idempotence(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "candidate.conf"
            self.assertTrue(rollout.write_once(destination, b"first", 0o600))
            self.assertFalse(rollout.write_once(destination, b"first", 0o600))
            with self.assertRaises(RuntimeError):
                rollout.write_once(destination, b"different", 0o600)
            self.assertEqual(destination.read_bytes(), b"first")
            self.assertEqual(list(Path(directory).iterdir()), [destination])

    def test_symlink_never_written_through(self):
        with tempfile.TemporaryDirectory() as directory:
            real = Path(directory) / "real"
            real.write_bytes(b"unchanged")
            alias = Path(directory) / "alias"
            alias.symlink_to(real)
            with self.assertRaises(RuntimeError):
                rollout.write_once(alias, b"unchanged", 0o600)
            self.assertEqual(real.read_bytes(), b"unchanged")

    def test_hash_drift_and_unexpected_dropin_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            system = Path(directory)
            drop = system / (rollout.UNIT + ".d")
            drop.mkdir()
            (system / rollout.UNIT).write_bytes(b"unit")
            (drop / "90-v6-modal.conf").write_bytes(b"old")
            baseline = {rollout.UNIT: hashlib.sha256(b"unit").hexdigest(),
                        rollout.UNIT + ".d/90-v6-modal.conf": hashlib.sha256(b"old").hexdigest()}
            with patch.object(rollout, "BASELINE", baseline):
                rollout.check_baseline(system, require_root=False)
                (drop / "unexpected.conf").write_bytes(b"extra")
                with self.assertRaises(RuntimeError):
                    rollout.check_baseline(system, require_root=False)
                (drop / "unexpected.conf").unlink()
                (drop / "90-v6-modal.conf").write_bytes(b"changed")
                with self.assertRaises(RuntimeError):
                    rollout.check_baseline(system, require_root=False)

    def test_wrong_effective_dropins_are_rejected(self):
        values = {"ActiveState":"active", "SubState":"running", "Restart":"on-failure",
                  "RestartUSec":"20s", "StartLimitIntervalUSec":"10min", "StartLimitBurst":"2",
                  "RestartSteps":"0", "RestartMaxDelayUSec":"infinity", "MainPID":"42",
                  "DropInPaths":"/etc/systemd/system/foreign.conf"}
        with self.assertRaises(RuntimeError):
            rollout.verify_state(values, False)


if __name__ == "__main__":
    unittest.main()
