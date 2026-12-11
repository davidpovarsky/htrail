from pathlib import Path
import json,os,sys,subprocess,time,resource,datetime,hashlib
SOURCE=Path('/mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality')
OUTPUT=Path('/srv/pureline-poc/quality-20261128/cpu-fp16-gelu-v2-qualification-20261128')
sys.path.insert(0,str(SOURCE))
from run_v5_continuation import attest_cgroup
observed=attest_cgroup({'cgroup':{'unit':'pureline-fp16-gelu-v2-conversion-20261128-01'}})
assert os.getuid()==os.getgid()==1002
cg=Path(observed['cgroup_path'])
def snapshot():
 return {name:(cg/name).read_text().strip() for name in ['memory.events','memory.current','memory.peak','cpu.stat']}
record={'schema':1,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_commit':'c50ced4e9a4111bf51e91746d471aa17819a86be','observed_cgroup':observed,'before':snapshot(),'model_sessions':0,'image_calls':0}
command=[sys.executable,str(SOURCE/'prepare_mixed_fp16_candidate.py'),'--source-commit','c50ced4e9a4111bf51e91746d471aa17819a86be','--gelu-fp32-v2','--attempt','1']
record['argv']=command
started=time.monotonic()
try:
 with (OUTPUT/'conversion.log').open('x') as log:
  result=subprocess.run(command,cwd=SOURCE,stdout=log,stderr=subprocess.STDOUT,timeout=110)
 record['exit_code']=result.returncode
except Exception as e:
 record['error_type']=type(e).__name__;record['error']=str(e);record['exit_code']=1
finally:
 record.update(finished_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),wall_seconds=time.monotonic()-started,child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,after=snapshot())
 with (OUTPUT/'conversion-resource.json').open('x') as f:json.dump(record,f,indent=2);f.write('\n')
raise SystemExit(record['exit_code'])
