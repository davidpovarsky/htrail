from pathlib import Path
from datetime import datetime,timezone
import subprocess,json,hashlib,tarfile,shutil,os,signal,time
ROOT=Path('/Users/m1/builds/pureline-wireguard-app-20261127')
STAGE=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
SOURCE='e8bf8f33e47f8eb3964c4a3477a33923da8814cd'
PLAN='728f62868af8a82f5557eb24602985c291ed7cfae18b1db25d122f790f135227'
SIM='6A58D1EB-9CA4-4714-9151-2FE8B54214D7'
BUNDLE='com.davidpovarsky.pureline.ImageFilterRuntimeHost'
RESOURCE='NativeProspective8020261130'
STORAGE='/Users/m1/.local/bin/mac-storage'
def now():return datetime.now(timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2,sort_keys=True,allow_nan=False)+'\n')
def hosts():return [l.strip()for l in subprocess.check_output(['ps','-axo','pid=,command='],text=True).splitlines()if 'ImageFilterRuntimeHost.app/ImageFilterRuntimeHost' in l]
def reap(p):
 if p.poll()is not None:return {'exitCode':p.returncode,'signals':[]}
 if os.getpgid(p.pid)!=p.pid:raise RuntimeError('owned-process-group')
 signals=['SIGTERM'];os.killpg(p.pid,signal.SIGTERM)
 try:status=p.wait(timeout=10)
 except subprocess.TimeoutExpired:signals.append('SIGKILL');os.killpg(p.pid,signal.SIGKILL);status=p.wait(timeout=5)
 return {'exitCode':status,'signals':signals}
out=STAGE/'build-attempt-02';out.mkdir(exist_ok=False)
receipt={'schema':1,'sourceCommit':SOURCE,'modelInferenceAuthorized':False,'actualRealModelCalls':0,
 'scope':'Test-harness compile correction, exact-source incremental build and one no-model frozen corpus/runtime identity test',
 'startedUTC':now(),'complete':False,'passed':False,'phases':[],'automaticRetry':False,
 'estimatedIncrementalBytes':int(.5*1024**3),'osMarginBytes':2*1024**3,
 'retainedPriorBuildAttempt':'build-attempt-01','productModelPolicyAndFixturesChanged':False}
