"""Run the owned 30-minute WireGuard soak with cgroup and OOM evidence.

This starts no server and changes no production service. Invoke only after the
parent coordinator has granted the Oracle inference lane to this exact phase.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
LAB = Path('/mnt/development/projects/pureline-throughput-lab-20261128')


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def resource_snapshot(unit):
    fields = 'MainPID,ActiveState,MemoryCurrent,MemoryPeak,MemoryHigh,MemoryMax,OOMPolicy,OOMScoreAdjust,CPUUsageNSec,TasksCurrent,NRestarts,ControlGroup,Result'
    p = subprocess.run(['systemctl', 'show', unit, '--property=' + fields],
                       capture_output=True, text=True, timeout=5, check=True)
    values = dict(line.split('=', 1) for line in p.stdout.splitlines() if '=' in line)
    cgroup_name = values.pop('ControlGroup', '')
    if not cgroup_name.startswith('/system.slice/pureline-acceptance-'):
        raise RuntimeError('Refusing a non-lab cgroup')
    cgroup = Path('/sys/fs/cgroup') / cgroup_name.lstrip('/')
    result = {'at': utc(), **values}
    for filename in ['memory.events', 'cpu.stat']:
        path = cgroup / filename
        if path.exists():
            result[filename] = dict((line.split()[0], int(line.split()[1]))
                                    for line in path.read_text().splitlines())
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run')
    ap.add_argument('--expected-manifest', required=True)
    args = ap.parse_args()
    if not re.fullmatch(r'[a-z0-9-]{1,64}', args.run):
        raise SystemExit('Unique bounded run label required')
    if not re.fullmatch(r'[a-f0-9]{64}', args.expected_manifest):
        raise SystemExit('Attested runtime identity required')
    phase = json.loads((LAB / 'phase-current.json').read_text())
    if (phase['runtime_manifest'] != args.expected_manifest or
            phase.get('kind') != 'candidate' or phase.get('http3_mode') != 'tcp' or
            phase.get('base_port') != 18820 or
            not re.fullmatch(r'pureline-acceptance-[a-z0-9-]+\.service', phase['unit'])):
        raise SystemExit('Exact isolated TCP phase required')
    output = LAB / ('soak-' + args.run + '-resources.json')
    if output.exists() or (LAB / 'evidence' / args.run).exists():
        raise SystemExit('Unique run required; never overwrite prior evidence')
    harness = ROOT / 'tools/wireguard-lab/native_stability_soak.cjs'
    subprocess.run(['runuser', '-u', 'chatgpt-agent', '--',
                    '/srv/pureline-poc/.venv/bin/python',
                    str(ROOT / 'tools/wireguard-lab/prepare_failure_placeholder_manifest.py')],
                   check=True, capture_output=True, text=True, timeout=90)
    report = {'schema': 1, 'started_at': utc(), 'phase': phase,
              'scope': 'Owned native-loopback UDP WireGuard phase; no production profile, no physical-iPad claim',
              'harness_sha256': hashlib.sha256(harness.read_bytes()).hexdigest(),
              'wrapper_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'samples': [], 'sampling_errors': []}
    report['before'] = resource_snapshot(phase['unit'])
    if report['before']['ActiveState'] != 'active' or report['before']['MainPID'] == '0':
        raise SystemExit('Runtime must be active before the soak')
    report['expected_pid'] = report['before']['MainPID']
    stop = threading.Event()

    def save():
        # The checkpoint is a replace, not a partial JSON write.
        temporary = output.with_suffix('.tmp')
        temporary.write_text(json.dumps(report, indent=2) + '\n')
        temporary.replace(output)

    def sample():
        while not stop.wait(5):
            try:
                report['samples'].append(resource_snapshot(phase['unit']))
            except Exception as error:
                report['sampling_errors'].append({'at': utc(), 'class': type(error).__name__})
            save()

    save()
    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    env = os.environ.copy()
    env.update(PURELINE_ACCEPTANCE_ROOT=str(LAB), PURELINE_SOAK_RUN=args.run,
               PURELINE_RUNTIME_MANIFEST_ID=phase['runtime_manifest'],
               PURELINE_ACCEPTANCE_SOURCE=phase['source'], PURELINE_SOAK_SECONDS='1800')
    begin = time.monotonic()
    try:
        with (LAB / ('soak-' + args.run + '.log')).open('w') as log:
            process = subprocess.run(['/usr/local/bin/node', str(harness)], env=env,
                                     stdout=log, stderr=subprocess.STDOUT, timeout=1900)
        report['runner_exit_code'] = process.returncode
    except Exception as error:
        report['runner_error_class'] = type(error).__name__
    finally:
        stop.set()
        sampler.join(7)
        report['finished_at'] = utc()
        report['wall_seconds'] = round(time.monotonic() - begin, 3)
        try:
            report['after'] = resource_snapshot(phase['unit'])
        except Exception as error:
            report['sampling_errors'].append({'at': utc(), 'class': type(error).__name__})
        detail = LAB / 'evidence' / args.run / 'summary.json'
        if detail.exists():
            result = json.loads(detail.read_text())
            report['receipt_sha256'] = hashlib.sha256(detail.read_bytes()).hexdigest()
            report['traffic_passed'] = result.get('passed') is True
            report['traffic_summary'] = {key: result.get(key) for key in [
                'elapsed_seconds', 'scheduled', 'completed', 'correct', 'placeholders',
                'cancellations', 'unsafe_originals', 'incorrect_outputs', 'transport_errors',
                'critical_errors', 'health_failures', 'skipped_at_client_bound', 'max_inflight']}
        samples = [report['before'], *report['samples']]
        if 'after' in report:
            samples.append(report['after'])
        report['stable_process'] = all(s.get('MainPID') == report['expected_pid'] and
                                      s.get('ActiveState') == 'active' and
                                      s.get('NRestarts') == report['before']['NRestarts']
                                      for s in samples)
        before_oom = report['before'].get('memory.events', {}).get('oom_kill', 0)
        report['oom_kill_delta'] = max(s.get('memory.events', {}).get('oom_kill', 0)
                                       for s in samples) - before_oom
        report['max_observed_memory_bytes'] = max(int(s.get('MemoryCurrent', 0)) for s in samples)
        report['passed'] = (report.get('runner_exit_code') == 0 and
                            report.get('traffic_passed') is True and
                            report['stable_process'] and report['oom_kill_delta'] == 0 and
                            not report['sampling_errors'] and 'after' in report)
        save()
        print(json.dumps({key: report.get(key) for key in [
            'passed', 'wall_seconds', 'traffic_summary', 'stable_process',
            'oom_kill_delta', 'max_observed_memory_bytes', 'sampling_errors']}))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
