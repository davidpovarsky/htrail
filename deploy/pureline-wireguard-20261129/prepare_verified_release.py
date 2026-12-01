#!/usr/bin/env python3
"""Stage an immutable Pureline release and its exact rollback; never activate it.

The release uses the same runtime recipe as isolated acceptance. Systemd changes
remain a separately reviewed file until acceptance has completed.
"""
from __future__ import annotations
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import tomllib

SOURCE = Path('/mnt/development/projects/pureline-integration-20261128')
BASE = Path('/srv/pureline-poc')
PREVIOUS = BASE / 'releases/20261127-wireguard-header-bounded-v6'
CONFIG_SHA = '8198c25521d3064a636215cf399a000dd4dd6030b91f463221d8ba609bc6d4eb'
UNIT = Path('/etc/systemd/system/pureline-poc.service')
DROPINS = UNIT.with_name(UNIT.name + '.d')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value, mode=0o600):
    data = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)


def git(*args):
    owner = pwd.getpwuid(SOURCE.stat().st_uid).pw_name
    return subprocess.check_output(
        ['runuser', '-u', owner, '--', 'git', '-C', str(SOURCE), *args],
        text=True, timeout=20).strip()


def stage(name, expected_source, expected_runtime):
    if os.geteuid() != 0:
        raise RuntimeError('root required for protected release ownership')
    if not re.fullmatch(r'[0-9]{8}-[a-z0-9-]{1,64}', name):
        raise ValueError('bounded explicit dated release name required')
    datetime.strptime(name[:8], '%Y%m%d')
    if not re.fullmatch(r'[a-f0-9]{40}', expected_source) or not re.fullmatch(r'[a-f0-9]{64}', expected_runtime):
        raise ValueError('full source and runtime identities required')
    if git('rev-parse', 'HEAD') != expected_source or git('status', '--porcelain'):
        raise RuntimeError('clean expected source required')
    if sha(PREVIOUS / 'production.toml') != CONFIG_SHA:
        raise RuntimeError('previous production configuration changed')
    release = BASE / 'releases' / name
    rollback = BASE / 'rollback' / (name + '-preactivation')
    cache = BASE / 'cache' / name
    diagnostics = BASE / 'diagnostics' / name
    for path in (release, rollback, cache, diagnostics):
        if path.exists() or path.is_symlink():
            raise RuntimeError('fresh staging paths required: ' + str(path))
    # Copy only the reviewed runtime, through the acceptance recipe itself.
    spec = importlib.util.spec_from_file_location('pureline_release_recipe', SOURCE / 'tools/wireguard-lab/lab_phase.py')
    recipe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recipe)
    recipe.ROOT = SOURCE
    actual_runtime = recipe.stage_candidate(release)
    if actual_runtime != expected_runtime:
        raise RuntimeError('staged runtime differs from accepted recipe; nothing activated')
    for path in release.rglob('*.py'):
        ast.parse(path.read_text(), filename=str(path))
    # Capture the real current unit and every drop-in; keep ownership and modes.
    rollback.mkdir(mode=0o700)
    backup_files = [UNIT, *sorted(DROPINS.glob('*.conf')), PREVIOUS / 'production.toml']
    backed = []
    for index, path in enumerate(backup_files):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError('regular unit/configuration files required')
        target = rollback / ('%02d-' % index + path.name)
        shutil.copy2(path, target)
        target.chmod(0o600)
        backed.append({'path': str(path), 'backup': str(target), 'sha256': sha(path),
                       'mode': stat.S_IMODE(info.st_mode), 'uid': info.st_uid, 'gid': info.st_gid})
    status = subprocess.check_output(['systemctl', 'show', 'pureline-poc.service',
        '--property=FragmentPath,DropInPaths,MainPID,NRestarts,ActiveState,SubState,ExecMainStartTimestamp,CPUQuotaPerSecUSec,MemoryHigh,MemoryMax,OOMScoreAdjust,User,Group,KillMode,KillSignal,TimeoutStopUSec'], text=True, timeout=10)
    save(rollback / 'receipt.json', {'schema': 1, 'utc': datetime.now(timezone.utc).isoformat(),
         'previous_release': str(PREVIOUS), 'files': backed, 'systemd_show': status,
         'restore_rule': 'Restore every captured file atomically to its exact path/mode/owner, daemon-reload, then restart the registered pureline-poc service. Do not remove 90-verified-candidate.conf.'})
    user = pwd.getpwnam('chatgpt-agent')
    for path in (cache, diagnostics):
        path.mkdir(mode=0o700)
        os.chown(path, user.pw_uid, user.pw_gid)
    config = (PREVIOUS / 'production.toml').read_text()
    replacements = {
        '/srv/pureline-poc/cache/20261127-wireguard-header-bounded-v6/decisions.sqlite3': str(cache / 'decisions.sqlite3'),
        '/srv/pureline-poc/diagnostics/20261127-wireguard-header-bounded-v6': str(diagnostics),
        'ignore_hosts = ["localhost","127.0.0.1","::1"]': 'ignore_hosts = []',
        'request_timeout_seconds = 18\n': ('request_timeout_seconds = 18\n'
            'image_dispatch_timeout_seconds = 100\n'
            'image_service_timeout_seconds = 120\n'),
    }
    for before, after in replacements.items():
        if config.count(before) != 1:
            raise RuntimeError('exact accepted configuration replacement required')
        config = config.replace(before, after)
    proxy = tomllib.loads(config)['proxy']
    expected_proxy = {'max_parallel_images': 2, 'max_queued_images': 8,
        'max_body_bytes': 4_194_304, 'request_timeout_seconds': 18,
        'image_dispatch_timeout_seconds': 100, 'image_service_timeout_seconds': 120,
        'fail_action': 'replace', 'ignore_hosts': []}
    if any(proxy.get(key) != value for key, value in expected_proxy.items()):
        raise RuntimeError('release image bounds differ from reviewed acceptance')
    (release / 'production.toml').write_text(config)
    # This verifier reads hashes, parses source and verifies pinned dependencies;
    # it never starts a model, listener or external request.
    verifier = '''from pathlib import Path
import ast, hashlib, importlib.util, json, os, sys
r=Path(__file__).resolve().parent
m=json.loads((r/'runtime-manifest.json').read_text())
if m['identity']!=os.environ['PURELINE_RUNTIME_MANIFEST_ID']: raise RuntimeError('runtime identity')
if hashlib.sha256(json.dumps(m['files'],sort_keys=True,separators=(',',':')).encode()).hexdigest()!=m['identity']: raise RuntimeError('runtime recipe')
for name, expected in m['files'].items():
 p=r/name
 if p.is_symlink() or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=expected: raise RuntimeError('runtime file: '+name)
 if p.suffix=='.py': ast.parse(p.read_text(),filename=str(p))
meta=json.loads((r/'release-staging.json').read_text())
if hashlib.sha256((r/'production.toml').read_bytes()).hexdigest()!=meta['config_sha256']: raise RuntimeError('configuration identity')
sys.path.insert(0,str(r))
from runtime_contract import prepare_runtime
prepare_runtime()
import tomllib
from downstream.service_budget import ServicePolicy
ServicePolicy.reviewed(tomllib.loads((r/'production.toml').read_text())['proxy'])
from network_policy import verify_transport_source
from pureline_quic_fallback import verify_fallback_source
from wireguard_lifecycle import verify_lifecycle_sources
if not (verify_transport_source() and verify_fallback_source() and verify_lifecycle_sources()): raise RuntimeError('transport dependency identity')
print('Pureline verified release preflight passed')
'''
    (release / 'verify_release.py').write_text(verifier)
    dropin = f'''# Pureline verified release {name}; activation is separate from staging.
[Service]
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=PURELINE_RUNTIME_MANIFEST_ID={actual_runtime}
Environment=PURELINE_TRANSPORT_DIAGNOSTICS_PATH={diagnostics}/transport.json
Environment=PURELINE_TRANSPORT_LIFECYCLE_PATH={diagnostics}/transport-lifecycle.json
CPUQuota=150%
CPUWeight=1000
MemoryHigh=1536M
MemoryMax=2G
OOMScoreAdjust=0
ExecStartPre=
ExecStartPre={BASE}/.venv/bin/python -B {release}/verify_release.py
ExecStart=
ExecStart={BASE}/.venv/bin/mitmdump --mode wireguard@51820 --mode regular@127.0.0.1:18530 --listen-host 0.0.0.0 --set confdir={BASE}/wg-profile --set local_image_filter_config={release}/production.toml --set flow_detail=0 --set connection_strategy=lazy --set ssl_insecure=false --set pureline_http3_mode=tcp --set pureline_quic_fast_reject=true -q -s {release}/downstream/pureline_addon_candidate.py -s {release}/network_policy.py -s {release}/transport_diagnostics_v3.py -s {release}/pureline_health.py -s {release}/wireguard_lifecycle.py
'''
    (release / '90-verified-candidate.conf').write_text(dropin)
    receipt = {'schema': 1, 'prepared_utc': datetime.now(timezone.utc).isoformat(), 'activated': False,
        'source': expected_source, 'source_root': str(SOURCE),
        'source_owner': pwd.getpwuid(SOURCE.stat().st_uid).pw_name,
        'runtime_identity': actual_runtime, 'release': str(release),
        'rollback': str(rollback), 'config_sha256': sha(release / 'production.toml'),
        'dropin_sha256': sha(release / '90-verified-candidate.conf'),
        'verifier_sha256': sha(release / 'verify_release.py'), 'previous_config_sha256': CONFIG_SHA,
        'limits': {'CPUQuota': '150%', 'CPUWeight': 1000, 'MemoryHigh': '1536M', 'MemoryMax': '2G', 'OOMScoreAdjust': 0},
        'image_limits': expected_proxy,
        'image_budget_note': 'Arrival-to-dispatch100s, arrival-to-finish120s, post-admission body18s and active worker18s are separate clocks. Queue capacity remains2workers+8slots; the former implicit54s combined wait is not the active service policy.',
        'cpu_note': 'Relative scheduling weight under shared-host contention; not an exclusive CPU reservation. The existing 150% cap remains.',
        'oom_note': 'Default OOM score restores ordinary size-based victim selection after the unrelated global pressure incidents. No process is protected with a negative score.',
        'activation_prerequisites': ['matching final full-runtime controls', 'matching load matrix',
             'matching quality and format evidence', 'public browsing comparisons', '1800-second stability soak',
             'fresh source/configuration/previous-unit identity check']}
    save(release / 'release-staging.json', receipt, 0o644)
    for path in [release, *release.rglob('*')]:
        if path.is_symlink():
            continue
        os.chown(path, 0, 0)
        path.chmod(0o755 if path.is_dir() else 0o644)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PURELINE_RUNTIME_MANIFEST_ID=actual_runtime)
    check = subprocess.run(['runuser', '-u', 'chatgpt-agent', '--', str(BASE / '.venv/bin/python'),
        '-B', str(release / 'verify_release.py')], env=env, capture_output=True, text=True, timeout=20)
    save(rollback / 'staging-preflight.json', {'returncode': check.returncode,
         'stdout': check.stdout, 'stderr': check.stderr, 'activated': False})
    if check.returncode:
        raise RuntimeError('staged preflight failed; no systemd files or active service changed')
    print(json.dumps(receipt))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--name', required=True)
    p.add_argument('--source-root', default=str(SOURCE),
                   help='Absolute path of the clean, exact release-source checkout')
    p.add_argument('--expected-source', required=True)
    p.add_argument('--expected-runtime', required=True)
    a = p.parse_args()
    source_root = Path(a.source_root)
    if not source_root.is_absolute():
        p.error('--source-root must be absolute')
    SOURCE = source_root.resolve(strict=True)
    if not SOURCE.is_dir():
        p.error('--source-root must identify a checkout directory')
    stage(a.name, a.expected_source, a.expected_runtime)