save(out/'receipt.json',receipt)
def run(name,cmd,cwd=ROOT,timeout=600):
 row={'name':name,'command':cmd,'startedUTC':now()};receipt['phases'].append(row);save(out/'receipt.json',receipt)
 proc=None;log=out/(name+'.log')
 try:
  with log.open('x')as stream:
   proc=subprocess.Popen(cmd,cwd=cwd,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
   row['pid']=proc.pid;save(out/'receipt.json',receipt);row['exitCode']=proc.wait(timeout=timeout)
  if row['exitCode']!=0:raise RuntimeError(name+'-failed')
 finally:
  if proc is not None:row['cleanup']=reap(proc)
  row['finishedUTC']=now()
  if log.exists():row['logSHA256']=sha(log)
  save(out/'receipt.json',receipt)
 return log
started_host=False
try:
 status=json.loads(subprocess.check_output([STORAGE,'status'],text=True))
 save(out/'storage-status.json',{k:v for k,v in status.items()if k!='last_maintenance'})
 receipt['freeBefore']=shutil.disk_usage(ROOT).free
 if receipt['freeBefore']<receipt['estimatedIncrementalBytes']+receipt['osMarginBytes']:raise RuntimeError('disk-admission')
 assert sha(STAGE/'source-plan-v2.json')==PLAN
 plan=json.loads((STAGE/'source-plan-v2.json').read_text());assert plan['sourceCommit']==SOURCE
 if hosts() or list((ROOT/'iosapp/RuntimeFixtures').glob('*/request.json')):raise RuntimeError('active-host-or-inference-marker')
 target=ROOT/plan['singleFileUpdate']['path'];update=STAGE/plan['singleFileUpdate']['name']
 row=next(x for x in plan['files']if x['path']==plan['singleFileUpdate']['path'])
 assert sha(target)==row['baseSHA256'] and sha(update)==row['sha256']==plan['singleFileUpdate']['sha256']
 shutil.copy2(target,out/'previous-harness.swift');target.write_bytes(update.read_bytes())
 prior=Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/NativeCoverage972c73b/Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app')
 assert sha(prior/'PurelineNativeCompiledAssets.json')==plan['priorCompiledManifestSHA256']
 receipt['retainedPriorCompiledManifestSHA256']=sha(prior/'PurelineNativeCompiledAssets.json')
 for row in plan['files']:
  if row['path']!='iosapp/Info.plist':assert sha(ROOT/row['path'])==row['sha256'],row['path']
 for row in plan['vendorFiles']:assert sha(ROOT/'Vendor/AI-Image-Classifier'/row['path'])==row['sha256']
 for row in plan['existingSymlinks']:assert os.readlink(ROOT/row['path'])==row['symlink']
 corpus_plan=json.loads((STAGE/'corpus-plan.json').read_text())
 fixture=ROOT/'iosapp/RuntimeFixtures'/RESOURCE
 assert sha(fixture/'manifest.json')==corpus_plan['manifestSHA256']
 manifest=json.loads((fixture/'manifest.json').read_text())
 assert len(manifest['cases'])==80
 for row in manifest['cases']:
  p=fixture/row['asset_file'];assert sha(p)==row['sha256'] and p.stat().st_size==row['bytes']
 manage_args=['--workspace',str(ROOT),'--project','pureline','--profile','native-prospective80-7405261',
  '--dependency-file',str(ROOT/'Package.resolved'),'--dependency-file',str(ROOT/'iosapp/DependencyPins/SwiftDraw.json')]
 managed=json.loads(subprocess.check_output([STORAGE,'plan',*manage_args],text=True));save(out/'storage-plan.json',managed)
 assert managed==json.loads((STAGE/'build-attempt-01/storage-plan.json').read_text())
 pin=json.loads((ROOT/'iosapp/DependencyPins/SwiftDraw.json').read_text())
 common=['-project',str(ROOT/'iosapp/HTTrailiOS.xcodeproj'),'-scheme','HTTrailRuntimeTests',
  '-onlyUsePackageVersionsFromResolvedFile','-disableAutomaticPackageResolution','-skipPackageUpdates',
  '-configuration','Debug','-destination','platform=iOS Simulator,id='+SIM,'-jobs','4',
  'ARCHS=arm64','ONLY_ACTIVE_ARCH=YES','CODE_SIGNING_ALLOWED=NO','COMPILER_INDEX_STORE_ENABLE=NO','-collect-test-diagnostics','never']
 wrapper=[STORAGE,'build',*manage_args,'--need-gib','.5','--margin-gib','2','--']
 run('build-for-testing',wrapper+common+['-resultBundlePath',str(out/'Build.xcresult'),'build-for-testing'],timeout=720)
 app=Path(managed['derived'])/'Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app'
 run('verify-built-assets',['/usr/bin/python3',str(ROOT/'scripts/pureline_native_assets.py'),'verify-bundle','--bundle',str(app)],timeout=40)
 compiled=app/'PurelineNativeCompiledAssets.json'
 shutil.copy2(compiled,out/'compiled-native-manifest.json');receipt['compiledManifestSHA256']=sha(compiled)
 built_fixture=app/'PlugIns/HTTrailRuntimeTests.xctest'/RESOURCE
 assert sha(built_fixture/'manifest.json')==corpus_plan['manifestSHA256'] and not (built_fixture/'request.json').exists()
 started_host=True
 run('unarmed-runtime-preflight',wrapper+common+['-parallel-testing-enabled','NO','-resultBundlePath',str(out/'Preflight.xcresult'),
  '-only-testing:HTTrailRuntimeTests/PurelineNativeProspective80Tests/testFrozen80DataAndUnarmedRuntime','test-without-building'],timeout=180)
 result=subprocess.run(['xcrun','xcresulttool','get','test-results','summary','--path',str(out/'Preflight.xcresult')],capture_output=True,text=True,check=True,timeout=30)
 summary=json.loads(result.stdout);save(out/'preflight-summary.json',summary)
 assert summary.get('totalTestCount')==1 and summary.get('passedTests')==1 and summary.get('failedTests')==0 and summary.get('skippedTests')==0
 receipt['preflightSummarySHA256']=sha(out/'preflight-summary.json')
 actual=[]
 for row in plan['files']:
  p=ROOT/row['path'];value={'path':row['path'],'bytes':p.stat().st_size,'sha256':sha(p)}
  if value['sha256']!=row['sha256']:
   if row['path']!='iosapp/Info.plist':raise RuntimeError('post-build-source-drift:'+row['path'])
   value['sourceGitSHA256']=row['sha256'];value['generatedBy']='XcodeGen from exact iosapp/project.yml'
  actual.append(value)
 for row in plan['vendorFiles']:assert sha(ROOT/'Vendor/AI-Image-Classifier'/row['path'])==row['sha256']
 proof={'schema':1,'sourceCommit':SOURCE,'sourcePlanSHA256':PLAN,'runtimeFiles':actual,
  'vendorFiles':plan['vendorFiles'],'existingSymlinks':plan['existingSymlinks'],
  'unchangedClassifierAndAssets':plan['unchangedClassifierAndAssets'],
  'priorQualifiedSourceCommit':plan['priorQualifiedSourceCommit'],
  'priorCompiledManifestSHA256':plan['priorCompiledManifestSHA256'],'passed':True}
 save(out/'full-source-attestation.json',proof);receipt['sourceAttestationSHA256']=sha(out/'full-source-attestation.json')
 inventory=[]
 for p in sorted(app.rglob('*')):
  if p.is_symlink():inventory.append({'path':str(p.relative_to(app)),'symlink':os.readlink(p)})
  elif p.is_file():inventory.append({'path':str(p.relative_to(app)),'bytes':p.stat().st_size,'sha256':sha(p)})
 save(out/'built-host-inventory.json',{'app':str(app),'files':inventory})
 receipt['binaryInventorySHA256']=sha(out/'built-host-inventory.json')
 receipt['appExecutableSHA256']=sha(app/'ImageFilterRuntimeHost')
 receipt['testExecutableSHA256']=sha(app/'PlugIns/HTTrailRuntimeTests.xctest/HTTrailRuntimeTests')
 receipt['swiftDrawSourceRevision']=pin['revision']
 receipt['derivedDataPath']=managed['derived'];receipt['sourcePackagesPath']=managed['sources'];receipt['packageCachePath']=managed['packages']
 assert sha(compiled)==receipt['compiledManifestSHA256']
 assert not list((ROOT/'iosapp/RuntimeFixtures').glob('*/request.json'))
 receipt['passed']=True
except BaseException as error:
 receipt['errorClass']=type(error).__name__;receipt['errorMessage']=str(error)[:500]
finally:
 if started_host and hosts():
  stopped=subprocess.run(['xcrun','simctl','terminate',SIM,BUNDLE],capture_output=True,text=True,timeout=15)
  receipt['ownedHostTerminateExit']=stopped.returncode
  if stopped.returncode!=0:receipt['passed']=False
 receipt['remainingOwnedHostProcesses']=hosts()
 if receipt['remainingOwnedHostProcesses']:receipt['passed']=False
 receipt.update({'complete':True,'finishedUTC':now(),'freeAfter':shutil.disk_usage(ROOT).free})
 save(out/'receipt.json',receipt)
 print(json.dumps(receipt,sort_keys=True))
