"""Lab-only ExecStopPost receipt before transient systemd unit collection."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re


def exit_receipt(phase: Path, unit: str, manifest: str, environ) -> dict:
    if (phase.parent.name != 'phases' or phase.parent.parent.as_posix() not in {
            '/mnt/development/projects/pureline-acceptance-lab-20261128',
            '/mnt/development/projects/pureline-throughput-lab-20261128'} or
            not re.fullmatch(r'[a-z0-9-]{1,60}', phase.name) or
            unit != 'pureline-acceptance-' + phase.name + '.service' or
            not re.fullmatch(r'[a-f0-9]{64}', manifest)):
        raise ValueError('isolated-exit-receipt-required')
    parent_pid = None
    observed = phase / 'diagnostics/cancellation/cancellation-observer.json'
    if observed.is_file() and observed.stat().st_size <= 65536:
        value = json.loads(observed.read_text())
        if value.get('runtime_manifest') == manifest and type(value.get('pid')) is int:
            parent_pid = value['pid']
    result = environ.get('SERVICE_RESULT', 'unknown')
    code = environ.get('EXIT_CODE', 'unknown')
    status = environ.get('EXIT_STATUS', 'unknown')
    return {'schema': 1, 'recorded_utc': datetime.now(timezone.utc).isoformat(),
            'unit': unit, 'runtime_manifest': manifest, 'observed_parent_pid': parent_pid,
            'service_result': result if re.fullmatch(r'[a-z-]{1,32}', result) else 'unknown',
            'exit_code': code if code in {'exited', 'killed', 'dumped'} else 'unknown',
            'exit_status': status if re.fullmatch(r'[A-Z0-9]{1,16}', status) else 'unknown',
            'recorder_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--phase', type=Path, required=True)
    parser.add_argument('--unit', required=True)
    parser.add_argument('--manifest', required=True)
    args = parser.parse_args()
    value = exit_receipt(args.phase, args.unit, args.manifest, os.environ)
    with (args.phase / 'diagnostics/unit-exit.json').open('x') as output:
        json.dump(value, output, indent=2, allow_nan=False)
        output.write('\n')
