#!/usr/bin/env python3
"""No-model negative controls for the bounded candidate runner."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('coverage_runner', HERE / 'run_native_coverage_candidate.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def passing():
    report = {'phase': 'coverage-known-315', 'passed': True, 'sets': []}
    rows = []
    for name, (count, allow, _) in runner.SETS.items():
        values = []
        for index in range(count):
            expected = 'allow' if index < allow else 'block'
            values.append({'set': name, 'id': name + '-' + str(index), 'expected': expected,
                           'actual': expected, 'risk': 'none' if expected == 'allow' else 'person-policy',
                           'validAllow': expected == 'allow', 'validPositiveBlock': expected == 'block',
                           'previouslyCorrectDecisionRegressed': False, 'actualSupplementalCalls': 1,
                           'actualMobileCalls': 1})
        report['sets'].append({'name': name, 'rows': values})
        rows.extend(values)
    return report, rows


class Controls(unittest.TestCase):
    def testCompleteKnownReceiptAcceptedWithoutAggregateAccuracy(self):
        report, rows = passing()
        runner.verify_rows(report, rows, 'coverage-known-315')
        self.assertEqual([len(s['rows']) for s in report['sets']], [240, 41, 34])

    def testMissingOrDuplicateRowsCannotPass(self):
        for duplicate in [False, True]:
            report, rows = passing()
            rows = rows[:-1] if not duplicate else rows[:-1] + [copy.deepcopy(rows[-2])]
            with self.assertRaises(RuntimeError):
                runner.verify_rows(report, rows, 'coverage-known-315')

    def testPreviouslyCorrectRegressionCannotHideInClassAverage(self):
        report, rows = passing()
        rows[0]['previouslyCorrectDecisionRegressed'] = True
        with self.assertRaisesRegex(RuntimeError, 'correct-row-regression'):
            runner.verify_rows(report, rows, 'coverage-known-315')

    def testSeparateFourthAllowFloorCannotHideInOriginal240(self):
        report, rows = passing()
        for row in [r for r in rows if r['set'] == 'fourth34'][:2]:
            row['validAllow'] = False
        with self.assertRaisesRegex(RuntimeError, 'class-floor'):
            runner.verify_rows(report, rows, 'coverage-known-315')

    def testMissingSupplementalCallCannotPass(self):
        report, rows = passing()
        rows[0]['actualSupplementalCalls'] = 0
        with self.assertRaisesRegex(RuntimeError, 'forward-contract'):
            runner.verify_rows(report, rows, 'coverage-known-315')

    def testFailedQualityReceiptKeepsAllItsFailureRows(self):
        report, rows = passing()
        report['passed'] = False
        rows[0]['actual'] = 'error'
        rows[1]['risk'] = 'incomplete-evidence'
        runner.verify_rows(report, rows, 'coverage-known-315')
        self.assertEqual(report['sets'][0]['rows'][:2], rows[:2])

    def testFormatsCannotBorrowAnotherCompiledCandidatePass(self):
        report, _ = passing()
        report.update({'declaredSourceCommit': runner.SOURCE, 'sourceManifestSHA256': runner.ASSETS,
                       'compiledManifestSHA256': 'a' * 64, 'newIndependentAccuracySample': False,
                       'all315RowsAreKnownRegressionInputs': True})
        with self.assertRaisesRegex(RuntimeError, 'prior-known-regression'):
            runner.prior_regression(json.dumps(report).encode(), {'compiledManifestSHA256': 'b' * 64})

    def testAtomicMarkerPublicationDoesNotReplaceForeignFile(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / 'request.json'
            target.write_bytes(b'foreign')
            owned = {}
            with self.assertRaises(FileExistsError):
                runner.publish_owned_resource(root, 'request.json', b'ours', owned)
            self.assertEqual(target.read_bytes(), b'foreign')
            self.assertEqual(owned, {})
            self.assertEqual(list(root.iterdir()), [target])

    def testFailedAtomicPublicationLeavesNoArmedMarker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            owned = {}
            with patch.object(runner.os, 'link', side_effect=OSError('controlled-link-failure')):
                with self.assertRaises(OSError):
                    runner.publish_owned_resource(root, 'request.json', b'ours', owned)
            self.assertEqual(owned, {})
            self.assertEqual(list(root.iterdir()), [])

    def testForeignMarkerIsNotRemovedDuringCleanup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / 'request.json'
            target.write_bytes(b'foreign')
            with patch.object(runner.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stdout='')):
                with self.assertRaisesRegex(RuntimeError, 'foreign-resource'):
                    runner.cleanup_owned_files(root, {'request.json': runner.digest(b'ours')})
            self.assertEqual(target.read_bytes(), b'foreign')

    def testExceptionAfterActualOwnedPopenReapsChildAndMarker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            resource = root / 'built-resource'
            resource.mkdir()
            (root / 'iosapp/RuntimeFixtures').mkdir(parents=True)
            (root / 'Build/Products').mkdir(parents=True)
            process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], start_new_session=True)
            plan = {'compiledManifestSHA256': 'a' * 64}
            original_save = runner.save
            injected = False
            def save(path, value):
                nonlocal injected
                if path.name == 'receipt.json' and value.get('pid') and not injected:
                    injected = True
                    raise OSError('controlled-post-popen-receipt-failure')
                original_save(path, value)
            args = SimpleNamespace(execution_manifest=root / 'unused.json', execution_sha256='a' * 64,
                                   phase='coverage-known-315', run_label='post-popen-failure',
                                   approved_slot='synthetic-control-only', known_regression_report=None)
            try:
                with patch.object(runner, 'STAGE', root), patch.object(runner, 'ROOT', root), \
                     patch.object(runner, 'DERIVED', root), patch.object(runner, 'execution_plan', return_value=plan), \
                     patch.object(runner, 'verify_frozen_build', return_value=resource), \
                     patch.object(runner, 'host_processes', return_value=[]), patch.object(runner, 'save', side_effect=save), \
                     patch.object(runner.subprocess, 'Popen', return_value=process), \
                     patch.object(runner.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stdout='')), \
                     contextlib.redirect_stdout(io.StringIO()):
                    result = runner.run(args)
                self.assertEqual(result, 1)
                self.assertIsNotNone(process.poll())
                self.assertFalse((resource / 'request.json').exists())
                receipt = json.loads((root / 'coverage-known-315-post-popen-failure/receipt.json').read_text())
                self.assertTrue(receipt['complete'])
                self.assertFalse(receipt['passed'])
                self.assertEqual(receipt['ownedProcessCleanup']['signals'], ['SIGTERM'])
                self.assertEqual(receipt['observedRows'], 0)
            finally:
                if process.poll() is None:
                    runner.reap_owned(process)


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Controls))
    print(json.dumps({'schema': 1, 'passed': result.wasSuccessful(), 'tests': result.testsRun,
                      'failures': len(result.failures), 'errors': len(result.errors), 'actualModelCalls': 0,
                      'actualOwnedChildCleanup': True, 'testSource': Path(__file__).name}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
