"""36 frozen no-service controls. Real flock/dummy children; fake systemd only.

Run only inside the separately approved bounded control unit. Fixture files are
under a fresh owned /run temporary directory; no production/slice installation,
network, model import, source download or actual systemctl invocation occurs.
"""
import copy
import contextlib
import fcntl
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import validation_admission as va
import lab_host_guard as hg
import lab_phase
import mac_transport_control as mt

ABSENT = {'LoadState': 'not-found', 'ActiveState': 'inactive', 'SubState': 'dead', 'MainPID': '0'}
CHILDREN = []
DUMMY_PID = int(Path('/proc/sys/kernel/pid_max').read_text()) + 100


def plan():
    return {'schema': 1, 'kind': 'pureline-validation-admission-v1', 'source': 'a' * 40,
            'runtime_manifest': 'b' * 64, 'config_sha256': 'c' * 64,
            'harness_files': {name: 'd' * 64 for name in va.SOURCE_FILES},
            'production': {'pid': 10, 'start_ticks': 100, 'restarts': 3, 'memory_max_bytes': 2 * va.GIB},
            'host_epoch': {'boot_id': va.boot_id(), 'oom_kill': 10},
            'limits': dict(va.LIMITS), 'targets': ['wikipedia'],
            'output': '/mnt/development/projects/pureline-webkit-filtered-20261129-99',
            'disk_budget': {'stage_bytes': 8 * va.MIB, 'retained_bytes': 64 * va.MIB,
                            'root_write_bytes': va.MIB, 'floor_bytes': 256 * va.MIB},
            'preflight_seconds': 60, 'max_elapsed_seconds': 900}


def sample(p, at=0, available=None):
    production = {**p['production'], 'memory_current_bytes': 512 * va.MIB}
    required = 1536 * va.MIB + 2 * va.GIB + 1536 * va.MIB + 64 * va.MIB
    host = {'monotonic': at, 'mem_available_bytes': required if available is None else available,
            'memory_psi': {'full': {'avg10': 0}}}
    return {'host': host, 'boot_id': p['host_epoch']['boot_id'], 'oom_kill': 10,
            'production': production, 'validation_current_bytes': 0,
            'development_free_bytes': 328 * va.MIB, 'root_free_bytes': 257 * va.MIB, 'owned_bytes': 0}


