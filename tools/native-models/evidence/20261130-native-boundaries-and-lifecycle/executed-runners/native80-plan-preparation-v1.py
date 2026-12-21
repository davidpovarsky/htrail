from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,tarfile,importlib.util,types,subprocess,shutil
STAGE=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
WK=Path('/Users/m1/builds/pureline-placeholder-calibration-20261130')
BUILD=STAGE/'build-attempt-02'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
print('WK_FILES',[(str(p.relative_to(WK)),p.stat().st_size)for p in WK.rglob('*')if p.is_file()and '.app/'not in str(p)])
receipts=[p for p in WK.rglob('receipt.json')if '.app/'not in str(p)]
assert len(receipts)==1
receipt_path=receipts[0];r=json.loads(receipt_path.read_text());assert r['passed']and r['complete']and r['model_calls']==0 and not r['remote_requests_permitted']
rows=r['rows'];assert len(rows)==2 and {x['repeat']for x in rows}=={1,2}
assert all(x['encoded_sha256']=='ef0817e2b50b8fef86b79c6617543c1ba92d8b4e5ac4d4c579bc53aa9ae2f1f9' and x['encoded_bytes']==527 and x['passed'] and x['width']==640 and x['height']==400 and x['background']=='white' and x['resource_entries']==0 for x in rows)
assert rows[0]['pixel_sha256']==rows[1]['pixel_sha256']=='89e57df91bbf5e29c9e2a746e9b03ef489c909ade9e118cb6745a062f2f392b2'
for row in rows:
 for key,hashkey in [('rgba_file','pixel_sha256'),('png_file','png_sha256')]:assert sha(receipt_path.parent/row[key])==row[hashkey]
source=next(WK.glob('*.swift'));assert sha(source)=='c29d45900e423a00027b05513a250247630d3edc5123c82874a57185d9b22566'
assert sha(WK/'plan.json')==r['plan_sha256']=='fbbf642dadceec8928bf0ae45189df9a0686160f699c5641a1ca92aea1f66938'
extraction=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-placeholder-v1-20261130/source-extraction.json')
extract=json.loads(extraction.read_text())
proof={'schema':1,'passed':True,'modelCalls':0,'remoteRequestsPermitted':False,
 'bodySHA256':extract['bodySHA256'],'bodyBytes':527,'responsePolicySourceSHA256':extract['responsePolicySourceSHA256'],
 'sourceExtractionSHA256':sha(extraction),'rendererSourceSHA256':sha(source),
 'rendererPlanSHA256':sha(WK/'plan.json'),'rendererReceiptSHA256':sha(receipt_path),
 'repeatPixelExactMatch':True,'pixelSHA256':rows[0]['pixel_sha256'],'width':640,'height':400,'background':'white',
 'scope':'Independent browser decode of exact fixed native protected output. Classifier correctness must independently supply positive evidence and actual product output hash must match.'}
