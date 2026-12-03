import pathlib,json,hashlib,subprocess,datetime,time,os,signal,shutil,plistlib,traceback
A=pathlib.Path('/Users/m1/builds/_artifacts/pureline-pr4-matched-0eed26ea-20261202-convcab85')
W=pathlib.Path('/Users/m1/builds/pureline-wireguard-app-20261127')
D=pathlib.Path('/Users/m1/caches/managed/derived/dba988bf1f980ff6fe2eb301')
R={'schema':1,'owner':'native_release','head':'0eed26eae597e7dec8901fe72d2ceaeabb7513f5','tree':'6ec21ceee7d19f6c09c12913442349c9f0df3cfc','state':'starting','started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':os.getpid(),'scope':{'build_invocations':0,'test_invocations':0,'model_conversion':0,'model_inference':0,'signing_archive_export_upload':0,'simulator_changes':0,'github_dispatches':0},'phases':[]}
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p):
 d=hashlib.sha256()
 with pathlib.Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):d.update(b)
 return d.hexdigest()
def save():
 t=A/'build-receipt.tmp';t.write_text(json.dumps(R,ensure_ascii=False,indent=2)+'\n');t.replace(A/'build-receipt.json')
def phase(name,cmd,cwd,timeout):
 path=A/(name+'.log');assert not path.exists()
 row={'name':name,'command':cmd,'cwd':str(cwd),'started_at':now(),'state':'running','log':path.name};R['phases'].append(row);R['state']=name;save()
 started=time.monotonic()
 with path.open('wb') as log:
  p=subprocess.Popen(cmd,cwd=cwd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True);row['pid']=p.pid;save()
  try:code=p.wait(timeout=timeout)
  except subprocess.TimeoutExpired:
   row['timeout_seconds']=timeout;os.killpg(p.pid,signal.SIGTERM)
   try:code=p.wait(timeout=10)
   except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);code=p.wait()
 row.update(exit_code=code,seconds=round(time.monotonic()-started,3),finished_at=now(),state='completed',log_sha256=sha(path),log_bytes=path.stat().st_size);save()
 if code:raise RuntimeError(name+' failed with exit '+str(code))
 return path
def source_inventory():
 m=json.loads((A/'frozen-native-input-manifest-0eed26ea.json').read_text());items=[];bad=[]
 for f in m['files']:
  p=W/f['path'];actual=hashlib.sha256(str(p.readlink()).encode()).hexdigest() if f.get('symlink_target') is not None else sha(p)
  items.append({'path':f['path'],'expected_sha256':f['sha256'],'actual_sha256':actual})
  if actual!=f['sha256']:bad.append(items[-1])
 return items,bad
def bundle_manifest(root):
 entries=[]
 for p in sorted(root.rglob('*')):
  if p.is_symlink():entries.append({'path':str(p.relative_to(root)),'type':'symlink','target':str(p.readlink())})
  elif p.is_file():entries.append({'path':str(p.relative_to(root)),'type':'file','bytes':p.stat().st_size,'sha256':sha(p)})
 canonical=json.dumps(entries,sort_keys=True,separators=(',',':')).encode()
 return {'path':str(root),'entries':entries,'manifest_sha256':hashlib.sha256(canonical).hexdigest(),'files':sum(x['type']=='file' for x in entries),'bytes':sum(x.get('bytes',0) for x in entries)}
