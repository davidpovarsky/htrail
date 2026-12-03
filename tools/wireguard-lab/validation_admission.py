"""Fail-closed admission for participating validation supervisors.

This module never installs a slice, creates a lease inode, reconciles a crashed
owner, changes production, or cleans another owner's resources. The advisory
lease is not a kernel prohibition on historical/privileged alternate launchers.
Provisioning and recovery require a separate reviewed owner action.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import time

from lab_host_guard import HostGuard, host_snapshot, process_start_ticks

MIB = 1024 ** 2
GIB = 1024 ** 3
LEASE_DIR = Path('/run/pureline-validation-admission')
LEASE_FILE = 'lease.lock'
JOURNAL_FILE = 'intent.json'
SOURCE_ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
LAB_ROOT = Path('/mnt/development/projects/pureline-acceptance-lab-20261128')
CGROUP_ROOT = Path('/sys/fs/cgroup')
SLICE_INSTALL_ROOT = Path('/etc/systemd/system')
SLICE_GROUP = '/pureline.slice/pureline-validation.slice'
PRODUCTION = 'pureline-poc.service'
TARGETS = frozenset(('inline_blocked', 'misdeclared_blocked', 'example', 'neverssl',
                     'google_search', 'google_images', 'google_images_query',
                     'wikipedia', 'commons', 'nature'))
SOURCE_FILES = ('validation_admission.py', 'lab_host_guard.py', 'lab_phase.py',
                'run_filtered_webkit.py', 'mac_transport_control.py', 'webkit-lab/run_webkit_lab.py',
                'units/pureline.slice', 'units/pureline-validation.slice')
LIMITS = {'cpu_percent': 150, 'cpu_weight': 1000, 'memory_high_bytes': 1536 * MIB,
          'memory_max_bytes': 2 * GIB, 'memory_swap_max_bytes': 0, 'tasks_max': 128}
SLICE_FIELDS = ('LoadState', 'ActiveState', 'ControlGroup', 'FragmentPath', 'DropInPaths',
                'Transient', 'CPUQuotaPerSecUSec', 'MemoryHigh', 'MemoryMax',
                'MemorySwapMax', 'TasksMax', 'MemoryCurrent')
PLAN_FIELDS = frozenset(('schema', 'kind', 'source', 'runtime_manifest', 'config_sha256', 'harness_files',
                         'production', 'host_epoch', 'limits', 'targets', 'output',
                         'disk_budget', 'preflight_seconds', 'max_elapsed_seconds'))
RECORD_FIELDS = frozenset(('schema', 'state', 'owner', 'lock', 'plan_sha256', 'plan',
                           'intent', 'completed', 'guard_failure', 'preflight', 'launch'))


def fail(reason):
    raise ValueError(reason)


def integer(value, minimum=0, maximum=2 ** 63 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        fail('invalid-bounded-integer')
    return value


def strict_object(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        fail('unrecognized-or-missing-fields')
    return value


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def load_json(data):
    def pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:
                fail('duplicate-json-key')
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=pairs,
                      parse_constant=lambda value: fail('nonfinite-json-value'))


def boot_id():
    value = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', value):
        fail('invalid-boot-identity')
    return value


def process_identity(pid):
    return {'pid': integer(pid, 1), 'start_ticks': process_start_ticks(pid), 'boot_id': boot_id()}


def validate_plan(plan):
    strict_object(plan, PLAN_FIELDS)
    if plan['schema'] != 1 or plan['kind'] != 'pureline-validation-admission-v1':
        fail('unsupported-admission-plan')
    for name, length in (('source', 40), ('runtime_manifest', 64), ('config_sha256', 64)):
        if not isinstance(plan[name], str) or not re.fullmatch('[a-f0-9]{' + str(length) + '}', plan[name]):
            fail('invalid-plan-source-or-runtime')
    strict_object(plan['harness_files'], SOURCE_FILES)
    if any(not isinstance(v, str) or not re.fullmatch('[a-f0-9]{64}', v)
           for v in plan['harness_files'].values()):
        fail('invalid-harness-digest')
    strict_object(plan['limits'], LIMITS)
    if any(type(plan['limits'][k]) is not int or plan['limits'][k] != v for k, v in LIMITS.items()):
        fail('unreviewed-validation-limits')
    production = strict_object(plan['production'], ('pid', 'start_ticks', 'restarts', 'memory_max_bytes'))
    for name in ('pid', 'start_ticks'):
        integer(production[name], 1)
    integer(production['restarts'])
    if production['memory_max_bytes'] != 2 * GIB or type(production['memory_max_bytes']) is not int:
        fail('unexpected-production-limit')
    epoch = strict_object(plan['host_epoch'], ('boot_id', 'oom_kill'))
    if not isinstance(epoch['boot_id'], str) or not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', epoch['boot_id']):
        fail('invalid-plan-boot-identity')
    integer(epoch['oom_kill'])
    targets = plan['targets']
    if (not isinstance(targets, list) or not targets or any(type(v) is not str for v in targets)
            or len(set(targets)) != len(targets) or not set(targets) <= TARGETS):
        fail('invalid-plan-targets')
    if not isinstance(plan['output'], str) or not re.fullmatch(
            '/mnt/development/projects/pureline-webkit-filtered-20261129-[0-9]{2}', plan['output']):
        fail('invalid-plan-output')
    budget = strict_object(plan['disk_budget'], ('stage_bytes', 'retained_bytes', 'root_write_bytes', 'floor_bytes'))
    for name in ('stage_bytes', 'retained_bytes', 'root_write_bytes'):
        integer(budget[name], 0, GIB)
    if type(budget['floor_bytes']) is not int or budget['floor_bytes'] != 256 * MIB:
        fail('unreviewed-disk-floor')
    if type(plan['preflight_seconds']) is not int or plan['preflight_seconds'] != 60:
        fail('stable-preflight-required')
    integer(plan['max_elapsed_seconds'], 60, 7200)
    return plan


def read_plan(path, expected_sha256):
    with Path(path).open('rb') as handle:
        data = handle.read(32769)
    if len(data) > 32768 or hashlib.sha256(data).hexdigest() != expected_sha256:
        fail('reviewed-plan-byte-hash-mismatch')
    return validate_plan(load_json(data))


def verify_source(plan):
    git = ['runuser', '-u', 'ubuntu', '--', 'git', '-C', str(SOURCE_ROOT)]
    if (subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip() != plan['source']
            or subprocess.check_output(git + ['status', '--porcelain'], text=True).strip()):
        fail('admission-source-not-clean-and-pinned')
    tools = SOURCE_ROOT / 'tools/wireguard-lab'
    if any(hashlib.sha256((tools / name).read_bytes()).hexdigest() != expected
           for name, expected in plan['harness_files'].items()):
        fail('admission-harness-hash-mismatch')


def safe_stat(path, *, mode, directory=False):
    info = path.lstat()
    correct_kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (not correct_kind or info.st_uid != 0 or info.st_gid != 0
            or stat.S_IMODE(info.st_mode) != mode or (not directory and info.st_nlink != 1)):
        fail('untrusted-owner-mode-or-type')
    return info


def trusted_directory():
    # A secure final directory is insufficient if an ancestor can be replaced.
    for ancestor in reversed(LEASE_DIR.parents):
        info = ancestor.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o022:
            fail('untrusted-lease-ancestor')
    expected = safe_stat(LEASE_DIR, mode=0o700, directory=True)
    fd = os.open(LEASE_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    actual = os.fstat(fd)
    if ((expected.st_dev, expected.st_ino) != (actual.st_dev, actual.st_ino)
            or not stat.S_ISDIR(actual.st_mode) or actual.st_uid != 0 or actual.st_gid != 0
            or stat.S_IMODE(actual.st_mode) != 0o700):
        os.close(fd); fail('lease-directory-changed')
    return fd


def directory_identity(directory_fd):
    current_fd = trusted_directory()
    try:
        held, current = os.fstat(directory_fd), os.fstat(current_fd)
        if (held.st_dev, held.st_ino) != (current.st_dev, current.st_ino):
            fail('fixed-lease-directory-replaced')
    finally:
        os.close(current_fd)


def lock_identity(fd, directory_fd):
    actual = os.fstat(fd)
    expected = os.stat(LEASE_FILE, dir_fd=directory_fd, follow_symlinks=False)
    for info in (actual, expected):
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
            fail('untrusted-lease-lock')
    if (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino):
        fail('lease-inode-replaced')
    return {'device': actual.st_dev, 'inode': actual.st_ino}


def read_record(directory_fd):
    try:
        fd = os.open(JOURNAL_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory_fd)
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1 or info.st_size > 65536):
            fail('untrusted-lease-journal')
        data = os.read(fd, 65537)
    finally:
        os.close(fd)
    record = strict_object(load_json(data), RECORD_FIELDS)
    if record['schema'] != 1 or record['state'] not in ('held', 'released'):
        fail('invalid-lease-journal')
    validate_plan(record['plan'])
    if digest(record['plan']) != record['plan_sha256']:
        fail('lease-plan-tampered')
    strict_object(record['lock'], ('device', 'inode'))
    for value in record['lock'].values(): integer(value, 1)
    strict_object(record['owner'], ('pid', 'start_ticks', 'boot_id'))
    integer(record['owner']['pid'], 1); integer(record['owner']['start_ticks'], 1)
    if record['owner']['boot_id'] != record['plan']['host_epoch']['boot_id']:
        fail('lease-owner-boot-mismatch')
    if not isinstance(record['completed'], list) or len(record['completed']) > 10:
        fail('invalid-lease-completed-record')
    for completed in record['completed']:
        strict_object(completed, ('intent', 'pids', 'mac_absent'))
        if (completed['intent'] != phase_intent(record['plan'], completed['intent']['generation'])
                or not isinstance(completed['pids'], list) or completed['mac_absent'] is not True):
            fail('invalid-completed-phase')
        for pid in completed['pids']: integer(pid, 1)
    if record['intent'] is not None:
        strict_object(record['intent'], ('generation', 'unit', 'group', 'phase', 'source', 'runtime_manifest'))
        if record['intent'] != phase_intent(record['plan'], record['intent']['generation']):
            fail('lease-intent-tampered')
    if record['launch'] is not None:
        strict_object(record['launch'], ('pid', 'start_ticks'))
        for value in record['launch'].values(): integer(value, 1)
        if record['intent'] is None:
            fail('launch-without-intent')
    if record['guard_failure'] is not None and record['guard_failure'] not in GUARD_REASONS:
        fail('invalid-lease-guard-reason')
    if record['preflight'] is not None:
        ready = strict_object(record['preflight'], ('first_monotonic', 'last_monotonic', 'samples'))
        if any(type(ready[k]) not in (int, float) or not math.isfinite(ready[k]) or ready[k] < 0
               for k in ('first_monotonic', 'last_monotonic')):
            fail('invalid-preflight-clock')
        if ready['last_monotonic'] - ready['first_monotonic'] < 60 or integer(ready['samples'], 13) < 13:
            fail('incomplete-preflight-proof')
    return record


def write_record(directory_fd, record):
    # Only the journal is atomically replaced. The lease inode is never changed.
    temporary = 'intent.pending-' + str(os.getpid())
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                 0o600, dir_fd=directory_fd)
    try:
        data = canonical(record) + b'\n'
        with os.fdopen(fd, 'wb', closefd=True) as handle:
            handle.write(data); handle.flush(); os.fsync(handle.fileno())
        os.replace(temporary, JOURNAL_FILE, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    except BaseException:
        # A leftover pending file is evidence for manual review, not auto-cleaned.
        raise


def terminal_name(record):
    return 'terminal-' + record['plan_sha256'] + '-' + str(record['owner']['pid']) + '-' + str(record['owner']['start_ticks']) + '.json'


def terminal_record(directory_fd, record, *, create=False):
    """Keep a successful cleanup's failed guard evidence across later leases."""
    data = canonical(record) + b'\n'
    name = terminal_name(record)
    if create:
        try:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=directory_fd)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, 'wb', closefd=True) as handle:
                handle.write(data); handle.flush(); os.fsync(handle.fileno())
            os.fsync(directory_fd)
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory_fd)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1 or info.st_size != len(data)
                or os.read(fd, len(data) + 1) != data):
            fail('terminal-lease-evidence-mismatch')
    finally:
        os.close(fd)


