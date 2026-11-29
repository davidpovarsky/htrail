"""Pure controls: no service commands, model sessions, client or network traffic."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import run_final_acceptance as runner
from check_final_acceptance_contract import matrix_rows


def plan():
    return {'source_commit': 'a' * 40, 'runtime_recipe': {'identity': 'b' * 64},
            'base_configuration': {'sha256': 'c' * 64}, 'counts': [10, 25, 50, 100, 200],
            'harness_sha256': {'lab_unit_exit.py': 'd' * 64, 'lab_cancellation_observer.py': 'e' * 64}}


class StartupTests(unittest.TestCase):
    def test_nonzero_starter_preserves_negative_and_stops_only_new_owned_unit(self):
        process = Mock(returncode=1)
        process.communicate.return_value = ('', 'fixed failure')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host = {'mem_available_bytes': 4 * 1024**3, 'memory_psi': {'full': {'avg10': 0}}}
            with patch.object(runner, 'LAB', root), patch.object(runner, 'host_snapshot', return_value=host), \
                 patch.object(runner.HostGuard, 'evaluate', return_value=None), \
                 patch.object(runner, 'unit_snapshot', return_value={'LoadState': 'not-found'}), \
                 patch.object(runner.subprocess, 'Popen', return_value=process), \
                 patch.object(runner, 'stop_child') as stop, \
                 patch.object(runner, 'cleanup_started_phase', return_value={'already_stopped': True}) as cleanup:
                with self.assertRaisesRegex(RuntimeError, 'phase-start-failed'):
                    runner.start_phase(plan(), 'negative', root)
                stop.assert_called_once_with(process)
                cleanup.assert_called_once_with(plan(), 'negative')
            receipt = json.loads((root / 'startup.json').read_text())
            self.assertFalse(receipt['passed'])
            self.assertEqual(receipt['exit_code'], 1)
            self.assertIn('owned_unit_cleanup', receipt)

    def test_starter_timeout_preserves_cleanup_failure_and_original_exception(self):
        process = Mock()
        process.communicate.side_effect = subprocess.TimeoutExpired('owned-starter', 45)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            host = {'memory_psi': {'full': {'avg10': 0}}}
            with patch.object(runner, 'LAB', root), patch.object(runner, 'host_snapshot', return_value=host), \
                 patch.object(runner.HostGuard, 'evaluate', return_value=None), \
                 patch.object(runner, 'unit_snapshot', return_value={'LoadState': 'not-found'}), \
                 patch.object(runner.subprocess, 'Popen', return_value=process), \
                 patch.object(runner, 'stop_child'), \
                 patch.object(runner, 'cleanup_started_phase', side_effect=ValueError('ownership mismatch')):
                with self.assertRaises(subprocess.TimeoutExpired):
                    runner.start_phase(plan(), 'timeout', root)
            receipt = json.loads((root / 'startup.json').read_text())
            self.assertFalse(receipt['passed'])
            self.assertEqual(receipt['error_class'], 'TimeoutExpired')
            self.assertEqual(receipt['cleanup_error_class'], 'ValueError')

    def test_existing_active_phase_is_not_stopped_or_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'phase-current.json').write_text(json.dumps({'unit': 'pureline-acceptance-other.service'}))
            with patch.object(runner, 'LAB', root), \
                 patch.object(runner, 'host_snapshot', return_value={'memory_psi': {'full': {'avg10': 0}}}), \
                 patch.object(runner.HostGuard, 'evaluate', return_value=None), \
                 patch.object(runner, 'unit_snapshot', side_effect=[{'LoadState': 'not-found'}, {'MainPID': '123', 'ActiveState': 'active'}]), \
                 patch.object(runner.subprocess, 'Popen') as popen, \
                 patch.object(runner, 'cleanup_started_phase') as cleanup:
                with self.assertRaisesRegex(RuntimeError, 'another-lab-phase-is-still-active'):
                    runner.start_phase(plan(), 'new', root)
                popen.assert_not_called()
                cleanup.assert_not_called()

    def test_exit_receipt_from_another_unit_cannot_prove_shutdown(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'diagnostics').mkdir()
            (root / 'diagnostics/transport-lifecycle.json').write_text('{}')
            (root / 'diagnostics/unit-exit.json').write_text(json.dumps({
                'unit': 'pureline-acceptance-wrong.service', 'recorder_sha256': 'd' * 64}))
            watch = SimpleNamespace(plan=plan(), stop_owned=lambda: {'after': {}})
            with patch.object(runner, 'observer', return_value={}), patch.object(runner, 'unit_snapshot', return_value={}):
                with self.assertRaisesRegex(RuntimeError, 'unit-exit-recorder-source-or-unit-mismatch'):
                    runner.shutdown_proof({'phase': str(root), 'unit': 'pureline-acceptance-right.service'}, watch)


class SequencingTests(unittest.TestCase):
    def run_matrix(self, directory, *, unsafe=False, watch_failure=False, resource_failure=False):
        def traffic(phase, plan, watch, run, script, extra, timeout):
            count = int(extra['PURELINE_LOAD_COUNTS'])
            detail = matrix_rows(count)
            if count == 10:
                detail['bursts'][0]['elapsed_ms'] = 5501
                if unsafe:
                    detail['bursts'][0]['rows'][0]['original_before_verdict'] = True
            return {'passed': True, 'detail': detail}
        watch = SimpleNamespace(check=lambda: None, stop_owned=lambda: {'stopped': True},
            finish=lambda: {'host_guard_failure': 'pressure' if resource_failure else None})
        with patch.object(runner, 'verify_plan'), patch.object(runner, 'start_phase', return_value={'unit': 'owned'}) as start, \
             patch.object(runner, 'Watch', side_effect=RuntimeError('capture-failed') if watch_failure else lambda *args: watch), \
             patch.object(runner, 'await_ready', return_value={}), patch.object(runner, 'restart_client'), \
             patch.object(runner, 'run_traffic', side_effect=traffic), \
             patch.object(runner, 'shutdown_proof', return_value={'assessment': {'passed': True}}), \
             patch.object(runner, 'cleanup_started_phase', return_value={'stopped': True}) as cleanup:
            result = runner.execute(plan(), 'matrix', 'control', Path(directory))
            return result, start.call_count, cleanup.call_count

    def test_latency_failure_is_retained_while_remaining_predeclared_counts_run(self):
        with tempfile.TemporaryDirectory() as directory:
            result, starts, _ = self.run_matrix(directory)
            self.assertFalse(result['passed'])
            self.assertEqual(starts, 5)
            self.assertEqual(len(result['phases']), 5)
            self.assertTrue(result['critical_resources']['passed'])
            self.assertFalse(result['phases'][0]['passed'])
            self.assertEqual(result['phases'][0]['delivery_assessment']['latency_problems'], ['distinct-cold:cold-target'])

    def test_safety_failure_stops_without_running_larger_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            result, starts, _ = self.run_matrix(directory, unsafe=True)
            self.assertFalse(result['passed'])
            self.assertEqual(starts, 1)
            self.assertIn('failure_cleanup', result['phases'][0])

    def test_capture_failure_after_start_still_attempts_verified_owned_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            result, starts, cleanups = self.run_matrix(directory, watch_failure=True)
            self.assertFalse(result['passed'])
            self.assertEqual((starts, cleanups), (1, 1))

    def test_resource_failure_cannot_be_overridden_by_passed_traffic(self):
        with tempfile.TemporaryDirectory() as directory:
            result, starts, _ = self.run_matrix(directory, resource_failure=True)
            self.assertFalse(result['passed'])
            self.assertEqual(starts, 1)


if __name__ == '__main__':
    unittest.main()
