"""Phase-bound Mac launch/stop protocol sent over the existing pinned SSH route.

No installation or secret read. A durable stop marker and stable phase flock
prevent a delayed transport/browser launcher from creating children after stop.
Unknown partial children remain failed evidence; never use a broad process kill.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time

ROOT = Path('/Users/m1/builds/pureline-acceptance-20261128')
WK = '/Users/m1/builds/pureline-network-protocols-20261128/webkit-lab'


def pid_exists(pid):
    try: os.kill(pid, 0)
    except ProcessLookupError: return False
    return True  # Permission errors propagate; they never establish absence.


def ps(pid, field, *, invoke=None, exists=None):
    result = (invoke or subprocess.run)(['/bin/ps', '-p', str(pid), '-o', field + '='],
                  capture_output=True, text=True, check=False, timeout=3)
    if result.returncode == 0 and result.stdout.strip() and not result.stderr.strip():
        return result.stdout.strip()
    if (result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip()
            and not (exists or pid_exists)(pid)):
        return None
    raise RuntimeError('mac-process-observation-failed')


def identity(pid, *, read=None, group=None):
    read, group = read or ps, group or os.getpgid
    start = read(pid, 'lstart')
    if start is None:
        return None
    command = read(pid, 'command')
    if command is None:
        if read(pid, 'lstart') is None: return None
        raise RuntimeError('mac-process-observation-inconsistent')
    try: pgid = group(pid)
    except ProcessLookupError:
        if read(pid, 'lstart') is None: return None
        raise
    if read(pid, 'lstart') != start:
        raise RuntimeError('mac-process-start-changed-during-observation')
    return {'pid': pid, 'start': start, 'command': command, 'process_group': pgid,
            'identity_sha256': hashlib.sha256((start + '\n' + command + '\n' + str(pgid)).encode()).hexdigest()}


def matches(row, *, read=None, group=None):
    current = identity(row['pid'], read=read, group=group)
    if current is None: return False
    if current != row: raise ValueError('mac-owned-process-identity-changed')
    return True


def signal_owned(row, sig, *, whole_group=False):
    if not matches(row): return False
    if whole_group and row['process_group'] != row['pid']:
        raise ValueError('mac-owned-process-group-changed')
    try:
        (os.killpg if whole_group else os.kill)(row['pid'], sig)
    except ProcessLookupError:
        if matches(row): raise
        return False
    return True


def owned_state(row):
    start = ps(row['pid'], 'lstart')
    if start is None: return 'absent'
    if start != row['start']: raise ValueError('mac-owned-pid-reused')
    state = ps(row['pid'], 'stat')
    if state is None:
        if ps(row['pid'], 'lstart') is None: return 'absent'
        raise RuntimeError('mac-process-observation-inconsistent')
    if state.startswith('Z'):
        # A zombie may lose its command text; never signal it or call it absent.
        if ps(row['pid'], 'lstart') != row['start']: raise ValueError('mac-owned-zombie-identity-changed')
        return 'zombie'
    if not matches(row): return 'absent'
    return 'live'


def stop_owned(row, *, whole_group=False):
    sent = []
    for sig, duration in ((signal.SIGTERM, 5), (signal.SIGKILL, 3)):
        state = owned_state(row)
        if state == 'absent': break
        if state == 'live' and signal_owned(row, sig, whole_group=whole_group): sent.append(int(sig))
        until = time.monotonic() + duration
        while owned_state(row) != 'absent':
            if time.monotonic() >= until: break
            time.sleep(.05)
        else: break
    absent = owned_state(row) == 'absent'
    if not absent: raise RuntimeError('mac-owned-process-stop-deadline')
    return {'pid': row['pid'], 'identity_sha256': row['identity_sha256'],
            'signals': sent, 'owned_pid_absent': True}


def paths(phase, token):
    if not re.fullmatch(r'wkfull29-[0-9]{2}-[a-z0-9-]+', phase) or not re.fullmatch('[a-f0-9]{64}', token):
        raise ValueError('mac-transport-scope-invalid')
    base = ROOT / 'logs' / ('transport-admission-' + phase)
    return base.with_suffix('.json'), base.with_suffix('.lock'), base.with_suffix('.stop')


def safe_read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1 or info.st_size > 32768):
            raise ValueError('untrusted-mac-phase-record')
        return json.loads(os.read(fd, 32769))
    finally: os.close(fd)


def write_record(path, record):
    temporary = path.with_name(path.name + '.pending-' + str(os.getpid()))
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as handle:
        json.dump(record, handle, sort_keys=True); handle.flush(); os.fsync(handle.fileno())
    os.replace(temporary, path)


def validate_record(record, phase, token):
    if (set(record) != {'schema', 'phase', 'token', 'state', 'launchers', 'processes', 'pending', 'transport_expected', 'browser_expected'}
            or record['schema'] != 2 or record['phase'] != phase or record['token'] != token
            or record['state'] not in ('prepared', 'starting', 'complete')
            or not isinstance(record['processes'], dict) or not isinstance(record['launchers'], dict)
            or not set(record['processes']) <= {'relay', 'proxy', 'browser'}
            or not set(record['launchers']) <= {'prepare', 'transport', 'browser-prepare', 'browser'}
            or 'prepare' not in record['launchers'] or record['transport_expected'] is not True
            or record['pending'] not in (None, 'relay', 'proxy', 'browser')
            or type(record['browser_expected']) is not bool):
        raise ValueError('mac-phase-record-binding-mismatch')
    for row in [*record['launchers'].values(), *record['processes'].values()]:
        if (set(row) != {'pid', 'start', 'command', 'process_group', 'identity_sha256'}
                or type(row['pid']) is not int or row['pid'] <= 0
                or type(row['process_group']) is not int or row['process_group'] <= 0
                or not isinstance(row['start'], str) or not row['start']
                or not isinstance(row['command'], str) or not row['command']
                or row['identity_sha256'] != hashlib.sha256((row['start'] + '\n' + row['command'] + '\n' + str(row['process_group'])).encode()).hexdigest()):
            raise ValueError('mac-phase-process-record-invalid')
    for label, row in record['processes'].items():
        if row['process_group'] != row['pid']: raise ValueError('mac-child-group-mismatch')
        if label == 'browser':
            if not row['command'].startswith(WK + '/PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab --mode browse --receipt ' + WK + '/browse-wkfull29'):
                raise ValueError('mac-browser-command-mismatch')
        else:
            executable = str(ROOT / ('pureline-wg-proxy' if label == 'proxy' else 'datagram_relay.py'))
            suffix = (' --config ' + str(ROOT / 'client.secret.json') + ' --listen 127.0.0.1:18720'
                      if label == 'proxy' else ' mac --tcp-port 18723 --udp-port 18721')
            if not row['command'].endswith(executable + suffix): raise ValueError('mac-transport-command-mismatch')
    return record


def open_lock(path):
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    info = os.fstat(fd)
    current = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_nlink != 1 or (info.st_dev, info.st_ino) != (current.st_dev, current.st_ino)):
        os.close(fd); raise ValueError('untrusted-mac-phase-lock')
    return fd


def require_no_stop(marker):
    if marker.exists() or marker.is_symlink(): raise ValueError('mac-phase-stopped-no-future-spawn')


def marker_stop(marker, phase, token):
    expected = {'phase': phase, 'token': token, 'stop_requested': True}
    try:
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        if safe_read(marker) != expected: raise ValueError('mac-stop-marker-mismatch')
    else:
        with os.fdopen(fd, 'w') as handle:
            json.dump(expected, handle, sort_keys=True); handle.flush(); os.fsync(handle.fileno())


def start_browser(command, phase, token):
    path, lock, marker = paths(phase, token)
    fd = open_lock(lock)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require_no_stop(marker)
        record = validate_record(safe_read(path), phase, token)
        if record['state'] != 'complete' or not record['browser_expected'] or 'browser' in record['launchers']:
            raise ValueError('browser-launch-not-prepared')
        record['launchers']['browser'] = identity(os.getpid())
        record['pending'] = 'browser'; write_record(path, record)
        require_no_stop(marker)
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        row = identity(process.pid)
        if row is None or row['command'] != ' '.join(command) or process.poll() is not None:
            raise ValueError('browser-start-identity-unproved')
        record['processes']['browser'] = row; record['pending'] = None
        validate_record(record, phase, token); write_record(path, record)
        return process, row
    finally: os.close(fd)


def main(action, phase, token):
    path, lock, marker = paths(phase, token)
    if action == 'prepare':
        require_no_stop(marker)
        if path.exists() or path.is_symlink() or lock.exists() or lock.is_symlink():
            raise ValueError('fresh-mac-phase-required')
        current = ROOT / 'logs/transport-current.json'
        if current.exists():
            for label, pid in json.loads(current.read_text())['processes'].items():
                if label not in ('proxy', 'relay') or type(pid) is not int or pid <= 0:
                    raise ValueError('prior-mac-transport-record-invalid')
                if ps(pid, 'pid') is not None: raise ValueError('live-prior-mac-helper-refused')
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600); os.close(fd)
        record = {'schema': 2, 'phase': phase, 'token': token, 'state': 'prepared',
                  'launchers': {'prepare': identity(os.getpid())}, 'processes': {}, 'pending': None,
                  'transport_expected': True, 'browser_expected': False}
        validate_record(record, phase, token)
        write_record(path, record)
        print(json.dumps({'prepared': True, 'phase': phase, 'token': token})); return
    if action not in ('start', 'prepare-browser', 'stop'): raise ValueError('mac-action-invalid')
    if action == 'stop':
        marker_stop(marker, phase, token)  # Also blocks a prepare/start delayed before its first receipt.
        if not lock.exists() and not path.exists():
            print(json.dumps({'phase': phase, 'token': token, 'stop_marker_retained': True,
                              'all_owned_absent': False, 'browser_absent': False,
                              'future_spawn_prevented': True, 'prepare_outcome_unknown': True})); return
    fd = open_lock(lock)
    try:
        if action == 'stop':
            deadline = time.monotonic() + 20
            launcher_results = {}
            launcher_errors = {}
            while True:
                record = validate_record(safe_read(path), phase, token)
                for label, row in record['launchers'].items():
                    if row['pid'] == os.getpid(): raise ValueError('stop-cannot-own-itself')
                    try: launcher_results[label] = stop_owned(row)
                    except Exception: launcher_errors[label] = 'owned-launcher-quiescence-unproved'
                if launcher_errors:
                    print(json.dumps({'phase': phase, 'token': token, 'stop_marker_retained': True,
                        'launchers': launcher_results, 'errors': launcher_errors, 'all_owned_absent': False,
                        'browser_absent': False, 'child_cleanup_blocked_by_unproved_launcher': True})); return
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); break
                except BlockingIOError:
                    if time.monotonic() >= deadline: raise RuntimeError('mac-launcher-quiescence-deadline')
                    time.sleep(.05)
            # Once launchers are absent, this lock and durable stop marker make
            # the child set stable. Never infer that from killing SSH alone.
            record = validate_record(safe_read(path), phase, token)
            for label, row in record['launchers'].items():
                try: launcher_results[label] = stop_owned(row)
                except Exception: launcher_errors[label] = 'owned-launcher-quiescence-unproved'
            if launcher_errors:
                print(json.dumps({'phase': phase, 'token': token, 'stop_marker_retained': True,
                    'launchers': launcher_results, 'errors': launcher_errors, 'all_owned_absent': False,
                    'browser_absent': False, 'child_cleanup_blocked_by_unproved_launcher': True})); return
            outcomes, errors = {}, {}
            for label in ('browser', 'relay', 'proxy'):
                if label not in record['processes']: continue
                try: outcomes[label] = stop_owned(record['processes'][label], whole_group=(label == 'browser'))
                except Exception: errors[label] = 'owned-process-cleanup-unproved'
            unknown = []
            if ('transport' not in record['launchers'] or not {'relay', 'proxy'} <= set(record['processes'])
                    or record['state'] != 'complete'):
                unknown.append('transport')
            if record['browser_expected'] and ('browser' not in record['launchers'] or 'browser' not in record['processes']):
                unknown.append('browser')
            complete = record['pending'] is None and not errors and not unknown
            result = {'schema': 2, 'phase': phase, 'token': token, 'stop_marker_retained': True,
                      'launchers': launcher_results, 'processes': outcomes, 'errors': errors,
                      'unknown_expected_launchers': unknown,
                      'pending_child': record['pending'], 'all_owned_absent': complete,
                      'browser_absent': complete and ('browser' not in record['processes'] or outcomes.get('browser', {}).get('owned_pid_absent') is True),
                      'preexisting_oracle_carrier_modified': False}
            print(json.dumps(result, sort_keys=True)); return
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require_no_stop(marker)
        record = validate_record(safe_read(path), phase, token)
        if action == 'prepare-browser':
            if record['state'] != 'complete' or record['browser_expected']: raise ValueError('browser-already-prepared-or-transport-incomplete')
            record['launchers']['browser-prepare'] = identity(os.getpid())
            record['browser_expected'] = True; write_record(path, record)
            print(json.dumps({'browser_prepared': True, 'phase': phase, 'token': token})); return
        if record['state'] != 'prepared': raise ValueError('transport-already-started')
        record['launchers']['transport'] = identity(os.getpid())
        record['state'] = 'starting'; write_record(path, record)
        for label, command in (
            ('relay', [sys.executable, str(ROOT / 'datagram_relay.py'), 'mac', '--tcp-port', '18723', '--udp-port', '18721']),
            ('proxy', [str(ROOT / 'pureline-wg-proxy'), '--config', str(ROOT / 'client.secret.json'), '--listen', '127.0.0.1:18720'])):
            record['pending'] = label; write_record(path, record)
            require_no_stop(marker)
            with (ROOT / 'logs' / (label + '.log')).open('ab') as log:
                child = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            row = identity(child.pid)
            if row is None or child.poll() is not None: raise ValueError('mac-transport-start-identity-unproved')
            record['processes'][label] = row; record['pending'] = None
            validate_record(record, phase, token); write_record(path, record)
        record['state'] = 'complete'; write_record(path, record)
        (ROOT / 'logs/transport-current.json').write_text(json.dumps({'phase': phase, 'processes': {k: v['pid'] for k, v in record['processes'].items()}}) + '\n')
        print(json.dumps(record, sort_keys=True))
    finally: os.close(fd)