def phase_intent(plan, generation):
    suffix = Path(plan['output']).name.rsplit('-', 1)[1]
    allowed = ['wkfull29-' + suffix + '-' + target.replace('_', '-') for target in plan['targets']]
    if generation not in allowed:
        fail('phase-not-in-reviewed-plan')
    unit = 'pureline-acceptance-' + generation + '.service'
    return {'generation': generation, 'unit': unit, 'group': SLICE_GROUP + '/' + unit,
            'phase': str(LAB_ROOT / 'phases' / generation), 'source': plan['source'],
            'runtime_manifest': plan['runtime_manifest']}


def no_remaining_resources(intent, pids, *, show, exists=lambda p: p.exists()):
    state = show(intent['unit'])
    if (state.get('LoadState') != 'not-found' or state.get('ActiveState') != 'inactive'
            or state.get('SubState') != 'dead' or state.get('MainPID') != '0'
            or exists(CGROUP_ROOT / intent['group'].lstrip('/'))):
        fail('owned-unit-or-cgroup-still-present')
    if any(exists(Path('/proc') / str(integer(pid, 1))) for pid in pids):
        fail('owned-pid-still-present')
    return True


class Lease:
    def __init__(self, plan, *, show, verify=verify_source):
        self.plan = validate_plan(plan)
        self.fd = self.directory_fd = None
        self.record = None
        verify(plan)
        self.directory_fd = trusted_directory()
        try:
            self.fd = os.open(LEASE_FILE, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=self.directory_fd)
            identity = lock_identity(self.fd, self.directory_fd)
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            prior = read_record(self.directory_fd)
            if prior is not None and (prior['state'] != 'released' or prior['intent'] is not None):
                fail('unclean-prior-intent-manual-review-required')
            if any(name.startswith('intent.pending-') for name in os.listdir(self.directory_fd)):
                fail('pending-journal-manual-review-required')
            if prior:
                if prior['lock'] != identity:
                    fail('fixed-lease-inode-changed')
                terminal_record(self.directory_fd, prior)
                for completed in prior['completed']:
                    strict_object(completed, ('intent', 'pids', 'mac_absent'))
                    no_remaining_resources(completed['intent'], completed['pids'], show=show)
                    if completed['mac_absent'] is not True:
                        fail('prior-native-cleanup-unproved')
            owner = process_identity(os.getpid())
            if owner['boot_id'] != plan['host_epoch']['boot_id']:
                fail('plan-boot-changed')
            self.record = {'schema': 1, 'state': 'held', 'owner': owner, 'lock': identity,
                           'plan_sha256': digest(plan), 'plan': plan, 'intent': None,
                           'completed': [], 'guard_failure': None, 'preflight': None, 'launch': None}
            write_record(self.directory_fd, self.record)
        except BaseException:
            self.close(); raise

    def check(self):
        if self.fd is None or self.directory_fd is None:
            fail('closed-lease')
        directory_identity(self.directory_fd)
        if lock_identity(self.fd, self.directory_fd) != self.record['lock']:
            fail('lease-identity-changed')
        if read_record(self.directory_fd) != self.record:
            fail('lease-journal-changed')

    def begin(self, generation, *, show):
        self.check()
        if self.record['intent'] is not None or self.record['preflight'] is None or self.record['guard_failure']:
            fail('prior-phase-not-clean')
        intent = phase_intent(self.plan, generation)
        if any(row['intent'] == intent for row in self.record['completed']):
            fail('phase-already-completed')
        no_remaining_resources(intent, (), show=show)
        if Path(intent['phase']).exists():
            fail('fresh-phase-required')
        self.record['intent'] = intent
        write_record(self.directory_fd, self.record)
        return intent

    def admit(self, guard):
        self.check()
        if guard.plan != self.plan or not guard.ready() or self.record['preflight'] is not None:
            fail('stable-admission-not-proved')
        self.record['preflight'] = {'first_monotonic': guard.first, 'last_monotonic': guard.last,
                                   'samples': guard.samples}
        write_record(self.directory_fd, self.record)

    def note_guard(self, reason):
        if reason and self.record['guard_failure'] is None:
            self.check()
            self.record['guard_failure'] = reason if reason in GUARD_REASONS else 'admission-observation-invalid'
            write_record(self.directory_fd, self.record)

    def acknowledge_start(self, owned):
        self.check()
        if (self.record['intent'] is None or self.record['launch'] is not None
                or owned.name != self.record['intent']['unit'] or owned.topology != 'validation-v1'):
            fail('invalid-start-acknowledgement')
        self.record['launch'] = {'pid': integer(owned.pid, 1), 'start_ticks': integer(owned.start_ticks, 1)}
        write_record(self.directory_fd, self.record)

    def finish_phase(self, pids, *, show, mac_absent):
        self.check()
        intent = self.record['intent']
        if intent is None or self.record['launch'] is None:
            fail('unknown-start-outcome-manual-review-required')
        if self.record['launch']['pid'] not in pids:
            fail('started-pid-absence-proof-required')
        no_remaining_resources(intent, pids, show=show)
        if mac_absent is not True:
            fail('native-cleanup-not-proved')
        self.record['completed'].append({'intent': intent, 'pids': list(pids), 'mac_absent': True})
        self.record['intent'] = None
        self.record['launch'] = None
        write_record(self.directory_fd, self.record)

    def release(self):
        if self.fd is None:
            return
        self.check()
        if self.record['intent'] is not None:
            fail('unclean-intent-retained')
        self.record['state'] = 'released'
        terminal_record(self.directory_fd, self.record, create=True)
        write_record(self.directory_fd, self.record)
        self.close()

    def close(self):
        # Close only; never LOCK_UN, unlink, replace the lease, or reconcile state.
        for name in ('fd', 'directory_fd'):
            fd = getattr(self, name, None)
            if fd is not None:
                os.close(fd); setattr(self, name, None)


