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
from check_final_acceptance_contract import matrix_rows, ownership_rows


def plan():
    return {'source_commit': 'a' * 40, 'runtime_recipe': {'identity': 'b' * 64},
            'base_configuration': {'sha256': 'c' * 64}, 'counts': [10, 25, 50, 100, 200],
            'cpu_weight': 1000, 'cpu_quota_percent': 150,
            'memory_high_bytes': 1536 * 1024**2, 'memory_max_bytes': 2 * 1024**3,
            'harness_sha256': {'lab_unit_exit.py': 'd' * 64, 'lab_cancellation_observer.py': 'e' * 64}}


class StartupTests(unittest.TestCase):
    def test_new_plan_binds_effective_limits_and_rejects_old_or_mutated_clock_claims(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'tools/wireguard-lab').mkdir(parents=True)
            (root / 'tools/wireguard-lab/fixture.py').write_text('fixed harness')
            target = root / 'review.json'
            expected = {'directory': str(root / 'expectations'), 'public_sha256': 'd' * 64,
                        'placeholder_sha256': 'e' * 64}
            with patch.object(runner, 'ROOT', root), patch.object(runner, 'ALLOWED_SOURCES', {root}), \
                 patch.object(runner, 'HARNESSES', ('fixture.py',)), \
                 patch.object(runner, 'source_head', return_value='a' * 40), \
                 patch.object(runner, 'staged_recipe', return_value={'identity': 'b' * 64}), \
                 patch.object(runner, 'expectation_contract', return_value=expected), \
                 patch.object(runner, 'configuration_contract', return_value={'sha256': 'c' * 64}):
                runner.prepare_plan(target, root / 'expectations', cpu_weight=1000)
                value = json.loads(target.read_text())
                self.assertEqual(value['schema'], 2)
                self.assertEqual(value['image_service_limits'], runner.IMAGE_SERVICE_LIMITS)
                self.assertNotIn('header_queue_deadline_seconds', value)
                value['prepared_for_review_only'] = False
                runner.verify_plan(value)
                for change in ('legacy-schema', 'missing', 'queue-renewed', 'active-raised', 'boolean-schema'):
                    negative = copy.deepcopy(value)
                    if change == 'legacy-schema': negative['schema'] = 1
                    elif change == 'missing': negative.pop('image_service_limits')
                    elif change == 'queue-renewed': negative['image_service_limits']['aggregate_queue_seconds'] = 90
                    elif change == 'active-raised': negative['image_service_limits']['execution_seconds'] = 90
                    else: negative['image_service_limits']['schema'] = True
                    with self.assertRaisesRegex(RuntimeError, 'frozen-approved-plan-mismatch'):
                        runner.verify_plan(negative)

    def test_configuration_labels_legacy_file_value_separately_from_effective_policy(self):
        raw = '''[proxy]
request_timeout_seconds = 18
max_parallel_images = 2
max_queued_images = 8
max_body_bytes = 4194304
fail_action = "replace"
image_queue_wait_seconds = 54
[runtime]
process_workers = 2
mock_models = false
'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'base.toml'
            path.write_text(raw)
            with patch.object(runner, 'BASE_CONFIG', path):
                value = runner.configuration_contract()
                self.assertEqual(value['legacy_image_queue_wait_seconds'], 54)
                self.assertEqual(value['effective_image_service_limits']['dispatch_seconds'], 100)
                self.assertNotIn('queue_wait_seconds', value)
                path.write_text(raw.replace('[runtime]', 'image_dispatch_timeout_seconds = 101\n[runtime]'))
                with self.assertRaises(RuntimeError): runner.configuration_contract()

    def test_actual_cgroup_weight_quota_and_memory_must_match_plan_and_phase(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            phase = dict(plan(), unit='pureline-acceptance-resource-proof.service')
            group = '/system.slice/' + phase['unit']
            path = root / group.lstrip('/'); path.mkdir(parents=True)
            (path / 'cpu.weight').write_text('1000\n')
            (path / 'cpu.max').write_text('150000 100000\n')
            state = dict(ControlGroup=group, MemoryHigh=str(plan()['memory_high_bytes']),
                         MemoryMax=str(plan()['memory_max_bytes']))
            with patch.object(runner, 'unit_snapshot', return_value=state):
                self.assertEqual(runner.resource_contract(phase, plan(), cgroup_root=root)['cpu_weight'], 1000)
                for weight, quota in [('100', '150000 100000'), ('1000', 'max 100000'), ('1000', '200000 100000')]:
                    (path / 'cpu.weight').write_text(weight)
                    (path / 'cpu.max').write_text(quota)
                    with self.assertRaisesRegex(RuntimeError, 'effective-resource-contract-mismatch'):
                        runner.resource_contract(phase, plan(), cgroup_root=root)
                (path / 'cpu.weight').write_text('1000')
                (path / 'cpu.max').write_text('150000 100000')
                state['MemoryHigh'] = str(2 * 1024**3)
                with self.assertRaisesRegex(RuntimeError, 'effective-resource-contract-mismatch'):
                    runner.resource_contract(phase, plan(), cgroup_root=root)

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
    def test_shutdown_only_runs_one_active_stop_and_cannot_pass_missing_join(self):
        for joined in (True, False):
            watch = SimpleNamespace(check=lambda: None, stop_owned=lambda: {'stopped': True},
                finish=lambda: {'host_guard_failure': None})
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(runner, 'verify_plan'), patch.object(runner, 'start_phase', return_value={'unit': 'owned'}) as start, \
                 patch.object(runner, 'Watch', return_value=watch), patch.object(runner, 'await_ready', return_value={}), \
                 patch.object(runner, 'restart_client'), \
                 patch.object(runner, 'run_traffic', return_value={'passed': True, 'detail': {'passed': True}}) as traffic, \
                 patch.object(runner, 'assess_ownership') as race, patch.object(runner, 'assess_cancel') as cancel, \
                 patch.object(runner, 'shutdown_proof', return_value={'assessment': {'passed': joined}}):
                result = runner.execute(plan(), 'shutdown', 'control', Path(directory))
            self.assertEqual(start.call_count, 1)
            traffic.assert_called_once()
            self.assertEqual(traffic.call_args.args[5]['PURELINE_FINAL_CONTROL_MODE'], 'active-stop')
            self.assertTrue(traffic.call_args.kwargs['active_stop'])
            self.assertEqual(traffic.call_args.args[6], 90)
            race.assert_not_called(); cancel.assert_not_called()
            self.assertEqual(result['passed'], joined)
            self.assertNotIn('cancel', result['phases'][0])
            if not joined:
                self.assertEqual(result['phases'][0]['error_code'], 'full-runtime-shutdown-gate-failed')

    def test_targeted_ownership_is_one_race_then_owned_active_stop_without_matrix(self):
        for broken in (False, True):
            calls = []
            def traffic(phase, plan, watch, run, script, extra, timeout, **kwargs):
                calls.append((extra['PURELINE_FINAL_CONTROL_MODE'], kwargs.get('active_stop', False)))
                detail = ownership_rows() if len(calls) == 1 else {}
                detail['passed'] = True
                if broken and len(calls) == 1: detail['observer']['cancelled_acks'][0]['ownership']['header_active'] = 8
                return {'passed': True, 'detail': detail}
            watch = SimpleNamespace(check=lambda: None, stop_owned=lambda: {'stopped': True},
                finish=lambda: {'host_guard_failure': None})
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(runner, 'verify_plan'), patch.object(runner, 'start_phase', return_value={'unit': 'owned'}) as start, \
                 patch.object(runner, 'Watch', return_value=watch), patch.object(runner, 'await_ready', return_value={}), \
                 patch.object(runner, 'restart_client'), patch.object(runner, 'run_traffic', side_effect=traffic), \
                 patch.object(runner, 'shutdown_proof', return_value={'assessment': {'passed': True}}):
                result = runner.execute(plan(), 'ownership', 'control', Path(directory))
            self.assertEqual(start.call_count, 1)
            self.assertEqual(result['passed'], not broken)
            self.assertEqual(calls, [('lease-race', False)] if broken else [('lease-race', False), ('active-stop', True)])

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
