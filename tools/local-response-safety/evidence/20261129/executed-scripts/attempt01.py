from pathlib import Path
import subprocess,json,hashlib,datetime,time,os,signal,shutil
base=Path('/Users/m1/builds/pureline-local-response-safety-20261129-d2f58ca');source=base/'source';phase=base/'compile-controls-attempt01';phase.mkdir()
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
helptext=subprocess.check_output(['xcrun','swift','test','--help'],text=True)
for option in ['--scratch-path','--disable-automatic-resolution','--jobs','--filter','--xunit-output','--disable-dependency-cache']:
 assert option in helptext,option
cmd=['xcrun','swift','test','--package-path',str(source),'--scratch-path',str(base/'build'),'--disable-automatic-resolution','--disable-dependency-cache','--skip-update','--jobs','2','--filter','ResponseSafetyTests|PurelineLocalDocumentContainmentTests','--xunit-output',str(phase/'tests.xml')]
receipt={'schema_version':1,'phase':'model-free-local-response-controls','source_commit':'d2f58ca30fcfd391e1ab514d1d192cd1b648839f','source_inventory_sha256':'41e5afedc5b803ad20c3004a4b039c5a92ce1099cedaa1c8f6d59183f43b4daa','command':cmd,'started_at':now(),'model_calls':0,'public_requests':0,'free_before':shutil.disk_usage(base).free,'complete':False,'reaped':False}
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
   if time.monotonic()-start>1200:stop_reason='bounded-build-timeout';break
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
print((phase/'build-test.log').read_text(errors='replace')[-10000:])
raise SystemExit(0 if receipt['passed'] else 1)
