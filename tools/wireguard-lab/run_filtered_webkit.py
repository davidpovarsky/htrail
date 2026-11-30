#!/usr/bin/env python3
"""Bounded candidate WebKit collection, fresh worker/cache scope per public target.

Two navigations share one nonpersistent WebKit store. The second is explicitly a
combined browser/server-cache observation. This is not a physical iPad result.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
TOOLS = ROOT / 'tools/wireguard-lab'
LAB = Path('/mnt/development/projects/pureline-acceptance-lab-20261128')
MAC = '/Users/m1/builds/pureline-acceptance-20261128'
WK = '/Users/m1/builds/pureline-network-protocols-20261128/webkit-lab'
TARGETS = {'inline_blocked', 'misdeclared_blocked', 'example', 'neverssl', 'google_search', 'google_images',
           'google_images_query', 'wikipedia', 'commons', 'nature'}
sys.path.insert(0, str(TOOLS))
from lab_host_guard import OwnedUnit, unit_snapshot, expected_group, process_start_ticks
from lab_phase import stage_candidate
from probe_embedded_routing import cache_rows, mac_source
from validation_admission import (AdmissionGuard, Lease, read_plan, observation, phase_start_arguments,
                                  CGROUP_ROOT, digest)


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')


def cleanup_layers(steps):
    results, failures = {}, {}
    for name, action in steps:
        try: results[name] = action()
        except Exception: failures[name] = 'owned-cleanup-unproved'
    return results, failures


def execute(source, output, targets, purpose, *, admission_plan=None, admission_sha256=None):
    if os.geteuid() != 0 or not re.fullmatch('[a-f0-9]{40}', source):
        raise RuntimeError('root and exact source required')
    if output.parent != Path('/mnt/development/projects') or not re.fullmatch('pureline-webkit-filtered-20261129-[0-9]{2}', output.name):
        raise RuntimeError('fixed fresh output directory required')
    if not targets or len(set(targets)) != len(targets) or not set(targets) <= TARGETS:
        raise RuntimeError('only distinct fixed target labels are accepted')
    if admission_plan is None or admission_sha256 is None:
        raise RuntimeError('reviewed validation admission plan required before startup')
    plan = read_plan(admission_plan, admission_sha256)
    if plan['source'] != source or plan['output'] != str(output) or plan['targets'] != targets:
        raise RuntimeError('reviewed admission plan differs from requested collection')
    git = ['runuser', '-u', 'ubuntu', '--', 'git', '-C', str(ROOT)]
    if subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip() != source or subprocess.check_output(git + ['status', '--porcelain'], text=True).strip():
        raise RuntimeError('source mismatch or dirty integration checkout')
    previous = LAB / 'phase-current.json'
    if previous.exists() and unit_snapshot(json.loads(previous.read_text())['unit']).get('ActiveState') == 'active':
        raise RuntimeError('another owned public phase is active')
    budget = plan['disk_budget']
    if (shutil.disk_usage(output.parent).free < budget['floor_bytes'] + budget['stage_bytes'] + budget['retained_bytes']
            or shutil.disk_usage('/').free < budget['floor_bytes'] + budget['root_write_bytes']):
        raise RuntimeError('declared disk budget unavailable before output creation')
    output.mkdir(mode=0o700)
    manifest = plan['runtime_manifest']
    guard, admission, owned_unit, phase, child, tag = AdmissionGuard(plan), None, None, None, None, None
    owned_paths, phase_pids = [output], set()
    local_children = []
    owned_stopped = shutdown_attempted = False
    transport_attempted = False
    transport_token = None
    browser_attempted = False
    ledger = (output / 'resources.jsonl').open('x')
    result = {'schema': 1, 'source': source, 'runtime_manifest': manifest,
              'purpose': purpose, 'started_utc': utc(), 'finished_utc': None,
              'passed': False, 'collection_complete': False, 'targets': targets,
              'physical_ipad': False, 'carrier': 'isolated real WireGuard over pinned SSH/TCP',
              'browser': 'native macOS WKWebView with normal scoped CA validation',
              'rows': [], 'failure': None, 'admission_plan_file_sha256': admission_sha256,
              'admission_plan_sha256': digest(plan), 'lease_released': False}

    def validation_unit(name):
        return unit_snapshot(name, topology='validation-v1')

    def sample(*, cleanup=False):
        try:
            intent = admission.record['intent'] if admission is not None else None
            current = observation(owned_paths, current_unit=intent['unit'] if intent else None)
            state = validation_unit(owned_unit.name) if owned_unit else None
            if owned_unit:
                if not owned_stopped:
                    owned_unit.verify_running(state)
                else:
                    owned_unit.verify_after_stop(state)
                group = CGROUP_ROOT / expected_group(owned_unit.name, 'validation-v1').lstrip('/')
                if (group / 'cgroup.procs').exists():
                    phase_pids.update(int(v) for v in (group / 'cgroup.procs').read_text().split())
            reason = guard.evaluate(current)
            admission.check()
            admission.note_guard(reason)
            ledger.write(json.dumps({'utc': utc(), 'admission': current, 'unit': state, 'guard_failure': reason}) + '\n')
        except Exception:
            guard.reason = guard.reason or 'admission-observation-invalid'
            ledger.write(json.dumps({'utc': utc(), 'guard_failure': guard.reason, 'observation_valid': False}) + '\n')
            if admission is not None:
                try: admission.note_guard(guard.reason)
                except Exception:
                    ledger.write(json.dumps({'utc': utc(), 'lease_journal_consistent': False}) + '\n')
        ledger.flush()
        if guard.reason and not cleanup:
            raise RuntimeError(guard.reason)

    def command(args, log, *, stdin=None, limit=40, allow_failure=False, cleanup=False, pass_fds=()):
        nonlocal child
        with log.open('x') as handle:
            child = subprocess.Popen(args, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                                     stdout=handle, stderr=subprocess.STDOUT, text=True, start_new_session=True,
                                     close_fds=True, pass_fds=pass_fds)
            local_children.append((child, process_start_ticks(child.pid)))
            if stdin is not None:
                child.stdin.write(stdin); child.stdin.close(); child.stdin = None
            started = time.monotonic()
            while child.poll() is None:
                sample(cleanup=cleanup)
                if time.monotonic() - started > limit:
                    raise RuntimeError('owned-command-deadline')
                time.sleep(.5)
            code = child.wait()
            sample(cleanup=cleanup)
        if code and not allow_failure:
            raise RuntimeError('owned-command-failed')
        return code

    def ssh_python(code, log, *, limit=40, cleanup=False):
        command(['runuser', '-u', 'ubuntu', '--', 'ssh', '-o', 'BatchMode=yes', 'scaleway-mac', 'python3', '-'],
                log, stdin=code, limit=limit, cleanup=cleanup)
        return json.loads(log.read_text())

    def reap_local():
        rows = []
        for process, ticks in local_children:
            row = {'pid': process.pid, 'start_ticks': ticks, 'owned_pid_absent': False}
            try:
                for sig, timeout in ((signal.SIGTERM, 5), (signal.SIGKILL, 3)):
                    if process.poll() is not None: break
                    if process_start_ticks(process.pid) != ticks or os.getpgid(process.pid) != process.pid:
                        raise ValueError('local-owned-process-identity-changed')
                    try: os.killpg(process.pid, sig)
                    except ProcessLookupError:
                        if process.poll() is None: raise
                    try: process.wait(timeout=timeout)
                    except subprocess.TimeoutExpired: continue
                    break
                process.wait(timeout=.1)
                row['owned_pid_absent'] = not (Path('/proc') / str(process.pid)).exists()
            except Exception: row['failure'] = 'local-owned-process-reap-unproved'
            rows.append(row)
        return {'rows': rows, 'all_owned_absent': all(row['owned_pid_absent'] for row in rows)}

    def mac_transport(action, generation, target_dir, *, cleanup=False):
        code = (TOOLS / 'mac_transport_control.py').read_text()
        code += '\nmain(' + repr(action) + ',' + repr(generation) + ',' + repr(transport_token) + ')\n'
        return ssh_python(code, target_dir / ('transport-' + action + '.json'), limit=40, cleanup=cleanup)

    try:
        admission = Lease(plan, show=validation_unit)
        # No staging, service or native helper before the full stable window.
        while not guard.ready():
            sample()
            if not guard.ready(): time.sleep(.5)
        admission.admit(guard)
        if stage_candidate(output / 'source-runtime') != manifest:
            raise RuntimeError('runtime changed from reviewed admission plan')
        ca = (LAB / 'ca/mitmproxy-ca-cert.pem').read_bytes()
        if b'PRIVATE KEY' in ca or len(ca) > 16384:
            raise RuntimeError('bounded public CA required')
        (output / 'lab-public-ca.pem').write_bytes(ca)
        for index, target in enumerate(targets):
            target_dir = output / target; target_dir.mkdir()
            suffix = output.name.rsplit('-', 1)[1]
            generation = f'wkfull29-{suffix}-{target.replace("_", "-")}'
            tag = 'wkfull29' + suffix + str(index)
            browser_attempted = False
            transport_attempted = False
            phase_pids = set()
            owned_stopped = shutdown_attempted = False
            phase_path = LAB / 'phases' / generation
            expected_unit = 'pureline-acceptance-' + generation + '.service'
            if phase_path.exists() or validation_unit(expected_unit).get('LoadState') != 'not-found':
                raise RuntimeError('phase-identity-already-exists')
            row = {'label': target, 'started_utc': utc(), 'phase': None, 'browser': None}
            result['rows'].append(row); save(output / 'receipt.json', result)
            try:
                sample()
                admission.begin(generation, show=validation_unit)
                owned_paths.append(phase_path)
                command(phase_start_arguments(plan, generation, admission.fd),
                        target_dir / 'startup.log', pass_fds=(admission.fd,))
                phase = json.loads((LAB / 'phases' / generation / 'start.json').read_text())
                owned_unit = OwnedUnit.capture(phase, manifest, source, topology='validation-v1')
                pid = owned_unit.pid; phase_pids.add(pid)
                admission.acknowledge_start(owned_unit)
                row['phase'] = phase
                transport_token = digest({'plan': digest(plan), 'phase': generation, 'owner': admission.record['owner']})
                transport_attempted = True
                row['transport_prepare'] = mac_transport('prepare', generation, target_dir)
                row['transport_start'] = mac_transport('start', generation, target_dir)
                ssh_python('import pathlib,base64,json\np=pathlib.Path(' + repr(MAC + '/' + generation) + ');p.mkdir()\n(p/"public-ca.pem").write_bytes(base64.b64decode(' + repr(base64.b64encode(ca).decode()) + '))\nprint(json.dumps({"public_ca_written":True}))\n', target_dir / 'public-ca-transfer.json')
                for attempt in range(12):
                    health = ssh_python(mac_source('health', generation, manifest, '', ''), target_dir / f'health-{attempt:02}.json')
                    if health.get('verified'):
                        break
                else:
                    raise RuntimeError('full-filter-readiness-unproved')
                row['health'] = health
                proof = {'schema': 1, 'kind': 'empty-filter-cache', 'runtime_manifest': manifest,
                         'target': target, 'sqlite_rows': cache_rows(phase), 'workers_started_fresh': True,
                         'phase': generation, 'unit_main_pid': pid, 'verified_utc': utc()}
                if proof['sqlite_rows'] != 0:
                    raise RuntimeError('fresh-cache-not-empty')
                save(target_dir / 'cache-before.json', proof)
                expected_sources = {name: hashlib.sha256((TOOLS / 'webkit-lab' / name).read_bytes()).hexdigest()
                                    for name in ['WebKitLab.swift', 'Info.plist', 'WebAudit.js', 'OfflineControls.js']}
                row['browser_preflight'] = ssh_python(f'''import pathlib,json,hashlib,subprocess,shutil
r=pathlib.Path({WK!r});expected={expected_sources!r}
for name,digest in expected.items():assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest
for name in ['WebAudit.js','OfflineControls.js']:assert hashlib.sha256((r/'PurelineWebKitLab.app/Contents/Resources'/name).read_bytes()).hexdigest()==expected[name]
receipt='browse-'+{tag!r}+'.json'
assert not (r/receipt).exists() and not (r/('process-start-'+receipt)).exists()
verified=subprocess.run(['codesign','--verify','--deep','--strict',str(r/'PurelineWebKitLab.app')],capture_output=True).returncode
assert verified==0
binary=r/'PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab'
print(json.dumps({{'source_sha256':expected,'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'signature_verified':True,'disk_free_bytes':shutil.disk_usage(r).free}}))
''', target_dir / 'browser-preflight.json')
                args = ['/usr/bin/python3', str(TOOLS / 'webkit-lab/run_webkit_lab.py'), '--action', 'browse',
                        '--comparison', 'wireguard_full_cold', '--tests', target, '--repeats', '2', '--tag', tag,
                        '--ca', str(output / 'lab-public-ca.pem'), '--manifest', manifest,
                        '--cache-receipt', str(target_dir / 'cache-before.json'), '--timeout', '50',
                        '--gallery-timeout', '120', '--output', str(target_dir / 'browser.json'),
                        '--admission-phase', generation, '--admission-token', transport_token]
                row['browser_prepare'] = mac_transport('prepare-browser', generation, target_dir)
                browser_attempted = True
                row['browser_exit'] = command(args, target_dir / 'browser.log', limit=470, allow_failure=True)
                if not (target_dir / 'browser.json').exists():
                    raise RuntimeError('browser-receipt-unavailable')
                row['browser'] = json.loads((target_dir / 'browser.json').read_text())
                row['cache_rows_after'] = cache_rows(phase)
            finally:
                def stop_oracle():
                    nonlocal owned_stopped, shutdown_attempted
                    shutdown_attempted = True
                    if owned_unit is None:
                        return {'start_acknowledged': False}
                    result = owned_unit.stop()
                    owned_stopped = True
                    return result

                def diagnostics():
                    if owned_unit is None or phase is None: return {}
                    diagnostic = Path(phase['phase']) / 'diagnostics'
                    shutil.copytree(diagnostic, target_dir / 'diagnostics')
                    return json.loads((diagnostic / 'transport-lifecycle.json').read_text())

                # Every layer is attempted even if an earlier reap/observation
                # fails. Native stop first quiesces launchers, then all children.
                cleanup, failures = cleanup_layers([
                    ('local', reap_local),
                    ('native', lambda: mac_transport('stop', generation, target_dir, cleanup=True)
                        if transport_attempted else {'all_owned_absent': True, 'browser_absent': not browser_attempted, 'not_started': True}),
                    ('oracle', stop_oracle),
                    ('diagnostics', diagnostics),
                    ('observation', lambda: sample(cleanup=True)),
                ])
                row['local_cleanup'] = cleanup.get('local', {})
                row['transport_cleanup'] = cleanup.get('native', {})
                row['browser_cleanup'] = {'owned_process_reaped': row['transport_cleanup'].get('browser_absent') is True}
                row['shutdown'] = cleanup.get('oracle', {})
                native = row['native_shutdown'] = cleanup.get('diagnostics', {})
                row['cleanup_failures'] = failures
                row['cleanup_passed'] = bool(not failures and owned_stopped and
                    row['local_cleanup'].get('all_owned_absent') is True and
                    row['transport_cleanup'].get('all_owned_absent') is True and
                    row['browser_cleanup']['owned_process_reaped'] is True and
                    native.get('success') is True and native.get('native_server_joins_completed', 0) >= 1 and
                    native.get('native_server_joins_completed') == native.get('native_server_joins_requested') and
                    native.get('close_errors') == 0 and native.get('pending_tasks') == 0 and native.get('connections_end') == 0)
                try:
                    if row['cleanup_passed']:
                        admission.finish_phase(sorted(phase_pids), show=validation_unit, mac_absent=True)
                        owned_unit = None
                finally:
                    row['finished_utc'] = utc(); save(output / 'receipt.json', result)
            if not row.get('cleanup_passed'):
                raise RuntimeError('owned-cleanup-gate-failed')
        result['collection_complete'] = True
        result['passed'] = all(row['browser_exit'] == 0 and row['browser'].get('receipt', {}).get('passed') is True for row in result['rows'])
    except Exception as exc:
        # Enum/class-only diagnostic; no raw paths, URLs or stderr in this field.
        result['failure'] = type(exc).__name__
        raise
    finally:
        cleanup, failures = cleanup_layers([
            ('local', reap_local),
            ('oracle', lambda: owned_unit.stop() if owned_unit is not None and not shutdown_attempted else {'already_attempted': True}),
            ('observation', lambda: sample(cleanup=True) if admission is not None else None),
        ])
        result['terminal_cleanup'] = cleanup
        result['terminal_cleanup_failures'] = failures
        try:
            if failures or cleanup.get('local', {}).get('all_owned_absent') is not True:
                raise RuntimeError('terminal-owned-cleanup-unproved')
            if admission is not None:
                admission.note_guard(guard.reason)
                result['lease_final_record'] = admission.record
                admission.release()
                result['lease_released'] = True
        except Exception as exc:
            result['cleanup_failure'] = type(exc).__name__
            result['passed'] = False
        finally:
            if admission is not None: admission.close()
            result['host_guard_failure'] = guard.reason
            result['finished_utc'] = utc()
            if guard.reason: result['passed'] = False
            save(output / 'receipt.json', result); ledger.close()
    return result['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tests', required=True)
    parser.add_argument('--purpose', choices=['correctness-diagnostic', 'candidate-acceptance'], required=True)
    parser.add_argument('--admission-plan', type=Path, required=True)
    parser.add_argument('--admission-sha256', required=True)
    options = parser.parse_args()
    raise SystemExit(0 if execute(options.source, options.output, options.tests.split(','), options.purpose,
                                  admission_plan=options.admission_plan,
                                  admission_sha256=options.admission_sha256) else 1)

