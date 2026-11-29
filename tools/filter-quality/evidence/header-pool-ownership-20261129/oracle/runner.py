from pathlib import Path
import subprocess,json,datetime,hashlib,os
r=Path('/mnt/development/projects/pureline-queue-ownership-20261129/tools/filter-quality');d=Path(__file__).parent
names=['downstream/process_pool.py','downstream/pureline_addon_candidate.py','check_header_pool_ownership.py','tests/cancellable_pipeline_worker.py']
x={'schema':1,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_base_commit':'1211ef8d14349d725e616c1cb9a4fe594ea822af','source_sha256':{n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in names},'passed':False,'actual_models':False,'actual_network':False}
env=os.environ.copy();env['PURELINE_EVIDENCE_DIR']=str(d/'report');env['PYTHONNOUSERSITE']='1'
try:
 with (d/'control.log').open('x') as f:
  p=subprocess.run(['/srv/pureline-poc/.venv/bin/python',str(r/'check_header_pool_ownership.py')],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=45)
 x['returncode']=p.returncode;x['passed']=p.returncode==0
except BaseException as e:x['runner_error_class']=type(e).__name__
finally:
 x['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();(d/'receipt.json').write_text(json.dumps(x,indent=2)+'\n')
raise SystemExit(0 if x['passed'] else 1)
