from pathlib import Path
import json,hashlib,subprocess,datetime,tarfile,shutil
b=Path('/Users/m1/builds/pureline-local-response-safety-20261129-d2f58ca');p=b/'compile-controls-attempt04-misdeclared'
j=json.loads((p/'receipt.json').read_text());assert j['passed'] is True and j['reaped'] is True
log=(p/'build-test.log').read_text(errors='replace')
matches=[line.split("Test Case '-[",1)[1].split("]' passed",1)[0] for line in log.splitlines() if line.startswith("Test Case '-[") and "]' passed " in line]
assert len(matches)==30 and len(set(matches))==30,len(matches)
assert len([x for x in matches if x.startswith('LocalPolicyTests.')])==12
assert len([x for x in matches if x.startswith('HTTrailCoreTests.')])==18
assert not any(line.startswith("Test Case '-[") and "]' failed " in line for line in log.splitlines())
inv=b/'source/source-inventory.json'
for row in json.loads(inv.read_text())['production_source_files']:
 assert hashlib.sha256((b/'source'/row['staged']).read_bytes()).hexdigest()==row['sha256']
rows=subprocess.check_output(['ps','-axo','pid=,args='],text=True).splitlines()
live=[r for r in rows if str(b) in r and any(k in r for k in ['swift-test','swift-frontend','xctest','xcodebuild'])]
assert not live,live
binaries={}
for file in (b/'build').glob('debug/*.xctest/Contents/MacOS/*'):
 if file.is_file():binaries[str(file.relative_to(b))]={'bytes':file.stat().st_size,'sha256':hashlib.sha256(file.read_bytes()).hexdigest()}
assert len(binaries)==2,binaries
summary={'schema_version':1,'recorded_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_commit':j['source_commit'],'source_inventory_sha256':hashlib.sha256(inv.read_bytes()).hexdigest(),'passed':True,'tests':matches,'counts':{'policy':12,'loopback':18,'failures':0},'models':0,'public_requests':0,'full_ios_build':False,'receipt_sha256':hashlib.sha256((p/'receipt.json').read_bytes()).hexdigest(),'log_sha256':hashlib.sha256((p/'build-test.log').read_bytes()).hexdigest(),'xunit_file_created':(p/'tests.xml').is_file(),'xml_sha256':hashlib.sha256((p/'tests.xml').read_bytes()).hexdigest() if (p/'tests.xml').is_file() else None,'compiled_test_binaries':binaries,'active_owned_processes':live,'free_bytes':shutil.disk_usage(b).free,'warnings_preserved':True}
(b/'misdeclared-evidence-summary.json').write_text(json.dumps(summary,indent=2)+'\n')
archive=b/'evidence-local-misdeclared-c7ea21f.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
 for file in sorted(p.iterdir()):tar.add(file,arcname='attempt04/'+file.name)
 tar.add(b/'misdeclared-stage-c7ea21f/receipt.json',arcname='stage/receipt.json')
 tar.add(inv,arcname='source-inventory.json')
 tar.add(b/'misdeclared-evidence-summary.json',arcname='summary.json')
print(json.dumps({'counts':summary['counts'],'receipt_sha256':summary['receipt_sha256'],'compiled_test_binaries':binaries,'free_bytes':summary['free_bytes'],'summary_sha256':hashlib.sha256((b/'misdeclared-evidence-summary.json').read_bytes()).hexdigest(),'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'archive_bytes':archive.stat().st_size}))