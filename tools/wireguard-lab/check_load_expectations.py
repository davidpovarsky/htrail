"""Pure metadata controls; no public image files or model/runtime imports."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

from prepare_load_expectations import construct_public, decision_sources


def values():
    original = [{'id': f'fixture-{index}', 'index': index, 'sha256': hashlib.sha256(str(index).encode()).hexdigest(),
                 'mime': 'image/png', 'expected': 'allow', 'action': 'allow', 'replacement_sha256': None}
                for index in range(240)]
    actual = [dict(row, model_evidence_complete=True, input_coverage={'allowEvidenceComplete': True}) for row in original]
    receipt = {'passed': True, 'actual_models': True, 'cache_enabled': False,
               'all_240_fixture_hashes_verified': True, 'rows': actual}
    return receipt, {'rows': original}, {'rows': copy.deepcopy(original)}


class ExpectationTests(unittest.TestCase):
    def test_actual_output_is_separate_from_immutable_ground_truth(self):
        actual, old, private = values()
        actual['rows'][0].update(action='blur', replacement_sha256='a' * 64, replacement_decodes=True,
                                 input_coverage={'blockEvidenceSufficient': True})
        rows, changed = construct_public(actual, old, private)
        self.assertEqual(rows[0]['expected'], 'allow')
        self.assertEqual(rows[0]['action'], 'blur')
        self.assertEqual(len(changed), 1)
        self.assertEqual(old['rows'][0]['action'], 'allow')

    def test_all_240_identity_label_and_private_mappings_are_required(self):
        for field, value in [('id', 'another'), ('sha256', 'a' * 64), ('mime', 'image/jpeg'), ('expected', 'block')]:
            actual, old, private = values()
            actual['rows'][3][field] = value
            with self.assertRaises(ValueError): construct_public(actual, old, private)
            actual, old, private = values()
            private['rows'][3][field] = value
            with self.assertRaises(ValueError): construct_public(actual, old, private)
        actual, old, private = values(); actual['rows'].pop()
        with self.assertRaises(ValueError): construct_public(actual, old, private)

    def test_reordered_indices_duplicate_inputs_and_boolean_index_fail(self):
        for change in ('reorder', 'duplicate', 'boolean'):
            actual, old, private = values()
            if change == 'reorder': old['rows'][0], old['rows'][1] = old['rows'][1], old['rows'][0]
            elif change == 'duplicate': old['rows'][1]['sha256'] = old['rows'][0]['sha256']
            else: old['rows'][0]['index'] = False
            with self.assertRaises(ValueError): construct_public(actual, old, private)

    def test_incomplete_allow_cannot_be_a_correct_output_oracle(self):
        for key, value in [('model_evidence_complete', False), ('input_coverage', {}),
                           ('replacement_sha256', 'a' * 64), ('action', 'error')]:
            actual, old, private = values(); actual['rows'][0][key] = value
            with self.assertRaises(ValueError): construct_public(actual, old, private)

    def test_block_requires_positive_proof_and_distinct_decoded_hash(self):
        for change in ({'input_coverage': {}}, {'replacement_decodes': False}, {'replacement_sha256': None},
                       {'replacement_sha256': 'original'}):
            actual, old, private = values()
            actual['rows'][0].update(action='blur', replacement_sha256='a' * 64, replacement_decodes=True,
                                     input_coverage={'blockEvidenceSufficient': True})
            if change.get('replacement_sha256') == 'original': change = {'replacement_sha256': old['rows'][0]['sha256']}
            actual['rows'][0].update(change)
            with self.assertRaises(ValueError): construct_public(actual, old, private)

    def test_uncached_actual_pass_is_required(self):
        for key, value in [('passed', False), ('actual_models', False), ('cache_enabled', True),
                           ('all_240_fixture_hashes_verified', False)]:
            actual, old, private = values(); actual[key] = value
            with self.assertRaises(ValueError): construct_public(actual, old, private)

    def test_unreviewed_runtime_source_change_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / 'tools/filter-quality'; source.mkdir(parents=True)
            hashes = {}
            for index in range(17):
                name = f'module-{index}.py'; raw = f'fixed-{index}'.encode()
                (source / name).write_bytes(raw); hashes[name] = hashlib.sha256(raw).hexdigest()
            receipt = {'source_sha256': hashes}
            self.assertEqual(len(decision_sources(root, receipt)), 17)
            (source / 'module-16.py').write_bytes(b'unreviewed')
            with self.assertRaises(ValueError): decision_sources(root, receipt)


if __name__ == '__main__': unittest.main()
