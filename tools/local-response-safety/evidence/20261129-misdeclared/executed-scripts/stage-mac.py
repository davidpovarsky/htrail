from pathlib import Path
import json,hashlib,tarfile,shutil,datetime,subprocess
base=Path('/Users/m1/builds/pureline-local-response-safety-20261129-d2f58ca');source=base/'source'
phase=base/'misdeclared-stage-c7ea21f';phase.mkdir()
archive=base/'source-misdeclared-c7ea21f.tar.gz'
assert hashlib.sha256(archive.read_bytes()).hexdigest()=='dbb026a2a028f074ad2b73b10d1941d017bb2ade6c1b1f0b960ef1be201dcf09'
rows=subprocess.check_output(['ps','-axo','pid=,args='],text=True).splitlines()
assert not [r for r in rows if str(base) in r and any(k in r for k in ['swift-test','swift-frontend','xctest','xcodebuild'])]
old=source/'source-inventory.json'
assert hashlib.sha256(old.read_bytes()).hexdigest()=='fe1bb122f4223b3d0f92e0f5c2bf7821adad992cc9aa825faf581002fe2871b1'
oldj=json.loads(old.read_text())
for row in oldj['production_source_files']:
 p=source/row['staged'];assert p.is_file() and not p.is_symlink()
 assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'],row['staged']
assert hashlib.sha256((source/'Package.swift').read_bytes()).hexdigest()==oldj['generated_lab_manifest_sha256']
with tarfile.open(archive) as tar:
 members=tar.getmembers()
 assert all(m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in members)
 files={m.name:tar.extractfile(m).read() for m in members}
newj=json.loads(files['source-inventory.json'])
assert hashlib.sha256(files['source-inventory.json']).hexdigest()=='86ce79b8723f78389043b2c9e8fb86c95ed4d82fe959a85a0e50aa2cec7d5780'
assert newj['source_commit']=='c7ea21f802ca2294a7a7442f217a4dc2b186462c'
for row in newj['production_source_files']:
 assert hashlib.sha256(files[row['staged']]).hexdigest()==row['sha256']
changed=[]
for name,data in files.items():
 p=source/name
 if p.exists() and p.read_bytes()==data:continue
 if p.exists():
  backup=phase/'before'/name;backup.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,backup)
 else:assert name.startswith('Tests/HTTrailCoreTests/ProductPolicy/')
 changed.append({'path':name,'new_bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
for row in changed:
 p=source/row['path'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(files[row['path']])
receipt={'schema_version':1,'staged_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_commit':newj['source_commit'],'inventory_sha256':hashlib.sha256(files['source-inventory.json']).hexdigest(),'prior_inventory_sha256':'fe1bb122f4223b3d0f92e0f5c2bf7821adad992cc9aa825faf581002fe2871b1','changed':changed,'models':0,'compiled':False,'free_bytes':shutil.disk_usage(base).free,'main_app_modified':False,'dependencies_copied':0}
(phase/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt))