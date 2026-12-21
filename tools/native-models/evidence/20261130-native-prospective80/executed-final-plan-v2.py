from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,tarfile,importlib.util,types,shutil
stage=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
prior=stage/'execution-manifest-native80-v1.json';plan=json.loads(prior.read_text())
build=stage/'build-attempt-03';b=json.loads((build/'receipt.json').read_text())
assert b['passed']and b['complete']and b['actualRealModelCalls']==0
assert b['compiledManifestSHA256']==plan['compiledManifestSHA256']
plan.update({'sourceCommit':b['sourceCommit'],'buildDirectory':'build-attempt-03',
 'sourceAttestationSHA256':b['sourceAttestationSHA256'],'buildReceiptSHA256':sha(build/'receipt.json'),
 'binaryInventorySHA256':b['binaryInventorySHA256'],'testExecutableSHA256':b['testExecutableSHA256'],
 'previousUnexecutedManifestSHA256':sha(prior),
 'revisionReason':'Optional corpus preflight skips only in unrelated builds without the optional folder; dedicated armed80 still requires all80 verified inputs and exactly1passed/0skipped. No product/model/policy/input change.',
 'createdUTC':datetime.now(timezone.utc).isoformat()})
p=stage/'execution-manifest-native80-v2.json';assert not p.exists();p.write_text(json.dumps(plan,indent=2,sort_keys=True)+'\n')
spec=importlib.util.spec_from_file_location('native80_frozen_driver',stage/'run_native_prospective80.py');driver=importlib.util.module_from_spec(spec);spec.loader.exec_module(driver)
pp,ss,helper=driver.load_plan(types.SimpleNamespace(execution_manifest=p,execution_sha256=sha(p)));resource,fixtures=driver.verify(pp,ss)
assert not helper.host_processes()and not(resource/'request.json').exists()
preflight={'schema':1,'passed':True,'modelCalls':0,'rows':len(fixtures),'executionManifestSHA256':sha(p),'freeBytes':shutil.disk_usage(stage).free,'ownedHostCount':0,'inferenceMarkerPresent':False}
(stage/'driver-readonly-preflight-v2.json').write_text(json.dumps(preflight,indent=2,sort_keys=True)+'\n')
archive=stage/'native80-preexecution-evidence-v2-delta.tar.gz'
with tarfile.open(archive,'x:gz')as tar:
 for name in ['source-plan-v3.json','execution-manifest-native80-v2.json','driver-readonly-preflight-v2.json']:
  tar.add(stage/name,arcname=name,recursive=False)
 for file in build.iterdir():
  if file.is_file()and file.suffix in ['.json','.log','.swift']:tar.add(file,arcname='build-attempt-03/'+file.name,recursive=False)
print(json.dumps({'planPath':str(p),'planSHA256':sha(p),'preflight':preflight,'buildReceiptSHA256':plan['buildReceiptSHA256'],'archivePath':str(archive),'archiveSHA256':sha(archive),'archiveBytes':archive.stat().st_size},indent=2))
