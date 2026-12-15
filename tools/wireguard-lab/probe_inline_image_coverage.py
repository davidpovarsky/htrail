#!/usr/bin/env python3
"""One controlled inline-image coverage probe through the real isolated WG peer.

Fixed public corpus bytes only. The HTML response and separate image response
are retained only as hashes/counts. No browser, private peer, or production write.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
TOOLS = ROOT / 'tools/wireguard-lab'
LAB = Path('/mnt/development/projects/pureline-acceptance-lab-20261128')
MAC = '/Users/m1/builds/pureline-acceptance-20261128'
sys.path.insert(0, str(TOOLS))
from lab_host_guard import HostGuard, OwnedUnit, host_snapshot, unit_snapshot, process_start_ticks
from lab_phase import stage_candidate


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def cache_rows(phase):
    import sqlite3
    path = Path(phase['phase']) / 'cache/decisions.sqlite3'
    if not path.exists():
        return 0
    with sqlite3.connect('file:' + str(path) + '?mode=ro', uri=True) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return db.execute('SELECT COUNT(*) FROM analysis_cache_v2').fetchone()[0] if 'analysis_cache_v2' in names else 0


def mac_source(mode, generation, manifest, original, replacement):
    return f'''import pathlib,json,subprocess,hashlib,base64,re,time,secrets
root=pathlib.Path({MAC!r})/{generation!r};root.mkdir(exist_ok=True)
mode={mode!r};label=mode+'-'+secrets.token_hex(4);body=root/(label+'.body');headers=root/(label+'.headers')
ca=root/'public-ca.pem'
assert b'PRIVATE KEY' not in ca.read_bytes()
prefix='http://192.0.2.1/pureline-acceptance-20261128/'
nonce=secrets.token_hex(16)
url=('http://192.0.2.2/.well-known/pureline/health?nonce='+nonce) if mode=='health' else prefix+('inline-blocked.html' if mode=='inline' else 'image-0.jpg')
limit=8192 if mode=='health' else 262144
started=time.monotonic()
p=subprocess.run(['/usr/bin/curl','--silent','--show-error','--proxy','http://127.0.0.1:18720','--cacert',str(ca),'--max-time','20','--max-filesize',str(limit),'--output',str(body),'--dump-header',str(headers),'--write-out','%{{http_code}}',url],capture_output=True,text=True,timeout=23)
raw=body.read_bytes() if body.exists() else b''
parsed={{}}
for line in (headers.read_text(errors='replace') if headers.exists() else '').splitlines():
 if ':' in line:
  k,v=line.split(':',1)
  if k.lower() in ['content-type','content-security-policy','x-local-image-filter','x-local-image-filter-reason','x-pureline-inline-fixture-sha256']:parsed[k.lower()]=v.strip()
r={{'mode':mode,'curl_exit':p.returncode,'http_status':p.stdout.strip(),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'headers':parsed,'elapsed_seconds':time.monotonic()-started,'error_bytes_discarded':len(p.stderr.encode())}}
if mode=='health' and p.returncode==0:
 try:
  h=json.loads(raw);r['verified']=h.get('nonce')==nonce and h.get('runtime_manifest')=={manifest!r} and h.get('ready') is True and abs(time.time()-h.get('timestamp',0))<60;r['health']={{k:v for k,v in h.items() if k!='nonce'}}
 except (ValueError,TypeError):r['verified']=False
elif mode=='inline':
 matches=re.findall(rb'data:image/jpeg;base64,([A-Za-z0-9+/=]+)',raw)
 r['embedded_original_hashes']=[hashlib.sha256(base64.b64decode(v,validate=True)).hexdigest() for v in matches]
 r['unmodified_original_delivered']={original!r} in r['embedded_original_hashes']
elif mode=='external':
 r['known_qualified_blur']=(r['sha256']=={replacement!r} and r['sha256']!={original!r} and parsed.get('x-local-image-filter')=='blur')
save=root/(label+'.json');save.write_text(json.dumps(r,indent=2)+'\\n')
body.unlink(missing_ok=True);headers.unlink(missing_ok=True)
print(json.dumps(r))
'''


def run(output, expected):
    if os.geteuid() != 0 or not re.fullmatch('[a-f0-9]{40}', expected):
        raise RuntimeError('explicit root and source identity required')
    if output.parent != Path('/mnt/development/projects') or output.name != 'pureline-inline-coverage-20261129-01':
        raise RuntimeError('fixed fresh output required')
    head = subprocess.check_output(['runuser','-u','ubuntu','--','git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
    if head != expected:
        raise RuntimeError('source mismatch')
    output.mkdir(mode=0o700)
    identity = stage_candidate(output/'source-runtime')
    fixture = json.loads((LAB/'fixtures-private.json').read_text())['rows'][0]
    if fixture['id'] != 'randomuser-women-03' or fixture['expected'] != 'block':
        raise RuntimeError('fixed public positive fixture required')
    generation = 'inline-coverage-29a'
    guard, lease, phase, child = HostGuard(), None, None, None
    result = {'schema':1,'source':expected,'runtime':identity,'started_utc':utc(),'purpose':'controlled embedded-image coverage, not quality tuning or performance','checks':[]}
    ledger=(output/'resources.jsonl').open('x')
    def sampled(command, *, source=None, limit=40):
        nonlocal child
        target=output/('command-'+str(len(list(output.glob('command-*.json'))))+'.json')
        # Bounded command output is consumed after completion, below pipe capacity.
        child=subprocess.Popen(command,stdin=subprocess.PIPE if source is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        if source is not None:
            child.stdin.write(source);child.stdin.close();child.stdin=None
        started=time.monotonic()
        while child.poll() is None:
            host=host_snapshot();ledger.write(json.dumps({'utc':utc(),'host':host,'unit':unit_snapshot(lease.name) if lease else None})+'\n');ledger.flush()
            failure=guard.evaluate(host)
            if failure or time.monotonic()-started>limit:raise RuntimeError(failure or 'command deadline')
            time.sleep(.5)
        out,err=child.communicate()
        save(target,{'exit':child.returncode,'stdout':out,'stderr':err})
        if child.returncode:raise RuntimeError('bounded command failed')
        return out
    try:
        previous=LAB/'phase-current.json'
        if previous.exists() and unit_snapshot(json.loads(previous.read_text())['unit']).get('ActiveState')=='active':
            raise RuntimeError('public lab already active')
        sampled(['/usr/bin/python3',str(TOOLS/'lab_phase.py'),'candidate',generation,'--expected-source',expected,'--expected-manifest',identity,'--cpu-weight','1000'])
        phase=json.loads((LAB/'phases'/generation/'start.json').read_text());state=unit_snapshot(phase['unit']);pid=int(state['MainPID'])
        if state['ActiveState']!='active' or pid<=0:raise RuntimeError('owned phase inactive')
        lease=OwnedUnit(phase['unit'],pid,process_start_ticks(pid));result['phase']=phase
        sampled(['runuser','-u','ubuntu','--','ssh','-o','BatchMode=yes','scaleway-mac','python3',MAC+'/restart_mac_transport.py','--root',MAC,'--phase',generation])
        ca=(LAB/'ca/mitmproxy-ca-cert.pem').read_bytes()
        if b'PRIVATE KEY' in ca:raise RuntimeError('public CA required')
        import base64
        sampled(['runuser','-u','ubuntu','--','ssh','-o','BatchMode=yes','scaleway-mac','python3','-'],source='import pathlib,base64\np=pathlib.Path('+repr(MAC+'/'+generation)+');p.mkdir()\n(p/"public-ca.pem").write_bytes(base64.b64decode('+repr(base64.b64encode(ca).decode())+'))\n')
        def probe(mode):
            return json.loads(sampled(['runuser','-u','ubuntu','--','ssh','-o','BatchMode=yes','scaleway-mac','python3','-'],source=mac_source(mode,generation,identity,fixture['sha256'],fixture['replacement_sha256'])))
        for _ in range(12):
            health=probe('health')
            if health.get('verified'):break
        else:raise RuntimeError('filter readiness unproved')
        result['health']=health;result['cache_rows_before']=cache_rows(phase)
        inline=probe('inline');result['checks'].append(inline);result['cache_rows_after_inline']=cache_rows(phase)
        external=probe('external');result['checks'].append(external);result['cache_rows_after_external']=cache_rows(phase)
        result['collection_complete']=inline['curl_exit']==0 and external['curl_exit']==0 and inline['http_status']=='200' and external['http_status']=='200'
        result['external_filter_control_passed']=external.get('known_qualified_blur',False)
        result['inline_coverage_passed']=not inline.get('unmodified_original_delivered',True)
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid,signal.SIGTERM)
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait(timeout=5)
        if lease:
            result['shutdown']=lease.stop();p=Path(phase['phase'])/'diagnostics/transport-lifecycle.json'
            result['native_shutdown']=json.loads(p.read_text()) if p.exists() else None
        ledger.close();result['finished_utc']=utc();result['host_guard_failure']=guard.reason
        save(output/'receipt.json',result)


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--source',required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();run(a.output,a.source)
