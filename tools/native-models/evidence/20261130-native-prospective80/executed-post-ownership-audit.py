from pathlib import Path
from datetime import datetime,timezone
import subprocess,json,hashlib,os
stage=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
output=stage/'native-prospective-80-frozen-once'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
approved=output/'approved-marker.json';expected=sha(approved)
sim='6A58D1EB-9CA4-4714-9151-2FE8B54214D7';bundle='com.davidpovarsky.pureline.ImageFilterRuntimeHost'
query=subprocess.run(['xcrun','simctl','get_app_container',sim,bundle,'app'],capture_output=True,text=True,check=True,timeout=15)
container=Path(query.stdout.strip())
prefix=Path('/Users/m1/Library/Developer/CoreSimulator/Devices')/sim/'data/Containers/Bundle/Application'
assert container.is_relative_to(prefix)and container.name=='ImageFilterRuntimeHost.app'
marker=container/'PlugIns/HTTrailRuntimeTests.xctest/NativeProspective8020261130/request.json'
audit={'schema':1,'startedUTC':datetime.now(timezone.utc).isoformat(),'modelCalls':0,'newInference':False,'originalRunnerReceiptSHA256':sha(output/'receipt.json'),
 'originalRunnerReceiptModified':False,'installedOwnedMarkerFoundAfterInitialCleanup':marker.exists(),
 'cause':'Reused cleanup helper retained its older RESOURCE leaf name; built marker was removed but installed native80 marker was not inspected',
 'expectedOwnedMarkerSHA256':expected,'installedMarkerPath':str(marker),'passed':False}
assert marker.is_file()and not marker.is_symlink()and sha(marker)==expected
audit['removedSHA256']=sha(marker);marker.unlink();audit['removedExactOwnedInstalledMarker']=True
built=Path('/Users/m1/caches/managed/derived/dba988bf1f980ff6fe2eb301/Build/Products/Debug-iphonesimulator/ImageFilterRuntimeHost.app/PlugIns/HTTrailRuntimeTests.xctest/NativeProspective8020261130/request.json')
hosts=[l.strip()for l in subprocess.check_output(['ps','-axo','pid=,command='],text=True).splitlines()if 'ImageFilterRuntimeHost.app/ImageFilterRuntimeHost'in l]
source_markers=list(Path('/Users/m1/builds/pureline-wireguard-app-20261127/iosapp/RuntimeFixtures').glob('*/request.json'))
assert not marker.exists()and not built.exists()and not hosts and not source_markers
audit.update({'installedMarkerAbsent':True,'builtMarkerAbsent':True,'sourceMarkersAbsent':True,'remainingOwnedHosts':hosts,
 'passed':True,'finishedUTC':datetime.now(timezone.utc).isoformat()})
path=output/'post-run-ownership-audit.json';assert not path.exists();path.write_text(json.dumps(audit,indent=2,sort_keys=True)+'\n')
print(json.dumps(audit,sort_keys=True));print('auditSHA256',sha(path))