assert not (STAGE/'native-placeholder-decoder-proof.json').exists()
(STAGE/'native-placeholder-decoder-proof.json').write_text(json.dumps(proof,indent=2,sort_keys=True)+'\n')
b=json.loads((BUILD/'receipt.json').read_text());assert b['passed']and b['complete']and b['actualRealModelCalls']==0
plan={'schema':1,'phase':'native-prospective-80','sourceCommit':b['sourceCommit'],
 'stage':str(STAGE),'buildDirectory':'build-attempt-02',
 'derivedDataPath':b['derivedDataPath'],'sourcePackagesPath':b['sourcePackagesPath'],'packageCachePath':b['packageCachePath'],
 'sourceAttestationSHA256':b['sourceAttestationSHA256'],'compiledManifestSHA256':b['compiledManifestSHA256'],
 'buildReceiptSHA256':sha(BUILD/'receipt.json'),'binaryInventorySHA256':b['binaryInventorySHA256'],
 'testExecutableSHA256':b['testExecutableSHA256'],'appExecutableSHA256':b['appExecutableSHA256'],
 'runnerSHA256':sha(STAGE/'run_native_prospective80.py'),'helperSHA256':sha(STAGE/'coverage_runner_helpers.py'),
 'assetSourceManifestSHA256':'5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db',
 'configurationSHA256':'846bdaac889bad362bef681e2db6e3dab574c46e0255d462b5f82e8909754d1f',
 'corpusManifestSHA256':'925bf84dd809897981d0b6836f3cbdb993f9dd10886ba64c37f07622245103f0',
 'singleCandidate':True,'automaticRetry':False,'sourceMutationAuthorized':False,
 'allowMinimumCorrect':36,'blockMinimumValidPositiveCorrect':36,'allowDenominator':40,'blockDenominator':40,
 'maximumMobileCalls':960,'maximumMobilePreparationSmoke':1,
 'maximumNudeNetCallsStaticBound':1040,'maximumNudeNetWarmup':1,'maximumSupplementalCalls':80,
 'maximumExplicitCoreMLPredictionsIncludingWarmup':2082,
 'maximumVisionBodyRequests':80,'maximumVisionFaceRequests':80,'maximumTotalOpaqueVisionRequests':160,'maximumModelLoads':3,
 'countEvidence':'MobileCLIP and supplemental counters observed. NudeNet and Vision ceilings are static bounds in unchanged live control flow; no claim of internal Apple Vision forward counts.',
 'outerTimeoutSeconds':1200,'perRepresentationSeconds':60,
 'timeoutLimit':'Checks around synchronous model/decoder calls do not preempt a running CoreML operation; owned outer process is reaped on timeout.',
 'estimatedIncrementalBytes':536870912,'osMarginBytes':2147483648,
 'expectedProtectedOutputSHA256':proof['bodySHA256'],
 'responsePolicySourceSHA256':proof['responsePolicySourceSHA256'],
 'protectedOutputDecoderProofSHA256':sha(STAGE/'native-placeholder-decoder-proof.json'),
 'qualifiedKnown315ResultSHA256':'bf8a551390e85aaa4f4369453aa2e443f5f319a948c58c1f1afd49f243d4d860',
 'qualifiedKnown315ReceiptSHA256':'3b2cceb1e6b6949b9a45170b323971da3f46ac5668643f35214b6f7456bbb99b',
 'compiledModelEquivalenceSHA256':sha(STAGE/'compiled-model-equivalence-v1.json'),
 'known315Reuse':'All15 classifier/asset source files identical to972c73b; MIL/weights identical; only metadata field ordering differs in compiled packages; original315 failed zero-regression result retained.',
 'inferenceAuthorizedByThisPlan':False,
 'scope':'One frozen public corpus on arm64 iOS27 simulator using actual product initializer, representation adapter and response policy. No physical Network Extension or universal Internet claim.',
 'createdUTC':datetime.now(timezone.utc).isoformat()}
plan_file=STAGE/'execution-manifest-native80-v1.json';assert not plan_file.exists();plan_file.write_text(json.dumps(plan,indent=2,sort_keys=True)+'\n')
spec=importlib.util.spec_from_file_location('native80_frozen_driver',STAGE/'run_native_prospective80.py');driver=importlib.util.module_from_spec(spec);spec.loader.exec_module(driver)
pp,stage,helper=driver.load_plan(types.SimpleNamespace(execution_manifest=plan_file,execution_sha256=sha(plan_file)))
resource,fixtures=driver.verify(pp,stage)
assert not helper.host_processes()and not(resource/'request.json').exists()
preflight={'schema':1,'passed':True,'modelCalls':0,'rows':len(fixtures),'executionManifestSHA256':sha(plan_file),'freeBytes':shutil.disk_usage(STAGE).free,'ownedHostCount':0,'inferenceMarkerPresent':False}
(STAGE/'driver-readonly-preflight-v1.json').write_text(json.dumps(preflight,indent=2,sort_keys=True)+'\n')
archive=STAGE/'native80-preexecution-evidence-v1.tar.gz'
with tarfile.open(archive,'x:gz')as tar:
 for name in ['source-plan.json','source-plan-v2.json','corpus-plan.json','compiled-model-equivalence-v1.json','native-placeholder-decoder-proof.json','execution-manifest-native80-v1.json','driver-readonly-preflight-v1.json','run_native_prospective80.py','coverage_runner_helpers.py']:
  tar.add(STAGE/name,arcname=name,recursive=False)
 for folder in ['build-attempt-01','build-attempt-02']:
  for p in (STAGE/folder).iterdir():
   if p.is_file()and p.suffix in ['.json','.log','.swift']:tar.add(p,arcname=folder+'/'+p.name,recursive=False)
 for p in WK.rglob('*'):
  if p.is_file()and '.app/'not in str(p):tar.add(p,arcname='native-placeholder-wk/'+str(p.relative_to(WK)),recursive=False)
 for p in extraction.parent.iterdir():
  if p.is_file():tar.add(p,arcname='native-placeholder-source/'+p.name,recursive=False)
print(json.dumps({'planPath':str(plan_file),'planSHA256':sha(plan_file),'readOnlyPreflight':preflight,'archivePath':str(archive),'archiveSHA256':sha(archive),'archiveBytes':archive.stat().st_size,'buildReceiptSHA256':plan['buildReceiptSHA256']},indent=2))
