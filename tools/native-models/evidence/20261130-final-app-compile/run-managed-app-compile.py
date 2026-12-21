from pathlib import Path
from datetime import datetime,timezone
import subprocess,json,hashlib,tarfile,shutil,os,signal,time
ROOT=Path('/Users/m1/builds/pureline-wireguard-app-20261127')
STAGE=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/app-compile-8c8daa8b-20261130')
SOURCE='8c8daa8b5d61d2c02e61696ccb58a80303f0df94'
PLAN_SHA='228e0a5a31eeb318094d8ad133ce6b067e175982b913ba2c4054fd7acda95dec'
STORAGE='/Users/m1/.local/bin/mac-storage'
NATIVE80=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
OUT=STAGE/'attempt01';OUT.mkdir(exist_ok=False)
def now():return datetime.now(timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):p.write_text(json.dumps(d,indent=2,sort_keys=True)+'\n')
def free():return shutil.disk_usage(ROOT).free
receipt={'schema':1,'sourceCommit':SOURCE,'startedUTC':now(),'actualModelCalls':0,'signedArchive':False,'simulatorRuntimeTests':0,
 'scope':'one managed Debug arm64 Simulator HTTrailiOS app including PacketTunnel; no archive, signing or upload',
 'complete':False,'passed':False,'phases':[],'estimatedIncrementalBytes':int(.75*1024**3),'osReserveBytes':2*1024**3,'automaticRetry':False}
def persist():save(OUT/'receipt.json',receipt)
def reap(p):
 if p.poll() is not None:return {'exitCode':p.returncode,'signals':[]}
 assert os.getpgid(p.pid)==p.pid
 signals=['SIGTERM'];os.killpg(p.pid,signal.SIGTERM)
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:signals.append('SIGKILL');os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
 return {'exitCode':p.returncode,'signals':signals}
