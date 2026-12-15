import pathlib,subprocess,json,os,datetime,hashlib,sys
root=pathlib.Path('/mnt/development/projects/pureline-service-budget-20261129/tools/filter-quality')
out=pathlib.Path(__file__).parent
report={'schema':1,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'actual_models':False,'actual_sockets':False,'passed':False,'rows':[]}
try:
 for name in ['check_service_budget.py','check_service_budget_hooks.py','check_header_pool_ownership.py']:
  d=out/name.removesuffix('.py');d.mkdir()
  r=subprocess.run(['/srv/pureline-poc/.venv/bin/python',str(root/name)],env=dict(os.environ,PURELINE_EVIDENCE_DIR=str(d)),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=25)
  (d/'run.log').write_text(r.stdout)
  report['rows'].append({'name':name,'exit_code':r.returncode,'source_sha256':hashlib.sha256((root/name).read_bytes()).hexdigest()})
  if r.returncode: raise RuntimeError('control-failed:'+name)
 report['passed']=True
except BaseException as e:
 report['failure_class']=type(e).__name__
finally:
 report['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
 cg=pathlib.Path('/sys/fs/cgroup'+pathlib.Path('/proc/self/cgroup').read_text().split(':',2)[2].strip())
 report['cgroup']={n:(cg/n).read_text().strip() for n in ['memory.events','memory.peak','cpu.stat','pids.current']}
 (out/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps(report))
sys.exit(0 if report['passed'] else 1)
