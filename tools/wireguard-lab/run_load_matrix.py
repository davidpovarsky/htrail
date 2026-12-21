"""Sequential real-WireGuard HTTP/2 model benchmark, with isolated cold caches."""
import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.request

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
LAB = Path('/mnt/development/projects/pureline-acceptance-lab-20261128')
MAC = '/Users/m1/builds/pureline-acceptance-20261128'

def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def ready(expected):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({'http': 'http://127.0.0.1:18722'}))
    deadline = time.monotonic()+90
    while time.monotonic() < deadline:
        try:
            request = urllib.request.Request('http://192.0.2.2/.well-known/pureline/health?nonce=00000000000000000000000000000001',headers={'Accept':'application/json'})
            with opener.open(request, timeout=3) as response:
                data = json.load(response)
                if data.get('ready') and data.get('runtime_manifest') == expected:
                    return data
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError('model readiness deadline')

def sample(unit, rows, stop):
    while not stop.is_set():
        p = subprocess.run(['systemctl','show',unit,'--property=MainPID,ActiveState,MemoryCurrent,MemoryPeak,CPUUsageNSec,TasksCurrent,NRestarts'],text=True,capture_output=True,timeout=5)
        rows.append({'at':utc(),**dict(line.split('=',1) for line in p.stdout.splitlines() if '=' in line)})
        stop.wait(2)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('kind',choices=['v6','candidate'])
    ap.add_argument('label')
    ap.add_argument('--reuse-first',action='store_true')
    ap.add_argument('--counts',default='10,25,50,100,200')
    args=ap.parse_args()
    counts=[int(n) for n in args.counts.split(',')]
    assert all(n in [10,25,50,100,200] for n in counts)
    report=LAB/('matrix-'+args.label+'.json')
    if report.exists(): raise RuntimeError('Unique matrix label required')
    result={'schema':1,'kind':args.kind,'label':args.label,'started_at':utc(),'phases':[]}
    try:
        for position,n in enumerate(counts):
            generation=args.label+'-'+str(n)
            if not (args.reuse_first and position==0):
                subprocess.run(['python3',str(ROOT/'tools/wireguard-lab/lab_phase.py'),args.kind,generation],check=True,timeout=60,stdout=subprocess.DEVNULL)
            phase=json.loads((LAB/'phase-current.json').read_text())
            readiness=ready(phase['runtime_manifest'])
            run='h2-'+generation
            env={'PURELINE_ACCEPTANCE_ROOT':MAC,'PURELINE_LOAD_RUN':run,
                 'PURELINE_LOAD_PHASE':args.kind+'-full-filter',
                 'PURELINE_ACCEPTANCE_SOURCE':phase['source']+'; runtime='+phase['runtime_manifest'],
                 'PURELINE_LOAD_COUNTS':str(n),'PURELINE_LOAD_CACHE_FRESH':'true'}
            code='''import subprocess,os,pathlib,json,sys
root=pathlib.Path(MACROOT)
restart=subprocess.run(['python3',str(root/'restart_mac_transport.py'),'--root',str(root),'--phase',PHASENAME],capture_output=True,text=True,timeout=15)
if restart.returncode: raise RuntimeError('owned transport restart failed: '+restart.stderr[:100])
env=os.environ.copy();env.update(ENVIRONMENT)
p=subprocess.run(['/opt/homebrew/bin/node',str(root/'h2_load_acceptance.cjs')],env=env,capture_output=True,text=True,timeout=330)
(root/'logs'/LOGNAME).write_text(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr[:1000]}))
print(p.stdout)
print('LOAD_RETURN_CODE',p.returncode)
sys.exit(p.returncode)
'''.replace('MACROOT',repr(MAC)).replace('ENVIRONMENT',repr(env)).replace('LOGNAME',repr(run+'-exit.json')).replace('PHASENAME',repr(run))
            rows=[];stop=threading.Event();worker=threading.Thread(target=sample,args=(phase['unit'],rows,stop),daemon=True);worker.start()
            start=utc()
            try:
                p=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8','scaleway-mac','python3 -'],input=code,text=True,capture_output=True,timeout=350)
            finally:
                stop.set();worker.join(7)
            target=Path(phase['phase'])/'h2-summary.json'
            copied=subprocess.run(['scp','-q','scaleway-mac:'+MAC+'/evidence/'+run+'/summary.json',str(target)],capture_output=True,text=True,timeout=20)
            record={'count':n,'phase':phase,'ready':readiness,'started_at':start,'finished_at':utc(),'returncode':p.returncode,'stdout':p.stdout[-3000:],'stderr':p.stderr[-1000:],'samples':rows,'receipt_copied':copied.returncode==0}
            if target.exists():
                data=json.loads(target.read_text());record['bursts']=[{k:v for k,v in burst.items() if k!='rows'} for burst in data.get('bursts',[])];record['runner_error']=data.get('runner_error')
            result['phases'].append(record)
            report.write_text(json.dumps(result,indent=2)+'\n')
            print(json.dumps({'count':n,'returncode':p.returncode,'bursts':[{k:v for k,v in b.items() if k not in ['rows','controls']} for b in record.get('bursts',[])]}),flush=True)
            if p.returncode or copied.returncode:
                raise RuntimeError('load runner or receipt failed')
    except Exception as error:
        result['error']=type(error).__name__+': '+str(error)[:500]
        raise
    finally:
        result['finished_at']=utc();report.write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__': main()
