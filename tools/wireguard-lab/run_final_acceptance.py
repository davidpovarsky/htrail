"""Explicitly approved final lab controls, matrix and soak; never production.

Preparing a plan performs no inference or network traffic. Execution requires an
approved copy of that exact plan and the root coordinator's exclusive CPU slot.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time
import tomllib

from final_acceptance_contract import (PERFORMANCE_GATES, OWNERSHIP_PROTOCOL, IMAGE_SERVICE_LIMITS, verified_service_limits,
                                       assess_matrix, assess_matrix_critical_samples,
                                       assess_cancel, assess_ownership, assess_shutdown, protocol_ready,
                                       sha, staged_recipe, verify_staged_runtime)
from lab_host_guard import GuardPolicy, HostGuard, OwnedUnit, host_snapshot, unit_snapshot, validate_phase
from prepare_v6_load_expectations import expectation_contract
from run_native_load_matrix import restart_client

ROOT = Path(__file__).resolve().parents[2]
LAB = Path('/mnt/development/projects/pureline-throughput-lab-20261128')
BASE_CONFIG = Path('/srv/pureline-poc/releases/20261127-wireguard-header-bounded-v6/production.toml')
ALLOWED_SOURCES = {Path('/mnt/development/projects/pureline-integration-20261128'),
                   Path('/mnt/development/projects/pureline-acceptance-final-20261128'),
                   Path('/mnt/development/projects/pureline-service-budget-acceptance-20261129')}
HARNESSES = ('lab_phase.py', 'lab_host_guard.py', 'lab_unit_exit.py', 'final_acceptance_contract.py',
             'lab_cancellation_observer.py', 'final_cancellation_control.cjs',
             'run_final_acceptance.py', 'run_native_load_matrix.py',
             'h2_load_acceptance.cjs', 'native_stability_soak.cjs', 'acceptance_fixtures.py',
             'prepare_load_expectations.py', 'prepare_v6_load_expectations.py', 'fixture_manifests.cjs')


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    temporary.replace(path)


def source_head():
    return subprocess.check_output(['runuser', '-u', 'ubuntu', '--', 'git', '-C', str(ROOT),
                                    'rev-parse', 'HEAD'], text=True).strip()


def configuration_contract():
    raw = BASE_CONFIG.read_bytes()
    config = tomllib.loads(raw.decode())
    proxy, runtime = config['proxy'], config['runtime']
    if (proxy.get('request_timeout_seconds') != 18 or proxy.get('max_parallel_images') != 2 or
            proxy.get('max_queued_images') != 8 or proxy.get('max_body_bytes') != 4194304 or
            proxy.get('fail_action') != 'replace' or
            proxy.get('image_queue_wait_seconds', proxy['request_timeout_seconds'] * 3) != 54 or
            proxy.get('image_dispatch_timeout_seconds', 100) != 100 or
            proxy.get('image_service_timeout_seconds', 120) != 120 or
            proxy.get('max_waiting_image_requests', 256) != 256 or
            runtime.get('process_workers') != 2 or runtime.get('mock_models') is not False):
        raise RuntimeError('unchanged-bounded-runtime-configuration-required')
    return {'path': str(BASE_CONFIG), 'sha256': hashlib.sha256(raw).hexdigest(),
            'legacy_image_queue_wait_seconds': 54,
            'effective_image_service_limits': dict(IMAGE_SERVICE_LIMITS), 'workers': 2,
            'body_bytes': 4194304, 'header_capacity': 10, 'payload_free_waiters': 256}


def prepare_plan(path, expectations, *, cpu_weight):
    if ROOT not in ALLOWED_SOURCES or path.exists():
        raise RuntimeError('owned-source-and-fresh-plan-required')
    if type(cpu_weight) is not int or cpu_weight != 1000:
        raise RuntimeError('explicit-reviewed-cpu-weight-required')
    recipe = staged_recipe(ROOT)
    selected = expectation_contract(expectations, ROOT)
    plan = {'schema': 2, 'prepared_for_review_only': True, 'prepared_utc': utc(),
            'source_worktree': str(ROOT), 'source_commit': source_head(),
            'runtime_recipe': recipe, 'fixture_manifest_sha256': selected['public_sha256'],
            'placeholder_manifest_sha256': selected['placeholder_sha256'], 'expectations': selected,
            'lab_root': str(LAB), 'base_port': 18820, 'http3_mode': 'tcp',
            'cpu_weight': cpu_weight, 'cpu_quota_percent': 150,
            'memory_high_bytes': 1536 * 1024**2, 'memory_max_bytes': 2 * 1024**3,
            'ownership_protocol': OWNERSHIP_PROTOCOL,
            'image_service_limits': dict(IMAGE_SERVICE_LIMITS),
            'client_observation_deadline_ms': 180000, 'counts': [10, 25, 50, 100, 200],
            'soak_seconds': 1800, 'host_guard': asdict(GuardPolicy()),
            'performance_gates': PERFORMANCE_GATES, 'base_configuration': configuration_contract(),
            'candidate_model': 'Pinned runtime sources determine the model; no precision/prompt override is enabled by this harness.',
            'harness_sha256': {name: sha(ROOT / 'tools/wireguard-lab' / name) for name in HARNESSES}}
    save(path, plan)
    print(json.dumps({'plan': str(path), 'plan_sha256': sha(path), 'prepared_for_review_only': True,
                      'source_commit': plan['source_commit'], 'runtime_manifest': recipe['identity']}))


def verify_plan(plan):
    if (type(plan.get('schema')) is not int or plan['schema'] != 2
            or plan.get('prepared_for_review_only') is not False or ROOT not in ALLOWED_SOURCES
            or plan.get('source_worktree') != str(ROOT) or plan.get('source_commit') != source_head()
            or plan.get('runtime_recipe') != staged_recipe(ROOT) or plan.get('lab_root') != str(LAB)
            or plan.get('base_port') != 18820 or plan.get('http3_mode') != 'tcp'
            or type(plan.get('cpu_weight')) is not int or plan['cpu_weight'] != 1000
            or plan.get('cpu_quota_percent') != 150
            or plan.get('memory_high_bytes') != 1536 * 1024**2 or plan.get('memory_max_bytes') != 2 * 1024**3
            or plan.get('ownership_protocol') != OWNERSHIP_PROTOCOL
            or plan.get('counts') != [10, 25, 50, 100, 200] or plan.get('soak_seconds') != 1800
            or plan.get('client_observation_deadline_ms') != 180000
            or not verified_service_limits(plan.get('image_service_limits'))
            or plan.get('performance_gates') != PERFORMANCE_GATES
            or plan.get('base_configuration') != configuration_contract()
            or plan.get('host_guard') != asdict(GuardPolicy())):
        raise RuntimeError('frozen-approved-plan-mismatch')
    for name in HARNESSES:
        if sha(ROOT / 'tools/wireguard-lab' / name) != plan['harness_sha256'].get(name):
            raise RuntimeError('harness-source-mismatch')
    selected = expectation_contract(Path(plan['expectations']['directory']), ROOT)
    if (selected != plan['expectations'] or selected['public_sha256'] != plan.get('fixture_manifest_sha256') or
            selected['placeholder_sha256'] != plan.get('placeholder_manifest_sha256')):
        raise RuntimeError('frozen-fixture-identity-mismatch')


class Watch:
    """One append-only host/cgroup resource ledger, with a sticky abort."""
    def __init__(self, phase, plan, directory):
        self.phase, self.plan, self.directory = phase, plan, directory
        self.guard = HostGuard()
        self.lease = OwnedUnit.capture(phase, plan['runtime_recipe']['identity'], plan['source_commit'])
        self.path = directory / 'resources.jsonl'
        self.stream = self.path.open('x')
        self.failed = None
        self.samples = 0
        self.minimum_available = None
        self.maximum_unit_memory = 0
        self.stop_receipt = None
        self.last = None
        self.stopping = False
        self.closed = threading.Event()
        self.sampled = threading.Event()
        self.thread = threading.Thread(target=self._sample_loop, daemon=True)
        self.thread.start()

    def _sample_loop(self):
        while not self.closed.is_set():
            self._sample()
            self.sampled.set()
            self.closed.wait(1)

    def _sample(self):
        try:
            host = host_snapshot()
            unit = unit_snapshot(self.phase['unit'])
            row = {'at': utc(), 'host': host, 'unit': unit}
            self.stream.write(json.dumps(row, allow_nan=False) + '\n')
            self.stream.flush()
            self.last = row
            self.samples += 1
            self.minimum_available = min(self.minimum_available or host['mem_available_bytes'], host['mem_available_bytes'])
            self.maximum_unit_memory = max(self.maximum_unit_memory,
                int(unit['MemoryCurrent']) if str(unit.get('MemoryCurrent', '')).isdigit() else 0)
            reason = self.guard.evaluate(host)
            events = dict(line.split() for line in unit.get('memory.events', '').splitlines())
            if any(int(events.get(name, '0')) > 0 for name in ('max', 'oom', 'oom_kill')):
                reason = reason or 'owned-cgroup-memory-limit-event'
            if not self.stopping and (unit.get('ActiveState') != 'active' or int(unit.get('MainPID', '0')) != self.lease.pid):
                reason = reason or 'owned-runtime-restarted-or-stopped'
            if reason:
                self.failed = self.failed or reason
        except Exception as error:
            self.failed = self.failed or 'required-resource-observation-failed'
            self.stream.write(json.dumps({'at': utc(), 'sampling_error_class': type(error).__name__}) + '\n')
            self.stream.flush()

    def check(self, *, stopping=False):
        self.stopping = self.stopping or stopping
        if not self.sampled.wait(6):
            self.failed = self.failed or 'first-resource-sample-missing'
        if self.failed:
            raise RuntimeError(self.failed)
        return self.last

    def stop_owned(self):
        if self.stop_receipt is None:
            self.stopping = True
            try:
                self.stop_receipt = self.lease.stop()
            except Exception as error:
                self.stop_receipt = {'failed': True, 'error_class': type(error).__name__}
                raise
        return self.stop_receipt

    def finish(self):
        self.closed.set()
        self.thread.join(7)
        if self.thread.is_alive():
            self.failed = self.failed or 'resource-sampler-not-joined'
        self.stream.flush()
        self.stream.close()
        return {'resource_ledger': str(self.path), 'resource_sha256': sha(self.path),
                'samples': self.samples, 'minimum_host_available_bytes': self.minimum_available,
                'maximum_observed_unit_memory_bytes': self.maximum_unit_memory,
                'host_guard_failure': self.failed, 'stop': self.stop_receipt}


def observer(phase):
    return json.loads((Path(phase['phase']) / 'diagnostics/cancellation/cancellation-observer.json').read_text())


def await_ready(phase, plan, watch):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        watch.check()
        try:
            row = observer(phase)
            if protocol_ready(row, expected_manifest=plan['runtime_recipe']['identity']):
                return row
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        time.sleep(1)
    raise RuntimeError('actual-protocol2-worker-readiness-deadline')


def expected_phase(plan, generation):
    phase = LAB / 'phases' / generation
    return {'schema': 1, 'kind': 'candidate', 'generation': generation,
            'unit': 'pureline-acceptance-' + generation + '.service', 'phase': str(phase),
            'runtime': str(phase / 'runtime'), 'source': plan['source_commit'],
            'runtime_manifest': plan['runtime_recipe']['identity'], 'base_port': 18820, 'http3_mode': 'tcp'}


def cleanup_started_phase(plan, generation):
    phase = expected_phase(plan, generation)
    state = unit_snapshot(phase['unit'])
    if state.get('ActiveState') in {'inactive', 'failed'} and int(state.get('MainPID', '0')) == 0:
        return {'already_stopped': True, 'after': state}
    # A newly started unit is stoppable only after the exact staged identity and
    # its current PID/start time have been verified. Never stop by process name.
    verify_staged_runtime(Path(phase['runtime']), plan['runtime_recipe'])
    lease = OwnedUnit.capture(phase, plan['runtime_recipe']['identity'], plan['source_commit'])
    return lease.stop()


def resource_contract(phase, plan, *, cgroup_root=Path('/sys/fs/cgroup')):
    """Read the owned cgroup's effective controls; weight is not a reservation."""
    state = unit_snapshot(phase['unit'])
    group = '/system.slice/' + phase['unit']
    if state.get('ControlGroup') != group:
        raise RuntimeError('owned-resource-cgroup-mismatch')
    directory = cgroup_root / group.lstrip('/')
    weight = (directory / 'cpu.weight').read_text().strip()
    quota = (directory / 'cpu.max').read_text().split()
    if (weight != str(plan['cpu_weight']) or len(quota) != 2 or
            not all(value.isdigit() for value in quota) or int(quota[1]) <= 0 or
            int(quota[0]) * 100 != plan['cpu_quota_percent'] * int(quota[1]) or
            str(state.get('MemoryHigh')) != str(plan['memory_high_bytes']) or
            str(state.get('MemoryMax')) != str(plan['memory_max_bytes']) or
            any(phase.get(name) != plan[name] for name in
                ('cpu_weight', 'cpu_quota_percent', 'memory_high_bytes', 'memory_max_bytes'))):
        raise RuntimeError('effective-resource-contract-mismatch')
    return {'cpu_weight': int(weight), 'cpu_max': ' '.join(quota),
            'memory_high_bytes': int(state['MemoryHigh']), 'memory_max_bytes': int(state['MemoryMax']),
            'interpretation': 'CPUWeight is relative priority; CPUQuota remains a cap. No CPU reservation is claimed.'}