try:
 claim=A/'run-claim.json'
 with claim.open('x') as f:json.dump({'pid':os.getpid(),'head':R['head'],'started_at':R['started_at'],'single_build':True},f)
 save()
 inputs,bad=source_inventory();assert not bad,bad
 R['source_before']={'verified_files':len(inputs),'manifest_sha256':sha(A/'frozen-native-input-manifest-0eed26ea.json')}
 phase('generate-project',['/opt/homebrew/bin/xcodegen','generate'],W/'iosapp',90)
 inputs,bad=source_inventory()
 assert bad==[{'path':'iosapp/Info.plist','expected_sha256':'4d65222c03df4c5e7dc1cde7bfd8eafdc6614b64397b73675844289e9a7d48b0','actual_sha256':'ec352743b740e8bb409ba53c874650f183a3951cdb77aa90e2814a94b75ef0a4'}],bad
 R['generated_input_differences']=bad;R['generated_project_sha256']=sha(W/'iosapp/HTTrailiOS.xcodeproj/project.pbxproj')
 shutil.copy2(W/'iosapp/Info.plist',A/'generated-Info.plist')
 assetlog=phase('native-raw-preflight',['/usr/bin/python3',str(W/'scripts/pureline_native_assets.py'),'inspect-raw','--repo-root',str(W)],W,60)
 R['native_raw_before']=json.loads(assetlog.read_text());assert R['native_raw_before']['passed'];assert R['native_raw_before']['modelInferenceCalls']==0
 R['free_before_build']=shutil.disk_usage(W).free
 R['scope']['build_invocations']=1;save()
 cmd=['/Users/m1/.local/bin/mac-storage','build','--workspace',str(W),'--project','pureline','--profile','native-prospective80-7405261','--dependency-file',str(W/'Package.resolved'),'--dependency-file',str(W/'iosapp/DependencyPins/SwiftDraw.json'),'--need-gib','3','--margin-gib','2','--','-project',str(W/'iosapp/HTTrailiOS.xcodeproj'),'-scheme','HTTrailiOS','-configuration','Debug','-destination','generic/platform=iOS Simulator','-onlyUsePackageVersionsFromResolvedFile','-disableAutomaticPackageResolution','-skipPackageUpdates','-jobs','4','ARCHS=arm64','ONLY_ACTIVE_ARCH=YES','CODE_SIGNING_ALLOWED=NO','COMPILER_INDEX_STORE_ENABLE=NO','-resultBundlePath',str(A/'MatchedAppPacketTunnel.xcresult'),'build']
 buildlog=phase('matched-build',cmd,W,1200)
 lines=buildlog.read_text(errors='replace').splitlines()
 R['build_log_summary']={'build_succeeded_marker':any('** BUILD SUCCEEDED **' in l for l in lines),'codesign_action_lines':[l for l in lines if l.startswith('CodeSign ')],'errors':[l for l in lines if ': error:' in l][:40],'changed_source_compile_lines':[l for l in lines if ('SwiftCompile' in l or 'SwiftDriver' in l) and ('SharedFlowStore' in l or 'PurelineBoundedFlowSink' in l)],'native_attestation_lines':[l for l in lines if 'Verify Pureline native assets before signing' in l or 'sourceManifestSHA256' in l][-12:]}
 assert R['build_log_summary']['build_succeeded_marker']
 app=D/'Build/Products/Debug-iphonesimulator/HTTrailiOS.app';ext=app/'PlugIns/PacketTunnel.appex'
 assert app.is_dir() and ext.is_dir()
 for name,b in [('app',app),('tunnel',ext)]:
  path=phase('verify-'+name+'-native-assets',['/usr/bin/python3',str(W/'scripts/pureline_native_assets.py'),'verify-bundle','--bundle',str(b)],W,60)
  info=plistlib.loads((b/'Info.plist').read_bytes());exe=b/info['CFBundleExecutable'];arch=subprocess.check_output(['/usr/bin/lipo','-archs',str(exe)],text=True).strip()
  assert arch=='arm64',arch
  R[name]={'bundle_id':info['CFBundleIdentifier'],'version':info['CFBundleShortVersionString'],'build':info['CFBundleVersion'],'executable':str(exe),'executable_sha256':sha(exe),'architecture':arch,'native_assets':json.loads(path.read_text()),'mach_o_files':[{'path':str(p.relative_to(b)),'bytes':p.stat().st_size,'sha256':sha(p)} for p in [exe,*b.glob('*.dylib')] if p.is_file()]}
 assert R['app']['bundle_id']=='com.davidpovarsky.pureline'
 assert R['tunnel']['bundle_id']=='com.davidpovarsky.pureline.PacketTunnel'
 after=phase('native-raw-postflight',['/usr/bin/python3',str(W/'scripts/pureline_native_assets.py'),'inspect-raw','--repo-root',str(W)],W,60)
 R['native_raw_after']=json.loads(after.read_text());assert R['native_raw_after']==R['native_raw_before']
 inputs,bad=source_inventory();assert bad==R['generated_input_differences']
 R['source_after']={'verified_files':len(inputs),'generated_only_differences':bad}
 retained=A/'products/HTTrailiOS.app';retained.parent.mkdir();shutil.copytree(app,retained,symlinks=True)
 bm=bundle_manifest(app);rm=bundle_manifest(retained);assert bm['manifest_sha256']==rm['manifest_sha256']
 (A/'binary-resource-manifest.json').write_text(json.dumps({'source_bundle':bm,'retained_bundle':rm},ensure_ascii=False,indent=2)+'\n')
 R['retained_products']={'app':str(retained),'tunnel':str(retained/'PlugIns/PacketTunnel.appex'),'manifest_sha256':rm['manifest_sha256'],'manifest_file_sha256':sha(A/'binary-resource-manifest.json'),'files':rm['files'],'bytes':rm['bytes']}
 R['state']='PASS';R['free_after']=shutil.disk_usage(W).free;R['finished_at']=now();save()
except BaseException as e:
 R['state']='FAIL';R['error']=str(e);R['traceback']=traceback.format_exc();R['finished_at']=now();save();raise