def inherited_lease(fd, expected_plan_digest, *, generation, source, runtime_manifest):
    integer(fd, 3)
    directory_fd = trusted_directory()
    try:
        identity = lock_identity(fd, directory_fd)
        record = read_record(directory_fd)
        if (record is None or record['state'] != 'held' or record['lock'] != identity
                or record['plan_sha256'] != expected_plan_digest or record['preflight'] is None or record['guard_failure']
                or record['owner'] != process_identity(os.getppid())
                or record['intent'] != phase_intent(record['plan'], generation)
                or record['plan']['source'] != source or record['plan']['runtime_manifest'] != runtime_manifest):
            fail('inherited-lease-binding-mismatch')
        # fdinfo describes locks on this open file description. An independently
        # opened or merely unlocked descriptor does not carry the parent's lock.
        info = Path('/proc/self/fdinfo/' + str(fd)).read_text()
        if not re.search(r'(?m)^lock:\s+\d+: FLOCK\s+ADVISORY\s+WRITE\s+' +
                         str(record['owner']['pid']) + r'\s', info):
            fail('inherited-fd-does-not-hold-parent-flock')
        verify_source(record['plan'])
        return record['plan']
    finally:
        os.close(directory_fd)


def systemd_show(unit, fields):
    completed = subprocess.run(['systemctl', 'show', unit, '--property=' + ','.join(fields)],
                               capture_output=True, text=True, check=True, timeout=5)
    return dict(line.split('=', 1) for line in completed.stdout.splitlines() if '=' in line)


