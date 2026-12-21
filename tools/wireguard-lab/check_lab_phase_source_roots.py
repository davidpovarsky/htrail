"""Exercise the real phase CLI's source boundary, before any stage or process.

The Git-read checkpoint is replaced by a sentinel. No model, service, socket,
directory mutation or real subprocess is permitted by these controls.
"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import lab_phase
import run_final_acceptance


class ReachedGitRead(Exception):
    pass


class SourceRootBoundaryTests(unittest.TestCase):
    def invoke(self, source, *, expected_source=None, git_value=None):
        argv = ['lab_phase.py', 'candidate', 'source-boundary-control',
                '--source-root', str(source),
                '--lab-root', '/mnt/development/projects/pureline-throughput-lab-20261128',
                '--base-port', '18820']
        if expected_source:
            argv += ['--expected-source', expected_source]
        return argv

    def test_every_supervisor_owned_root_reaches_actual_cli_git_boundary(self):
        for source in sorted(run_final_acceptance.ALLOWED_SOURCES):
            with self.subTest(source=str(source)), \
                 patch.object(sys, 'argv', self.invoke(source)), \
                 patch.object(lab_phase, 'ROOT', Path('/mnt/development/projects/pureline-integration-20261128')), \
                 patch.object(lab_phase.subprocess, 'check_output', side_effect=ReachedGitRead) as checked, \
                 patch.object(lab_phase.subprocess, 'run', side_effect=AssertionError('process forbidden')) as run, \
                 patch.object(Path, 'mkdir', side_effect=AssertionError('stage forbidden')) as mkdir:
                with self.assertRaises(ReachedGitRead):
                    lab_phase.main()
                checked.assert_called_once()
                self.assertEqual(checked.call_args.kwargs['cwd'], source.resolve())
                run.assert_not_called(); mkdir.assert_not_called()

    def test_unowned_root_and_similar_prefix_are_rejected_before_git_or_staging(self):
        for source in ('/tmp/unowned-pureline',
                       '/mnt/development/projects/pureline-service-budget-acceptance-20261129-extra',
                       '/mnt/development/projects/pureline-service-budget-acceptance-20261129/child'):
            with self.subTest(source=source), patch.object(sys, 'argv', self.invoke(source)), \
                 patch.object(lab_phase, 'ROOT', Path('/mnt/development/projects/pureline-integration-20261128')), \
                 patch.object(lab_phase.subprocess, 'check_output') as checked, \
                 patch.object(lab_phase.subprocess, 'run') as run, \
                 patch.object(Path, 'mkdir') as mkdir:
                with self.assertRaises(AssertionError):
                    lab_phase.main()
                checked.assert_not_called(); run.assert_not_called(); mkdir.assert_not_called()

    def test_new_owned_root_still_requires_the_exact_approved_source_commit(self):
        source = '/mnt/development/projects/pureline-service-budget-acceptance-20261129'
        with patch.object(sys, 'argv', self.invoke(source, expected_source='a' * 40)), \
             patch.object(lab_phase, 'ROOT', Path('/mnt/development/projects/pureline-integration-20261128')), \
             patch.object(lab_phase.subprocess, 'check_output', return_value='b' * 40 + '\n') as checked, \
             patch.object(lab_phase.subprocess, 'run') as run, \
             patch.object(Path, 'mkdir') as mkdir:
            with self.assertRaisesRegex(SystemExit, 'Expected source commit mismatch'):
                lab_phase.main()
            checked.assert_called_once(); run.assert_not_called(); mkdir.assert_not_called()


if __name__ == '__main__':
    unittest.main()
