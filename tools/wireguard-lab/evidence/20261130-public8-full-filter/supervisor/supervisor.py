#!/usr/bin/python3
import contextlib,datetime,hashlib,json,os,pathlib,shutil,signal,subprocess,sys,time,traceback
ROOT=pathlib.Path('/mnt/development/projects/pureline-integration-20261128')
TOOLS=ROOT/'tools/wireguard-lab'
SUP=pathlib.Path('/mnt/development/projects/pureline-public-supervisor-20261130-01')
OUT=pathlib.Path('/mnt/development/projects/pureline-webkit-filtered-20261129-04')
SOURCE='98789325f43c29077590efbced452db4d014c281'
MANIFEST='4383324bf27a3827af3f07cb95ccd7ecf40a082d2c0ef3bc30c5662cb81078e4'
TARGETS=['example','neverssl','google_search','google_images','google_images_query','wikipedia','commons','nature']
sys.path.insert(0,str(TOOLS))
from lab_host_guard import HostGuard,host_snapshot,unit_snapshot
from lab_phase import stage_candidate
from run_filtered_webkit import execute
def utc(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,value): (SUP/name).write_text(json.dumps(value,indent=2,sort_keys=True)+chr(10))
def git(*args): return subprocess.check_output(['runuser','-u','ubuntu','--','git','-C',str(ROOT),*args],text=True).strip()
def production():
 s=subprocess.check_output(['systemctl','show','pureline-poc.service','-p','MainPID','-p','NRestarts','-p','MemoryCurrent','-p','ActiveState','-p','SubState'],text=True)
 v=dict(x.split('=',1) for x in s.splitlines())
 pid=int(v['MainPID'])
 v['start_ticks']=int((pathlib.Path('/proc')/str(pid)/'stat').read_text().rsplit(') ',1)[1].split()[19])
 return v
def stopped_units():
 result={}
 for target in TARGETS:
  unit='pureline-acceptance-wkfull29-04-'+target.replace('_','-')+'.service'
  result[target]={'state':unit_snapshot(unit),'cgroup_exists':(pathlib.Path('/sys/fs/cgroup/system.slice')/unit).exists()}
 return result
def abort(signum,frame):
 signal.alarm(0)
 raise RuntimeError('supervisor-deadline-or-signal-'+str(signum))
for sig in [signal.SIGALRM,signal.SIGTERM,signal.SIGINT]: signal.signal(sig,abort)
started=time.monotonic()
status={'schema':1,'source':SOURCE,'runtime_manifest':MANIFEST,'targets':TARGETS,'started_utc':utc(),'finished_utc':None,'passed':False,'exception':None}
try:
 assert git('rev-parse','HEAD')==SOURCE and not git('status','--porcelain')
 assert not OUT.exists()
 for target,x in stopped_units().items():
  assert x['state'].get('LoadState')=='not-found' and not x['cgroup_exists'],target
 state=host_snapshot()
 assert HostGuard().evaluate(state) is None
 before=production()
 assert before['MainPID']=='2286638' and before['NRestarts']=='2' and before['ActiveState']=='active'
 actual_manifest=stage_candidate(SUP/'preflight-runtime')
 assert actual_manifest==MANIFEST,actual_manifest
 assert not (SUP/'preflight-runtime/lab_stream_origin.py').exists()
 hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in [
  'tools/wireguard-lab/run_filtered_webkit.py','tools/wireguard-lab/lab_phase.py',
  'tools/wireguard-lab/lab_host_guard.py','tools/wireguard-lab/webkit-lab/run_webkit_lab.py',
  'tools/wireguard-lab/webkit-lab/WebKitLab.swift','tools/wireguard-lab/webkit-lab/WebAudit.js',
  'tools/wireguard-lab/webkit-lab/OfflineControls.js']}
 assert hashes['tools/wireguard-lab/run_filtered_webkit.py']=='ffff0eea39a7e204f14457fed172bd754dc543abcdd1eedc41ec5e3aff0077dd'
 save('preflight.json',{'utc':utc(),'head':SOURCE,'dirty':False,'source_sha256':hashes,'runtime_manifest':actual_manifest,
      'host':state,'production':before,'free_disk_bytes':{p:shutil.disk_usage(p).free for p in ['/','/mnt/development']},
      'units':stopped_units(),'supervisor_sha256':hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()})
 save('status.json',status)
 signal.alarm(3300)
 with (SUP/'run.log').open('x') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
  status['passed']=bool(execute(SOURCE,OUT,TARGETS,'candidate-acceptance'))
except BaseException as exc:
 status['exception']={'type':type(exc).__name__,'message':str(exc)}
 (SUP/'exception.txt').write_text(traceback.format_exc())
finally:
 signal.alarm(0)
 status['elapsed_seconds']=time.monotonic()-started
 status['finished_utc']=utc()
 try:
  status['production_after']=production()
  status['production_identity_unchanged']=all(status['production_after'][k]==before[k] for k in ['MainPID','NRestarts','start_ticks','ActiveState'])
  status['host_after']=host_snapshot()
  status['units_after']=stopped_units()
  status['units_and_cgroups_absent']=all(v['state'].get('LoadState')=='not-found' and v['state'].get('MainPID')=='0' and not v['cgroup_exists'] for v in status['units_after'].values())
  if (OUT/'receipt.json').exists():
   r=json.loads((OUT/'receipt.json').read_text())
   status['collection_complete']=r.get('collection_complete')
   status['collection_failure']=r.get('failure')
   status['host_guard_failure']=r.get('host_guard_failure')
   status['completed_labels']=[x['label'] for x in r['rows'] if x.get('browser') is not None]
   status['rows']=[{'label':x['label'],'browser_exit':x.get('browser_exit'),'browser_passed':x.get('browser',{}).get('receipt',{}).get('passed'),'cleanup_passed':x.get('cleanup_passed')} for x in r['rows']]
 except BaseException as exc:
  status['terminal_observation_error']={'type':type(exc).__name__,'message':str(exc)}
 save('status.json',status)
 print(json.dumps(status,indent=2))
sys.exit(0 if status['passed'] and status.get('units_and_cgroups_absent') and status.get('production_identity_unchanged') else 1)
