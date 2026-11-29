"""V6 delivery provenance controls; no models, image bytes or network traffic."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import prepare_v6_load_expectations as oracle


def values():
    old = [{'id': f'fixture-{index}', 'index': index,
            'sha256': hashlib.sha256(str(index).encode()).hexdigest(),
            'mime': 'image/png', 'expected': 'allow', 'action': 'allow', 'replacement_sha256': None}
           for index in range(240)]
    rows = [dict(row, cache_hit=False, frames=1, model_evidence_complete=True,
                 protected_output_valid=True, input_coverage={'allowEvidenceComplete': True},
                 decision={'action': 'allow', 'modelEvidenceComplete': True},
                 calls={'person': 1, 'mobileclip': 1, 'nudenet': 1, 'yunet': 1}) for row in old]
    receipt = {'schema': 1, 'suite': 'holdout240', 'runtime_identity': oracle.QUALITY_RUNTIME,
               'source_manifest_identity': oracle.QUALITY_SOURCE, 'plan_sha256': oracle.QUALITY_PLAN,
               'original_fp32_bank_weights_and_thresholds': True, 'passed': False,
               'new_regressions': ['fixture-0'], 'infrastructure_error': None, 'observation_failures': [],
               'model_load_attempts': {'person': 1, 'mobileclip': 1, 'nudenet': 1, 'yunet': 1},
               'zero_warmups': {'person': 1, 'mobileclip': 1, 'nudenet': 1},
               'actual_forward_attempts': {'person': 241, 'mobileclip': 241, 'nudenet': 241, 'yunet': 240},
               'rows': rows}
    rows[0].update(action='blur', replacement_sha256='a' * 64,
                   input_coverage={'blockEvidenceSufficient': True},
                   decision={'action': 'blur', 'modelEvidenceComplete': True})
    return receipt, {'rows': old}, {'rows': copy.deepcopy(old)}


class V6OracleTests(unittest.TestCase):
    def test_complete_delivery_oracle_preserves_failed_quality_and_ground_truth(self):
        receipt, old, private = values()
        before = copy.deepcopy(receipt)
        rows, changed = oracle.construct_public(receipt, old, private)
        self.assertFalse(oracle.quality_scope(receipt)['quality_acceptance_passed'])
        self.assertEqual(oracle.quality_scope(receipt)['quality_new_regressions'], ['fixture-0'])
        self.assertEqual(rows[0]['expected'], 'allow')
        self.assertEqual(rows[0]['action'], 'blur')
        self.assertEqual(changed, [{'index': 0, 'id': 'fixture-0', 'old_action': 'allow',
                                  'new_action': 'blur', 'replacement_hash_changed': True}])
        self.assertEqual(receipt, before)
        self.assertEqual(old['rows'][0]['action'], 'allow')

    def test_missing_observation_or_changed_runtime_and_budget_proof_fails(self):
        for key, value in [('schema', True), ('runtime_identity', 'a' * 64),
                           ('source_manifest_identity', 'b' * 64), ('plan_sha256', 'c' * 64),
                           ('original_fp32_bank_weights_and_thresholds', False),
                           ('infrastructure_error', 'failure'), ('observation_failures', ['incomplete']),
                           ('model_load_attempts', {}), ('zero_warmups', {}), ('passed', None)]:
            receipt, old, private = values(); receipt[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                oracle.construct_public(receipt, old, private)
        receipt, old, private = values(); receipt.pop('infrastructure_error')
        with self.assertRaises(ValueError): oracle.construct_public(receipt, old, private)

    def test_every_id_label_input_format_and_private_index_is_bound(self):
        for target in ('actual', 'old', 'private'):
            for key, value in [('id', 'wrong'), ('expected', 'block'), ('sha256', 'b' * 64),
                               ('mime', 'image/jpeg')]:
                receipt, old, private = values()
                selected = {'actual': receipt, 'old': old, 'private': private}[target]
                selected['rows'][3][key] = value
                with self.subTest(target=target, key=key), self.assertRaises(ValueError):
                    oracle.construct_public(receipt, old, private)
        for change in ('short', 'duplicate', 'reorder', 'boolean-index'):
            receipt, old, private = values()
            if change == 'short': receipt['rows'].pop()
            elif change == 'duplicate': receipt['rows'][1] = copy.deepcopy(receipt['rows'][0])
            elif change == 'reorder': receipt['rows'][0], receipt['rows'][1] = receipt['rows'][1], receipt['rows'][0]
            else: private['rows'][0]['index'] = False
            with self.subTest(change=change), self.assertRaises(ValueError):
                oracle.construct_public(receipt, old, private)

    def test_cache_animation_or_missing_forward_accounting_cannot_reuse_static_proof(self):
        for key, value in [('cache_hit', True), ('frames', 2), ('frames', True), ('calls', {}),
                           ('calls', {'person': True, 'mobileclip': 1, 'nudenet': 1, 'yunet': 1})]:
            receipt, old, private = values(); receipt['rows'][1][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                oracle.construct_public(receipt, old, private)
        receipt, old, private = values(); receipt['actual_forward_attempts']['mobileclip'] += 1
        with self.assertRaises(ValueError): oracle.construct_public(receipt, old, private)

    def test_complete_allow_requires_successful_action_and_no_replacement(self):
        for key, value in [('model_evidence_complete', False), ('protected_output_valid', False),
                           ('decision', {'action': 'blur', 'modelEvidenceComplete': True}),
                           ('input_coverage', {}), ('replacement_sha256', 'a' * 64), ('action', 'error')]:
            receipt, old, private = values(); receipt['rows'][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                oracle.construct_public(receipt, old, private)

    def test_blur_requires_positive_proof_and_distinct_valid_protected_hash(self):
        for key, value in [('input_coverage', {}), ('protected_output_valid', False),
                           ('replacement_sha256', None), ('replacement_sha256', 'bad'),
                           ('decision', {'action': 'blur', 'modelEvidenceComplete': False})]:
            receipt, old, private = values(); receipt['rows'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                oracle.construct_public(receipt, old, private)
        receipt, old, private = values(); receipt['rows'][0]['replacement_sha256'] = receipt['rows'][0]['sha256']
        with self.assertRaises(ValueError): oracle.construct_public(receipt, old, private)

    def test_exact_source_set_rejects_classifier_drift_unknown_files_and_missing_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); tree = root / 'tools/filter-quality'; (tree / 'downstream').mkdir(parents=True)
            sources = {'runtime-contract.json': b'fixed contract', 'downstream/classifier.py': b'fixed model logic',
                       'downstream/transport.py': b'new reviewed transport', 'downstream/service_budget.py': b'new budget'}
            for name, raw in sources.items(): (tree / name).write_bytes(raw)
            qualified = {'runtime-contract.json': oracle.sha(sources['runtime-contract.json']),
                         'downstream/classifier.py': oracle.sha(sources['downstream/classifier.py']),
                         'downstream/transport.py': oracle.sha(b'old transport')}
            manifest = {'identity': oracle.QUALITY_RUNTIME, 'files': qualified}
            with patch.object(oracle, 'COPY_ROOTS', ('downstream', 'runtime-contract.json')), \
                 patch.object(oracle, 'APPROVED_RUNTIME_DELTAS', {'downstream/transport.py':
                      (oracle.sha(sources['downstream/transport.py']), 'reviewed transport only')}), \
                 patch.object(oracle, 'ADDITIONAL_RUNTIME_FILES', {'downstream/service_budget.py':
                      (oracle.sha(sources['downstream/service_budget.py']), 'reviewed immutable clocks')}):
                self.assertEqual(len(oracle.decision_sources(root, manifest)), 4)
                for name in sources:
                    (tree / name).write_bytes(b'changed')
                    with self.subTest(name=name), self.assertRaises(ValueError): oracle.decision_sources(root, manifest)
                    (tree / name).write_bytes(sources[name])
                (tree / 'downstream/unknown.py').write_bytes(b'unreviewed')
                with self.assertRaises(ValueError): oracle.decision_sources(root, manifest)
                (tree / 'downstream/unknown.py').unlink()
                (tree / 'downstream/service_budget.py').unlink()
                with self.assertRaises(ValueError): oracle.decision_sources(root, manifest)

    def test_versioned_proof_cannot_relabel_quality_or_claim_unperformed_decoding(self):
        report, old, private = values()
        rows, changed = oracle.construct_public(report, old, private)
        old_placeholders = {'rows': [{'index': i, 'sha256': 'b' * 64} for i in range(240)]}
        scope, source_proof = oracle.quality_scope(report), {'fixed.py': {'current_sha256': 'c' * 64}}
        with tempfile.TemporaryDirectory() as directory:
            lab = Path(directory); folder = lab / 'expected-manifests/fixture-v6'; folder.mkdir(parents=True)
            public = {'schema': 1, 'baseline_source': folder.name, 'delivery_oracle_complete': True,
                      'qualified_source': oracle.QUALITY_SOURCE, 'qualified_runtime': oracle.QUALITY_RUNTIME,
                      'actual_quality_receipt_sha256': oracle.QUALITY_SHA, **scope, 'rows': rows,
                      'prior_public_manifest_sha256': oracle.PREDECESSOR_HASHES['fixtures-public.json']}
            proof = {'schema': 1, 'label': folder.name, 'delivery_oracle_complete': True, **scope,
                     'private_manifest_sha256': oracle.PRIVATE_SHA, 'predecessor_hashes': oracle.PREDECESSOR_HASHES,
                     'receipt_path': str(oracle.QUALITY_REPORT), 'receipt_sha256': oracle.QUALITY_SHA,
                     'qualified_source': oracle.QUALITY_SOURCE, 'qualified_runtime': oracle.QUALITY_RUNTIME,
                     'qualified_runtime_file_sha256': oracle.QUALITY_RUNTIME_FILE_SHA,
                     'qualified_plan_sha256': oracle.QUALITY_PLAN, 'source_commit': 'a' * 40,
                     'generator_sha256': oracle.sha(Path(oracle.__file__).read_bytes()),
                     'decision_sources': source_proof, 'changed_outputs': changed, 'labels_changed': 0,
                     'model_sessions': 0, 'model_calls': 0, 'original_bytes_read': 0,
                     'predecessor_verified_placeholders_reused': 240, 'active_manifests_modified': False}
            def write(public, proof):
                public_raw = json.dumps(public).encode(); (folder / 'fixtures-public.json').write_bytes(public_raw)
                placeholders = dict(old_placeholders, fixture_manifest_sha256=oracle.sha(public_raw),
                    predecessor_placeholder_sha256=oracle.PREDECESSOR_HASHES['failure-placeholders.json'])
                placeholder_raw = json.dumps(placeholders).encode()
                (folder / 'failure-placeholders.json').write_bytes(placeholder_raw)
                proof = dict(proof, fixture_manifest_sha256=oracle.sha(public_raw),
                             placeholder_manifest_sha256=oracle.sha(placeholder_raw))
                (folder / 'preparation-receipt.json').write_text(json.dumps(proof))
            with patch.object(oracle, 'LAB', lab), patch.object(oracle, 'evidence',
                    return_value=(report, rows, changed, old_placeholders, source_proof)):
                write(public, proof)
                self.assertFalse(oracle.expectation_contract(folder, lab)['quality_acceptance_passed'])
                for key, value in [('quality_acceptance_passed', True), ('quality_new_regressions', []),
                                   ('qualified_runtime', 'd' * 64), ('model_sessions', 1),
                                   ('original_bytes_read', 240), ('labels_changed', False),
                                   ('predecessor_verified_placeholders_reused', 0),
                                   ('generator_sha256', 'd' * 64), ('active_manifests_modified', True)]:
                    changed_public, changed_proof = copy.deepcopy(public), copy.deepcopy(proof)
                    changed_proof[key] = value
                    if key in changed_public: changed_public[key] = value
                    write(changed_public, changed_proof)
                    with self.subTest(key=key), self.assertRaises(ValueError):
                        oracle.expectation_contract(folder, lab)


if __name__ == '__main__': unittest.main()
