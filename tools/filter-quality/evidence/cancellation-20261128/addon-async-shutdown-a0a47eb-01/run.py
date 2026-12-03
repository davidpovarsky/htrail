import pathlib,subprocess,os,json,datetime,time,hashlib
root=pathlib.Path('/mnt/development/projects/pureline-cancellation-20261128');out=pathlib.Path(__file__).parent
cgroup_name=pathlib.Path('/proc/self/cgroup').read_text().strip().split('::',1)[1]
cgroup=pathlib.Path('/sys/fs/cgroup')/cgroup_name.lstrip('/')
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def snap():
 result={}
 for name in ['memory.events','memory.current','memory.peak','cpu.stat']:
  p=cgroup/name
  if p.exists():result[name]=p.read_text().strip()
 return result
record={'schema':1,'source_commit':'a0a47eb8a5532819ddfb75f568e937a543149018','actual_models':False,'started_utc':now(),'limits':{'CPUQuota':'50%','MemoryMax':402653184,'MemorySwapMax':0,'RuntimeMaxSec':30,'KillMode':'control-group','OOMScoreAdjust':700},'before':snap()}
env=os.environ.copy();env['PURELINE_EVIDENCE_DIR']=str(out);env['PYTHONDONTWRITEBYTECODE']='1'
try:
 with (out/'runtime.log').open('w') as log:
  p=subprocess.run(['/srv/pureline-poc/.venv/bin/python',str(root/'tools/filter-quality/check_addon_shutdown.py')],env=env,stdout=log,stderr=subprocess.STDOUT,timeout=22)
 record['exit_code']=p.returncode
except BaseException as error:
 record['error_class']=type(error).__name__
finally:
 record['finished_utc']=now();record['after']=snap();record['runner_sha256']=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()
 (out/'runner-receipt.json').write_text(json.dumps(record,indent=2)+'\n')
raise SystemExit(record.get('exit_code',1))
