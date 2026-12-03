import pathlib,subprocess,json,datetime,time,re
root=pathlib.Path('/Users/m1/builds/pureline-wireguard-app-20261127');out=pathlib.Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/ipv6-containment-97e8f20')
r={'source_commit':'97e8f20e0c2a08c1286af355e1f790fbb72dc10f','scope':'Containment invariant and full existing WireGuard lifecycle unit suite; simulator cannot prove real NE/IPv6 routing','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'phases':[]}
def save():(out/'receipt.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
 commands=[('generate',['/opt/homebrew/bin/xcodegen','generate','--spec','project.wireguard-validation.yml']),('unit',['xcodebuild','-project',str(root/'iosapp/PurelineWireGuardValidation.xcodeproj'),'-scheme','PurelineWireGuardValidation','-derivedDataPath','/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Validation','-clonedSourcePackagesDirPath','/Users/m1/caches/DerivedData/pureline-wireguard-20261127/Validation/SourcePackages','-onlyUsePackageVersionsFromResolvedFile','-disableAutomaticPackageResolution','-skipPackageUpdates','-configuration','Debug','-destination','platform=iOS Simulator,id=6A58D1EB-9CA4-4714-9151-2FE8B54214D7','-jobs','4','ARCHS=arm64','ONLY_ACTIVE_ARCH=YES','CODE_SIGNING_ALLOWED=NO','COMPILER_INDEX_STORE_ENABLE=NO','-collect-test-diagnostics','never','-resultBundlePath',str(out/'WireGuard.xcresult'),'-only-testing:PurelineWireGuardTests','test'])]
 for name,cmd in commands:
  t=time.monotonic()
  with (out/(name+'.log')).open('w') as f:p=subprocess.run(cmd,cwd=root/'iosapp',stdout=f,stderr=subprocess.STDOUT,timeout=600)
  r['phases'].append({'name':name,'exit_code':p.returncode,'elapsed_seconds':round(time.monotonic()-t,3),'command':cmd});save()
  if p.returncode:raise RuntimeError(name+' failed exit '+str(p.returncode))
 r['outcome']='PASS'
except Exception as e:r['outcome']='FAIL';r['error']=type(e).__name__+':'+str(e)[:500]
finally:
 r['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();r['disk_after']=subprocess.run(['df','-k','/System/Volumes/Data'],capture_output=True,text=True).stdout;save()
