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
from lab_host_guard import HostGuard, OwnedUnit, host_snapshot, unit_snapshot, process_start_ticks
from lab_phase import stage_candidate
from probe_embedded_routing import cache_rows, mac_source


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')


def execute(source, output, targets, purpose):
    if os.geteuid() != 0 or not re.fullmatch('[a-f0-9]{40}', source):
        raise RuntimeError('root and exact source required')
    if output.parent != Path('/mnt/development/projects') or not re.fullmatch('pureline-webkit-filtered-20261129-[0-9]{2}', output.name):
        raise RuntimeError('fixed fresh output directory required')
    if not targets or len(set(targets)) != len(targets) or not set(targets) <= TARGETS:
        raise RuntimeError('only distinct fixed target labels are accepted')
    git = ['runuser', '-u', 'ubuntu', '--', 'git', '-C', str(ROOT)]
    if subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip() != source or subprocess.check_output(git + ['status', '--porcelain'], text=True).strip():
        raise RuntimeError('source mismatch or dirty integration checkout')
    previous = LAB / 'phase-current.json'
    if previous.exists() and unit_snapshot(json.loads(previous.read_text())['unit']).get('ActiveState') == 'active':
        raise RuntimeError('another owned public phase is active')
    output.mkdir(mode=0o700)
    manifest = stage_candidate(output / 'source-runtime')
    ca = (LAB / 'ca/mitmproxy-ca-cert.pem').read_bytes()
    if b'PRIVATE KEY' in ca or len(ca) > 16384:
        raise RuntimeError('bounded public CA required')
    (output / 'lab-public-ca.pem').write_bytes(ca)
    guard, lease, phase, child, tag = HostGuard(), None, None, None, None
    browser_attempted = False
    ledger = (output / 'resources.jsonl').open('x')
    result = {'schema': 1, 'source': source, 'runtime_manifest': manifest,
              'purpose': purpose, 'started_utc': utc(), 'finished_utc': None,
              'passed': False, 'collection_complete': False, 'targets': targets,
              'physical_ipad': False, 'carrier': 'isolated real WireGuard over pinned SSH/TCP',
              'browser': 'native macOS WKWebView with normal scoped CA validation',
              'rows': [], 'failure': None}

    def command(args, log, *, stdin=None, limit=40, allow_failure=False, cleanup=False):
        nonlocal child
        with log.open('x') as handle:
            child = subprocess.Popen(args, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                                     stdout=handle, stderr=subprocess.STDOUT, text=True, start_new_session=True)
            if stdin is not None:
                child.stdin.write(stdin); child.stdin.close(); child.stdin = None
            started = time.monotonic()
            while child.poll() is None:
                host = host_snapshot()
                ledger.write(json.dumps({'utc': utc(), 'host': host, 'unit': unit_snapshot(lease.name) if lease else None}) + '\n')
                ledger.flush()
                failure = None if cleanup else guard.evaluate(host)
                if failure or time.monotonic() - started > limit:
                    raise RuntimeError(failure or 'owned-command-deadline')
                time.sleep(.5)
            code = child.wait()
        if code and not allow_failure:
            raise RuntimeError('owned-command-failed')
        return code

    def ssh_python(code, log, *, limit=40, cleanup=False):
        command(['runuser', '-u', 'ubuntu', '--', 'ssh', '-o', 'BatchMode=yes', 'scaleway-mac', 'python3', '-'],
                log, stdin=code, limit=limit, cleanup=cleanup)
        return json.loads(log.read_text())

    def reap_local():
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try: child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL); child.wait(timeout=5)

    def cleanup_browser(target_dir):
        # A terminated SSH caller is not proof that its remote WK child exited.
        # Match the fixed executable, unique receipt and recorded process group.
        if tag is None or not browser_attempted:
            return {'not_started': True, 'owned_process_reaped': True}
        code = f'''import pathlib,json,subprocess,os,signal,time
r=pathlib.Path({WK!r});receipt=r/('browse-'+{tag!r}+'.json');start=r/('process-start-'+receipt.name)
result={{'record_present':start.exists(),'owned_process_reaped':True,'signal_sent':False}}
if start.exists():
 s=json.loads(start.read_text());pid=s['pid'];expected=s['command']
 assert expected[0]==str(r/'PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab')
 assert expected[expected.index('--receipt')+1]==str(receipt)
 p=subprocess.run(['/bin/ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
 if p.returncode==0 and p.stdout.strip():
  assert expected[0] in p.stdout and str(receipt) in p.stdout and os.getpgid(pid)==pid
  os.killpg(pid,signal.SIGTERM);result['signal_sent']=True
  until=time.monotonic()+5
  while time.monotonic()<until:
   try:os.kill(pid,0)
   except ProcessLookupError:break
   time.sleep(.1)
  else:
   os.killpg(pid,signal.SIGKILL)
  try:os.kill(pid,0);result['owned_process_reaped']=False
  except ProcessLookupError:pass
print(json.dumps(result))
'''
        return ssh_python(code, target_dir / 'browser-cleanup.json', limit=15, cleanup=True)

    try:
        for index, target in enumerate(targets):
            target_dir = output / target; target_dir.mkdir()
            suffix = output.name.rsplit('-', 1)[1]
            generation = f'wkfull29-{suffix}-{target.replace("_", "-")}'
            tag = 'wkfull29' + suffix + str(index)
            browser_attempted = False
            phase_path = LAB / 'phases' / generation
            expected_unit = 'pureline-acceptance-' + generation + '.service'
            if phase_path.exists() or unit_snapshot(expected_unit).get('LoadState') not in {'not-found', None}:
                raise RuntimeError('phase-identity-already-exists')
            row = {'label': target, 'started_utc': utc(), 'phase': None, 'browser': None}
            result['rows'].append(row); save(output / 'receipt.json', result)
            try:
                command(['/usr/bin/python3', str(TOOLS / 'lab_phase.py'), 'candidate', generation,
                         '--expected-source', source, '--expected-manifest', manifest, '--cpu-weight', '1000'],
                        target_dir / 'startup.log')
                phase = json.loads((LAB / 'phases' / generation / 'start.json').read_text())
                state = unit_snapshot(phase['unit']); pid = int(state['MainPID'])
                if state['ActiveState'] != 'active' or pid <= 0:
                    raise RuntimeError('candidate-phase-inactive')
                lease = OwnedUnit(phase['unit'], pid, process_start_ticks(pid)); row['phase'] = phase
                command(['runuser', '-u', 'ubuntu', '--', 'ssh', '-o', 'BatchMode=yes', 'scaleway-mac',
                         'python3', MAC + '/restart_mac_transport.py', '--root', MAC, '--phase', generation],
                        target_dir / 'transport-restart.json')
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
                        '--gallery-timeout', '120', '--output', str(target_dir / 'browser.json')]
                browser_attempted = True
                row['browser_exit'] = command(args, target_dir / 'browser.log', limit=470, allow_failure=True)
                if not (target_dir / 'browser.json').exists():
                    raise RuntimeError('browser-receipt-unavailable')
                row['browser'] = json.loads((target_dir / 'browser.json').read_text())
                row['cache_rows_after'] = cache_rows(phase)
            finally:
                reap_local()
                if lease is None:
                    # Reconcile a start command interrupted after its own unit
                    # was created but before its startup receipt was returned.
                    state = unit_snapshot(expected_unit)
                    pid = int(state.get('MainPID', '0'))
                    if pid > 0 and state.get('ActiveState') == 'active':
                        command_line = (Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0')
                        if str(phase_path / 'runtime/downstream/pureline_addon_candidate.py').encode() not in command_line:
                            raise RuntimeError('startup-unit-ownership-mismatch')
                        lease = OwnedUnit(expected_unit, pid, process_start_ticks(pid))
                        phase = {'phase': str(phase_path), 'unit': expected_unit}
                try:
                    row['browser_cleanup'] = cleanup_browser(target_dir)
                finally:
                    if lease is not None:
                        row['shutdown'] = lease.stop()
                        diagnostic = Path(phase['phase']) / 'diagnostics'
                        shutil.copytree(diagnostic, target_dir / 'diagnostics')
                        native = json.loads((diagnostic / 'transport-lifecycle.json').read_text())
                        row['native_shutdown'] = native
                        row['cleanup_passed'] = bool(native.get('success') is True and native.get('native_server_joins_completed', 0) >= 1
                            and native.get('native_server_joins_completed') == native.get('native_server_joins_requested')
                            and native.get('close_errors') == 0 and native.get('pending_tasks') == 0 and native.get('connections_end') == 0
                            and row.get('browser_cleanup', {}).get('owned_process_reaped'))
                        lease = None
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
        reap_local()
        if lease is not None:
            result['emergency_shutdown'] = lease.stop()
        result['host_guard_failure'] = guard.reason
        result['finished_utc'] = utc()
        if guard.reason:
            result['passed'] = False
        save(output / 'receipt.json', result); ledger.close()
    return result['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tests', required=True)
    parser.add_argument('--purpose', choices=['correctness-diagnostic', 'candidate-acceptance'], required=True)
    options = parser.parse_args()
    raise SystemExit(0 if execute(options.source, options.output, options.tests.split(','), options.purpose) else 1)
