#!/usr/bin/env python3
"""Fixed public WebKit transport comparison on the isolated WireGuard peer.

Run as Oracle root. The no-inference endpoint and listener are lab-only. This
does not alter production, user profiles, system trust, routes or browser data.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

SOURCE = Path('/mnt/development/projects/pureline-integration-20261128')
TOOLS = SOURCE / 'tools/wireguard-lab'
LAB = Path('/mnt/development/projects/pureline-acceptance-lab-20261128')
MAC = '/Users/m1/builds/pureline-acceptance-20261128'
TESTS = ['example', 'neverssl', 'google_search', 'google_images',
         'google_images_query', 'wikipedia', 'commons', 'nature']
sys.path.insert(0, str(TOOLS))
from lab_host_guard import HostGuard, OwnedUnit, host_snapshot, unit_snapshot, process_start_ticks


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')
    path.chmod(0o600)


def user_command(arguments, **kwargs):
    return subprocess.run(['runuser', '-u', 'ubuntu', '--', *arguments], **kwargs)


def reap(process):
    if process is None or process.poll() is not None:
        return
    if os.getpgid(process.pid) != process.pid:
        raise RuntimeError('owned child group changed')
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def run(output, expected_source, tag):
    if os.geteuid() != 0 or not re.fullmatch(r'[a-f0-9]{40}', expected_source) or not re.fullmatch(r'[a-z0-9]{1,16}', tag):
        raise RuntimeError('explicit root source/tag required')
    if output.parent != Path('/mnt/development/projects') or not output.name.startswith('pureline-webkit-noinfer-'):
        raise RuntimeError('isolated output path required')
    head = user_command(['git', '-C', str(SOURCE), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
    if head != expected_source:
        raise RuntimeError('source head changed')
    output.mkdir(mode=0o700)
    os.chown(output, 1001, 1001)
    runner = TOOLS / 'webkit-lab/run_webkit_lab.py'
    runner_sha = hashlib.sha256(runner.read_bytes()).hexdigest()
    phase, lease, child = None, None, None
    guard = HostGuard()
    receipt = {'schema': 1, 'source_commit': expected_source, 'runner_sha256': runner_sha,
        'comparison': 'wireguard_no_inference', 'started_utc': utc(), 'tests': [], 'complete': False,
        'scope': 'Native Mac WKWebView with scoped normal SecTrust; real encrypted WireGuard over pinned SSH/TCP carrier, not iPad NE or native WAN UDP.'}
    ledger = (output / 'resources.jsonl').open('x')
    def sample():
        host = host_snapshot()
        row = {'utc': utc(), 'host': host, 'unit': unit_snapshot(lease.name) if lease else None}
        ledger.write(json.dumps(row) + '\n');ledger.flush()
        reason = guard.evaluate(host)
        if reason:
            raise RuntimeError(reason)
        if lease and (row['unit'].get('MainPID') != str(lease.pid) or row['unit'].get('ActiveState') != 'active'):
            raise RuntimeError('owned no-inference service changed')
    try:
        sample()
        prior_path = LAB / 'phase-current.json'
        if prior_path.exists():
            previous = unit_snapshot(json.loads(prior_path.read_text())['unit'])
            if previous.get('ActiveState') not in ['inactive', 'failed'] or int(previous.get('MainPID', '0')):
                raise RuntimeError('previous public lab phase still active')
        generation = 'public-none-' + tag
        started = subprocess.run(['/usr/bin/python3', str(TOOLS / 'lab_phase.py'), 'none', generation,
            '--source-root', str(SOURCE), '--expected-source', expected_source,
            '--lab-root', str(LAB), '--base-port', '18720', '--cpu-weight', '1000'], capture_output=True, text=True, timeout=40)
        save(output / 'startup-command.json', {'exit': started.returncode, 'stdout': started.stdout, 'stderr': started.stderr})
        if started.returncode:
            raise RuntimeError('no-inference phase start failed')
        phase = json.loads((LAB / 'phases' / generation / 'start.json').read_text())
        if not (phase['kind'] == 'none' and phase['runtime'] is None and phase['generation'] == generation
                and phase['source'] == expected_source and phase['base_port'] == 18720
                and phase['phase'] == str(LAB / 'phases' / generation)
                and phase['unit'] == 'pureline-acceptance-' + generation + '.service'):
            raise RuntimeError('no-inference phase identity mismatch')
        state = unit_snapshot(phase['unit'])
        pid = int(state.get('MainPID', '0'))
        if state.get('ActiveState') != 'active' or pid <= 0 or state.get('FragmentPath') != '/run/systemd/transient/' + phase['unit']:
            raise RuntimeError('owned active transient unit required')
        lease = OwnedUnit(phase['unit'], pid, process_start_ticks(pid))
        receipt['phase'] = phase
        ca = output / 'lab-public-ca.pem'
        ca.write_bytes((LAB / 'ca/mitmproxy-ca-cert.pem').read_bytes())
        os.chown(ca, 1001, 1001);ca.chmod(0o600)
        if b'PRIVATE KEY' in ca.read_bytes():
            raise RuntimeError('public CA only')
        user_command(['scp', '-q', str(TOOLS / 'restart_mac_transport.py'), 'scaleway-mac:' + MAC + '/restart_mac_transport.py'], capture_output=True, check=True, timeout=20)
        restart = user_command(['ssh', '-o', 'BatchMode=yes', 'scaleway-mac', 'python3', MAC + '/restart_mac_transport.py', '--root', MAC, '--phase', generation], capture_output=True, text=True, timeout=25)
        save(output / 'mac-transport-restart.json', {'exit': restart.returncode, 'stdout': restart.stdout, 'stderr': restart.stderr})
        if restart.returncode:
            raise RuntimeError('owned Mac transport restart failed')
        # Reset after bounded setup; record it separately from the 1 Hz traffic ledger.
        guard = HostGuard()
        for label in TESTS:
            if hashlib.sha256(runner.read_bytes()).hexdigest() != runner_sha:
                raise RuntimeError('frozen WebKit runner changed')
            sample()
            row = {'label': label, 'started_utc': utc()}
            command = ['runuser', '-u', 'ubuntu', '--', '/usr/bin/python3', str(runner), '--action', 'browse',
                '--comparison', 'wireguard_no_inference', '--ca', str(ca), '--manifest', phase['runtime_manifest'],
                '--proxy-port', '18720', '--tests', label, '--repeats', '1', '--timeout', '50',
                '--gallery-timeout', '120', '--tag', tag + label.replace('_', ''), '--output', str(output / (label + '.json'))]
            started_at = time.monotonic()
            with (output / (label + '.log')).open('x') as log:
                child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                while child.poll() is None:
                    sample()
                    if time.monotonic() - started_at > 270:
                        raise RuntimeError('bounded public target deadline')
                    time.sleep(1)
                row.update(exit_code=child.returncode, elapsed_seconds=time.monotonic() - started_at, finished_utc=utc())
            receipt['tests'].append(row)
            save(output / 'runner-receipt.json', receipt)
        receipt['complete'] = True
        receipt['passed'] = all(row['exit_code'] == 0 for row in receipt['tests'])
    except BaseException as error:
        receipt.update(passed=False, error_class=type(error).__name__, error=str(error)[:200])
        raise
    finally:
        try:
            reap(child)
            if lease:
                receipt['owned_unit_stop'] = lease.stop()
                lifecycle = Path(phase['phase']) / 'diagnostics/transport-lifecycle.json'
                receipt['transport_shutdown'] = json.loads(lifecycle.read_text())
                if receipt['transport_shutdown'].get('success') is not True:
                    receipt['passed'] = False
        finally:
            ledger.close()
            receipt['finished_utc'] = utc()
            receipt['host_guard_failure'] = guard.reason
            receipt['resource_sha256'] = hashlib.sha256((output / 'resources.jsonl').read_bytes()).hexdigest()
            save(output / 'runner-receipt.json', receipt)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source', required=True)
    parser.add_argument('--tag', required=True)
    args = parser.parse_args()
    run(args.output, args.source, args.tag)
