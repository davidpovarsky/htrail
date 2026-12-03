"""Fixed local test/dummy bootstrap. Importing this module runs no controls."""
import os
import resource
import sys

MIB = 1024 ** 2


def limits(memory, cpu, fsize, nofile):
    for kind, value in ((resource.RLIMIT_AS, memory), (resource.RLIMIT_CPU, cpu),
                        (resource.RLIMIT_FSIZE, fsize), (resource.RLIMIT_NOFILE, nofile),
                        (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(kind, (value, value))


def main():
    role, plan_path, output = sys.argv[1:4]
    if role not in ('test', 'dummy'): raise RuntimeError('invalid-local-role')
    limits((192 if role == 'test' else 128) * MIB, 10 if role == 'test' else 3,
           (256 if role == 'test' else 128) * 1024, 64 if role == 'test' else 32)
    sys.dont_write_bytecode = True
    import hashlib, json, pathlib, re, runpy, subprocess
    from fixture_adapter import install
    plan_path, output = pathlib.Path(plan_path), pathlib.Path(output)
    plan = json.loads(plan_path.read_text())
    subject = pathlib.Path(plan['subject_root'])
    controls = subject / 'tools/wireguard-lab/check_validation_admission.py'
    for row in plan['subject_source_files']:
        if hashlib.sha256((subject / row['path']).read_bytes()).hexdigest() != row['sha256']:
            raise RuntimeError('frozen-subject-source-mismatch')
    real = {'uid': os.getuid(), 'euid': os.geteuid(), 'gid': os.getgid()}
    if real != {'uid': 1000, 'euid': 1000, 'gid': 1000}: raise RuntimeError('unexpected-real-user')
    os.sched_setaffinity(0, {plan['cpu_affinity']})
    programs = {row['sha256']: row for row in plan['dummy_programs']}
    actual_limits = {name: list(resource.getrlimit(getattr(resource, name)))
        for name in ('RLIMIT_AS', 'RLIMIT_CPU', 'RLIMIT_FSIZE', 'RLIMIT_NOFILE')}
    if role == 'test':
        ready = {'pid': os.getpid(), 'real_identity': real, 'limits': actual_limits,
                 'affinity': sorted(os.sched_getaffinity(0))}
        ready_path = output / 'test-ready.pending'
        ready_path.write_text(json.dumps(ready, sort_keys=True) + '\n')
        os.replace(ready_path, output / 'test-ready.json')
        if sys.stdin.read(1) != 'G': raise RuntimeError('watchdog-start-barrier-refused')
    adapter = install()
    original_popen = subprocess.Popen
    children = []
    permitted_spawn = [False]

    def audit(event, args):
        if event in ('subprocess.Popen', 'os.fork', 'os.posix_spawn', 'os.posix_spawnp', 'os.system', 'os.exec'):
            if not permitted_spawn[0]: raise RuntimeError('unapproved-local-process-path')
        if event in ('socket.__new__', 'socket.connect', 'socket.connect_ex', 'socket.bind'):
            raise RuntimeError('local-control-network-refused')
    sys.addaudithook(audit)

    def bounded_popen(argv, **kwargs):
        if role != 'test' or not isinstance(argv, list) or len(argv) < 3 or argv[:2] != [sys.executable, '-c']:
            raise RuntimeError('only-frozen-dummy-programs-allowed')
        code_sha = hashlib.sha256(argv[2].encode()).hexdigest()
        if code_sha not in programs or programs[code_sha]['source'] != argv[2]: raise RuntimeError('dummy-program-not-frozen')
        kind, values = programs[code_sha]['kind'], argv[3:]
        if kind == 'flock' and (len(values) != 1 or not re.fullmatch(r'/run/pureline-admission-control-[a-z0-9_]+/lease/lease.lock', values[0])):
            raise RuntimeError('unreviewed-flock-arguments')
        if kind == 'hold' and values: raise RuntimeError('unreviewed-hold-arguments')
        if kind == 'inherit' and (len(values) != 7 or values[0] != str(controls.parent)
                or not re.fullmatch(r'/run/pureline-admission-control-[a-z0-9_]+/lease', values[1])
                or not values[2].isdigit() or not 3 <= int(values[2]) <= 1000000
                or not re.fullmatch('[a-f0-9]{64}', values[3]) or values[4] != 'wkfull29-99-wikipedia'
                or not re.fullmatch('[a-f0-9]{40}', values[5]) or not re.fullmatch('[a-f0-9]{64}', values[6])):
            raise RuntimeError('unreviewed-inheritance-arguments')
        if len(children) >= plan['max_dummy_spawns'] or any(p.poll() is None for p in children):
            raise RuntimeError('dummy-count-or-concurrency-ceiling')
        if set(kwargs) != {'stdin', 'stdout', 'stderr', 'text', 'close_fds', 'pass_fds'}:
            raise RuntimeError('unreviewed-dummy-options')
        if any(kwargs[k] != subprocess.PIPE for k in ('stdin', 'stdout', 'stderr')) or kwargs['text'] is not True or kwargs['close_fds'] is not True:
            raise RuntimeError('unreviewed-dummy-streams')
        for fd in kwargs['pass_fds']:
            if type(fd) is not int or fd < 3 or not os.readlink('/proc/self/fd/' + str(fd)).startswith('/run/pureline-admission-control-'):
                raise RuntimeError('unreviewed-dummy-descriptor')
        number = len(children)
        command = [sys.executable, str(pathlib.Path(__file__).resolve()), 'dummy', str(plan_path), str(output), str(number), code_sha, *values]
        permitted_spawn[0] = True
        try: child = original_popen(command, **kwargs)
        finally: permitted_spawn[0] = False
        children.append(child)
        ticks = int((pathlib.Path('/proc') / str(child.pid) / 'stat').read_text().rsplit(') ', 1)[1].split()[19])
        with (output / 'dummy-starts.jsonl').open('a') as handle:
            handle.write(json.dumps({'number': number, 'pid': child.pid, 'start_ticks': ticks,
                'code_sha256': code_sha, 'process_group': os.getpgid(child.pid)}) + '\n')
        return child

    subprocess.Popen = bounded_popen
    if role == 'dummy':
        number, code_sha = sys.argv[4:6]
        if not number.isdigit() or not 0 <= int(number) < plan['max_dummy_spawns'] or code_sha not in programs:
            raise RuntimeError('invalid-dummy-dispatch')
        receipt = {'pid': os.getpid(), 'parent_pid': os.getppid(), 'real_identity': real,
                   'limits': actual_limits, 'adapter': adapter, 'code_sha256': code_sha}
        (output / ('dummy-limits-' + number.zfill(2) + '.json')).write_text(json.dumps(receipt, sort_keys=True) + '\n')
        sys.argv = ['-c', *sys.argv[6:]]
        exec(compile(programs[code_sha]['source'], '<frozen-dummy>', 'exec'), {'__name__': '__main__'})
        return
    sys.path.insert(0, str(controls.parent))
    try:
        runpy.run_path(str(controls), run_name='__main__')
    finally:
        receipt = {'adapter': adapter, 'actual_dummy_spawns': len(children), 'max_dummy_concurrency': 1,
                   'dummy_pids': [p.pid for p in children], 'all_children_terminal': all(p.poll() is not None for p in children)}
        (output / 'bootstrap-terminal.json').write_text(json.dumps(receipt, sort_keys=True) + '\n')


if __name__ == '__main__': main()
