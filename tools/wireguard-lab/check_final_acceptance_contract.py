"""No-service receipt mutation controls and observational wrapper checks."""
import asyncio
import copy
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from final_acceptance_contract import (PERFORMANCE_GATES, assess_cancel, assess_matrix,
    assess_matrix_critical_samples, assess_shutdown, identity, protocol_ready, verify_staged_runtime)
from lab_cancellation_observer import Ledger, attach_observers, seed_ready, validate_attachment
from lab_unit_exit import exit_receipt


def snapshot():
    return {"runtime_manifest": "a" * 64, "monotonic": 10, "stage": "running", "pid": 100,
            "observation_errors": 0, "admission": {"closed": False, "active": 0, "pending": 0,
                "reserved_images": 0, "request_waiters": 0, "active_inspections": 0},
            "pool": {"closed": False, "admitted": 0, "inflight": 0, "drain_leases": 0,
                "exchanges": 0, "inspection_tasks": 0, "warming_tasks": 0, "recoveries": 0,
                "cache_bytes": 0, "metrics": {"active": 0, "retained_request_bytes": 0}, "workers": [
                    {"slot": slot, "pid": slot + 10, "generation": str(slot) * 32, "ready": True,
                     "protocol": 2, "cancel_ack": True, "poisoned": False, "returncode": None}
                    for slot in range(2)]}}


def cancel_rows():
    return {"observation_errors": 0, "cancel_requests": [
        {"generation": "0" * 32, "id": 1, "pid": 10, "monotonic": 10.1, "slot": 0}],
        "cancelled_acks": [{"generation": "0" * 32, "id": 1, "pid": 10, "monotonic": 10.2, "slot": 0}]}


def matrix_rows(count=10):
    return {'bursts': [{'kind': kind, 'count': count, 'elapsed_ms': 1000,
        'rows': [{'status': 200, 'error': None, 'original_before_verdict': False,
                  'output_matches_baseline': True, 'placeholder': False,
                  'cache': 'parent-hit' if kind == 'distinct-second-repeat' else 'miss'} for _ in range(count)],
        'controls': [{'status': 200, 'error': None, 'elapsed_ms': 50} for _ in range(3)],
        'fully_primed_parent_cache_repeat': kind == 'distinct-second-repeat',
        'actual_inspections_delta': 0 if kind == 'distinct-second-repeat' else 1,
        'observer_workers_unchanged': True}
        for kind in ['distinct-cold', 'distinct-first-repeat', 'distinct-second-repeat', 'duplicate']]}


