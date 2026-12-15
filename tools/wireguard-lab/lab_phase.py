"""Start a uniquely identified, resource-limited isolated acceptance phase.

Run as Oracle root. Never touches production service, peer or CA material.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import subprocess
import time

from validation_admission import inherited_lease, require_installed_slices

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
LAB = Path('/mnt/development/projects/pureline-acceptance-lab-20261128')
BASE_PORT = 18720
V6 = Path('/srv/pureline-poc/releases/20261127-wireguard-header-bounded-v6')
PYTHON = '/srv/pureline-poc/.venv/bin/python'
MITM = '/srv/pureline-poc/.venv/bin/mitmdump'

def launch_admitted(args, source_head, identity, argv, *, invoke=None):
    """Last fail-closed check before the only admitted systemd start call."""
    inherited_lease(args.admission_fd, args.admission_plan_sha256,
                    generation=args.generation, source=source_head, runtime_manifest=identity)
    require_installed_slices()
    required = ['--slice=pureline-validation.slice', '--uid=chatgpt-agent', '--gid=chatgpt-agent',
                '--property=CPUQuota=150%', '--property=CPUWeight=1000', '--property=MemoryMax=2G',
                '--property=MemoryHigh=1536M', '--property=MemorySwapMax=0', '--property=TasksMax=128']
    if (argv[0] != 'systemd-run' or argv.count('--unit') != 1
            or argv[argv.index('--unit') + 1] != 'pureline-acceptance-' + args.generation + '.service'
            or any(argv.count(value) != 1 or sum(v.startswith(value.split('=')[0] + '=') for v in argv) != 1
                   for value in required[:3])
            or any(argv.count(value) != 1 or sum(v.startswith(value.rsplit('=', 1)[0] + '=') for v in argv) != 1
                   for value in required[3:])):
        raise ValueError('admitted-start-arguments-mismatch')
    (invoke or subprocess.run)(argv, check=True, timeout=20, close_fds=True)

def own_tree(path):
    user = pwd.getpwnam('chatgpt-agent')
    for entry in [path, *path.rglob('*')]:
        os.chown(entry, user.pw_uid, user.pw_gid, follow_symlinks=False)

def stop_owned():
    receipt = LAB / 'phase-current.json'
    if receipt.exists():
        previous = json.loads(receipt.read_text())
        unit = previous['unit']
        assert re.fullmatch(r'pureline-acceptance-[a-z0-9-]+\.service', unit)
        loaded = subprocess.check_output(['systemctl', 'show', unit, '--property=LoadState', '--value'], text=True).strip()
        if loaded != 'not-found':
            subprocess.run(['systemctl', 'stop', unit], check=True, timeout=30)
    # The initial unfiltered fixture control predates transient service use.
    legacy = LAB / 'no-inference-fixtures-start.json'
    if not receipt.exists() and legacy.exists():
        old = json.loads(legacy.read_text())
        pid = old.get('pid')
        proc = Path('/proc') / str(pid)
        if pid and proc.exists():
            cmd = (proc / 'cmdline').read_bytes().replace(b'\x00', b' ').decode()
            if str(LAB / 'wireguard.json') not in cmd or MITM not in cmd:
                raise RuntimeError('Refusing non-owned process')
            os.kill(pid, signal.SIGINT)
            for _ in range(100):
                if not proc.exists() or (proc/'stat').read_text().split()[2] == 'Z':
                    break
                time.sleep(.1)
            else:
                raise RuntimeError('Owned legacy proxy did not stop')

def stage_candidate(destination, *, stream_origin=False):
    source = ROOT / 'tools/filter-quality'
    destination.mkdir()
    for rel in ['downstream', 'runtime-contract.json', 'runtime_contract.py',
                'approved-ui-rasters.json', 'requirements-svg.lock']:
        p = source / rel
        if p.is_dir():
            shutil.copytree(p, destination / rel, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        else:
            shutil.copy2(p, destination / rel)
    # Existing exact SVG dependency tree is immutable and already verified.
    os.symlink(V6 / '.vendor-svg', destination / '.vendor-svg')
    for name in ['network_policy.py', 'pureline_quic_fallback.py', 'transport_diagnostics_v3.py', 'pureline_health.py', 'wireguard_lifecycle.py']:
        shutil.copy2(ROOT / 'deploy/pureline-wireguard-20261128' / name, destination / name)
    if stream_origin:
        shutil.copy2(ROOT / 'tools/wireguard-lab/lab_stream_origin.py', destination / 'lab_stream_origin.py')
    files = {str(p.relative_to(destination)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in destination.rglob('*') if p.is_file() and not p.is_symlink()}
    identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    (destination / 'runtime-manifest.json').write_text(json.dumps({'schema': 1, 'files': files, 'identity': identity}, indent=2)+'\n')
    return identity

def main():
    global LAB, BASE_PORT, ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument('kind', choices=['v6', 'candidate', 'none'])
    ap.add_argument('generation')
    ap.add_argument('--lab-root', default=str(LAB))
    ap.add_argument('--base-port',type=int,default=BASE_PORT)
    ap.add_argument('--http3-mode', choices=['tcp', 'auto'], default='tcp')
    ap.add_argument('--cpu-weight', type=int, choices=[100, 1000], default=100)
    ap.add_argument('--source-root', default=str(ROOT))
    ap.add_argument('--expected-source')
    ap.add_argument('--expected-manifest')
    ap.add_argument('--expected-config-sha256')
    ap.add_argument('--cancellation-observer', action='store_true')
    ap.add_argument('--stream-fixture-origin', action='store_true')
    ap.add_argument('--admission-fd', type=int)
    ap.add_argument('--admission-plan-sha256')
    args = ap.parse_args()
    # No unadapted caller may launch a service. Historical read-only tools can
    # still inspect their explicit old topology; they receive no startup bypass.
    if args.admission_fd is None or args.admission_plan_sha256 is None:
        raise SystemExit('Reviewed inherited validation lease required before startup')
    admitted = inherited_lease(args.admission_fd, args.admission_plan_sha256,
                               generation=args.generation, source=args.expected_source,
                               runtime_manifest=args.expected_manifest)
    if (args.kind != 'candidate' or args.source_root != str(ROOT) or args.lab_root != str(LAB)
            or args.base_port != BASE_PORT or args.http3_mode != 'tcp' or args.cpu_weight != 1000
            or args.expected_config_sha256 != admitted['config_sha256']
            or args.cancellation_observer or args.stream_fixture_origin):
        raise SystemExit('Startup arguments differ from the reviewed admission protocol')
    require_installed_slices()
    ROOT = Path(args.source_root).resolve()
    assert ROOT.as_posix() in ['/mnt/development/projects/pureline-integration-20261128',
                              '/mnt/development/projects/pureline-acceptance-final-20261128',
                              '/mnt/development/projects/pureline-service-budget-acceptance-20261129']
    LAB=Path(args.lab_root)
    assert str(LAB) in ['/mnt/development/projects/pureline-acceptance-lab-20261128',
                        '/mnt/development/projects/pureline-throughput-lab-20261128']
    BASE_PORT=args.base_port
    assert BASE_PORT in [18720,18820]
    if not re.fullmatch(r'[a-z0-9-]{1,60}', args.generation):
        raise SystemExit('Invalid generation')
    source_head = subprocess.check_output(['runuser','-u','ubuntu','--','git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    if args.expected_source and source_head != args.expected_source:
        raise SystemExit('Expected source commit mismatch')
    if args.cancellation_observer and (args.kind != 'candidate' or not args.expected_source or not args.expected_manifest):
        raise SystemExit('Observer requires a bound candidate source and manifest')
    if args.stream_fixture_origin and (args.kind != 'candidate' or not args.expected_source or not args.expected_manifest
            or str(LAB) != '/mnt/development/projects/pureline-acceptance-lab-20261128' or BASE_PORT != 18720
            or re.fullmatch(r'mime-stream-30-[0-9]{2}', args.generation) is None
            or args.http3_mode != 'tcp' or args.cancellation_observer):
        raise SystemExit('Stream origin requires its exact isolated candidate phase')
    phase = LAB / 'phases' / args.generation
    if phase.exists():
        raise SystemExit('Fresh phase directory required')
    phase.mkdir(parents=True, mode=0o700)
    for name in ['cache', 'diagnostics']:
        (phase/name).mkdir()
    if args.kind == 'candidate':
        package = phase / 'runtime'
        identity = stage_candidate(package, stream_origin=args.stream_fixture_origin)
    elif args.kind == 'v6':
        package = V6
        manifest = package / 'runtime-candidate-20261127-header-bounded-v6.json'
        identity = hashlib.sha256(manifest.read_bytes()).hexdigest()
    else:
        package = None
        control_files = {name: hashlib.sha256((ROOT / 'tools/wireguard-lab' / name).read_bytes()).hexdigest()
                         for name in ['acceptance_fixtures.py', 'lab_transport_health.py']}
        control_files['wireguard_lifecycle.py'] = hashlib.sha256((ROOT / 'deploy/pureline-wireguard-20261128/wireguard_lifecycle.py').read_bytes()).hexdigest()
        control_identity = {'scope': 'isolated unfiltered transport control v3', 'files': control_files}
        identity = hashlib.sha256(json.dumps(control_identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        (phase/'transport-control-manifest.json').write_text(json.dumps({**control_identity, 'identity': identity}, indent=2)+'\n')
    if args.expected_manifest and identity != args.expected_manifest:
        raise SystemExit('Expected runtime manifest mismatch before service start')
    observer = None
    if args.cancellation_observer:
        observer = phase / 'lab_cancellation_observer.py'
        shutil.copy2(ROOT / 'tools/wireguard-lab/lab_cancellation_observer.py', observer)
        shutil.copy2(ROOT / 'tools/wireguard-lab/lab_unit_exit.py', phase / 'lab_unit_exit.py')
        (phase / 'diagnostics/cancellation').mkdir(mode=0o700)
    config = (V6 / 'production.toml').read_text()
    if args.expected_config_sha256 and hashlib.sha256(config.encode()).hexdigest() != args.expected_config_sha256:
        raise SystemExit('Expected configuration mismatch before service start')
    config = config.replace('/srv/pureline-poc/cache/20261127-wireguard-header-bounded-v6/decisions.sqlite3', str(phase/'cache/decisions.sqlite3'))
    config = config.replace('/srv/pureline-poc/diagnostics/20261127-wireguard-header-bounded-v6', str(phase/'diagnostics'))
    if args.kind == 'candidate':
        # Strict transport policy must never tunnel around image inspection.
        config = config.replace('ignore_hosts = ["localhost","127.0.0.1","::1"]', 'ignore_hosts = []')
    (phase/'config.toml').write_text(config)
    own_tree(phase)
    # The supervisor persisted this exact launch intent after proving absence.
    # Never stop a previous phase or reconcile a stale owner at admitted startup.
    unit = 'pureline-acceptance-' + args.generation + '.service'
    argv = ['systemd-run', '--quiet', '--collect', '--slice=pureline-validation.slice', '--unit', unit,
            '--uid=chatgpt-agent', '--gid=chatgpt-agent',
            '--property=CPUQuota=150%', '--property=CPUWeight='+str(args.cpu_weight), '--property=MemoryMax=2G', '--property=TasksMax=128',
            '--property=MemoryHigh=1536M', '--property=MemorySwapMax=0', '--property=OOMScoreAdjust=700',
            '--property=OOMPolicy=stop',
            '--property=LimitNOFILE=4096', '--property=KillMode=control-group',
            '--property=TimeoutStopSec=20', '--property=StandardOutput=null',
            '--property=StandardError=append:'+str(phase/'private-stderr.log'), '--property=NoNewPrivileges=yes',
            '--property=PrivateTmp=yes', '--property=PrivateDevices=yes',
            '--setenv=PYTHONDONTWRITEBYTECODE=1',
            '--setenv=PURELINE_ACCEPTANCE_FIXTURES='+str(LAB/'fixtures-private.json'),
            '--setenv=PURELINE_LAB_NO_INFERENCE='+('1' if args.kind == 'none' else '0'),
            '--setenv=PURELINE_RUNTIME_MANIFEST_ID='+identity,
            '--setenv=PURELINE_TRANSPORT_DIAGNOSTICS_PATH='+str(phase/'diagnostics/transport.json'),
            '--setenv=PURELINE_TRANSPORT_LIFECYCLE_PATH='+str(phase/'diagnostics/transport-lifecycle.json'),
            MITM, '--mode', 'wireguard:'+str(LAB/'wireguard.json')+'@127.0.0.1:'+str(BASE_PORT+1),
            '--mode', 'regular@127.0.0.1:'+str(BASE_PORT+2), '--set', 'confdir='+str(LAB/'ca'),
            '--set', 'flow_detail=0', '--set', 'connection_strategy=lazy',
            '--set', 'ssl_insecure=false', '-q']
    if package is not None:
        argv += ['--set','local_image_filter_config='+str(phase/'config.toml'),
                 '-s',str(package/'downstream/pureline_addon_candidate.py')]
    argv += ['-s',str(ROOT/'tools/wireguard-lab/acceptance_fixtures.py')]
    if args.kind == 'candidate':
        argv += ['--set', 'pureline_http3_mode='+args.http3_mode,
                 '--set', 'pureline_quic_fast_reject=true']
        for name in ['network_policy.py', 'transport_diagnostics_v3.py', 'pureline_health.py', 'wireguard_lifecycle.py']:
            argv += ['-s', str(package/name)]
    elif args.kind == 'none':
        argv += ['--set', 'http3=false', '-s', str(ROOT/'tools/wireguard-lab/lab_transport_health.py'),
                 '-s', str(ROOT/'deploy/pureline-wireguard-20261128/wireguard_lifecycle.py')]
    else:
        argv += ['-s', str(ROOT/'deploy/pureline-wireguard-20261128/pureline_health.py')]
    if args.stream_fixture_origin:
        executable = argv.index(MITM)
        argv[executable:executable] = ['--setenv=PURELINE_LAB_STREAM_ORIGIN='+str(phase)]
        argv += ['-s', str(package/'lab_stream_origin.py')]
    if observer is not None:
        executable = argv.index(MITM)
        argv[executable:executable] = [
            '--setenv=PURELINE_LAB_OBSERVED_RUNTIME='+str(package),
            '--setenv=PURELINE_LAB_CANCELLATION_OBSERVER='+str(phase/'diagnostics/cancellation'),
            '--property=ExecStopPost=/usr/bin/python3 '+str(phase/'lab_unit_exit.py')+
                ' --phase='+str(phase)+' --unit='+unit+' --manifest='+identity]
        # The lab observer is last and never closes filter/transports itself.
        argv += ['-s', str(observer)]
    # The child closes its duplicate normally. LOCK_UN here would also unlock
    # the supervisor's shared open file description and is deliberately absent.
    launch_admitted(args, source_head, identity, argv)
    receipt = {'schema': 1, 'kind': args.kind, 'generation': args.generation, 'unit': unit,
               'phase': str(phase), 'runtime': str(package) if package else None, 'runtime_manifest': identity,
               'base_port':BASE_PORT,
               'http3_mode':args.http3_mode if args.kind == 'candidate' else 'unchanged',
               'config_sha256': hashlib.sha256(config.encode()).hexdigest(),
               'source': source_head,
               'guard_topology': 'validation-v1', 'admission_plan_sha256': args.admission_plan_sha256,
               'stream_origin_sha256': hashlib.sha256((package/'lab_stream_origin.py').read_bytes()).hexdigest() if args.stream_fixture_origin else None,
               'cancellation_observer_sha256': hashlib.sha256(observer.read_bytes()).hexdigest() if observer else None,
               'exit_recorder_sha256': hashlib.sha256((phase/'lab_unit_exit.py').read_bytes()).hexdigest() if observer else None,
               'cpu_quota_percent':150,'cpu_weight':args.cpu_weight,'memory_max_bytes':2*1024**3,
               'memory_high_bytes':1536*1024**2,'oom_score_adjust':700,'oom_policy':'stop',
               'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    (phase/'start.json').write_text(json.dumps(receipt,indent=2)+'\n')
    (LAB/'phase-current.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt))

if __name__ == '__main__':
    main()