def require_installed_slices(*, show=systemd_show):
    rows = {}
    for name, group in (('pureline.slice', '/pureline.slice'),
                        ('pureline-validation.slice', SLICE_GROUP)):
        installed = SLICE_INSTALL_ROOT / name
        for ancestor in installed.parents:
            info = ancestor.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o022:
                fail('untrusted-installed-slice-ancestor')
        safe_stat(installed, mode=0o644)
        if installed.read_bytes() != (SOURCE_ROOT / 'tools/wireguard-lab/units' / name).read_bytes():
            fail('installed-slice-source-mismatch')
        row = show(name, SLICE_FIELDS)
        expected = {'LoadState': 'loaded', 'ActiveState': 'active', 'ControlGroup': group,
                    'FragmentPath': str(installed), 'DropInPaths': '', 'Transient': 'no',
                    'CPUQuotaPerSecUSec': '1.500000s', 'MemoryHigh': str(1536 * MIB),
                    'MemoryMax': str(2 * GIB), 'MemorySwapMax': '0', 'TasksMax': '128'}
        if any(row.get(k) != v for k, v in expected.items()):
            fail('installed-slice-topology-or-cap-mismatch')
        integer(int(row['MemoryCurrent']))
        rows[name] = row
    return rows


def owned_bytes(paths):
    total = count = 0
    for root in paths:
        if not root.exists():
            continue
        for directory, _, files in os.walk(root, followlinks=False):
            for name in files:
                path = Path(directory) / name
                info = path.lstat()
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
                count += 1
                if count > 100000:
                    fail('owned-output-inventory-bound')
    return total


