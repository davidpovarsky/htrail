"""One approved frozen matrix plus bounded, read-only host CPU pressure evidence.

This launch wrapper changes no runtime, test expectation or acceptance result.
The frozen supervisor remains responsible for owned-unit safety and cleanup.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

SOURCE = Path('/mnt/development/projects/pureline-service-budget-acceptance-20261129')
LAB = Path('/mnt/development/projects/pureline-throughput-lab-20261128')
PLAN = LAB / 'final-service-budget-eager-079f3ad-matrix-approved-plan.json'
PLAN_SHA = '922e963bf1a6d4b5f5143846c2a6df529b7c22b616fa538bbb01f9e21cb7edb2'
SOURCE_HEAD = '079f3adf277f123d00b2cdf5c18ffc3ef3cd7134'
LABEL = 'eager-budget-v6-29-01'
OUT = LAB / ('launch-' + LABEL + '-matrix')
MAX_SAMPLES = 5000


def utc():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def main():
    if os.getuid() != 0 or digest(PLAN) != PLAN_SHA:
        raise RuntimeError('approved-plan-and-supervisor-user-required')
    git = ['runuser', '-u', 'ubuntu', '--', 'git', '-C', str(SOURCE)]
    if (subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip() != SOURCE_HEAD
            or subprocess.check_output(git + ['status', '--porcelain'], text=True).strip()):
        raise RuntimeError('frozen-clean-source-required')
    if (LAB / ('final-' + LABEL + '-matrix')).exists():
        raise RuntimeError('matrix-retry-refused')
    OUT.mkdir(exist_ok=False)
    command = ['/srv/pureline-poc/.venv/bin/python',
               str(SOURCE / 'tools/wireguard-lab/run_final_acceptance.py'),
               '--plan', str(PLAN), '--mode', 'matrix', '--label', LABEL,
               '--approved-cpu-slot', 'root-oracle-eager-matrix-20261129-01']
    record = {'schema': 1, 'started_utc': utc(), 'wrapper_sha256': digest(Path(__file__)),
              'wrapper_pid': os.getpid(), 'source_commit': SOURCE_HEAD,
              'approved_plan_sha256': PLAN_SHA, 'argv': command,
              'sampling_scope': '/proc/pressure/cpu only; no process inventory or payloads',
              'maximum_samples': MAX_SAMPLES, 'interval_seconds': 1,
              'changes_runtime_or_acceptance': False}
    with (OUT / 'supervisor.log').open('x') as log:
        child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        record['supervisor_pid'] = child.pid
        record['supervisor_start_ticks'] = int(
            (Path('/proc') / str(child.pid) / 'stat').read_text().rsplit(') ', 1)[1].split()[19])
        save('launch-receipt.json', record)
        samples, failures = 0, 0
        pressure = OUT / 'host-cpu-pressure.jsonl'
        with pressure.open('x') as stream:
            while child.poll() is None and samples < MAX_SAMPLES:
                row = {'utc': utc(), 'monotonic': time.monotonic()}
                try:
                    raw = Path('/proc/pressure/cpu').read_text()
                    if not 0 < len(raw) <= 1024:
                        raise ValueError('cpu-pressure-size')
                    row['raw'] = raw
                except Exception as error:
                    row['observation_error_class'] = type(error).__name__
                    failures += 1
                stream.write(json.dumps(row, allow_nan=False) + '\n')
                stream.flush()
                samples += 1
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        # The supervisor's existing phase/client bounds and host guard remain
        # the only execution controls. Reaching a sample cap is recorded, never
        # interpreted as successful observation or permission to retry.
        reached_cap = child.poll() is None
        code = child.wait()
    save('completion-receipt.json', {
        **record, 'finished_utc': utc(), 'supervisor_returncode': code,
        'supervisor_exited': child.poll() is not None,
        'samples': samples, 'observation_errors': failures,
        'sample_cap_reached': reached_cap, 'pressure_sha256': digest(pressure),
        'supervisor_log_sha256': digest(OUT / 'supervisor.log')})
    return code


if __name__ == '__main__':
    raise SystemExit(main())
