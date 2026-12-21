"""One fixed local attempt; reserve leader identity until its group is quiescent."""
import os
import resource
import sys

MIB = 1024 ** 2


def cap(memory, cpu):
    for kind, value in ((resource.RLIMIT_AS, memory), (resource.RLIMIT_CPU, cpu),
                        (resource.RLIMIT_FSIZE, 256 * 1024), (resource.RLIMIT_NOFILE, 64),
                        (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(kind, (value, value))


def main():
    cap(192 * MIB, 10)
    import ctypes, datetime, hashlib, json, pathlib, signal, subprocess, time, shutil, traceback
    plan_path, expected_hash = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2]
    with plan_path.open('rb') as handle: raw = handle.read(65537)
    if len(raw) > 65536 or hashlib.sha256(raw).hexdigest() != expected_hash: raise RuntimeError('local-plan-hash-mismatch')
    plan = json.loads(raw); folder = plan_path.parent
    for row in plan['runner_source_files']:
        if hashlib.sha256((folder / row['path']).read_bytes()).hexdigest() != row['sha256']: raise RuntimeError('local-runner-source-mismatch')
    output = pathlib.Path(plan['output'])
    if output.parent != folder or output.name != 'attempt01' or output.exists(): raise RuntimeError('fresh-fixed-local-output-required')
    if os.geteuid() != 1000: raise RuntimeError('local-real-uid-mismatch')
    if shutil.disk_usage(folder).free < 256 * MIB + plan['max_retained_bytes']: raise RuntimeError('local-disk-floor')
    os.sched_setaffinity(0, {plan['cpu_affinity']})
    output.mkdir(mode=0o700)
    child, leader, cache, issues = None, None, {}, []
    start, group_quiet, leader_reaped = time.monotonic(), False, False
    last_census_complete = False
    receipt = {'schema': 2, 'plan_sha256': expected_hash, 'scope': 'local-nonroot-synthetic-only',
               'passed': False, 'tests_started': False,
               'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat()}

    def issue(code, *, trace=False):
        if code not in [row['code'] for row in issues] and len(issues) < 16:
            row = {'code': code}
            if trace: row['bounded_traceback'] = traceback.format_exc(limit=6)[-4096:]
            issues.append(row)

    def proc(pid):
        try: fields = (pathlib.Path('/proc') / str(pid) / 'stat').read_text().rsplit(') ', 1)[1].split()
        except FileNotFoundError: return None
        return {'pid': pid, 'state': fields[0], 'parent_pid': int(fields[1]),
                'process_group': int(fields[2]), 'session': int(fields[3]), 'start_ticks': int(fields[19])}

    def remember(row, provenance):
        key = (row['pid'], row['start_ticks'])
        if key not in cache: cache[key] = {**row, 'provenance': provenance}

    def journal():
        path = output / 'dummy-starts.jsonl'
        try:
            if not path.exists(): return
            with path.open('rb') as handle: raw = handle.read(65537)
            if len(raw) > 65536: raise ValueError('bounded-child-journal-exceeded')
            for line in raw.decode().splitlines():
                try:
                    row = json.loads(line)
                    if (set(row) != {'number', 'pid', 'start_ticks', 'code_sha256', 'process_group'}
                            or type(row['number']) is not int or not 0 <= row['number'] < 11
                            or type(row['pid']) is not int or row['pid'] <= 0
                            or type(row['start_ticks']) is not int or row['start_ticks'] <= 0
                            or row['process_group'] != child.pid
                            or row['code_sha256'] not in {r['sha256'] for r in plan['dummy_programs']}):
                        raise ValueError('invalid-child-journal-row')
                    current = proc(row['pid'])
                    if current is not None and (current['start_ticks'] != row['start_ticks']
                            or current['process_group'] != child.pid or current['session'] != child.pid):
                        raise ValueError('child-journal-live-identity-mismatch')
                    remember({**row, 'session': child.pid}, 'validated-journal')
                except Exception: issue('child-journal-invalid', trace=True)
        except Exception: issue('child-journal-unreadable', trace=True)

    def census():
        nonlocal last_census_complete
        rows = []
        last_census_complete = False
        if child is None or leader is None or leader_reaped: return rows
        try:
            held = proc(child.pid)
            if held is None or any(held[k] != leader[k] for k in ('pid', 'start_ticks', 'process_group', 'session')):
                raise RuntimeError('reserved-leader-identity-lost')
            seen = 0
            for path in pathlib.Path('/proc').iterdir():
                if not path.name.isdigit(): continue
                seen += 1
                if seen > 512: raise RuntimeError('local-process-census-bound')
                row = proc(int(path.name))
                if row is None: continue
                if row['process_group'] == child.pid:
                    if row['session'] != child.pid: raise RuntimeError('owned-session-mismatch')
                    rows.append(row); remember(row, 'reserved-group-census')
            last_census_complete = True
        except Exception: issue('owned-group-census-incomplete', trace=True)
        return rows

    def leader_event():
        return os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)

    def group_signal(sig):
        held = proc(child.pid)
        if held is None or any(held[k] != leader[k] for k in ('start_ticks', 'process_group', 'session')):
            raise RuntimeError('reserved-leader-changed-before-signal')
        os.killpg(child.pid, sig)

    def reap_adopted(rows):
        for row in rows:
            if row['pid'] == child.pid or row['parent_pid'] != os.getpid(): continue
            current = proc(row['pid'])
            if current is None: continue
            if any(current[k] != row[k] for k in ('start_ticks', 'process_group', 'session')):
                issue('adopted-child-identity-changed'); continue
            try: os.waitid(os.P_PID, row['pid'], os.WEXITED | os.WNOHANG)
            except ChildProcessError: issue('adopted-child-parentage-unproved')

    try:
        # This flag affects only this unprivileged watchdog's orphan-reaping
        # role. It grants no capability and changes no UID or host setting.
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(36, 1, 0, 0, 0) != 0: raise RuntimeError('local-subreaper-refused')
        flag = ctypes.c_int()
        if libc.prctl(37, ctypes.byref(flag), 0, 0, 0) != 0 or flag.value != 1:
            raise RuntimeError('local-subreaper-readback-failed')
        receipt['subreaper_verified'] = True
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        env = dict(os.environ); env['PYTHONDONTWRITEBYTECODE'] = '1'; env['PYTHONNOUSERSITE'] = '1'
        with (output / 'stdout.log').open('x') as out, (output / 'stderr.log').open('x') as err:
            child = subprocess.Popen([sys.executable, str(folder / 'bootstrap.py'), 'test', str(plan_path), str(output)],
                                     stdin=subprocess.PIPE, stdout=out, stderr=err, text=True,
                                     close_fds=True, start_new_session=True, env=env)
            leader = proc(child.pid)
            if leader is None or leader['process_group'] != child.pid or leader['session'] != child.pid:
                raise RuntimeError('local-child-session-unproved')
            remember(leader, 'direct-child')
            cap(64 * MIB, 5)
            while not (output / 'test-ready.json').exists():
                if leader_event() is not None or time.monotonic() - start > 5: raise RuntimeError('local-bootstrap-not-ready')
                time.sleep(.02)
            ready = json.loads((output / 'test-ready.json').read_text())
            expected = {'RLIMIT_AS': [192 * MIB] * 2, 'RLIMIT_CPU': [10] * 2,
                        'RLIMIT_FSIZE': [256 * 1024] * 2, 'RLIMIT_NOFILE': [64] * 2}
            if ready['pid'] != child.pid or ready['real_identity']['euid'] != 1000 or ready['limits'] != expected:
                raise RuntimeError('local-bootstrap-limit-mismatch')
            receipt['watchdog_limits'] = {name: list(resource.getrlimit(getattr(resource, name)))
                for name in ('RLIMIT_AS', 'RLIMIT_CPU', 'RLIMIT_FSIZE', 'RLIMIT_NOFILE')}
            child.stdin.write('G'); child.stdin.close(); child.stdin = None
            receipt['tests_started'] = True
            while leader_event() is None:
                census(); journal()
                if issues: raise RuntimeError('local-supervision-observation-failed')
                if time.monotonic() - start >= 50: raise RuntimeError('local-work-deadline')
                time.sleep(.05)
    except Exception as exc:
        receipt['failure_class'] = type(exc).__name__
        allowed = {'local-subreaper-refused', 'local-subreaper-readback-failed', 'local-child-session-unproved',
                   'local-bootstrap-not-ready', 'local-bootstrap-limit-mismatch', 'local-supervision-observation-failed', 'local-work-deadline'}
        receipt['failure_code'] = str(exc) if str(exc) in allowed else 'unexpected-local-watchdog-failure'
        receipt['bounded_traceback'] = traceback.format_exc(limit=6)[-4096:]
    finally:
        if child is not None:
            if child.stdin is not None:
                try: child.stdin.close(); child.stdin = None
                except Exception: issue('local-input-close-failed', trace=True)
            if leader is not None:
                for sig, grace in ((signal.SIGTERM, 2), (signal.SIGKILL, 3)):
                    try:
                        journal(); rows = census(); reap_adopted(rows)
                        rows = census()
                        group_quiet = bool(leader_event() is not None and not [r for r in rows if r['pid'] != child.pid]
                                           and proc(child.pid) is not None and last_census_complete)
                        if group_quiet: break
                        group_signal(sig)
                        until = time.monotonic() + grace
                        while time.monotonic() < until:
                            journal(); rows = census(); reap_adopted(rows); rows = census()
                            if leader_event() is not None and not [r for r in rows if r['pid'] != child.pid] and last_census_complete:
                                group_quiet = True; break
                            time.sleep(.02)
                        if group_quiet: break
                    except Exception: issue('owned-group-cleanup-failed', trace=True)
                if group_quiet:
                    try: receipt['returncode'] = child.wait(timeout=.2); leader_reaped = True
                    except Exception: issue('reserved-leader-reap-failed', trace=True)
                else: issue('owned-group-not-quiescent')
        receipt['issues'] = issues
        receipt['group_quiet_before_leader_reap'] = group_quiet
        receipt['leader_reaped'] = leader_reaped
        def absent(pid):
            try: return proc(pid) is None
            except Exception: issue('terminal-pid-observation-failed', trace=True); return False
        receipt['owned_processes'] = [{**row, 'pid_absent': absent(row['pid'])} for row in cache.values()]
        receipt['all_owned_absent'] = bool(leader_reaped and group_quiet and all(r['pid_absent'] for r in receipt['owned_processes']))
        receipt['elapsed_seconds'] = time.monotonic() - start
        receipt['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        def bounded_json(path, bound=32768):
            try:
                with path.open('rb') as handle: value = handle.read(bound + 1)
                if len(value) > bound: raise ValueError('receipt-bound')
                return json.loads(value)
            except Exception: issue('terminal-evidence-unreadable', trace=True); return None
        terminal = bounded_json(output / 'bootstrap-terminal.json') if (output / 'bootstrap-terminal.json').exists() else None
        receipt['bootstrap'] = terminal
        limit_rows = [bounded_json(p) for p in sorted(output.glob('dummy-limits-*.json'))]
        expected_child = {'RLIMIT_AS': [128 * MIB] * 2, 'RLIMIT_CPU': [3] * 2,
                          'RLIMIT_FSIZE': [128 * 1024] * 2, 'RLIMIT_NOFILE': [32] * 2}
        receipt['dummy_limits_verified'] = (len(limit_rows) == 11 and all(isinstance(r, dict) and r.get('limits') == expected_child
            and r.get('real_identity', {}).get('euid') == 1000 for r in limit_rows))
        parsed = None
        try: parsed = json.loads((output / 'stdout.log').read_text().splitlines()[-1])
        except Exception: issue('control-summary-unavailable', trace=True)
        receipt['control_summary'] = ({k: parsed.get(k) for k in ('tests_run', 'passed', 'model_calls', 'network_requests')}
                                      if isinstance(parsed, dict) else None)
        receipt['passed'] = bool(receipt.get('returncode') == 0 and not receipt.get('failure_code') and not issues and
            receipt['all_owned_absent'] and receipt['dummy_limits_verified'] and isinstance(terminal, dict) and
            terminal.get('actual_dummy_spawns') == 11 and isinstance(parsed, dict) and parsed.get('tests_run') == 36 and parsed.get('passed') is True)
        prior = sum(p.stat().st_size for p in output.iterdir() if p.is_file())
        receipt['retained_bytes'] = prior
        for _ in range(4): receipt['retained_bytes'] = prior + len((json.dumps(receipt, sort_keys=True, indent=2) + '\n').encode())
        if receipt['retained_bytes'] > plan['max_retained_bytes']:
            receipt['passed'] = False; issue('aggregate-retained-budget-exceeded')
        for _ in range(4): receipt['retained_bytes'] = prior + len((json.dumps(receipt, sort_keys=True, indent=2) + '\n').encode())
        (output / 'watchdog-receipt.json').write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')
        print(json.dumps({'passed': receipt['passed'], 'output': str(output), 'tests_started': receipt['tests_started'],
            'all_owned_absent': receipt['all_owned_absent'], 'elapsed_seconds': receipt['elapsed_seconds'], 'retained_bytes': receipt['retained_bytes']}))
    raise SystemExit(0 if receipt['passed'] else 1)


if __name__ == '__main__': main()
