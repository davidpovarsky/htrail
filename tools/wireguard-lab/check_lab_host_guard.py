"""Pure no-service controls for host-pressure and owned-unit cancellation."""
import copy
import unittest
from unittest.mock import patch

from lab_host_guard import HostGuard, OwnedUnit, parse_host_memory, validate_phase


def sample(at=0, available=2 * 1024**3, full=0):
    return parse_host_memory(
        f"MemTotal: 8388608 kB\nMemAvailable: {available // 1024} kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n",
        f"some avg10=20 avg60=5 avg300=1 total=500\nfull avg10={full} avg60=1 avg300=0 total=100\n",
        monotonic=at)


def phase():
    path = "/mnt/development/projects/pureline-throughput-lab-20261128/phases/test-final"
    return {"phase": path, "runtime": path + "/runtime", "generation": "test-final",
            "unit": "pureline-acceptance-test-final.service", "base_port": 18820,
            "kind": "candidate", "http3_mode": "tcp", "runtime_manifest": "a" * 64,
            "source": "b" * 40}


def active():
    unit = phase()["unit"]
    return {"MainPID": "10", "ActiveState": "active", "ControlGroup": "/system.slice/" + unit,
            "FragmentPath": "/run/systemd/transient/" + unit}


class GuardTests(unittest.TestCase):
    def setUp(self):
        # Synthetic phase names must not stat the actual protected lab tree.
        self.symlink = self.enterContext(patch('lab_host_guard.Path.is_symlink', return_value=False))

    def test_immediate_low_memory_and_sticky_failure(self):
        guard = HostGuard()
        self.assertEqual(guard.evaluate(sample(available=1536 * 1024**2 - 1024)), "host-memory-available-below-bound")
        self.assertEqual(guard.evaluate(sample(at=1)), "host-memory-available-below-bound")

    def test_exact_floor_is_allowed(self):
        self.assertIsNone(HostGuard().evaluate(sample(available=1536 * 1024**2)))

    def test_sustained_full_pressure_requires_ten_seconds(self):
        guard = HostGuard()
        for at in range(10):
            self.assertIsNone(guard.evaluate(sample(at=at, full=10)))
        self.assertEqual(guard.evaluate(sample(at=10, full=10)), "host-memory-pressure-sustained")

    def test_pressure_dip_resets_sustained_clock(self):
        guard = HostGuard()
        for at in range(10):
            self.assertIsNone(guard.evaluate(sample(at=at, full=11)))
        self.assertIsNone(guard.evaluate(sample(at=10, full=9.99)))
        for at in range(11, 21):
            self.assertIsNone(guard.evaluate(sample(at=at, full=11)))
        self.assertEqual(guard.evaluate(sample(at=21, full=11)), "host-memory-pressure-sustained")

    def test_sampling_gap_and_clock_reversal_fail(self):
        for next_time in (6, -1):
            guard = HostGuard()
            guard.evaluate(sample())
            value = sample()
            value["monotonic"] = next_time
            self.assertEqual(guard.evaluate(value), "host-sampling-gap")

    def test_missing_or_nonfinite_host_fields_fail(self):
        for memory, pressure in [
            ("MemAvailable: 100 kB", ""),
            ("MemTotal: 1 MB\nMemAvailable: 0 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB", ""),
            ("MemTotal: 10 kB\nMemAvailable: 11 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB", ""),
            ("MemTotal: 10 kB\nMemAvailable: 1 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB",
             "some avg10=nan avg60=0 avg300=0 total=0\nfull avg10=0 avg60=0 avg300=0 total=0"),
        ]:
            with self.assertRaises(ValueError):
                parse_host_memory(memory, pressure, monotonic=0)

    def test_production_and_mismatched_phase_refused(self):
        for key, value in [("unit", "pureline-poc.service"), ("source", "c" * 40),
                           ("runtime_manifest", "c" * 64), ("base_port", 18720),
                           ("phase", "/srv/pureline-poc/releases/current"),
                           ("runtime", "/srv/pureline-poc"), ("generation", "../escape")]:
            candidate = phase()
            candidate[key] = value
            with self.assertRaises(ValueError):
                validate_phase(candidate, expected_manifest="a" * 64, expected_source="b" * 40)
        self.symlink.return_value = True
        with self.assertRaises(ValueError):
            validate_phase(phase(), expected_manifest="a" * 64, expected_source="b" * 40)

    def test_owned_transient_identity_captured(self):
        unit = OwnedUnit.capture(phase(), "a" * 64, "b" * 40,
                                 snapshot=lambda name: active(), start_ticks=lambda pid: 99)
        self.assertEqual((unit.pid, unit.start_ticks), (10, 99))

    def test_wrong_fragment_or_cgroup_cannot_be_owned(self):
        for key, value in [("FragmentPath", "/etc/systemd/system/production.service"),
                           ("ControlGroup", "/system.slice/pureline-poc.service")]:
            state = active()
            state[key] = value
            with self.assertRaises(ValueError):
                OwnedUnit.capture(phase(), "a" * 64, "b" * 40,
                                  snapshot=lambda name: state, start_ticks=lambda pid: 99)

    def test_pid_reuse_or_new_main_pid_refuses_stop(self):
        unit = OwnedUnit(phase()["unit"], 10, 99)
        calls = []
        for new_pid, ticks in [("10", 100), ("11", 99)]:
            state = active()
            state["MainPID"] = new_pid
            with self.assertRaises(ValueError):
                unit.stop(snapshot=lambda name: state, start_ticks=lambda pid: ticks,
                          invoke=lambda *args, **kwargs: calls.append(args))
        self.assertFalse(calls)

    def test_stop_targets_only_its_exact_unit(self):
        unit = OwnedUnit(phase()["unit"], 10, 99)
        calls = []
        states = iter([active(), {"MainPID": "0", "ActiveState": "inactive"}])
        result = unit.stop(snapshot=lambda name: next(states), start_ticks=lambda pid: 99,
                           invoke=lambda args, **kwargs: calls.append(args))
        self.assertEqual(calls, [["systemctl", "stop", unit.name]])
        self.assertTrue(result["stop_requested"])

    def test_inactive_is_no_action_and_retained_process_is_failure(self):
        unit = OwnedUnit(phase()["unit"], 10, 99)
        result = unit.stop(snapshot=lambda name: {"MainPID": "0", "ActiveState": "inactive"},
                           invoke=lambda *args, **kwargs: self.fail("unexpected stop"))
        self.assertFalse(result["stop_requested"])
        with self.assertRaises(RuntimeError):
            unit.stop(snapshot=lambda name: active(), start_ticks=lambda pid: 99,
                      invoke=lambda *args, **kwargs: None)


if __name__ == "__main__":
    unittest.main()