def run(name,command,cwd=ROOT,timeout=900,monitor=False):
 row={'name':name,'command':command,'startedUTC':now()};receipt['phases'].append(row);persist()
 log=OUT/(name+'.log');p=None
 try:
  with log.open('x') as stream:
   p=subprocess.Popen(command,cwd=cwd,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
   row['pid']=p.pid;persist();start=time.monotonic();minimum=free()
   while p.poll() is None:
    available=free();minimum=min(minimum,available)
    if monitor and available<receipt['osReserveBytes']:
     row['stoppedForOSReserve']=True;row['cleanup']=reap(p);break
    if time.monotonic()-start>timeout:
     row['timedOut']=True;row['cleanup']=reap(p);break
    time.sleep(1)
   row['exitCode']=p.returncode;row['minimumObservedFreeBytes']=minimum
 finally:
  if p is not None:row.setdefault('cleanup',reap(p))
  row['finishedUTC']=now()
  if log.exists():row['logSHA256']=sha(log)
  persist()
 return row,log
def verify_native80():
 inventory=json.loads((NATIVE80/'build-attempt-03/built-host-inventory.json').read_text())
 witness=NATIVE80/'qualified-binary-46efe772/ImageFilterRuntimeHost.app'
 for row in inventory['files']:
  p=witness/row['path']
  if 'symlink'in row:assert p.is_symlink() and os.readlink(p)==row['symlink']
  else:assert p.is_file() and sha(p)==row['sha256']
 assert not list(witness.rglob('request.json'))
 assert sha(NATIVE80/'native-prospective-80-frozen-once/receipt.json')=='12ae2be17c48257541fbf2ff6008cd23d5f79a952350e0ef5a4dcc3d8d866a2a'
 return {'fileCount':len(inventory['files']),'allHashesMatch':True,'requestMarkersAbsent':True,'originalReceiptUnmodified':True}
try:
 status=json.loads(subprocess.check_output([STORAGE,'status'],text=True));save(OUT/'storage-status-before.json',status)
 receipt['freeBefore']=free()
 assert sha(STAGE/'source-plan.json')==PLAN_SHA
 plan=json.loads((STAGE/'source-plan.json').read_text());assert plan['sourceCommit']==SOURCE
 hosts=[x for x in subprocess.check_output(['ps','-axo','pid=,command='],text=True).splitlines()if 'ImageFilterRuntimeHost.app/ImageFilterRuntimeHost' in x]
 assert not hosts and not list((ROOT/'iosapp/RuntimeFixtures').glob('*/request.json'))
 receipt['native80WitnessBefore']=verify_native80()
 prior=Path('/Users/m1/caches/DerivedData/pureline-wireguard-20261127/NativeCoverage972c73b/Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app/PurelineNativeCompiledAssets.json')
 assert sha(prior)=='86bed08f301030f3b0a6973c7e9ea2273d774fa7641576c64ef8c496bd17273b'
 for row in plan['files']:
  p=ROOT/row['path'];assert (sha(p) if p.is_file() else None)==row['baseSHA256'],row['path']
 for row in plan['vendorFiles']:assert sha(ROOT/'Vendor/AI-Image-Classifier'/row['path'])==row['sha256']
 for row in plan['existingSymlinks']:assert os.readlink(ROOT/row['path'])==row['symlink']
 archive=STAGE/plan['archive']['name'];assert sha(archive)==plan['archive']['sha256']
 changed={r['path']:r for r in plan['files'] if r['sha256']!=r['baseSHA256']}
 for rel,row in changed.items():
  p=ROOT/rel
  if p.is_file():
   back=OUT/'previous-source'/rel;back.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,back)
 with tarfile.open(archive) as tar:
  members=tar.getmembers();assert {m.name for m in members}==set(changed)
  for member in members:
   path=Path(member.name);assert member.isfile() and not path.is_absolute() and '..' not in path.parts
   data=tar.extractfile(member).read();assert hashlib.sha256(data).hexdigest()==changed[member.name]['sha256']
   dest=ROOT/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data);os.chmod(dest,int(changed[member.name]['mode'][-3:],8))
 for row in plan['files']:assert sha(ROOT/row['path'])==row['sha256']
 project=ROOT/'iosapp/HTTrailiOS.xcodeproj'
 shutil.copy2(project/'project.pbxproj',OUT/'previous-project.pbxproj')
 lock=project/'project.xcworkspace/xcshareddata/swiftpm/Package.resolved'
 old_lock=lock.read_bytes();save(OUT/'declared-xcode-package-lock.json',json.loads(old_lock))
 generated,_=run('generate',['/opt/homebrew/bin/xcodegen','generate'],ROOT/'iosapp',45)
 assert generated['exitCode']==0
 assert lock.read_bytes()==old_lock,'generated project changed frozen package lock'
 manage=['--workspace',str(ROOT),'--project','pureline','--profile','native-prospective80-7405261',
  '--dependency-file',str(ROOT/'Package.resolved'),'--dependency-file',str(ROOT/'iosapp/DependencyPins/SwiftDraw.json')]
 storage_plan=json.loads(subprocess.check_output([STORAGE,'plan',*manage],text=True));save(OUT/'storage-plan.json',storage_plan)
 assert storage_plan==json.loads((NATIVE80/'build-attempt-03/storage-plan.json').read_text())
 command=[STORAGE,'build',*manage,'--need-gib','.75','--margin-gib','2','--',
  '-project',str(project),'-scheme','HTTrailiOS','-configuration','Debug','-destination','generic/platform=iOS Simulator',
  '-onlyUsePackageVersionsFromResolvedFile','-disableAutomaticPackageResolution','-skipPackageUpdates',
  '-jobs','4','ARCHS=arm64','ONLY_ACTIVE_ARCH=YES','CODE_SIGNING_ALLOWED=NO','COMPILER_INDEX_STORE_ENABLE=NO',
  '-resultBundlePath',str(OUT/'Build.xcresult'),'build']
 built,log=run('managed-app-build',command,timeout=900,monitor=True)
 output=log.read_text(errors='replace')
 receipt['managedAdmissionGranted']='"managed_build":' in output
 receipt['storageAdmissionDenied']='next phase cannot fit:' in output
 if receipt['storageAdmissionDenied']:
  receipt['admissionDiagnostic']=[line for line in output.splitlines()if 'next phase cannot fit:' in line][-1]
 if built['exitCode']!=0:raise RuntimeError('managed-app-build-failed')
 products=Path(storage_plan['derived'])/'Build/Products/Debug-iphonesimulator'
 app=products/'HTTrailiOS.app';extension=app/'PlugIns/PacketTunnel.appex'
 assert app.is_dir() and extension.is_dir()
 for label,bundle in [('app',app),('packet-tunnel',extension)]:
  row,_=run('verify-'+label+'-assets',['/usr/bin/python3',str(ROOT/'scripts/pureline_native_assets.py'),'verify-bundle','--bundle',str(bundle)],timeout=45)
  assert row['exitCode']==0
  manifest=bundle/'PurelineNativeCompiledAssets.json';shutil.copy2(manifest,OUT/(label+'-compiled-native-manifest.json'))
  receipt[label+'CompiledManifestSHA256']=sha(manifest)
  listing=[]
  for p in sorted(bundle.rglob('*')):
   if p.is_symlink():listing.append({'path':str(p.relative_to(bundle)),'symlink':os.readlink(p)})
   elif p.is_file():listing.append({'path':str(p.relative_to(bundle)),'bytes':p.stat().st_size,'sha256':sha(p)})
  save(OUT/(label+'-bundle-inventory.json'),{'bundle':str(bundle),'files':listing})
 receipt['appExecutableSHA256']=sha(app/'HTTrailiOS')
 receipt['packetTunnelExecutableSHA256']=sha(extension/'PacketTunnel')
 receipt['passed']=True
except BaseException as e:
 receipt['errorClass']=type(e).__name__;receipt['errorMessage']=str(e)[:600]
finally:
 if 'plan' in locals():
  actual=[];valid=True
  for row in plan['files']:
   p=ROOT/row['path']
   if not p.is_file():valid=False;actual.append({'path':row['path'],'missing':True});continue
   value={'path':row['path'],'bytes':p.stat().st_size,'sha256':sha(p)}
   if value['sha256']!=row['sha256']:
    if row['path']=='iosapp/Info.plist':value['sourceGitSHA256']=row['sha256'];value['generatedBy']='XcodeGen from exact iosapp/project.yml'
    else:valid=False
   actual.append(value)
  vendor_valid=all(sha(ROOT/'Vendor/AI-Image-Classifier'/r['path'])==r['sha256'] for r in plan['vendorFiles'])
  save(OUT/'full-source-attestation.json',{'sourceCommit':SOURCE,'sourcePlanSHA256':PLAN_SHA,'runtimeFiles':actual,'vendorFiles':plan['vendorFiles'],
    'existingSymlinks':plan['existingSymlinks'],'unchangedClassifierAndAssets':plan['unchangedClassifierAndAssets'],'passed':valid and vendor_valid})
  receipt['sourceAttestationSHA256']=sha(OUT/'full-source-attestation.json')
  receipt['sourcePostCheckPassed']=valid and vendor_valid
  if not valid or not vendor_valid:receipt['passed']=False
 try:receipt['native80WitnessAfter']=verify_native80()
 except BaseException as e:receipt['native80WitnessAfterError']=str(e)[:200];receipt['passed']=False
 receipt.update({'complete':True,'finishedUTC':now(),'freeAfter':free()});persist()
 print(json.dumps(receipt,sort_keys=True))
