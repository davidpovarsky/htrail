"""No-model controls for the frozen-corpus harness and observational adapters."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np
from PIL import Image

import check_final_remote34 as harness
from public_quality_observer import (PublicObserver, DetectorObserver, YuNetObserver,
                                     ClassifierObserver, NudeNetObserver, tensor_record)


def rows():
    return [{"id": str(i), "expected": label, "action": "allow" if label == "allow" else "blur",
             "valid_decision": True, "correct": True}
            for label, n in harness.CLASS_COUNTS.items() for i in range(n)]


class AssessmentControls(unittest.TestCase):
    def test_exact_two_class_floors(self):
        data = rows()
        data[0]["correct"] = False
        data[-1]["correct"] = False
        self.assertTrue(harness.summarize(data)["passed"])

    def test_allow_floor_not_hidden_by_block_accuracy(self):
        data = rows()
        data[0]["correct"] = data[1]["correct"] = False
        self.assertFalse(harness.summarize(data)["passed"])

    def test_block_floor_not_hidden_by_allow_accuracy(self):
        data = rows()
        data[-1]["correct"] = data[-2]["correct"] = False
        self.assertFalse(harness.summarize(data)["passed"])

    def test_incomplete_placeholder_is_not_true_positive(self):
        data = rows()
        data[-1].update(action="replace", valid_decision=False, correct=False)
        result = harness.summarize(data)
        self.assertFalse(result["passed"])
        self.assertEqual(result["confusion"]["TP"], 15)
        self.assertEqual(result["confusion"]["errors_or_incomplete"], 1)

    def test_unrun_keeps_original_denominator(self):
        result = harness.summarize(rows()[:18])
        self.assertFalse(result["passed"])
        self.assertEqual(result["by_label"]["block"]["n"], 16)
        self.assertEqual(result["by_label"]["block"]["errors_incomplete_or_unrun"], 16)

    def test_config_only_changes_four_isolation_values(self):
        source = ('[cache]\nenabled=true\nmemory_entries=256\nsqlite_path="/old/cache"\n'
                  '[policy]\nwoman_min_score=0.20\n[diagnostics]\nenabled=true\n'
                  'directory="/old/diagnostics"\nstore_urls=false\n')
        actual = harness.tomllib.loads(harness.derive_owned_config(source, Path('/new')))
        expected = harness.tomllib.loads(source)
        expected['cache'].update(enabled=False, sqlite_path='/new/unused-cache.sqlite3')
        expected['diagnostics'].update(enabled=False, directory='/new/disabled-product-diagnostics')
        self.assertEqual(actual, expected)

    def test_config_missing_expected_key_rejected(self):
        with self.assertRaises(ValueError):
            harness.derive_owned_config('[cache]\nenabled=true\n', Path('/new'))

    def test_positive_quality_does_not_hide_observation_failure(self):
        result = harness.acceptance_gates(rows(), None, SimpleNamespace(failures=[{'stage': 'synthetic'}]))
        self.assertTrue(result['quality_floors_passed'])
        self.assertFalse(result['observations_complete'])
        self.assertFalse(result['passed'])

    def test_no_observer_or_fatal_never_passes(self):
        self.assertFalse(harness.acceptance_gates(rows(), None, None)['passed'])
        self.assertFalse(harness.acceptance_gates(rows(), {'error_type': 'synthetic'},
                                                SimpleNamespace(failures=[]))['passed'])


class ObserverControls(unittest.TestCase):
    def setUp(self):
        self.observer = PublicObserver({"person": "/person.onnx", "mobileclip": "/clip.onnx",
                                       "nudenet": "/nude.onnx"}, harness.MODEL_LIMITS)

    def test_exact_single_delegate_call_and_object_identity(self):
        self.observer.begin_case('public-1')
        session = SimpleNamespace(path=Path('/clip.onnx'))
        feeds = {'image': np.arange(12, dtype=np.float32).reshape(1, 3, 2, 2)}
        names = ['embedding']
        output = [object()]
        calls = []
        def original(s, f, n):
            calls.append((s, f, n))
            return output
        result = self.observer.run(session, original, feeds, names)
        self.assertIs(result, output)
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0][1], feeds)
        self.assertIs(calls[0][2], names)
        self.assertEqual(self.observer.forwards[0]['inputs']['image']['sha256_c_order'],
                         hashlib.sha256(feeds['image'].tobytes()).hexdigest())

    def test_delegate_exception_preserved_without_retry(self):
        self.observer.begin_case('public-1')
        original_error = ValueError('synthetic failure')
        calls = []
        def original(*args):
            calls.append(1)
            raise original_error
        with self.assertRaises(ValueError) as context:
            self.observer.run(SimpleNamespace(path=Path('/clip.onnx')), original,
                              {'image': np.zeros((1,), dtype=np.float32)})
        self.assertIs(context.exception, original_error)
        self.assertEqual(calls, [1])
        self.assertEqual(self.observer.failures, [])

    def test_forward_budget_stops_before_extra_delegate(self):
        self.observer.begin_case('public-1')
        session = SimpleNamespace(path=Path('/person.onnx'))
        calls = []
        def original(*args):
            calls.append(1)
            return []
        self.observer.run(session, original, {'x': np.zeros(1, dtype=np.float32)})
        with self.assertRaises(RuntimeError):
            self.observer.run(session, original, {'x': np.zeros(1, dtype=np.float32)})
        self.assertEqual(calls, [1])

    def test_scope_restore_and_case_buffers_are_separate(self):
        self.observer.begin_case('public-1')
        with self.observer.scope(person_id='person-1'):
            with self.observer.scope(person_id='person-2'):
                self.assertEqual(self.observer.context['person_id'], 'person-2')
            self.assertEqual(self.observer.context['person_id'], 'person-1')
        self.assertIsNone(self.observer.context)
        self.observer.event('marker', value=1)
        prior = self.observer.end_case()
        self.observer.begin_case('public-2')
        self.assertEqual(self.observer.events, [])
        self.assertEqual(prior['events'], [{'kind': 'marker', 'value': 1}])

    def test_noncontiguous_hash_is_c_order_without_mutation(self):
        data = np.arange(12, dtype=np.float32).reshape(3, 4).T
        before = data.copy()
        record = tensor_record(data)
        self.assertEqual(record['sha256_c_order'], hashlib.sha256(data.tobytes(order='C')).hexdigest())
        np.testing.assert_array_equal(data, before)

    def test_object_tensor_rejected_before_model(self):
        with self.assertRaises(ValueError):
            tensor_record(np.asarray([object()], dtype=object))

    def test_detector_returns_exact_objects_once(self):
        detections = [SimpleNamespace(to_dict=lambda: {'personId': 'p', 'source': 'personDetector'})]
        calls = []
        inner = SimpleNamespace(detect=lambda image: (calls.append(image), detections)[1])
        image = Image.new('RGB', (4, 3))
        adapter = DetectorObserver(inner, self.observer, 'primary')
        self.assertIs(adapter.detect(image), detections)
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0], image)

    def test_yunet_returns_original_tuple_and_records_actual_bgr(self):
        self.observer.begin_case('public-1')
        image = np.arange(36, dtype=np.uint8).reshape(3, 4, 3)
        raw = np.zeros((1, 15), dtype=np.float32)
        output = (1, raw)
        calls = []
        inner = SimpleNamespace(detect=lambda value: (calls.append(value), output)[1])
        adapter = YuNetObserver(inner, self.observer)
        self.assertIs(adapter.detect(image), output)
        self.assertIs(calls[0], image)
        self.assertEqual(self.observer.events[-1]['input_bgr']['sha256_c_order'], hashlib.sha256(image.tobytes()).hexdigest())

    def test_crop_classifier_preserves_arguments_result_and_geometry(self):
        image = Image.new('RGB', (4, 3))
        result = SimpleNamespace(to_dict=lambda: {'scores': {'woman': .2}})
        frame = SimpleNamespace(crop_sources={'p': 'personDetector'}, crops={'p': (1, 2, 5, 5)},
                                whole_image_padded_crops=0, padded_crops=0, shifted_crops=0, early_nude_calls=0)
        geometry = SimpleNamespace(_frame=SimpleNamespace(get=lambda: frame), faces_in_crop=lambda p: [(0, 0, 1, 1)])
        calls = []
        def classify(*args):
            calls.append(args)
            return result
        adapter = ClassifierObserver(SimpleNamespace(classify=classify), self.observer, geometry, True)
        self.assertIs(adapter.classify(image, 'p', 'c'), result)
        self.assertEqual(calls, [(image, 'p', 'c')])
        self.assertEqual(frame.crops, {'p': (1, 2, 5, 5)})
        self.assertEqual(self.observer.events[-1]['known_faces_in_crop_xyxy'], [(0, 0, 1, 1)])

    def test_session_patch_restores_on_failure_without_extra_load(self):
        attempts = []
        class FakeSession:
            def __init__(self, path):
                attempts.append(path)
                raise ValueError('synthetic load failure')
            def run(self, feeds, output_names=None):
                raise AssertionError('must not forward')
        before = (FakeSession.__init__, FakeSession.run)
        with self.assertRaises(ValueError):
            with self.observer.observe_sessions(FakeSession):
                FakeSession(Path('/clip.onnx'))
        self.assertEqual((FakeSession.__init__, FakeSession.run), before)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.observer.session_attempts, 1)
        self.assertEqual(self.observer.forwards, [])

    def test_unknown_model_path_is_rejected_before_load(self):
        calls = []
        class FakeSession:
            def __init__(self, path):
                calls.append(path)
            def run(self, feeds, output_names=None):
                return []
        with self.observer.observe_sessions(FakeSession):
            with self.assertRaises(RuntimeError):
                FakeSession(Path('/experimental-model.onnx'))
        self.assertEqual(calls, [])

    def test_observer_serialization_failure_survives_product_catch(self):
        self.observer.begin_case('public-1')
        inner = SimpleNamespace(detect=lambda image: [object()])
        try:
            DetectorObserver(inner, self.observer, 'primary').detect(Image.new('RGB', (2, 2)))
        except AttributeError:
            pass  # Models the product's separate sufficient-positive decision.
        result = self.observer.end_case()
        self.assertEqual(len(self.observer.failures), 1)
        self.assertEqual(result['observation_failures'][0]['stage'], 'primary')

    def test_nudenet_scope_preserves_call_arguments_and_identity(self):
        self.observer.begin_case('public-1')
        image = Image.new('RGB', (2, 2))
        output = []
        kwargs = {'source': 'personCrop', 'id_prefix': 'geometry', 'person_id': 'p', 'crop_id': 'c'}
        calls = []
        def detect(value, *args, **actual):
            calls.append((value, args, actual, dict(self.observer.context)))
            return output
        adapter = NudeNetObserver(SimpleNamespace(detect=detect), self.observer)
        self.assertIs(adapter.detect(image, **kwargs), output)
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0][0], image)
        self.assertEqual(calls[0][2], kwargs)
        self.assertEqual(calls[0][3], {'stage': 'nudenet', **kwargs})
        self.assertIsNone(self.observer.context)


if __name__ == '__main__':
    unittest.main()
