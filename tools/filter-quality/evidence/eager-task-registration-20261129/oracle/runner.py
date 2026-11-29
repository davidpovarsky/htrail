from pathlib import Path
import os,subprocess,json,sys,hashlib,datetime
ROOT=Path('/mnt/development/projects/pureline-response-budget-fix-20261129/tools/filter-quality')
OUT=Path('/srv/pureline-poc/quality-20261128/eager-publication-controls-20261129-01')
assert hashlib.sha256((ROOT/'downstream/process_pool.py').read_bytes()).hexdigest()=='0a625bac08b087b123cf1feda14f7e9c8f327410d866aa05c5b1f8d2c6aad905'
steps=[(f'{factory}-{suite}',['check_task_factory_regressions.py','--factory',factory,'--suite',suite],'factory-regression-receipt.json') for factory in ['default','eager'] for suite in ['budget','cancellation','ownership']]
steps += [('pinned-hooks',['check_service_budget_hooks.py'],'service-budget-hook-controls.json'),('terminal-race',['check_eager_terminal_cancel.py'],'eager-terminal-cancel-controls.json')]
rows=[]
report={'schema':1,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'model_calls':0,'model_sessions':0,'sockets':0,'passed':False,'rows':rows}
try:
 for name,args,receipt_name in steps:
  target=OUT/name;target.mkdir()
  env=os.environ.copy();env['PURELINE_EVIDENCE_DIR']=str(target)
  result=subprocess.run([sys.executable,'-B']+[str(ROOT/args[0])]+args[1:],cwd=ROOT,env=env,capture_output=True,text=True,timeout=30)
  (target/'stdout-stderr.log').write_text(result.stdout+result.stderr)
  receipt=json.loads((target/receipt_name).read_text()) if (target/receipt_name).exists() else {}
  row={'phase':name,'returncode':result.returncode,'passed':receipt.get('passed') is True,'cases':receipt.get('completed_cases',receipt.get('cases',len(receipt.get('rows',[])))),'receipt_sha256':hashlib.sha256((target/receipt_name).read_bytes()).hexdigest() if (target/receipt_name).exists() else None}
  rows.append(row);print(json.dumps(row),flush=True)
  if result.returncode or not row['passed']:raise RuntimeError('focused-control-failed:'+name)
 report['passed']=True
finally:
 report['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
 group=next(line.split(':',2)[2] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0:'))
 cgroup=Path('/sys/fs/cgroup')/group.lstrip('/')
 report['final_resources']={name:(cgroup/name).read_text() for name in ['memory.events','memory.peak','cpu.stat','pids.current','cgroup.procs']}
 report['runner_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
 (OUT/'summary.json').write_text(json.dumps(report,indent=2)+chr(10))
 print(json.dumps({'passed':report['passed'],'phases':len(rows),'summary':str(OUT/'summary.json')}),flush=True)
