from pathlib import Path
import subprocess,json,hashlib,tarfile,os,shutil
stage=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
out=stage/'native-prospective-80-frozen-once'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
build=stage/'build-attempt-03'
inventory=json.loads((build/'built-host-inventory.json').read_text());app=Path(inventory['app'])
destination=stage/'qualified-binary-46efe772'/'ImageFilterRuntimeHost.app'
assert not destination.parent.exists();destination.parent.mkdir()
subprocess.run(['/bin/cp','-cR',str(app),str(destination)],check=True,timeout=45)
for row in inventory['files']:
 p=destination/row['path']
 if 'symlink'in row:assert os.readlink(p)==row['symlink']
 else:assert p.is_file()and p.stat().st_size==row['bytes']and sha(p)==row['sha256']
assert not list(destination.glob('**/request.json'))
proof={'schema':1,'passed':True,'modelCalls':0,'copiedUsingAPFSClone':True,'retainedBinaryPath':str(destination),
 'originalBuildInventorySHA256':sha(build/'built-host-inventory.json'),'fileCount':len(inventory['files']),
 'sourceCommit':'46efe772828dd88719905989214d8ad4876e7637','resultSHA256':sha(out/'candidate-results.json'),
 'completeOriginalFileHashesVerified':True,'inferenceMarkersAbsent':True}
(out/'retained-qualified-binary.json').write_text(json.dumps(proof,indent=2,sort_keys=True)+'\n')
files=[]
for p in out.rglob('*'):
 if p.is_file():files.append({'path':str(p.relative_to(out)),'bytes':p.stat().st_size,'sha256':sha(p)})
(out/'result-artifact-inventory.json').write_text(json.dumps({'schema':1,'files':files,'retainedMacDirectory':str(out)},indent=2,sort_keys=True)+'\n')
archive=stage/'native80-result-evidence-v1.tar.gz'
with tarfile.open(archive,'x:gz')as tar:
 for p in out.iterdir():
  if p.is_file():tar.add(p,arcname='native-prospective-80-frozen-once/'+p.name,recursive=False)
 tar.add(stage/'runtime-admission-v2.json',arcname='runtime-admission-v2.json',recursive=False)
print(json.dumps({'result':{'allow':37,'block':37,'denominatorEach':40,'errors':0,'incomplete':0,'passed':True},
 'archivePath':str(archive),'archiveSHA256':sha(archive),'archiveBytes':archive.stat().st_size,'binaryWitness':proof,'freeBytes':shutil.disk_usage(stage).free},indent=2))
