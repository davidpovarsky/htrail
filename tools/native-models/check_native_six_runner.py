#!/usr/bin/env python3
"""No-model controls for fixed-plan refusal and owned child/marker cleanup."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

MODULE_PATH = Path(__file__).with_name('run_native_six_observer.py')
SPEC = importlib.util.spec_from_file_location('observer_runner', MODULE_PATH)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def valid_plan():
    return {'schema': 1, 'phase': 'native-six-observer', 'sourceCommit': runner.SOURCE,
            'productBehaviorBase': runner.BEHAVIOR, 'sourceManifestSHA256': runner.SOURCE_ASSETS,
            'retainedFailureReportSHA256': runner.FAILURE, 'corpusSHA256': runner.CORPUS,
            'fixtureIDs': list(runner.IDS), 'selector': runner.SELECTOR, 'modelPolicyOrLabelChange': False,
            'newIndependentAccuracySample': False, 'timeoutSeconds': 600, 'maximumFixtureForwards': 6,
            'expectedSupplementalForwards': 1, 'maximumMobileForwards': 72, 'maximumMobileWarmups': 1,
            'maximumNudeForwardsIncludingWarmup': 79, 'automaticRetry': False,
            'buildForTestingDuringRun': False, 'sevenRecorderControlsRequired': True,
            **{key: 'a' * 64 for key in ['sourceAttestationSHA256', 'compiledManifestSHA256',
                'buildReceiptSHA256', 'recorderControlsSummarySHA256', 'historicalBinaryBackupSHA256', 'runnerSHA256']}}


class RunnerControls(unittest.TestCase):
    def test_fixed_fixture_and_forward_budget_cannot_be_expanded(self):
        runner.validate_plan(valid_plan())
        for key, value in [('fixtureIDs', runner.IDS + ['fourth-02']), ('expectedSupplementalForwards', 6),
                           ('maximumMobileForwards', 73), ('newIndependentAccuracySample', True),
                           ('automaticRetry', True), ('buildForTestingDuringRun', True)]:
            plan = valid_plan()
            plan[key] = value
            with self.assertRaises(RuntimeError, msg=key):
                runner.validate_plan(plan)

    def test_unknown_hash_and_nonexact_behavior_source_are_refused(self):
        for key, value in [('compiledManifestSHA256', 'pending'), ('productBehaviorBase', '0' * 40),
                           ('sourceCommit', '0' * 40)]:
            plan = valid_plan()
            plan[key] = value
            with self.assertRaises(RuntimeError):
                runner.validate_plan(plan)

    def test_partial_rows_are_retained_without_final_success(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'log'
            path.write_text('PURELINE_NATIVE_DIAGNOSTIC_ROW {"id":"fourth-01"}\n')
            rows, summaries = runner.parse_log(path)
            self.assertEqual(rows, [{'id': 'fourth-01'}])
            self.assertEqual(summaries, [])

    def test_foreign_marker_is_never_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'request.json'
            marker.write_bytes(b'foreign')
            with mock.patch.object(runner.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', '')):
                with self.assertRaises(RuntimeError):
                    runner.cleanup_markers([marker], runner.digest(b'owned'))
            self.assertEqual(marker.read_bytes(), b'foreign')

    def test_receipt_error_after_popen_reaps_owned_real_child_and_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'root'
            stage = Path(directory) / 'stage'
            app = Path(directory) / 'RuntimeHost.app'
            stage.mkdir()
            (root / 'iosapp/RuntimeFixtures' / runner.RESOURCE).mkdir(parents=True)
            (app / 'PlugIns/HTTrailRuntimeTests.xctest' / runner.RESOURCE).mkdir(parents=True)
            plan_path = stage / 'plan.json'
            runner.save(plan_path, valid_plan())
            real_popen, real_save = subprocess.Popen, runner.save
            children, injected = [], False

            def launch(*args, **kwargs):
                process = real_popen([sys.executable, '-c', 'import time; time.sleep(60)'], **kwargs)
                children.append(process)
                return process

            def save(path, value):
                nonlocal injected
                if path.name == 'receipt.json' and 'pid' in value and not injected:
                    injected = True
                    raise OSError('injected-receipt-write-error-after-Popen')
                return real_save(path, value)

            try:
                with mock.patch.multiple(runner, ROOT=root, STAGE=stage), \
                        mock.patch.object(runner, 'verify', return_value=app), \
                        mock.patch.object(runner, 'hosts', return_value=[]), \
                        mock.patch.object(runner, 'save', side_effect=save), \
                        mock.patch.object(runner.subprocess, 'Popen', side_effect=launch), \
                        mock.patch.object(runner.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', '')), \
                        contextlib.redirect_stdout(io.StringIO()):
                    status = runner.run(plan_path, runner.sha(plan_path), 'zero-model-cleanup-control')
                self.assertEqual(status, 1)
                self.assertTrue(injected)
                self.assertEqual(len(children), 1)
                self.assertIsNotNone(children[0].poll())
                receipt = json.loads((stage / 'six-id-observer-once/receipt.json').read_bytes())
                self.assertFalse(receipt['passed'])
                self.assertEqual(receipt['ownedProcessCleanup']['signals'], ['SIGTERM'])
                self.assertEqual(len(receipt['markersRemoved']), 2)
                self.assertFalse(list(root.rglob('request.json')))
                self.assertFalse(list(app.rglob('request.json')))
            finally:
                for process in children:
                    if process.poll() is None:
                        runner.reap(process)


if __name__ == '__main__':
    unittest.main(verbosity=2)