def start_phase(plan, generation, directory):
    # Host admission is checked before any model process is launched.
    first = host_snapshot()
    if HostGuard().evaluate(first) or first['memory_psi']['full']['avg10'] >= GuardPolicy().full_avg10_percent:
        raise RuntimeError('host-pressure-refuses-new-model-phase')
    expected = plan['runtime_recipe']['identity']
    wanted = expected_phase(plan, generation)
    if Path(wanted['phase']).exists() or unit_snapshot(wanted['unit']).get('LoadState') != 'not-found':
        raise RuntimeError('fresh-phase-and-unit-required')
    current = LAB / 'phase-current.json'
    if current.exists():
        prior = json.loads(current.read_text())
        state = unit_snapshot(prior['unit'])
        if int(state.get('MainPID', '0')) or state.get('ActiveState') not in {'inactive', 'failed'}:
            raise RuntimeError('another-lab-phase-is-still-active')
    command = ['python3', str(ROOT / 'tools/wireguard-lab/lab_phase.py'), 'candidate', generation,
               '--source-root', str(ROOT), '--lab-root', str(LAB), '--base-port', '18820',
               '--http3-mode', 'tcp', '--expected-source', plan['source_commit'],
               '--expected-manifest', expected, '--expected-config-sha256', plan['base_configuration']['sha256'],
               '--cancellation-observer', '--cpu-weight', str(plan['cpu_weight'])]
    process, attempt = None, {'started_utc': utc(), 'host_before_start': first, 'passed': False}
    try:
        process = subprocess.Popen(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True)
        stdout, stderr = process.communicate(timeout=45)
        attempt.update(exit_code=process.returncode, stdout_bytes=len(stdout.encode()), stderr_bytes=len(stderr.encode()))
        if process.returncode:
            raise RuntimeError('phase-start-failed')
        phase = json.loads((Path(wanted['phase']) / 'start.json').read_text())
        validate_phase(phase, expected_manifest=expected, expected_source=plan['source_commit'])
        phase['verified_runtime'] = verify_staged_runtime(Path(phase['runtime']), plan['runtime_recipe'])
        phase['effective_resource_contract'] = resource_contract(phase, plan)
        if (phase.get('cancellation_observer_sha256') != plan['harness_sha256']['lab_cancellation_observer.py'] or
                phase.get('exit_recorder_sha256') != plan['harness_sha256']['lab_unit_exit.py']):
            raise RuntimeError('observational-hook-source-mismatch')
        attempt['passed'] = True
        return phase
    except BaseException as error:
        attempt['error_class'] = type(error).__name__
        if process is not None:
            try: stop_child(process)
            except Exception as failure: attempt['starter_cleanup_error_class'] = type(failure).__name__
            try: attempt['owned_unit_cleanup'] = cleanup_started_phase(plan, generation)
            except Exception as failure: attempt['cleanup_error_class'] = type(failure).__name__
        raise
    finally:
        attempt['finished_utc'] = utc()
        save(directory / 'startup.json', attempt)