def require_slice_members(current_unit=None):
    """Count only the phase in the current intent; never credit foreign load."""
    if current_unit is not None and not re.fullmatch(r'pureline-acceptance-[a-z0-9-]{1,60}\.service', current_unit):
        fail('invalid-admitted-unit-name')
    for group, allowed in (('/pureline.slice', {'pureline-validation.slice'}),
                           (SLICE_GROUP, {current_unit} if current_unit else set())):
        directory = CGROUP_ROOT / group.lstrip('/')
        children = set()
        for path in directory.iterdir():
            if path.is_symlink(): fail('unexpected-cgroup-symlink')
            if path.is_dir(): children.add(path.name)
        if not children <= allowed or (group == '/pureline.slice' and children != allowed):
            fail('unexpected-validation-slice-child')
        if (directory / 'cgroup.procs').read_text().strip():
            fail('unexpected-direct-validation-task')
    return True


def observation(paths=(), *, current_unit=None):
    rows = require_installed_slices()
    require_slice_members(current_unit)
    prod = systemd_show(PRODUCTION, ('MainPID', 'ActiveState', 'SubState', 'NRestarts',
                                    'MemoryCurrent', 'MemoryMax', 'ControlGroup'))
    if (prod.get('ActiveState') != 'active' or prod.get('SubState') != 'running'
            or prod.get('ControlGroup') != '/system.slice/' + PRODUCTION):
        fail('production-not-active')
    raw = [line.split() for line in Path('/proc/vmstat').read_text().splitlines() if line.startswith('oom_kill ')]
    if len(raw) != 1 or len(raw[0]) != 2 or not raw[0][1].isdigit():
        fail('invalid-host-oom-counter')
    pid = integer(int(prod['MainPID']), 1)
    def free(path):
        s = os.statvfs(path); return s.f_bavail * s.f_frsize
    return {'host': host_snapshot(), 'boot_id': boot_id(), 'oom_kill': int(raw[0][1]),
            'production': {'pid': pid, 'start_ticks': process_start_ticks(pid),
                           'restarts': int(prod['NRestarts']), 'memory_max_bytes': int(prod['MemoryMax']),
                           'memory_current_bytes': int(prod['MemoryCurrent'])},
            'validation_current_bytes': int(rows['pureline-validation.slice']['MemoryCurrent']),
            'development_free_bytes': free('/mnt/development/projects'), 'root_free_bytes': free('/'),
            'owned_bytes': owned_bytes(paths)}


