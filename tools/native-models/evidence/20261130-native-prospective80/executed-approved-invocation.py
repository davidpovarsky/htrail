from pathlib import Path
import subprocess,json,hashlib,os,shutil
stage=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
plan=stage/'execution-manifest-native80-v2.json'
assert hashlib.sha256(plan.read_bytes()).hexdigest()=='32f49cc9a51e4896fe4a05f0418c9c879ecd71ed233d2490d72f8dc2b0ab0bf0'
status=json.loads(subprocess.check_output(['/Users/m1/.local/bin/mac-storage','status'],text=True))
management=['--workspace','/Users/m1/builds/pureline-wireguard-app-20261127','--project','pureline','--profile','native-prospective80-7405261',
 '--dependency-file','/Users/m1/builds/pureline-wireguard-app-20261127/Package.resolved',
 '--dependency-file','/Users/m1/builds/pureline-wireguard-app-20261127/iosapp/DependencyPins/SwiftDraw.json']
storage_plan=json.loads(subprocess.check_output(['/Users/m1/.local/bin/mac-storage','plan',*management],text=True))
assert storage_plan==json.loads((stage/'build-attempt-03/storage-plan.json').read_text())
admission={'schema':1,'approval':'root-native80-v2-20261130-one-pass','freeBytes':shutil.disk_usage(stage).free,
 'status':{k:v for k,v in status.items()if k!='last_maintenance'},'plan':storage_plan}
target=stage/'runtime-admission-v2.json';assert not target.exists();target.write_text(json.dumps(admission,indent=2,sort_keys=True)+'\n')
assert admission['freeBytes']>=536870912+2147483648
os.execv('/usr/bin/python3',['/usr/bin/python3',str(stage/'run_native_prospective80.py'),
 '--execution-manifest',str(plan),'--execution-sha256','32f49cc9a51e4896fe4a05f0418c9c879ecd71ed233d2490d72f8dc2b0ab0bf0',
 '--approved-slot','root-native80-v2-20261130-one-pass'])