class ReceiptTests(unittest.TestCase):
    def test_full_correct_matrix_and_all_sixty_critical_requests_pass(self):
        rows = [assess_matrix(matrix_rows(n), n) for n in (10, 25, 50, 100, 200)]
        self.assertTrue(all(row['passed'] for row in rows))
        self.assertTrue(assess_matrix_critical_samples(rows)['passed'])
        self.assertFalse(assess_matrix_critical_samples(rows[:4])['passed'])

    def test_safe_placeholder_is_never_a_gallery_completion_pass(self):
        detail = matrix_rows()
        detail['bursts'][0]['rows'][0].update(output_matches_baseline=False, placeholder=True)
        result = assess_matrix(detail, 10)
        self.assertFalse(result['passed'])
        self.assertTrue(result['continuation_safe'])
        self.assertIn('distinct-cold:gallery-incomplete', result['completion_problems'])

    def test_fixed_cold_and_primed_targets_are_not_relaxed(self):
        for n in (10, 25, 50, 100, 200):
            detail = matrix_rows(n)
            detail['bursts'][0]['elapsed_ms'] = PERFORMANCE_GATES['cold_complete_ms'][str(n)] + .01
            result = assess_matrix(detail, n)
            self.assertFalse(result['passed'])
            self.assertTrue(result['continuation_safe'])
            self.assertIn('distinct-cold:cold-target', result['latency_problems'])
        detail = matrix_rows()
        detail['bursts'][2]['elapsed_ms'] = 3000.01
        self.assertIn('distinct-second-repeat:primed-repeat-target', assess_matrix(detail, 10)['latency_problems'])

    def test_transport_unsafe_unknown_or_missing_rows_stop_later_phases(self):
        for change in [{'error': 'deadline'}, {'original_before_verdict': True}, {'status': 503},
                       {'output_matches_baseline': False, 'placeholder': False}]:
            detail = matrix_rows()
            detail['bursts'][0]['rows'][0].update(change)
            self.assertFalse(assess_matrix(detail, 10)['continuation_safe'])
        detail = matrix_rows()
        detail['bursts'][0]['rows'].pop()
        self.assertFalse(assess_matrix(detail, 10)['continuation_safe'])

    def test_cache_claim_needs_every_real_parent_hit_and_zero_inspections(self):
        for key, value in [('fully_primed_parent_cache_repeat', False), ('actual_inspections_delta', 1)]:
            detail = matrix_rows()
            detail['bursts'][2][key] = value
            self.assertFalse(assess_matrix(detail, 10)['passed'])
        detail = matrix_rows()
        detail['bursts'][2]['rows'][0]['cache'] = 'worker-hit'
        self.assertFalse(assess_matrix(detail, 10)['passed'])

    def test_duplicate_requires_one_actual_completed_inspection_without_restart(self):
        for key, value in [('actual_inspections_delta', 0), ('actual_inspections_delta', 2),
                           ('observer_workers_unchanged', False)]:
            detail = matrix_rows()
            detail['bursts'][3][key] = value
            self.assertFalse(assess_matrix(detail, 10)['continuation_safe'])

    def test_critical_p95_and_maximum_have_independent_fixed_gates(self):
        rows = [assess_matrix(matrix_rows(n), n) for n in (10, 25, 50, 100, 200)]
        rows[0]['critical_samples_ms'][:4] = [251] * 4
        self.assertFalse(assess_matrix_critical_samples(rows)['passed'])
        rows[0]['critical_samples_ms'][:4] = [50] * 4
        rows[0]['critical_samples_ms'][0] = 1001
        self.assertFalse(assess_matrix_critical_samples(rows)['passed'])
        detail = matrix_rows()
        detail['bursts'][0]['controls'][0]['elapsed_ms'] = float('nan')
        self.assertFalse(assess_matrix(detail, 10)['continuation_safe'])

    def test_protocol_requires_both_real_generation_ack_rows(self):
        value = snapshot()
        self.assertTrue(protocol_ready(value, expected_manifest="a" * 64))
        for name, changed in [("protocol", True), ("protocol", 1), ("cancel_ack", False),
                              ("generation", "stale"), ("pid", None), ("ready", False)]:
            candidate = copy.deepcopy(value)
            candidate["pool"]["workers"][0][name] = changed
            self.assertFalse(protocol_ready(candidate, expected_manifest="a" * 64))

    def test_real_matched_ack_with_all_released_ownership_passes(self):
        before, after = snapshot(), snapshot()
        after["pool"]["metrics"]["cancel_terminal_acks"] = 1
        self.assertTrue(assess_cancel(before, after, cancel_rows())["passed"])

    def test_client_reset_without_worker_ack_fails(self):
        before, after = snapshot(), snapshot()
        after["pool"]["metrics"]["cancel_terminal_acks"] = 1
        self.assertFalse(assess_cancel(before, after, {"cancel_requests": cancel_rows()["cancel_requests"]})["passed"])

    def test_stale_duplicate_boolean_and_late_acks_fail(self):
        before, after = snapshot(), snapshot()
        after["pool"]["metrics"]["cancel_terminal_acks"] = 2
        for key, value in [("generation", "1" * 32), ("id", True), ("pid", 99), ("monotonic", 12.1)]:
            rows = cancel_rows()
            rows["cancelled_acks"][0][key] = value
            self.assertFalse(assess_cancel(before, after, rows)["passed"])
        rows = cancel_rows()
        rows["cancelled_acks"] *= 2
        self.assertFalse(assess_cancel(before, after, rows)["passed"])

    def test_unaccepted_terminal_recovery_or_retained_charge_fails(self):
        before, after = snapshot(), snapshot()
        self.assertFalse(assess_cancel(before, after, cancel_rows())["passed"])
        for key in ("admitted", "drain_leases", "exchanges", "inspection_tasks", "inflight"):
            after = snapshot()
            after["pool"]["metrics"]["cancel_terminal_acks"] = 1
            after["pool"][key] = 1
            self.assertFalse(assess_cancel(before, after, cancel_rows())["passed"])
        after = snapshot()
        after["pool"]["metrics"] = {"cancel_terminal_acks": 1, "cancel_hard_fallbacks": 1}
        self.assertFalse(assess_cancel(before, after, cancel_rows())["passed"])
        after = snapshot()
        after["pool"]["metrics"]["cancel_terminal_acks"] = 1
        after["pool"]["workers"][0]["pid"] = 42
        self.assertFalse(assess_cancel(before, after, cancel_rows())["passed"])

    def test_shutdown_requires_both_pool_and_native_close_proof(self):
        value = snapshot()
        value["stage"] = "addon-done"
        value["pool"]["closed"] = value["admission"]["closed"] = True
        for row in value["pool"]["workers"]:
            row["pid"] = None
        life = {"phase": "stopped", "success": True, "loop_running": True,
                "pending_tasks": 0, "connections_end": 0, "close_errors": 0, "wait_errors": 0,
                "native_waits_requested": 2, "native_waits_completed": 2}
        unit = {"ActiveState": "inactive", "MainPID": "0", "Result": "success", "ExecMainStatus": "0"}
        proof = {'schema': 1, 'runtime_manifest': 'a' * 64, 'observed_parent_pid': 100,
                 'service_result': 'success', 'exit_code': 'exited', 'exit_status': '0'}
        self.assertTrue(assess_shutdown(value, life, unit, proof)["passed"])
        missing = copy.deepcopy(value)
        missing.pop('pid')
        no_parent = dict(proof); no_parent.pop('observed_parent_pid')
        self.assertFalse(assess_shutdown(missing, life, unit, no_parent)['passed'])
        for key in ('active', 'retained_request_bytes'):
            missing = copy.deepcopy(value)
            missing['pool']['metrics'].pop(key)
            self.assertFalse(assess_shutdown(missing, life, unit, proof)['passed'])
        missing = copy.deepcopy(value)
        missing['pool'].pop('metrics')
        self.assertFalse(assess_shutdown(missing, life, unit, proof)['passed'])
        self.assertFalse(assess_shutdown(value, life, unit)["passed"])
        for field, changed in [("success", False), ("native_waits_completed", 1), ("pending_tasks", 1)]:
            negative = dict(life, **{field: changed})
            self.assertFalse(assess_shutdown(value, negative, unit, proof)["passed"])
        for field, changed in [('service_result', 'oom-kill'), ('exit_status', '9'),
                               ('exit_code', 'killed'), ('observed_parent_pid', 99), ('runtime_manifest', 'b' * 64)]:
            self.assertFalse(assess_shutdown(value, life, unit, dict(proof, **{field: changed}))["passed"])
        self.assertFalse(assess_shutdown(value, life, dict(unit, MainPID='100'), proof)["passed"])
        value["pool"]["drain_leases"] = 1
        self.assertFalse(assess_shutdown(value, life, unit, proof)["passed"])

    def test_exit_recorder_filters_environment_and_refuses_production(self):
        phase = Path('/mnt/development/projects/pureline-throughput-lab-20261128/phases/unit-control')
        with patch('lab_unit_exit.Path.is_file', return_value=False):
            value = exit_receipt(phase, 'pureline-acceptance-unit-control.service', 'a' * 64,
                                 {'SERVICE_RESULT': 'success', 'EXIT_CODE': 'exited', 'EXIT_STATUS': '0',
                                  'SHOULD_NEVER_BE_LOGGED': 'private-marker'})
        self.assertEqual(value['exit_status'], '0')
        self.assertNotIn('private-marker', json.dumps(value))
        self.assertIsNone(value['observed_parent_pid'])
        with self.assertRaises(ValueError):
            exit_receipt(phase, 'pureline-poc.service', 'a' * 64, {})

    def test_staged_identity_rejects_changed_extra_or_missing_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "x.py").write_bytes(b"frozen")
            files = {"x.py": hashlib.sha256(b"frozen").hexdigest()}
            expected = {"schema": 1, "files": files, "identity": identity(files)}
            (root / "runtime-manifest.json").write_text(json.dumps(expected))
            self.assertEqual(verify_staged_runtime(root, expected)["files_verified"], 1)
            (root / "x.py").write_bytes(b"changed")
            with self.assertRaises(ValueError): verify_staged_runtime(root, expected)
            (root / "x.py").write_bytes(b"frozen")
            (root / "extra.py").write_bytes(b"extra")
            with self.assertRaises(ValueError): verify_staged_runtime(root, expected)
            (root / "extra.py").unlink()
            (root / "x.py").unlink()
            with self.assertRaises(ValueError): verify_staged_runtime(root, expected)