GUARD_REASONS = frozenset(('host-sampling-gap', 'host-memory-available-below-bound',
    'host-memory-pressure-sustained', 'production-incarnation-changed', 'host-boot-changed',
    'host-oom-counter-changed', 'admission-observation-invalid', 'aggregate-memory-reserve-shortfall',
    'development-disk-budget-shortfall', 'root-disk-budget-shortfall', 'declared-output-budget-exceeded',
    'validation-elapsed-bound'))


class AdmissionGuard:
    def __init__(self, plan):
        self.plan = validate_plan(plan)
        self.host = HostGuard()
        self.reason = None
        self.first = self.last = None
        self.samples = 0

    def evaluate(self, sample):
        if self.reason:
            return self.reason
        try:
            host = sample['host']
            self.reason = self.host.evaluate(host)
            now = host['monotonic']
            if self.first is None:
                self.first = now
            self.last = now
            self.samples += 1
            prod = sample['production']
            for value in prod.values(): integer(value)
            for name in ('oom_kill', 'validation_current_bytes', 'development_free_bytes', 'root_free_bytes', 'owned_bytes'):
                integer(sample[name])
            if any(prod.get(k) != v for k, v in self.plan['production'].items()):
                self.reason = self.reason or 'production-incarnation-changed'
            if sample['boot_id'] != self.plan['host_epoch']['boot_id']:
                self.reason = self.reason or 'host-boot-changed'
            if sample['oom_kill'] != self.plan['host_epoch']['oom_kill']:
                self.reason = self.reason or 'host-oom-counter-changed'
            planned = self.plan['limits']['memory_max_bytes']
            if sample['validation_current_bytes'] > planned or prod['memory_current_bytes'] > prod['memory_max_bytes']:
                fail('invalid-memory-current')
            required = (1536 * MIB + planned - sample['validation_current_bytes']
                        + prod['memory_max_bytes'] - prod['memory_current_bytes'] + 64 * MIB)
            if host['mem_available_bytes'] < required:
                self.reason = self.reason or 'aggregate-memory-reserve-shortfall'
            budget = self.plan['disk_budget']
            declared = budget['stage_bytes'] + budget['retained_bytes']
            if sample['owned_bytes'] > declared:
                self.reason = self.reason or 'declared-output-budget-exceeded'
            remaining = max(0, declared - sample['owned_bytes'])
            if sample['development_free_bytes'] < budget['floor_bytes'] + remaining:
                self.reason = self.reason or 'development-disk-budget-shortfall'
            if sample['root_free_bytes'] < budget['floor_bytes'] + budget['root_write_bytes']:
                self.reason = self.reason or 'root-disk-budget-shortfall'
            if now - self.first > self.plan['max_elapsed_seconds']:
                self.reason = self.reason or 'validation-elapsed-bound'
        except (ValueError, KeyError, TypeError, OverflowError):
            self.reason = self.reason or 'admission-observation-invalid'
        return self.reason

    def ready(self):
        return (self.reason is None and self.first is not None and self.last is not None
                and self.last - self.first >= self.plan['preflight_seconds'])


def phase_start_arguments(plan, generation, fd):
    phase_intent(plan, generation)
    integer(fd, 3)
    return ['/usr/bin/python3', str(SOURCE_ROOT / 'tools/wireguard-lab/lab_phase.py'),
            'candidate', generation, '--expected-source', plan['source'],
            '--expected-manifest', plan['runtime_manifest'], '--cpu-weight', '1000',
            '--expected-config-sha256', plan['config_sha256'],
            '--admission-fd', str(fd), '--admission-plan-sha256', digest(plan)]
