from pathlib import Path
import subprocess,json,hashlib,datetime,time,os,signal,shutil
base=Path('/Users/m1/builds/pureline-local-response-safety-20261129-d2f58ca');source=base/'source';phase=base/'compile-controls-attempt04-misdeclared';phase.mkdir()
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
inventory=source/'source-inventory.json'
assert hashlib.sha256(inventory.read_bytes()).hexdigest()=='86ce79b8723f78389043b2c9e8fb86c95ed4d82fe959a85a0e50aa2cec7d5780'
for row in json.loads(inventory.read_text())['production_source_files']:
 assert hashlib.sha256((source/row['staged']).read_bytes()).hexdigest()==row['sha256'],row['staged']
cmd=['xcrun','swift','test','--package-path',str(source),'--scratch-path',str(base/'build'),'--disable-automatic-resolution','--disable-dependency-cache','--skip-update','--jobs','2','--filter','ResponseSafetyTests|PurelineLocalDocumentContainmentTests','--xunit-output',str(phase/'tests.xml')]
receipt={'schema_version':1,'phase':'model-free-local-misdeclared-image-controls','source_commit':'c7ea21f802ca2294a7a7442f217a4dc2b186462c','source_inventory_sha256':'86ce79b8723f78389043b2c9e8fb86c95ed4d82fe959a85a0e50aa2cec7d5780','command':cmd,'started_at':now(),'model_calls':0,'public_requests':0,'free_before':shutil.disk_usage(base).free,'complete':False,'reaped':False}
(phase/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
process=None;start=time.monotonic();stop_reason=None
try:
 with (phase/'build-test.log').open('wb') as log:
  process=subprocess.Popen(cmd,cwd=source,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  receipt['pid']=process.pid
  while process.poll() is None:
   free=shutil.disk_usage(base).free
   receipt['minimum_free_bytes']=min(receipt.get('minimum_free_bytes',free),free)
   if free<400*1024*1024:stop_reason='disk-reserve';break
   if time.monotonic()-start>600:stop_reason='bounded-build-timeout';break
   time.sleep(2)
  if stop_reason:raise RuntimeError(stop_reason)
  receipt['returncode']=process.returncode;receipt['complete']=True
except Exception as exc:
 receipt['failure']=str(exc)
finally:
 if process is not None and process.poll() is None:
  os.killpg(process.pid,signal.SIGTERM)
  try:process.wait(timeout=12)
  except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=12)
 receipt['reaped']=process is None or process.poll() is not None
 receipt['ended_at']=now();receipt['wall_seconds']=time.monotonic()-start;receipt['free_after']=shutil.disk_usage(base).free
 if process is not None:receipt['returncode']=process.returncode
 receipt['passed']=receipt.get('complete',False) and receipt.get('returncode')==0 and receipt['reaped']
 (phase/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt))
print((phase/'build-test.log').read_text(errors='replace')[-14000:])
raise SystemExit(0 if receipt['passed'] else 1)
