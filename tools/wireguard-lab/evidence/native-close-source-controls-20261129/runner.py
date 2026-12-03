import subprocess,json,hashlib,os,time,resource
from pathlib import Path
from datetime import datetime,timezone
p=Path('/tmp/pureline-native-close-sourcefix-20261129-01');out=p/'controls';root=Path('/mnt/development/projects/pureline-queue-ownership-20261129')
r={'schema':1,'started_utc':datetime.now(timezone.utc).isoformat(),'source_stage':json.loads((p/'source-stage.json').read_text()),'model_calls':0,'network_connections':0,'passed':False,'commands':[]}
try:
 for name,want in r['source_stage']['files'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==want,name
 commands=[('lifecycle',root/'deploy/pureline-wireguard-20261128',['check_wireguard_lifecycle.py']),('acceptance',root/'tools/wireguard-lab',['-m','unittest','-v','check_final_acceptance_contract','check_final_acceptance_runner'])]
 for name,cwd,args in commands:
  began=time.monotonic();v=subprocess.run(['/srv/pureline-poc/.venv/bin/python',*args],cwd=cwd,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=15)
  (out/(name+'.log')).write_bytes(v.stdout);r['commands'].append({'name':name,'exit_code':v.returncode,'seconds':time.monotonic()-began,'log_sha256':hashlib.sha256(v.stdout).hexdigest()})
  if v.returncode:break
 r['passed']=len(r['commands'])==2 and all(v['exit_code']==0 for v in r['commands'])
except BaseException as error:r['error_type']=type(error).__name__
finally:
 r['finished_utc']=datetime.now(timezone.utc).isoformat();r['child_peak_rss_kib']=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
 cg=Path('/sys/fs/cgroup/system.slice/pureline-native-close-controls-20261129-01.service')
 r['cgroup']={n:(cg/n).read_text().strip() for n in ('memory.events','memory.peak','cpu.stat') if (cg/n).is_file()}
 (out/'receipt.json').write_text(json.dumps(r,indent=2)+'\n')
raise SystemExit(0 if r['passed'] else 1)