def stop_child(process):
    if process.poll() is not None:
        return
    # Only this Popen child owns this new process group.
    if os.getpgid(process.pid) != process.pid:
        raise RuntimeError('owned-client-process-group-mismatch')
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def run_traffic(phase, plan, watch, run, script, extra, timeout, *, active_stop=False):
    env = os.environ.copy()
    env.update(PURELINE_ACCEPTANCE_ROOT=str(LAB), PURELINE_ACCEPTANCE_SOURCE=plan['source_commit'],
               PURELINE_RUNTIME_MANIFEST_ID=plan['runtime_recipe']['identity'],
               PURELINE_ACCEPTANCE_PUBLIC_MANIFEST=plan['expectations']['public_path'],
               PURELINE_ACCEPTANCE_PLACEHOLDER_MANIFEST=plan['expectations']['placeholder_path'],
               PURELINE_ACCEPTANCE_FIXTURE_SHA256=plan['fixture_manifest_sha256'],
               PURELINE_ACCEPTANCE_PLACEHOLDER_SHA256=plan['placeholder_manifest_sha256'],
               PURELINE_LAB_CANCELLATION_OBSERVER=str(Path(phase['phase']) / 'diagnostics/cancellation/cancellation-observer.json'))
    env.update(extra)
    log = watch.directory / (run + '.log')
    result = {'run': run, 'started_utc': utc(), 'passed': False}
    process = None
    try:
        with log.open('x') as output:
            process = subprocess.Popen(['/usr/local/bin/node', str(ROOT / 'tools/wireguard-lab' / script)],
                env=env, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            end = time.monotonic() + timeout
            issued = False
            while process.poll() is None:
                watch.check(stopping=issued)
                if time.monotonic() >= end:
                    raise RuntimeError('traffic-supervisor-deadline')
                ready = LAB / 'evidence' / run / 'active-ready.json'
                if active_stop and not issued and ready.exists():
                    state = observer(phase)
                    if state['pool']['metrics']['active'] < 1 or state['pool']['exchanges'] < 1:
                        raise RuntimeError('active-work-not-observed-at-stop')
                    result['active_at_stop'] = state
                    save(ready.parent / 'shutdown-issued.json', {'at': utc(), 'unit': phase['unit'], 'main_pid': watch.lease.pid})
                    result['stop'] = watch.stop_owned()
                    issued = True
                time.sleep(.25 if active_stop else 1)
            result['exit_code'] = process.returncode
            detail = LAB / 'evidence' / run / 'summary.json'
            if not detail.is_file():
                raise RuntimeError('missing-traffic-receipt')
            result['receipt_path'], result['receipt_sha256'] = str(detail), sha(detail)
            result['detail'] = json.loads(detail.read_text())
            result['passed'] = process.returncode == 0 and not watch.failed
    except Exception as error:
        result['error_class'] = type(error).__name__
        result['error_code'] = str(error) if re.fullmatch(r'[a-z0-9-]{1,100}', str(error)) else 'traffic-control-failure'
        if process is not None:
            try:
                stop_child(process)
            except Exception as client_error:
                result['client_cleanup_error_class'] = type(client_error).__name__
        # Failure still leaves a final, reviewable result; only owned lab stops.
        try:
            result['stop_after_failure'] = watch.stop_owned()
        except Exception as stop_error:
            result['stop_error_class'] = type(stop_error).__name__
    result['finished_utc'] = utc()
    return result


def shutdown_proof(phase, watch):
    stop = watch.stop_owned()
    state = observer(phase)
    life = json.loads((Path(phase['phase']) / 'diagnostics/transport-lifecycle.json').read_text())
    unit = stop.get('after') or unit_snapshot(phase['unit'])
    proof = json.loads((Path(phase['phase']) / 'diagnostics/unit-exit.json').read_text())
    if (proof.get('recorder_sha256') != watch.plan['harness_sha256']['lab_unit_exit.py'] or
            proof.get('unit') != phase['unit']):
        raise RuntimeError('unit-exit-recorder-source-or-unit-mismatch')
    return {'observer': state, 'lifecycle': life, 'unit': unit, 'exit_proof': proof,
            'assessment': assess_shutdown(state, life, unit, proof)}


def execute(plan, mode, label, output, *, plan_digest=None, approved_slot=None):
    result = {'schema': 1, 'mode': mode, 'started_utc': utc(), 'plan_sha256': plan_digest,
              'approved_cpu_slot': approved_slot,
              'source_commit': plan['source_commit'], 'runtime_manifest': plan['runtime_recipe']['identity'],
              'passed': False, 'phases': []}
    phases = [(mode, None)] if mode in {'controls', 'ownership', 'shutdown'} else [(str(n), n) for n in plan['counts']] if mode == 'matrix' else [('soak', None)]
    try:
        for suffix, count in phases:
            generation = label + '-' + suffix
            record = {'generation': generation, 'passed': False}
            result['phases'].append(record)
            save(output / 'summary.json', result)
            watch, phase = None, None
            directory = output / generation
            directory.mkdir()
            try:
                verify_plan(plan)
                phase = start_phase(plan, generation, directory)
                record['phase'] = phase
                watch = Watch(phase, plan, directory)
                record['ready'] = await_ready(phase, plan, watch)
                restart_client(generation)
                watch.check()
                if mode in {'controls', 'ownership'}:
                    control_mode = 'lease-race' if mode == 'ownership' else 'cancel'
                    record['cancel'] = run_traffic(phase, plan, watch, generation + '-cancel',
                        'final_cancellation_control.cjs', {'PURELINE_FINAL_CONTROL_RUN': generation + '-cancel',
                            'PURELINE_FINAL_CONTROL_MODE': control_mode}, 120)
                    detail = record['cancel'].get('detail', {})
                    record['cancel_assessment'] = (assess_ownership(detail) if mode == 'ownership' else
                        assess_cancel(detail.get('before', {}), detail.get('after', {}), detail.get('observer', {})))
                    if not record['cancel']['passed'] or not detail.get('passed') or not record['cancel_assessment']['passed']:
                        raise RuntimeError('actual-cancel-ack-or-survivor-gate-failed')
                if mode in {'controls', 'ownership', 'shutdown'}:
                    record['active_stop'] = run_traffic(phase, plan, watch, generation + '-stop',
                        'final_cancellation_control.cjs', {'PURELINE_FINAL_CONTROL_RUN': generation + '-stop',
                            'PURELINE_FINAL_CONTROL_MODE': 'active-stop'}, 90, active_stop=True)
                    if not record['active_stop']['passed'] or not record['active_stop'].get('detail', {}).get('passed'):
                        raise RuntimeError('active-stop-client-gate-failed')
                elif mode == 'matrix':
                    record['traffic'] = run_traffic(phase, plan, watch, generation,
                        'h2_load_acceptance.cjs', {'PURELINE_LOAD_RUN': generation,
                            'PURELINE_LOAD_PHASE': 'final-candidate-full-filter', 'PURELINE_LOAD_COUNTS': str(count),
                            'PURELINE_LOAD_CACHE_FRESH': 'true', 'PURELINE_LOAD_PROXY_PORT': '18820',
                            'PURELINE_LOAD_DEADLINE_MS': '180000'}, 750)
                    record['delivery_assessment'] = assess_matrix(record['traffic'].get('detail', {}), count)
                    if not record['traffic']['passed'] or not record['delivery_assessment']['continuation_safe']:
                        raise RuntimeError('matrix-delivery-gate-failed')
                else:
                    record['traffic'] = run_traffic(phase, plan, watch, generation,
                        'native_stability_soak.cjs', {'PURELINE_SOAK_RUN': generation, 'PURELINE_SOAK_SECONDS': '1800'}, 1900)
                    if not record['traffic']['passed'] or not record['traffic'].get('detail', {}).get('passed'):
                        raise RuntimeError('thirty-minute-traffic-gate-failed')
                record['shutdown'] = shutdown_proof(phase, watch)
                if not record['shutdown']['assessment']['passed']:
                    raise RuntimeError('full-runtime-shutdown-gate-failed')
                record['passed'] = mode != 'matrix' or record['delivery_assessment']['passed']
                record['continuation_safe'] = True
            except Exception as error:
                record['continuation_safe'] = False
                record['error_class'] = type(error).__name__
                record['error_code'] = str(error) if re.fullmatch(r'[a-z0-9-]{1,100}', str(error)) else 'phase-failure'
                if watch is not None:
                    try: record['failure_cleanup'] = watch.stop_owned()
                    except Exception as stop_error: record['cleanup_error_class'] = type(stop_error).__name__
                elif phase is not None:
                    try: record['failure_cleanup'] = cleanup_started_phase(plan, generation)
                    except Exception as stop_error: record['cleanup_error_class'] = type(stop_error).__name__
            finally:
                if watch is not None:
                    try:
                        record['resources'] = watch.finish()
                    except Exception as error:
                        record['resources'] = {'host_guard_failure': 'resource-ledger-finalization-failed',
                                               'error_class': type(error).__name__}
                    if record['resources']['host_guard_failure']:
                        record['passed'] = False
                        record['continuation_safe'] = False
                startup = directory / 'startup.json'
                if startup.exists():
                    record['startup_receipt'] = str(startup)
                    record['startup_sha256'] = sha(startup)
                save(output / 'summary.json', result)
            if not record['passed'] and not record.get('continuation_safe'):
                break  # No automatic retries after safety, transport, resource or shutdown failure.
        result['passed'] = len(result['phases']) == len(phases) and all(p['passed'] for p in result['phases'])
        if mode == 'matrix':
            result['critical_resources'] = assess_matrix_critical_samples(
                [row.get('delivery_assessment', {}) for row in result['phases']])
            result['passed'] = result['passed'] and result['critical_resources']['passed']
    finally:
        result['finished_utc'] = utc()
        save(output / 'summary.json', result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare-plan', type=Path)
    parser.add_argument('--expectations', type=Path)
    parser.add_argument('--cpu-weight', type=int, choices=[1000])
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--mode', choices=['controls', 'ownership', 'shutdown', 'matrix', 'soak'])
    parser.add_argument('--label')
    parser.add_argument('--approved-cpu-slot')
    args = parser.parse_args()
    if args.prepare_plan:
        if not args.expectations or args.cpu_weight is None:
            raise SystemExit('explicit-versioned-expectations-and-cpu-weight-required')
        prepare_plan(args.prepare_plan, args.expectations, cpu_weight=args.cpu_weight)
        return 0
    if (not args.plan or not args.mode or not args.approved_cpu_slot or os.getuid() != 0 or
            not re.fullmatch(r'[a-z0-9-]{1,45}', args.label or '')):
        raise SystemExit('explicit-approved-isolated-run-required')
    plan = json.loads(args.plan.read_text())
    verify_plan(plan)
    def interrupted(signum, frame):
        raise RuntimeError('supervisor-signal')
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    output = LAB / ('final-' + args.label + '-' + args.mode)
    output.mkdir(exist_ok=False)
    save(output / 'approved-plan.json', plan)
    result = execute(plan, args.mode, args.label, output,
                     plan_digest=sha(args.plan), approved_slot=args.approved_cpu_slot)
    result['plan_sha256'] = sha(args.plan)
    result['approved_cpu_slot'] = args.approved_cpu_slot
    save(output / 'summary.json', result)
    print(json.dumps({'passed': result['passed'], 'mode': args.mode, 'summary': str(output / 'summary.json')}))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