class AdmissionControls(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix='pureline-admission-control-', dir='/run'))
        self.root = Path(self.temp)
        self.directory = self.root / 'lease'; self.directory.mkdir(mode=0o700)
        self.lock = self.directory / 'lease.lock'; self.lock.touch(mode=0o600)
        self.cgroup = self.root / 'cgroup'; self.cgroup.mkdir()
        self.enterContext(patch.object(va, 'LEASE_DIR', self.directory))
        self.enterContext(patch.object(va, 'CGROUP_ROOT', self.cgroup))
        self.p = plan()
        self.leases = []
        self.children = []
        self.show = lambda name: dict(ABSENT)
        self.generation = 'wkfull29-99-wikipedia'

    def tearDown(self):
        for child, receipt in self.children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=3)
            receipt['returncode'] = child.returncode
            receipt['pid_absent'] = not (Path('/proc') / str(child.pid)).exists()
            self.assertTrue(receipt['pid_absent'])
        for lease in self.leases:
            lease.close()

    def refused(self, call):
        with self.assertRaises((ValueError, OSError, RuntimeError, SystemExit)):
            call()

    def lease(self):
        value = va.Lease(self.p, show=self.show, verify=lambda p: None)
        self.leases.append(value)
        return value

    def admitted(self):
        lease = self.lease()
        guard = va.AdmissionGuard(self.p)
        for at in range(61): self.assertIsNone(guard.evaluate(sample(self.p, at)))
        lease.admit(guard)
        return lease

    def begun(self, acknowledge=False):
        lease = self.admitted()
        lease.begin(self.generation, show=self.show)
        if acknowledge:
            lease.acknowledge_start(hg.OwnedUnit('pureline-acceptance-' + self.generation + '.service',
                                               DUMMY_PID, 77, 'validation-v1'))
        return lease

    def child(self, code, arguments=(), pass_fds=()):
        child = subprocess.Popen([sys.executable, '-c', code, *map(str, arguments)], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 close_fds=True, pass_fds=pass_fds)
        receipt = {'pid': child.pid, 'scope': self._testMethodName}
        try: receipt['start_ticks'] = hg.process_start_ticks(child.pid)
        except FileNotFoundError: receipt['already_exited_before_start_read'] = True
        self.children.append((child, receipt)); CHILDREN.append(receipt)
        return child

    def inherited_child(self, lease, *, fd=None, source=None, manifest=None, plan_digest=None):
        fd = lease.fd if fd is None else fd
        code = ("import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
                "import validation_admission as v;v.LEASE_DIR=Path(sys.argv[2]);v.verify_source=lambda p:None;"
                "p=v.inherited_lease(int(sys.argv[3]),sys.argv[4],generation=sys.argv[5],source=sys.argv[6],runtime_manifest=sys.argv[7]);print('verified')")
        args = (str(Path(__file__).parent), self.directory, fd, plan_digest or va.digest(self.p),
                self.generation, source or self.p['source'], manifest or self.p['runtime_manifest'])
        passed = (fd,) if fd < 100000 else ()
        child = self.child(code, args, passed)
        stdout, stderr = child.communicate(timeout=4)
        return child.returncode, stdout, stderr

    def installed(self):
        source = self.root / 'source'
        templates = source / 'tools/wireguard-lab/units'; templates.mkdir(parents=True)
        installed = self.root / 'installed'; installed.mkdir()
        for name in ('pureline.slice', 'pureline-validation.slice'):
            data = (Path(__file__).parent / 'units' / name).read_bytes()
            (templates / name).write_bytes(data)
            (installed / name).write_bytes(data); (installed / name).chmod(0o644)
        self.enterContext(patch.object(va, 'SOURCE_ROOT', source))
        self.enterContext(patch.object(va, 'SLICE_INSTALL_ROOT', installed))
        rows = {}
        for name, group in (('pureline.slice', '/pureline.slice'), ('pureline-validation.slice', va.SLICE_GROUP)):
            rows[name] = {'LoadState': 'loaded', 'ActiveState': 'active', 'ControlGroup': group,
                'FragmentPath': str(installed / name), 'DropInPaths': '', 'Transient': 'no',
                'CPUQuotaPerSecUSec': '1.500000s', 'MemoryHigh': str(1536 * va.MIB),
                'MemoryMax': str(2 * va.GIB), 'MemorySwapMax': '0', 'TasksMax': '128', 'MemoryCurrent': '0'}
        return installed, rows

    def test_01_lease_exclusive_live_owner(self):
        lease = self.lease()
        self.assertEqual(lease.record['owner'], va.process_identity(os.getpid()))
        self.assertIn('FLOCK', Path('/proc/self/fdinfo/' + str(lease.fd)).read_text())
        self.refused(self.lease)
        lease.release()
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try: self.assertEqual(va.read_record(fd)['state'], 'released')
        finally: os.close(fd)

    def test_02_concurrent_second_holder_refused(self):
        lease = self.lease()
        code = "import os,sys,fcntl;f=os.open(sys.argv[1],os.O_RDWR)\ntry:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);print('unsafe')\nexcept BlockingIOError:print('refused')"
        child = self.child(code, (self.lock,))
        out, err = child.communicate(timeout=3)
        self.assertEqual((child.returncode, out.strip(), err), (0, 'refused', ''))
        lease.release()

    def test_03_shared_fd_lifetime_retained_until_child_close(self):
        lease = self.lease()
        child = self.child("import sys;print('holding',flush=True);sys.stdin.read(1)", pass_fds=(lease.fd,))
        self.assertEqual(child.stdout.readline().strip(), 'holding')
        lease.release()
        self.refused(self.lease)
        child.communicate(input='x', timeout=3)
        second = self.lease(); second.release()

    def test_04_fixed_inode_survives_releases(self):
        before = self.lock.stat().st_ino
        for _ in range(2): self.lease().release()
        self.assertEqual(self.lock.stat().st_ino, before)
        self.assertEqual(self.lock.stat().st_nlink, 1)

    def test_05_symlink_directory_refused(self):
        link = self.root / 'link'; link.symlink_to(self.directory, target_is_directory=True)
        with patch.object(va, 'LEASE_DIR', link): self.refused(self.lease)

    def test_06_symlink_lock_refused(self):
        self.lock.rename(self.directory / 'original')
        self.lock.symlink_to(self.directory / 'original')
        self.refused(self.lease)

    def test_07_unexpected_owner_or_mode_refused(self):
        for mode, uid, gid in ((0o640, 0, 0), (0o600, 12345, 0), (0o600, 0, 12345)):
            self.lock.chmod(mode); os.chown(self.lock, uid, gid)
            self.refused(self.lease)
        os.chown(self.lock, 0, 0); self.lock.chmod(0o600)
        self.directory.chmod(0o750); self.refused(self.lease)

    def test_08_hardlinked_or_nonregular_lock_refused(self):
        linked = self.directory / 'other'; os.link(self.lock, linked)
        self.refused(self.lease)
        linked.unlink(); self.lock.unlink(); self.lock.mkdir(mode=0o600)
        self.refused(self.lease)

    def test_09_replaced_lock_inode_refused(self):
        lease = self.lease()
        self.lock.rename(self.directory / 'old-inode')
        self.lock.touch(mode=0o600)
        self.refused(lease.check)
        # Establish an independent good baseline before testing the directory:
        # otherwise the earlier lock mismatch alone would explain the refusal.
        self.lock.unlink(); (self.directory / 'old-inode').rename(self.lock)
        lease.check()
        self.directory.rename(self.root / 'replaced-directory')
        self.directory.mkdir(mode=0o700); self.lock.touch(mode=0o600)
        self.refused(lease.check)

    def test_10_lease_record_tamper_or_unrecognized_fields_refused(self):
        lease = self.lease()
        for change in ('extra', 'plan', 'completed'):
            record = copy.deepcopy(lease.record)
            if change == 'extra': record['unexpected'] = 'value'
            if change == 'plan': record['plan']['runtime_manifest'] = 'e' * 64
            if change == 'completed': record['completed'] = [{'unexpected': True}]
            va.write_record(lease.directory_fd, record)
            self.refused(lease.check)
        va.write_record(lease.directory_fd, lease.record)
        from unittest.mock import MagicMock
        handle = MagicMock(); handle.read.return_value = b'x' * 32769
        opened = MagicMock(); opened.__enter__.return_value = handle
        with patch.object(Path, 'open', return_value=opened):
            self.refused(lambda: va.read_plan('/oversized-fixture', 'a' * 64))
        handle.read.assert_called_once_with(32769)

    def test_11_inherited_lease_source_manifest_mismatch_refused(self):
        lease = self.begun()
        self.assertEqual(self.inherited_child(lease)[:2], (0, 'verified\n'))
        for kwargs in ({'source': 'e' * 40}, {'manifest': 'e' * 64}, {'plan_digest': 'e' * 64}):
            self.assertNotEqual(self.inherited_child(lease, **kwargs)[0], 0)

    def test_12_inherited_lease_parent_pid_start_boot_mismatch_refused(self):
        lease = self.begun()
        for field, value in (('pid', os.getpid() + 1000000), ('start_ticks', 1), ('boot_id', '0' * 8 + '-0000-0000-0000-' + '0' * 12)):
            modified = copy.deepcopy(lease.record); modified['owner'][field] = value
            va.write_record(lease.directory_fd, modified)
            self.assertNotEqual(self.inherited_child(lease)[0], 0)
        va.write_record(lease.directory_fd, lease.record)

    def test_13_missing_or_unlocked_inherited_fd_refused(self):
        lease = self.begun()
        self.assertNotEqual(self.inherited_child(lease, fd=1000000)[0], 0)
        fd = os.open(self.lock, os.O_RDWR | os.O_CLOEXEC)
        try: self.assertNotEqual(self.inherited_child(lease, fd=fd)[0], 0)
        finally: os.close(fd)

    def test_14_launch_intent_saved_before_spawn(self):
        lease = self.admitted()
        intent = lease.begin(self.generation, show=self.show)
        events = []
        def fake_spawn():
            persisted = va.read_record(lease.directory_fd)
            self.assertEqual(persisted['intent'], intent)
            self.assertIsNone(persisted['launch'])
            events.append('spawn')
        fake_spawn(); self.assertEqual(events, ['spawn'])
        mac = self.root / 'mac'; (mac / 'logs').mkdir(parents=True)
        token = 'e' * 64
        fake_identity = self.mac_identity(DUMMY_PID, 'python3 -')
        with patch.object(mt, 'ROOT', mac), patch.object(mt, 'identity', return_value=fake_identity), \
             patch.object(mt, 'owned_state', return_value='absent'), patch.object(mt.subprocess, 'Popen', side_effect=AssertionError('late child forbidden')):
            with contextlib.redirect_stdout(io.StringIO()): mt.main('prepare', self.generation, token)
            with contextlib.redirect_stdout(io.StringIO()) as out: mt.main('stop', self.generation, token)
            stopped = json.loads(out.getvalue()); self.assertFalse(stopped['all_owned_absent'])
            self.assertEqual(stopped['unknown_expected_launchers'], ['transport'])
            self.refused(lambda: mt.main('start', self.generation, token))
            self.refused(lambda: mt.start_browser(['/dummy'], self.generation, token))
            self.assertTrue(mt.paths(self.generation, token)[2].exists())

    def test_15_stale_unclean_intent_blocks_even_if_owner_dead(self):
        lease = self.begun()
        record = copy.deepcopy(lease.record); record['owner']['pid'] = 99999999
        va.write_record(lease.directory_fd, record); lease.close()
        self.refused(self.lease)

    def test_16_surviving_unit_or_cgroup_blocks_reacquire(self):
        lease = self.begun(True)
        intent = copy.deepcopy(lease.record['intent'])
        lease.finish_phase([DUMMY_PID], show=self.show, mac_absent=True); lease.release()
        with patch.object(self, 'show', lambda n: {**ABSENT, 'LoadState': 'loaded'}): self.refused(self.lease)
        group = self.cgroup / intent['group'].lstrip('/'); group.mkdir(parents=True)
        self.refused(self.lease)

    def test_17_unknown_start_outcome_requires_manual_reconciliation(self):
        lease = self.begun()
        self.refused(lambda: lease.finish_phase([], show=self.show, mac_absent=True))
        self.refused(lease.release)
        self.assertIsNotNone(va.read_record(lease.directory_fd)['intent'])
        mac = self.root / 'mac'; (mac / 'logs').mkdir(parents=True)
        token = 'e' * 64
        with patch.object(mt, 'ROOT', mac), patch.object(mt.subprocess, 'Popen', side_effect=AssertionError('late child forbidden')):
            with contextlib.redirect_stdout(io.StringIO()) as out: mt.main('stop', self.generation, token)
            stopped = json.loads(out.getvalue()); self.assertFalse(stopped['all_owned_absent'])
            self.assertTrue(stopped['future_spawn_prevented'])
            self.refused(lambda: mt.main('prepare', self.generation, token))
            self.assertTrue(mt.paths(self.generation, token)[2].exists())

    def test_18_clean_release_requires_unit_cgroup_pid_absence(self):
        lease = self.begun(True)
        group = self.cgroup / lease.record['intent']['group'].lstrip('/'); group.mkdir(parents=True)
        self.refused(lambda: lease.finish_phase([DUMMY_PID], show=self.show, mac_absent=True))
        group.rmdir()
        self.refused(lambda: lease.finish_phase([DUMMY_PID, os.getpid()], show=self.show, mac_absent=True))
        self.refused(lambda: lease.finish_phase([], show=self.show, mac_absent=True))
        self.refused(lambda: lease.finish_phase([DUMMY_PID], show=self.show, mac_absent=False))
        lease.finish_phase([DUMMY_PID], show=self.show, mac_absent=True)
        self.assertIsNone(lease.record['intent'])
        lease.release()

    def test_19_guard_failure_retained_after_successful_cleanup(self):
        lease = self.begun(True)
        lease.note_guard('production-incarnation-changed')
        lease.finish_phase([DUMMY_PID], show=self.show, mac_absent=True); lease.release()
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try: record = va.read_record(fd)
        finally: os.close(fd)
        self.assertEqual(record['state'], 'released')
        self.assertEqual(record['guard_failure'], 'production-incarnation-changed')
        retained = self.directory / va.terminal_name(record)
        original = retained.read_bytes()
        self.p['output'] = self.p['output'].removesuffix('-99') + '-98'
        self.lease().release()
        self.assertEqual(retained.read_bytes(), original)

    def test_20_repeated_cleanup_idempotent_and_no_second_release_fault(self):
        unit = hg.OwnedUnit('pureline-acceptance-' + self.generation + '.service', DUMMY_PID, 77, 'validation-v1')
        for _ in range(2): self.assertFalse(unit.stop(snapshot=self.show)['stop_requested'])
        lease = self.begun(True)
        lease.finish_phase([DUMMY_PID], show=self.show, mac_absent=True)
        lease.release(); lease.release()
        self.assertEqual(len(lease.record['completed']), 1)

    def test_21_host_budget_exact_boundary_accepted(self):
        self.assertIsNone(va.AdmissionGuard(self.p).evaluate(sample(self.p)))

    def test_22_host_budget_shortfall_or_nonfinite_limit_refused(self):
        row = sample(self.p); row['host']['mem_available_bytes'] -= 1
        self.assertEqual(va.AdmissionGuard(self.p).evaluate(row), 'aggregate-memory-reserve-shortfall')
        for value in (float('nan'), float('inf'), '2147483648', True):
            modified = copy.deepcopy(self.p); modified['limits']['memory_max_bytes'] = value
            self.refused(lambda: va.validate_plan(modified))

    def test_23_disk_floor_and_output_budget_refused(self):
        for key, value, reason in (
            ('development_free_bytes', 328 * va.MIB - 1, 'development-disk-budget-shortfall'),
            ('root_free_bytes', 257 * va.MIB - 1, 'root-disk-budget-shortfall'),
            ('owned_bytes', 72 * va.MIB + 1, 'declared-output-budget-exceeded')):
            row = sample(self.p); row[key] = value
            self.assertEqual(va.AdmissionGuard(self.p).evaluate(row), reason)
        row = sample(self.p); row.update(owned_bytes=72 * va.MIB, development_free_bytes=256 * va.MIB)
        self.assertIsNone(va.AdmissionGuard(self.p).evaluate(row))

    def test_24_preflight_duration_and_sampling_gap_enforced(self):
        guard = va.AdmissionGuard(self.p)
        for at in range(60): self.assertIsNone(guard.evaluate(sample(self.p, at)))
        self.assertFalse(guard.ready()); guard.evaluate(sample(self.p, 60)); self.assertTrue(guard.ready())
        failed = va.AdmissionGuard(self.p); failed.evaluate(sample(self.p, 0))
        self.assertEqual(failed.evaluate(sample(self.p, 6)), 'host-sampling-gap')
        self.assertFalse(failed.ready())
        lease = self.lease(); self.refused(lambda: lease.admit(failed))

    def test_25_production_pid_change_sticky(self):
        guard = va.AdmissionGuard(self.p); changed = sample(self.p); changed['production']['pid'] += 1
        self.assertEqual(guard.evaluate(changed), 'production-incarnation-changed')
        self.assertEqual(guard.evaluate(sample(self.p, 1)), 'production-incarnation-changed')

    def test_26_production_start_or_restart_change_sticky(self):
        for field in ('start_ticks', 'restarts'):
            guard = va.AdmissionGuard(self.p); changed = sample(self.p); changed['production'][field] += 1
            self.assertEqual(guard.evaluate(changed), 'production-incarnation-changed')
            self.assertEqual(guard.evaluate(sample(self.p, 1)), 'production-incarnation-changed')

    def test_27_boot_change_or_host_oom_increment_sticky(self):
        for field, value, reason in (('boot_id', 'changed', 'host-boot-changed'), ('oom_kill', 11, 'host-oom-counter-changed')):
            guard = va.AdmissionGuard(self.p); changed = sample(self.p); changed[field] = value
            self.assertEqual(guard.evaluate(changed), reason)
            self.assertEqual(guard.evaluate(sample(self.p, 1)), reason)

    def test_28_malformed_or_decreasing_counter_refused(self):
        for value, reason in ((-1, 'admission-observation-invalid'), ('10', 'admission-observation-invalid'), (9, 'host-oom-counter-changed')):
            row = sample(self.p); row['oom_kill'] = value
            self.assertEqual(va.AdmissionGuard(self.p).evaluate(row), reason)
        row = sample(self.p); row['production']['memory_current_bytes'] = 'infinity'
        self.assertEqual(va.AdmissionGuard(self.p).evaluate(row), 'admission-observation-invalid')

    def test_29_exact_validation_slice_and_source_caps_accepted(self):
        _, rows = self.installed(); calls = []
        def show(name, fields): calls.append(name); return rows[name]
        self.assertEqual(va.require_installed_slices(show=show), rows)
        self.assertEqual(calls, ['pureline.slice', 'pureline-validation.slice'])

    def test_30_missing_misconfigured_or_wrong_owner_installed_slice_refused(self):
        installed, rows = self.installed(); path = installed / 'pureline-validation.slice'; original = path.read_bytes()
        read = lambda: va.require_installed_slices(show=lambda name, fields: rows[name])
        path.unlink(); self.refused(read); path.write_bytes(original); path.chmod(0o644)
        path.chmod(0o666); self.refused(read); path.chmod(0o644)
        os.chown(path, 12345, 0); self.refused(read); os.chown(path, 0, 0)
        path.write_bytes(original + b'#different\n'); self.refused(read); path.write_bytes(original)
        for key, value in (('MemorySwapMax', '1'), ('ActiveState', 'inactive'), ('DropInPaths', '/unreviewed.conf')):
            old = rows['pureline-validation.slice'][key]; rows['pureline-validation.slice'][key] = value
            self.refused(read); rows['pureline-validation.slice'][key] = old

    def test_31_wrong_slice_parent_cgroup_refused(self):
        _, rows = self.installed()
        for name, value in (('pureline.slice', '/system.slice/pureline.slice'),
                            ('pureline-validation.slice', '/system.slice/pureline-validation.slice')):
            old = rows[name]['ControlGroup']; rows[name]['ControlGroup'] = value
            self.refused(lambda: va.require_installed_slices(show=lambda n, f: rows[n]))
            rows[name]['ControlGroup'] = old
        parent = self.cgroup / 'pureline.slice'; child = parent / 'pureline-validation.slice'
        child.mkdir(parents=True)
        for directory in (parent, child): (directory / 'cgroup.procs').write_text('')
        self.assertTrue(va.require_slice_members())
        other = child / 'unreviewed.service'; other.mkdir()
        self.refused(va.require_slice_members); other.rmdir()
        (child / 'cgroup.procs').write_text('123\n'); self.refused(va.require_slice_members)
        (child / 'cgroup.procs').write_text('')
        own = child / self.phase()['unit']; own.mkdir()
        self.assertTrue(va.require_slice_members(self.phase()['unit']))
        self.refused(va.require_slice_members)
        (parent / 'foreign.slice').mkdir()
        self.refused(lambda: va.require_slice_members(self.phase()['unit']))

    def test_32_production_or_other_unit_cleanup_refused(self):
        self.refused(lambda: hg.OwnedUnit('pureline-poc.service', 1, 1).stop(snapshot=self.show))
        phase = self.phase(); phase['unit'] = 'pureline-acceptance-other.service'
        self.refused(lambda: hg.OwnedUnit.capture(phase, 'b' * 64, 'a' * 40, topology='validation-v1', snapshot=lambda n: self.active()))
        row = self.mac_identity(123, 'frozen-command')
        for start, command, group in (('changed', 'frozen-command', 123), ('frozen-start', 'changed', 123), ('frozen-start', 'frozen-command', 1)):
            self.refused(lambda: mt.matches(row, read=lambda pid, field: {'lstart': start, 'command': command, 'pid': '123'}[field], group=lambda pid: group))
        for code, stdout, stderr, exists in ((0, '', '', False), (1, '', '', True), (1, '', 'denied', False), (2, '', '', False)):
            response = types.SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)
            self.refused(lambda: mt.ps(123, 'pid', invoke=lambda *a, **k: response, exists=lambda pid: exists))
        response = types.SimpleNamespace(returncode=1, stdout='', stderr='')
        self.assertIsNone(mt.ps(123, 'pid', invoke=lambda *a, **k: response, exists=lambda pid: False))
        sent = []
        with patch.object(mt, 'matches', side_effect=[True, ValueError('identity changed')]), \
             patch.object(mt.os, 'killpg', side_effect=lambda pid, sig: sent.append((pid, sig))):
            self.assertTrue(mt.signal_owned(row, mt.signal.SIGTERM, whole_group=True))
            self.refused(lambda: mt.signal_owned(row, mt.signal.SIGKILL, whole_group=True))
        self.assertEqual(sent, [(123, mt.signal.SIGTERM)])
        with patch.object(mt, 'owned_state', side_effect=['zombie', 'zombie', 'absent', 'absent']), \
             patch.object(mt, 'signal_owned', side_effect=AssertionError('zombie is not signalled')), patch.object(mt.time, 'sleep'):
            self.assertTrue(mt.stop_owned(row)['owned_pid_absent'])
        self.mac_cleanup_controls()

    def mac_identity(self, pid, command):
        start = 'frozen-start'
        return {'pid': pid, 'start': start, 'command': command, 'process_group': pid,
                'identity_sha256': hashlib.sha256((start + '\n' + command + '\n' + str(pid)).encode()).hexdigest()}

    def mac_cleanup_controls(self):
        mac = self.root / 'mac'; (mac / 'logs').mkdir(parents=True)
        token = 'e' * 64
        record = {'schema': 2, 'phase': self.generation, 'token': token, 'state': 'complete',
            'launchers': {'prepare': self.mac_identity(DUMMY_PID - 1, 'python3 -'),
                          'transport': self.mac_identity(DUMMY_PID, 'python3 -'),
                          'browser': self.mac_identity(DUMMY_PID + 1, 'python3 -')},
            'processes': {'relay': self.mac_identity(DUMMY_PID + 2, 'python3 ' + str(mac / 'datagram_relay.py') + ' mac --tcp-port 18723 --udp-port 18721'),
                          'proxy': self.mac_identity(DUMMY_PID + 3, str(mac / 'pureline-wg-proxy') + ' --config ' + str(mac / 'client.secret.json') + ' --listen 127.0.0.1:18720'),
                          'browser': self.mac_identity(DUMMY_PID + 4, mt.WK + '/PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab --mode browse --receipt ' + mt.WK + '/browse-wkfull29990.json --manifest ' + 'b' * 64)},
            'pending': None, 'transport_expected': True, 'browser_expected': True}
        calls = []
        def stop(row, **kwargs):
            calls.append(row['pid'])
            if row['pid'] == DUMMY_PID + 4: raise RuntimeError('injected browser stop failure')
            return {'pid': row['pid'], 'owned_pid_absent': True}
        with patch.object(mt, 'ROOT', mac), patch.object(mt, 'stop_owned', side_effect=stop):
            path, lock, marker = mt.paths(self.generation, token)
            lock.touch(mode=0o600); mt.write_record(path, record)
            with contextlib.redirect_stdout(io.StringIO()) as out: mt.main('stop', self.generation, token)
            result = json.loads(out.getvalue())
            self.assertFalse(result['all_owned_absent'])
            self.assertIn('browser', result['errors'])
            self.assertEqual(calls[-3:], [DUMMY_PID + 4, DUMMY_PID + 2, DUMMY_PID + 3])
            first_child = next(i for i, pid in enumerate(calls) if pid >= DUMMY_PID + 2)
            self.assertTrue(all(pid in {DUMMY_PID - 1, DUMMY_PID, DUMMY_PID + 1} for pid in calls[:first_child]))
            self.assertTrue(marker.exists())
        # A durable browser dispatch expectation is not acknowledgement of its
        # launcher or child; clean known transports, but retain unknown failure.
        missing = copy.deepcopy(record)
        del missing['launchers']['browser']; del missing['processes']['browser']
        clean_calls = []
        def clean(row, **kwargs):
            clean_calls.append(row['pid']); return {'pid': row['pid'], 'owned_pid_absent': True}
        with patch.object(mt, 'ROOT', mac), patch.object(mt, 'stop_owned', side_effect=clean):
            mt.write_record(path, missing)
            with contextlib.redirect_stdout(io.StringIO()) as out: mt.main('stop', self.generation, token)
            unknown = json.loads(out.getvalue())
            self.assertFalse(unknown['all_owned_absent']); self.assertFalse(unknown['browser_absent'])
            self.assertEqual(unknown['unknown_expected_launchers'], ['browser'])
            self.assertIn(DUMMY_PID + 2, clean_calls); self.assertIn(DUMMY_PID + 3, clean_calls)
            mt.write_record(path, record)
            with contextlib.redirect_stdout(io.StringIO()) as out: mt.main('stop', self.generation, token)
            complete = json.loads(out.getvalue()); self.assertTrue(complete['all_owned_absent'])

    def phase(self):
        intent = va.phase_intent(self.p, self.generation)
        return {'generation': self.generation, 'unit': intent['unit'], 'phase': intent['phase'],
                'runtime': intent['phase'] + '/runtime', 'kind': 'candidate', 'base_port': 18720,
                'http3_mode': 'tcp', 'runtime_manifest': 'b' * 64, 'source': 'a' * 40, 'guard_topology': 'validation-v1'}

    def active(self):
        unit = self.phase()['unit']
        return {'MainPID': str(DUMMY_PID), 'ActiveState': 'active', 'ControlGroup': va.SLICE_GROUP + '/' + unit,
                'FragmentPath': '/run/systemd/transient/' + unit}

    def test_33_owned_unit_pid_reuse_or_fragment_change_refused(self):
        unit = hg.OwnedUnit(self.phase()['unit'], DUMMY_PID, 77, 'validation-v1')
        calls = []
        for pid, ticks, fragment in ((str(DUMMY_PID), 78, '/run/systemd/transient/' + unit.name),
                                      (str(DUMMY_PID + 1), 77, '/run/systemd/transient/' + unit.name),
                                      (str(DUMMY_PID), 77, '/etc/systemd/system/unowned.service')):
            state = {**self.active(), 'MainPID': pid, 'FragmentPath': fragment}
            self.refused(lambda: unit.stop(snapshot=lambda name: state, start_ticks=lambda pid: ticks,
                                           invoke=lambda *a, **k: calls.append(a)))
        self.assertEqual(calls, [])
        self.assertTrue(unit.verify_running(self.active(), start_ticks=lambda pid: 77))
        self.refused(lambda: unit.verify_running(self.active(), start_ticks=lambda pid: 78))
        self.refused(lambda: unit.verify_running({**self.active(), 'ActiveState': 'inactive'}, start_ticks=lambda pid: 77))
        self.assertTrue(unit.verify_after_stop(dict(ABSENT)))
        self.refused(lambda: unit.verify_after_stop(self.active()))

    def test_34_historical_topology_separate_from_admitted_path(self):
        state = self.active(); state['ControlGroup'] = '/system.slice/' + self.phase()['unit']
        self.refused(lambda: hg.OwnedUnit.capture(self.phase(), 'b' * 64, 'a' * 40, topology='validation-v1', snapshot=lambda n: state))
        old = hg.OwnedUnit.capture(self.phase(), 'b' * 64, 'a' * 40, topology='legacy-system-slice',
                                   snapshot=lambda n: state, start_ticks=lambda pid: 77)
        self.assertEqual(old.topology, 'legacy-system-slice')
        self.assertNotEqual(hg.expected_group(old.name, old.topology), hg.expected_group(old.name, 'validation-v1'))

    def test_35_admitted_startup_argv_bound_and_no_stop_owned(self):
        args = types.SimpleNamespace(admission_fd=5, admission_plan_sha256=va.digest(self.p), generation=self.generation)
        argv = ['systemd-run', '--quiet', '--collect', '--slice=pureline-validation.slice', '--unit', self.phase()['unit'],
                '--uid=chatgpt-agent', '--gid=chatgpt-agent', '--property=CPUQuota=150%', '--property=CPUWeight=1000',
                '--property=MemoryMax=2G', '--property=MemoryHigh=1536M', '--property=MemorySwapMax=0', '--property=TasksMax=128', '/dummy']
        calls = []
        with patch.object(lab_phase, 'inherited_lease', return_value=self.p), patch.object(lab_phase, 'require_installed_slices'), \
             patch.object(lab_phase, 'stop_owned', side_effect=AssertionError('broad cleanup forbidden')):
            lab_phase.launch_admitted(args, 'a' * 40, 'b' * 64, argv, invoke=lambda a, **k: calls.append((a, k)))
            self.refused(lambda: lab_phase.launch_admitted(args, 'a' * 40, 'b' * 64, argv + ['--property=MemoryMax=3G'], invoke=lambda *a, **k: calls.append(a)))
        self.assertEqual(len(calls), 1); self.assertTrue(calls[0][1]['close_fds'])
        generated = va.phase_start_arguments(self.p, self.generation, 5)
        self.assertIn('--admission-fd', generated); self.assertIn(va.digest(self.p), generated)

    def test_36_protocol_requires_lease_and_unadapted_launcher_fails_before_spawn(self):
        with patch.object(sys, 'argv', ['lab_phase.py', 'candidate', self.generation]), \
             patch.object(subprocess, 'run', side_effect=AssertionError('no child before lease')), \
             patch.object(subprocess, 'check_output', side_effect=AssertionError('no git before lease')):
            self.refused(lab_phase.main)
        module = types.ModuleType('probe_embedded_routing')
        module.cache_rows = module.mac_source = lambda *a: self.fail('unadapted browser started')
        with patch.dict(sys.modules, {'probe_embedded_routing': module}):
            driver = importlib.import_module('run_filtered_webkit')
        with patch.object(subprocess, 'Popen', side_effect=AssertionError('no child before lease')):
            with self.assertRaisesRegex(RuntimeError, 'reviewed validation admission plan required'):
                driver.execute(self.p['source'], Path(self.p['output']), self.p['targets'], 'correctness-diagnostic')
        actions = []
        def broken_reap(): actions.append('local'); raise ProcessLookupError('injected poll-signal race')
        rows, failures = driver.cleanup_layers([('local', broken_reap), ('native', lambda: actions.append('native')),
                                               ('oracle', lambda: actions.append('oracle')), ('lease', lambda: actions.append('lease'))])
        self.assertEqual(actions, ['local', 'native', 'oracle', 'lease'])
        self.assertEqual(failures, {'local': 'owned-cleanup-unproved'})


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AdmissionControls)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'schema': 1, 'tests_run': result.testsRun, 'passed': result.wasSuccessful(),
              'failures': [{'case': str(case), 'traceback': trace} for case, trace in result.failures],
              'errors': [{'case': str(case), 'traceback': trace} for case, trace in result.errors],
              'dummy_children': CHILDREN, 'real_systemd_calls': 0, 'actual_slice_installed': False,
              'model_calls': 0, 'network_requests': 0}
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() else 1)
