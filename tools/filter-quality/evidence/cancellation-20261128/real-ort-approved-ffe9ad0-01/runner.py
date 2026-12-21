from pathlib import Path
import subprocess,json,hashlib,os,sys,time
from datetime import datetime,timezone
root=Path(__file__).resolve().parent
cg=Path('/sys/fs/cgroup')/next(x[3:] for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::')).lstrip('/')
def resources():return {n:(cg/n).read_text().strip() for n in ['memory.current','memory.peak','memory.events','cpu.stat','pids.current','pids.peak'] if (cg/n).exists()}
report={'schema':1,'started_utc':datetime.now(timezone.utc).isoformat(),'source_commit':'ffe9ad0b2629151b2b48d862447d122599f6f036','approved_plan_sha256':'b45be2667aa037ea82ca293c05bf066cc63d5fc3a9059f301fe8fa4b156ca027','uid':os.getuid(),'actual_models':True,'maximum_real_forwards_including_warmup':4,'maximum_model_loads':1,'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'resources_before':resources()}
(root/'unit-receipt.json').write_text(json.dumps(report,indent=2)+'\n')
command=['/srv/pureline-poc/.venv/bin/python','/mnt/development/projects/pureline-cancellation-20261128/tools/filter-quality/qualify_real_ort_cancellation.py','--plan','/mnt/development/projects/pureline-cancellation-20261128/tools/filter-quality/evidence/cancellation-20261128/real-ort-plan-approved-01.json','--output',str(root/'run')]
with (root/'runtime.log').open('w') as log:
 try:r=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=85);report['exit_code']=r.returncode
 except subprocess.TimeoutExpired:report['exit_code']=124;report['watchdog_expired']=True
report['resources_after']=resources();report['finished_utc']=datetime.now(timezone.utc).isoformat()
report['runtime_log_sha256']=hashlib.sha256((root/'runtime.log').read_bytes()).hexdigest()
receipt=root/'run/receipt.json'
if receipt.exists():
 report['qualification_receipt_sha256']=hashlib.sha256(receipt.read_bytes()).hexdigest();report['qualification_passed']=json.loads(receipt.read_text()).get('passed')
report['other_unit_pids_before_exit']=[int(pid) for pid in (cg/'cgroup.procs').read_text().split() if int(pid)!=os.getpid()]
report['passed']=report['exit_code']==0 and report.get('qualification_passed') is True and not report['other_unit_pids_before_exit']
(root/'unit-receipt.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report));raise SystemExit(0 if report['passed'] else 1)
