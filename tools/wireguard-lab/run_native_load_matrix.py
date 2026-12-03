"""Cold/warm acceptance on isolated native UDP WireGuard, never production."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
import urllib.request

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
LAB = Path('/mnt/development/projects/pureline-throughput-lab-20261128')

def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def ready(manifest):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({'http': 'http://127.0.0.1:18822'}))
    end = time.monotonic() + 90
    while time.monotonic() < end:
        try:
            request = urllib.request.Request('http://192.0.2.2/.well-known/pureline/health?nonce=00000000000000000000000000000002', headers={'Accept': 'application/json'})
            with opener.open(request, timeout=3) as response:
                body = json.load(response)
                if body.get('ready') and body.get('runtime_manifest') == manifest:
                    return body
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError('Model readiness timeout')

def restart_client(generation):
    executable = str(LAB/'protocol-client')
    receipt = LAB/'client-process.json'
    if receipt.exists():
        prior = json.loads(receipt.read_text())
        proc = Path('/proc')/str(prior['pid'])
        if proc.exists() and (proc/'stat').read_text().split()[2] != 'Z':
            cmd = (proc/'cmdline').read_bytes().replace(b'\x00', b' ').decode()
            if executable not in cmd:
                raise RuntimeError('Refusing unrelated client PID')
            os.killpg(prior['pid'], signal.SIGTERM)
            for _ in range(50):
                if not proc.exists() or (proc/'stat').read_text().split()[2] == 'Z':
                    break
                time.sleep(.1)
            else:
                raise RuntimeError('Owned client did not stop')
    with (LAB/(generation+'-client-private.log')).open('w') as log:
        p = subprocess.Popen(['runuser','-u','chatgpt-agent','--',executable,
                              '--config',str(LAB/'client.json'),'--listen','127.0.0.1:18820',
                              '--udp-listen','127.0.0.1:18843','--udp-target','192.0.2.1:443'],
                             stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    receipt.write_text(json.dumps({'pid':p.pid,'executable':executable,'generation':generation}))
    time.sleep(1)
    if p.poll() is not None:
        raise RuntimeError('Isolated client exited')

def sample(unit, rows, done):
    while not done.is_set():
        p = subprocess.run(['systemctl','show',unit,'--property=MainPID,ActiveState,MemoryCurrent,MemoryPeak,CPUUsageNSec,TasksCurrent,NRestarts'],text=True,capture_output=True,timeout=5)
        rows.append({'at':utc(),**dict(s.split('=',1) for s in p.stdout.splitlines() if '=' in s)})
        done.wait(2)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('label')
    ap.add_argument('--counts',default='10,25,50,100,200')
    ap.add_argument('--deadline-ms',type=int,choices=[95000,180000],default=95000)
    args=ap.parse_args()
    counts=[int(n) for n in args.counts.split(',')]
    assert all(n in [10,25,50,100,200] for n in counts)
    report=LAB/('matrix-'+args.label+'.json')
    if report.exists():raise RuntimeError('Unique matrix label required')
    subprocess.run(['/srv/pureline-poc/.venv/bin/python',str(ROOT/'tools/wireguard-lab/prepare_failure_placeholder_manifest.py')],check=True,timeout=45,capture_output=True)
    result={'schema':1,'started_at':utc(),'request_deadline_ms':args.deadline_ms,'transport':'Native encrypted WireGuard over loopback UDP; shared two-core Oracle host, not physical WAN/iPad','phases':[]}
    try:
        for n in counts:
            generation=args.label+'-'+str(n)
            subprocess.run(['python3',str(ROOT/'tools/wireguard-lab/lab_phase.py'),'candidate',generation,'--lab-root',str(LAB),'--base-port','18820','--http3-mode','tcp'],check=True,timeout=60,stdout=subprocess.DEVNULL)
            phase=json.loads((LAB/'phase-current.json').read_text())
            readiness=ready(phase['runtime_manifest'])
            restart_client(generation)
            samples=[];done=threading.Event()
            sampler=threading.Thread(target=sample,args=(phase['unit'],samples,done),daemon=True);sampler.start()
            env=os.environ.copy();env.update({'PURELINE_ACCEPTANCE_ROOT':str(LAB),'PURELINE_LOAD_RUN':generation,'PURELINE_LOAD_PHASE':'candidate-full-filter','PURELINE_ACCEPTANCE_SOURCE':phase['source']+'; runtime='+phase['runtime_manifest'],'PURELINE_LOAD_COUNTS':str(n),'PURELINE_LOAD_CACHE_FRESH':'true','PURELINE_LOAD_PROXY_PORT':'18820','PURELINE_LOAD_DEADLINE_MS':str(args.deadline_ms)})
            try:
                p=subprocess.run(['/usr/local/bin/node',str(ROOT/'tools/wireguard-lab/h2_load_acceptance.cjs')],env=env,text=True,capture_output=True,timeout=args.deadline_ms/1000*4+30)
            finally:
                done.set();sampler.join(7)
            path=LAB/'evidence'/generation/'summary.json'
            detail=json.loads(path.read_text()) if path.exists() else {}
            record={'count':n,'phase':phase,'readiness':readiness,'returncode':p.returncode,'samples':samples,'receipt_path':str(path),'receipt_sha256':hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None,'runner_error':detail.get('runner_error'),'bursts':[{k:v for k,v in b.items() if k!='rows'} for b in detail.get('bursts',[])]}
            result['phases'].append(record);report.write_text(json.dumps(result,indent=2)+'\n')
            print(json.dumps({'count':n,'returncode':p.returncode,'runner_error':record['runner_error'],'bursts':[{k:v for k,v in b.items() if k!='controls'} for b in record['bursts']]}),flush=True)
            if p.returncode:raise RuntimeError('Load runner failed')
    except Exception as e:
        result['error']=type(e).__name__+': '+str(e)[:300]
    finally:
        result['finished_at']=utc();report.write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':main()
