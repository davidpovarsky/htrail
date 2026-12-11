"""One fixed local run with an independent process-group deadline and receipt."""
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
    cap(192 * MIB, 10)  # Parent drops to64MiB before releasing the child barrier.
    import hashlib, json, pathlib, signal, subprocess, time, shutil
    plan_path = pathlib.Path(sys.argv[1]).resolve()
    expected_hash = sys.argv[2]
    with plan_path.open('rb') as handle: raw = handle.read(65537)
    if len(raw) > 65536 or hashlib.sha256(raw).hexdigest() != expected_hash: raise RuntimeError('local-plan-hash-mismatch')
    plan = json.loads(raw)
    folder = plan_path.parent
    for row in plan['runner_source_files']:
        if hashlib.sha256((folder / row['path']).read_bytes()).hexdigest() != row['sha256']: raise RuntimeError('local-runner-source-mismatch')
    output = pathlib.Path(plan['output'])
    if output.parent != folder or output.name != 'attempt01' or output.exists(): raise RuntimeError('fresh-fixed-local-output-required')
    if os.geteuid() != 1000: raise RuntimeError('local-real-uid-mismatch')
    if shutil.disk_usage(output.parent).free < 256 * MIB + plan['max_retained_bytes']: raise RuntimeError('local-disk-floor')
    os.sched_setaffinity(0, {plan['cpu_affinity']})
    output.mkdir(mode=0o700)
    child, known = None, []
    receipt = {'schema': 1, 'plan_sha256': expected_hash, 'scope': 'local-nonroot-synthetic-only',
               'passed': False, 'tests_started': False}
    start = time.monotonic()

    def ticks(pid):
        try: return int((pathlib.Path('/proc') / str(pid) / 'stat').read_text().rsplit(') ', 1)[1].split()[19])
        except FileNotFoundError: return None

    def members():
        rows = list(known)
        path = output / 'dummy-starts.jsonl'
        if path.exists():
            for line in path.read_text().splitlines(): rows.append(json.loads(line))
        return rows

    def signal_group(sig):
        alive = [row for row in members() if row['start_ticks'] is not None and ticks(row['pid']) == row['start_ticks']]
        if not alive: return False
        if any(os.getpgid(row['pid']) != child.pid for row in alive): raise RuntimeError('owned-local-group-changed')
        try: os.killpg(child.pid, sig)
        except ProcessLookupError:
            if any(ticks(row['pid']) == row['start_ticks'] for row in alive): raise
        return True

    try:
        env = dict(os.environ); env['PYTHONDONTWRITEBYTECODE'] = '1'; env['PYTHONNOUSERSITE'] = '1'
        with (output / 'stdout.log').open('x') as out, (output / 'stderr.log').open('x') as err:
            child = subprocess.Popen([sys.executable, str(folder / 'bootstrap.py'), 'test', str(plan_path), str(output)],
                                     stdin=subprocess.PIPE, stdout=out, stderr=err, text=True,
                                     close_fds=True, start_new_session=True, env=env)
            known.append({'pid': child.pid, 'start_ticks': ticks(child.pid)})
            if known[0]['start_ticks'] is None: raise RuntimeError('local-child-identity-unavailable')
            cap(64 * MIB, 5)
            while not (output / 'test-ready.json').exists():
                if child.poll() is not None or time.monotonic() - start > 5: raise RuntimeError('local-bootstrap-not-ready')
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
            while child.poll() is None:
                if time.monotonic() - start >= 50: raise RuntimeError('local-work-deadline')
                time.sleep(.05)
            receipt['returncode'] = child.wait()
    except Exception as exc:
        receipt['failure'] = type(exc).__name__
    finally:
        cleanup_errors = []
        if child is not None:
            if child.stdin is not None: child.stdin.close(); child.stdin = None
            for sig, grace in ((signal.SIGTERM, 2), (signal.SIGKILL, 3)):
                try:
                    if child.poll() is not None and all(ticks(row['pid']) is None for row in members()): break
                    signal_group(sig)
                    until = time.monotonic() + grace
                    while time.monotonic() < until:
                        child.poll()
                        if all(ticks(row['pid']) is None for row in members()): break
                        time.sleep(.02)
                except Exception as exc: cleanup_errors.append(type(exc).__name__)
            try: child.wait(timeout=.2)
            except Exception as exc: cleanup_errors.append(type(exc).__name__)
        rows = members()
        receipt['owned_processes'] = [{**row, 'pid_absent': ticks(row['pid']) is None} for row in rows]
        receipt['cleanup_errors'] = cleanup_errors
        receipt['all_owned_absent'] = all(row['pid_absent'] for row in receipt['owned_processes'])
        receipt['elapsed_seconds'] = time.monotonic() - start
        if (output / 'bootstrap-terminal.json').exists(): receipt['bootstrap'] = json.loads((output / 'bootstrap-terminal.json').read_text())
        child_limit_rows = []
        for path in sorted(output.glob('dummy-limits-*.json')): child_limit_rows.append(json.loads(path.read_text()))
        expected_child = {'RLIMIT_AS': [128 * MIB] * 2, 'RLIMIT_CPU': [3] * 2,
                          'RLIMIT_FSIZE': [128 * 1024] * 2, 'RLIMIT_NOFILE': [32] * 2}
        receipt['dummy_limits_verified'] = (len(child_limit_rows) == plan['max_dummy_spawns'] and
            all(row['limits'] == expected_child and row['real_identity']['euid'] == 1000 for row in child_limit_rows))
        parsed = None
        try: parsed = json.loads((output / 'stdout.log').read_text().splitlines()[-1])
        except Exception: pass
        receipt['control_summary'] = parsed
        receipt['passed'] = bool(receipt.get('returncode') == 0 and not receipt.get('failure') and not cleanup_errors and
            receipt['all_owned_absent'] and receipt['dummy_limits_verified'] and
            receipt.get('bootstrap', {}).get('actual_dummy_spawns') == plan['max_dummy_spawns'] and
            parsed and parsed.get('tests_run') == 36 and parsed.get('passed') is True)
        (output / 'watchdog-receipt.json').write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')
        print(json.dumps({'passed': receipt['passed'], 'output': str(output), 'tests_started': receipt['tests_started'],
                         'all_owned_absent': receipt['all_owned_absent'], 'elapsed_seconds': receipt['elapsed_seconds']}))
    raise SystemExit(0 if receipt['passed'] else 1)


if __name__ == '__main__': main()
