import pathlib,json,subprocess,hashlib,tarfile,os,datetime,shutil,signal
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
root=pathlib.Path('/Users/m1/builds/pureline-native-representation-support-20261129')
phase=root/'attempt05-20261130'
phase.mkdir(exist_ok=False)
receipt={'schema':1,'source_commit':'06d8c5da3a892e803312c0a3d045d3111d51a3c0','started_at':now(),'model_calls':0,'public_requests':0,'phase':'compile only, no candidate pixels before independent reference freeze','complete':False,'passed':False,'free_before':shutil.disk_usage('/System/Volumes/Data').free,'estimated_incremental_bytes':268435456,'os_margin_bytes':2147483648,'custom_workflow_reason':'Retained standalone SwiftPM cache; mac-storage build wraps Xcode actions; live managed plan retained'}
def save(): (phase/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
try:
 assert receipt['free_before']>receipt['estimated_incremental_bytes']+receipt['os_margin_bytes'],'measured storage shortfall'
 old=json.loads((root/'source-20261130-v2.json').read_text())
 assert all(sha(root/'source'/x['staged'])==x['sha256'] for x in old['files']),'unowned staged source drift'
 for x in old['files']:
  target=phase/'previous-source'/x['staged'];target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/'source'/x['staged'],target)
 binary=root/'build/out/Products/Release/PurelineRepresentationControls'
 if binary.exists():shutil.copyfile(binary,phase/'previous-binary')
 plan=json.loads((root/'source-06d8c5d.json').read_text())
 assert sha(root/'source-06d8c5d.tar.gz')==plan['source_archive_sha256']=='0b80ad96f99e1dfff9909364c7487895e6be346fe4b7781c4d6d0c57b3a47741'
 with tarfile.open(root/'source-06d8c5d.tar.gz') as tar:
  members=tar.getmembers()
  assert len(members)==5 and all(m.isfile() and not pathlib.PurePosixPath(m.name).is_absolute() and '..' not in pathlib.PurePosixPath(m.name).parts for m in members)
  assert sum(m.size for m in members)<300000
  tar.extractall(root/'source')
 assert all(sha(root/'source'/x['staged'])==x['sha256'] for x in plan['files'])
 storage=subprocess.run(['/Users/m1/.local/bin/mac-storage','plan','--workspace',str(root),'--project','pureline','--profile','macOS-Release-representation','--dependency-file',str(root/'source/Package.swift'),'--dependency-file',str(root/'SwiftDraw/Package.swift')],capture_output=True,text=True,timeout=40)
 (phase/'storage-plan.json').write_text(storage.stdout);assert storage.returncode==0,storage.stderr
 receipt['source_plan_sha256']=sha(root/'source-06d8c5d.json')
 cmd=['xcrun','swift','build','--package-path',str(root/'source'),'--scratch-path',str(root/'build'),'--jobs','4','-c','release','--disable-automatic-resolution','--disable-dependency-cache','--skip-update']
 with (phase/'build.log').open('x') as log:
  p=subprocess.Popen(cmd,cwd=root,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  receipt['build']={'command':cmd,'pid':p.pid,'started_at':now()};save()
  try:rc=p.wait(timeout=180)
  except subprocess.TimeoutExpired:
   os.killpg(p.pid,signal.SIGTERM)
   try:p.wait(timeout=5)
   except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
   rc=p.returncode;receipt['build']['timeout']=True
  receipt['build'].update({'returncode':rc,'ended_at':now()})
 receipt['passed']=rc==0
 if rc==0:receipt['binary_sha256']=sha(binary)
 else:receipt['diagnostic_tail']=(phase/'build.log').read_text()[-5000:]
except Exception as e:receipt['failure']=str(e)[:700]
finally:
 receipt.update({'complete':True,'reaped':True,'ended_at':now(),'free_after':shutil.disk_usage('/System/Volumes/Data').free});save()
print(json.dumps(receipt))