class ObserverTests(unittest.IsolatedAsyncioTestCase):
    def configured(self):
        class Worker: pass
        class Pool: pass
        pool = Pool()
        for name, value in {'closed': False, 'admitted': 0, 'inflight': {}, '_drain_leases': {},
                            '_exchanges': set(), '_inspection_tasks': set(),
                            '_warming_tasks': {object(), object()}, 'metrics': Counter(),
                            'workers': [Worker(), Worker()]}.items(): setattr(pool, name, value)
        candidate = SimpleNamespace(pool=pool, admission=SimpleNamespace(closed=False, active={}, pending={}),
                                    request_waiters={}, reserved_images={}, active_inspections={})
        return candidate, SimpleNamespace(BoundedProcessPool=Pool, _Worker=Worker)

    async def test_attachment_accepts_already_configured_warming_pool(self):
        candidate, module = self.configured()
        validate_attachment(candidate, module)
        candidate.pool = None
        validate_attachment(candidate, module)

    async def test_attachment_rejects_active_closed_foreign_or_duplicate_pool(self):
        for name, changed in [('closed', True), ('admitted', 1), ('inflight', {'image': object()}),
                              ('_exchanges', {object()}), ('_drain_leases', {object()}),
                              ('_inspection_tasks', {object()})]:
            candidate, module = self.configured(); setattr(candidate.pool, name, changed)
            with self.assertRaises(RuntimeError): validate_attachment(candidate, module)
        candidate, module = self.configured(); candidate.pool = object()
        with self.assertRaises(RuntimeError): validate_attachment(candidate, module)
        candidate, module = self.configured(); candidate._cancellation_observed = True
        with self.assertRaises(RuntimeError): validate_attachment(candidate, module)
        candidate, module = self.configured(); candidate.request_waiters['pending'] = object()
        with self.assertRaises(RuntimeError): validate_attachment(candidate, module)

    async def test_ready_seed_uses_only_live_unpoisoned_original_ready_info(self):
        rows = [SimpleNamespace(ready_info={'protocol': 2}, process=SimpleNamespace(returncode=None), poisoned=False),
                SimpleNamespace(ready_info=None, process=SimpleNamespace(returncode=None), poisoned=False),
                SimpleNamespace(ready_info={'protocol': 2}, process=SimpleNamespace(returncode=1), poisoned=False),
                SimpleNamespace(ready_info={'protocol': 2}, process=SimpleNamespace(returncode=None), poisoned=True)]
        recorded = []
        seed_ready(SimpleNamespace(workers=rows), SimpleNamespace(record=lambda kind, row: recorded.append((kind, row))))
        self.assertEqual(recorded, [('worker-ready', rows[0])])

    async def test_arguments_results_and_accepted_ack_exception_are_unchanged(self):
        class AcceptedAck(Exception):
            pass
        class Worker:
            slot = 0
            generation = "a" * 32
            request_sequence = 1
            process = SimpleNamespace(pid=10)
            ready_info = {"protocol": 2, "cancel_ack": True}
            async def start(self): return result
            def request_cancel(self): return True
            async def exchange(self, request):
                self.received = request
                if request is failure: raise failure
                return result
        class Recorder:
            def __init__(self): self.events = []
            def record(self, kind, worker): self.events.append(kind)
        result, request, failure = object(), object(), AcceptedAck()
        recorder = Recorder()
        attach_observers(SimpleNamespace(_Worker=Worker, _CancellationAcknowledged=AcceptedAck), recorder)
        worker = Worker()
        self.assertIs(await worker.start(), result)
        self.assertTrue(worker.request_cancel())
        self.assertIs(await worker.exchange(request), result)
        self.assertIs(worker.received, request)
        with self.assertRaises(AcceptedAck) as caught:
            await worker.exchange(failure)
        self.assertIs(caught.exception, failure)
        self.assertEqual(recorder.events, ["worker-ready", "cancel-request", "cancelled-ack"])

    async def test_non_ack_error_and_task_cancel_are_not_relabelled(self):
        class AcceptedAck(Exception): pass
        class Worker:
            async def start(self): pass
            def request_cancel(self): return False
            async def exchange(self, error): raise error
        class Recorder:
            def record(self, *args): raise AssertionError("unexpected observation")
        attach_observers(SimpleNamespace(_Worker=Worker, _CancellationAcknowledged=AcceptedAck), Recorder())
        for error in [ValueError(), asyncio.CancelledError()]:
            with self.assertRaises(type(error)) as caught:
                await Worker().exchange(error)
            self.assertIs(caught.exception, error)


if __name__ == "__main__":
    unittest.main()
