import pathlib,subprocess,json,datetime,time,hashlib
root=pathlib.Path('/Users/m1/builds/pureline-wireguard-app-20261127');out=pathlib.Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-yolox-candidate-v2-ff3db5b');marker=root/'iosapp/RuntimeFixtures/NativeYOLOXExperiment20261128/request.json'
r={'source_state':'committed','source_commit':'ff3db5b7eba834561c8d8fda633e21d957701ce8','scope':'Fullnative41+240, supplementalYOLOX onlyafterbothemptynativepasses; existingthresholds/fixedbank;test-only','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'phases':[]}
def save():(out/'receipt.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
 commands=[('generate',['/opt/homebrew/bin/xcodegen','generate']),('runtime',['xcodebuild','-project',str(root/'iosapp/HTTrailiOS.xcodeproj'),'-scheme','HTTrailRuntimeTests','-derivedDataPath','/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Full','-clonedSourcePackagesDirPath','/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Full/SourcePackages','-onlyUsePackageVersionsFromResolvedFile','-disableAutomaticPackageResolution','-skipPackageUpdates','-configuration','Debug','-destination','platform=iOS Simulator,id=6A58D1EB-9CA4-4714-9151-2FE8B54214D7','-jobs','4','ARCHS=arm64','ONLY_ACTIVE_ARCH=YES','CODE_SIGNING_ALLOWED=NO','COMPILER_INDEX_STORE_ENABLE=NO','-collect-test-diagnostics','never','-resultBundlePath',str(out/'Runtime.xcresult'),'-only-testing:HTTrailRuntimeTests/NativeYOLOXContractTests','-only-testing:HTTrailRuntimeTests/PurelineNativeCoverageTests','-only-testing:HTTrailRuntimeTests/NativeYOLOXCandidateReplayTests/testSupplementalYOLOXAfterNativeFacesOnAllFrozen41AndOriginal240','test'])]
 for name,cmd in commands:
  start=time.monotonic()
  with (out/(name+'.log')).open('w') as f:p=subprocess.run(cmd,cwd=root/'iosapp',stdout=f,stderr=subprocess.STDOUT,timeout=900)
  r['phases'].append({'name':name,'exit_code':p.returncode,'elapsed_seconds':round(time.monotonic()-start,3),'command':cmd});save()
  if name=='generate':
   if p.returncode:raise RuntimeError('generatefailed')
   b=(root/'iosapp/Info.plist').read_bytes();r['generated_info_git_blob']=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest();save();assert r['generated_info_git_blob']=='99c00a0d6185fcb47b85fc8a90b4e839e46e0908'
 rows=[];summary=None
 with (out/'runtime.log').open(errors='replace') as log:
  for line in log:
   if 'PURELINE_NATIVE_YOLOX_CANDIDATE_ROW ' in line:rows.append(json.loads(line.split('PURELINE_NATIVE_YOLOX_CANDIDATE_ROW ',1)[1]))
   if 'PURELINE_NATIVE_YOLOX_CANDIDATE_SUMMARY ' in line:summary=json.loads(line.split('PURELINE_NATIVE_YOLOX_CANDIDATE_SUMMARY ',1)[1])
 (out/'partial-rows.json').write_text(json.dumps(rows,indent=2,sort_keys=True)+'\n');r['rows_observed']=len(rows)
 if summary:
  for s in summary['sets']:s['rows']=[x for x in rows if x['set']==s['name']]
  data=(json.dumps(summary,indent=2,sort_keys=True)+'\n').encode();(out/'candidate-results.json').write_bytes(data);r['candidate_sha256']=hashlib.sha256(data).hexdigest();r['quality_passed']=summary['passed'];assert len(rows)==281 and all(len(s['rows'])==s['total'] for s in summary['sets'])
 r['outcome']='PASS' if p.returncode==0 and summary and summary['passed'] else 'FAIL'
except Exception as e:r['outcome']='FAIL';r['error']=type(e).__name__+':'+str(e)[:500]
finally:
 if marker.exists():marker.unlink()
 r['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();r['disk_after']=subprocess.run(['df','-k','/System/Volumes/Data'],capture_output=True,text=True).stdout;save()
