#!/usr/bin/env python3
"""Focused diagnostics/privacy checks with real HTTP objects; no models or sockets."""
import asyncio
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from downstream.pureline_addon_v2 import (
    PurelineRemoteFilter, IMAGE_PIPELINE_FAILURE_REASONS,
)
from downstream.pureline_http_addon import LocalImageFilterAddon
from check_image_destination import flow, SAFE

OBSERVED_CASES = Counter()


class ImageFailureCounterControls(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.addon = PurelineRemoteFilter()
        self.addon.runtime = SimpleNamespace(settings=SimpleNamespace(
            section=lambda name: {'max_body_bytes': 4194304, 'fail_action': 'replace'}))

    async def asyncTearDown(self):
        await self.addon.embedded.close()

    def test_fixed_allowlist_and_existing_aggregate(self):
        for reason in sorted(IMAGE_PIPELINE_FAILURE_REASONS):
            with self.subTest(reason=reason):
                self.addon._count_image_pipeline_failure(reason)
                self.assertEqual(self.addon._counts['image_pipeline_failure_reason_' + reason.replace('-', '_')], 1)
                OBSERVED_CASES['known_reasons'] += 1
        self.assertEqual(self.addon._counts['image_pipeline_failure'], len(IMAGE_PIPELINE_FAILURE_REASONS))
        self.assertEqual(self.addon._counts['image_pipeline_failure_timeout_phase_unknown'], 1)
        self.assertEqual(self.addon._counts['image_pipeline_failure_worker_category_unknown'], 1)
        self.assertEqual(len(self.addon._counts), len(IMAGE_PIPELINE_FAILURE_REASONS) + 3)

    def test_unknown_values_never_become_diagnostic_text(self):
        secret = 'private-canary-not-a-real-secret'
        values = [
            'https://private.invalid/' + secret,
            'worker-failure?token=' + secret, 'MODEL-FAILURE',
            'model-failure' + chr(10) + 'Authorization: ' + secret,
            '<html>' + secret + '</html>', '', None, 42, [], {'secret': secret},
        ]
        class StringSubclass(str):
            pass
        values.append(StringSubclass('model-failure'))
        for value in values:
            self.addon._count_image_pipeline_failure(value)
            OBSERVED_CASES['unknown_privacy_values'] += 1
        self.assertEqual(dict(self.addon._counts), {
            'image_pipeline_failure': len(values),
            'image_pipeline_failure_reason_unknown': len(values),
        })
        text = json.dumps(dict(self.addon._counts))
        for forbidden in [secret, 'private.invalid', 'Authorization', '<html>', 'token=']:
            self.assertNotIn(forbidden, text)

    async def test_actual_response_hook_counts_six_existing_failure_reasons(self):
        reasons = ['model-failure', 'missing-rewrite', 'policy-error',
                   'inspection-timeout', 'inspection-queue-full', 'worker-failure']
        for reason in reasons:
            item = flow(mime='image/png', body=SAFE)
            async def verdict(actual, *, inspected_content, reason=reason):
                self.assertEqual(inspected_content, SAFE)
                actual.response.headers['x-local-image-filter'] = 'replace'
                actual.response.headers['x-local-image-filter-reason'] = reason
            with patch.object(LocalImageFilterAddon, 'response', new=AsyncMock(side_effect=verdict)) as inherited:
                await self.addon.response(item)
                inherited.assert_awaited_once()
            self.assertEqual(item.response.raw_content, SAFE)
            self.assertEqual(item.response.status_code, 200)
            self.assertEqual(item.response.headers['x-local-image-filter-reason'], reason)
            self.assertEqual(self.addon._counts['image_pipeline_failure_reason_' + reason.replace('-', '_')], 1)
            OBSERVED_CASES['actual_response_failure_branches'] += 1
        self.assertEqual(self.addon._counts['image_pipeline_failure'], 6)
        self.assertEqual(self.addon._counts['image_replace'], 6)

    async def test_actual_bounded_decode_errors_keep_existing_replacement(self):
        cases = [
            ('unsupported-content-encoding', SAFE, 'private-unsupported-codec'),
            ('image-decode-error', b'not a gzip image', 'gzip'),
            ('image-encoded-too-large', b'x' * (4194304 + 1), ''),
        ]
        for reason, body, encoding in cases:
            item = flow(mime='image/png', body=body)
            if encoding:
                item.response.headers['content-encoding'] = encoding
            with patch.object(LocalImageFilterAddon, 'response', new=AsyncMock()) as inherited:
                await self.addon.response(item)
                inherited.assert_not_awaited()
            self.assertEqual(item.response.headers['x-local-image-filter'], 'replace')
            self.assertEqual(item.response.headers['x-local-image-filter-reason'], reason)
            self.assertNotEqual(item.response.raw_content, body)
            self.assertEqual(self.addon._counts['image_pipeline_failure_reason_' + reason.replace('-', '_')], 1)
            OBSERVED_CASES['actual_bounded_decode_branches'] += 1
        self.assertEqual(self.addon._counts['image_pipeline_failure'], len(cases))

    async def test_nonfailure_response_decisions_do_not_change_aggregate(self):
        for action, reason in [('allow', 'policy'), ('blur', 'policy'),
                               ('replace', 'image-origin-http-error'), ('replace', 'unknown-new-reason')]:
            item = flow(mime='image/png', body=SAFE)
            async def verdict(actual, *, inspected_content, action=action, reason=reason):
                actual.response.headers['x-local-image-filter'] = action
                actual.response.headers['x-local-image-filter-reason'] = reason
            with patch.object(LocalImageFilterAddon, 'response', new=AsyncMock(side_effect=verdict)):
                await self.addon.response(item)
            self.assertEqual(item.response.raw_content, SAFE)
            self.assertEqual(item.response.headers['x-local-image-filter-reason'], reason)
            OBSERVED_CASES['unchanged_nonfailure_branches'] += 1
        self.assertNotIn('image_pipeline_failure', self.addon._counts)
        self.assertFalse(any(k.startswith('image_pipeline_failure_reason_') for k in self.addon._counts))

    def test_reason_and_aggregate_flush_together_and_io_failure_is_nonfatal(self):
        with TemporaryDirectory() as temporary:
            self.addon._health_file = Path(temporary) / 'transport-summary.json'
            self.addon._last_write = 0
            self.addon._count_image_pipeline_failure('worker-failure')
            written = json.loads(self.addon._health_file.read_text())
            self.assertEqual(written['image_pipeline_failure'], 1)
            self.assertEqual(written['image_pipeline_failure_reason_worker_failure'], 1)
            OBSERVED_CASES['diagnostic_flush_branches'] += 1
            self.addon._health_file = Path(temporary) / 'missing' / 'transport-summary.json'
            self.addon._last_write = 0
            self.addon._count_image_pipeline_failure('worker-failure')
            self.assertIsNone(self.addon._health_file)
            self.assertEqual(self.addon._counts['image_pipeline_failure'], 2)
            self.assertEqual(self.addon._counts['image_pipeline_failure_reason_worker_failure'], 2)
            OBSERVED_CASES['diagnostic_flush_branches'] += 1


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=1).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(ImageFailureCounterControls))
    print(json.dumps({'passed': result.wasSuccessful(), 'test_methods': result.testsRun,
                      'observed_cases': dict(OBSERVED_CASES),
                      'failures': len(result.failures), 'errors': len(result.errors),
                      'real_model_calls': 0, 'network_requests': 0}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
