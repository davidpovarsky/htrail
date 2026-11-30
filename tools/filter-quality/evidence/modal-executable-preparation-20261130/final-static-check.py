
from pathlib import Path
import ast,hashlib,json,sys,tomllib
sys.dont_write_bytecode=True
root=Path('/mnt/development/projects/pureline-performance-20261130')
pkg=root/'tools/filter-quality/modal_diagnostic'
evidence=root/'tools/filter-quality/evidence/modal-executable-preparation-20261130'
sys.path.insert(0,str(pkg))
from common import load_frozen,verify_approval
plan,corpus,lock=load_frozen()
checks={}
for name in ('common.py','worker.py','launch.py','controls.py','guard_controls.py'):
 compile((pkg/name).read_text(),name,'exec',dont_inherit=True)
checks['all_python_sources_compile']=True
try: verify_approval(pkg/'approval.example.json')
except RuntimeError as error:
 assert str(error)=='unmet-launch-prerequisite:root_launch_authorized'
else: raise AssertionError('unapproved permit accepted')
checks['default_permit_fails_before_modal_import']=True
assert not ({'modal','onnxruntime','numpy','cv2','PIL'}&set(sys.modules))
checks['model_and_modal_imports_absent']=True
oldlock=json.loads((evidence/'controls-attempt01-source-lock.json').read_text())
def segment(path,name):
 text=path.read_text()
 node=next(n for n in ast.parse(text).body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name==name)
 return ast.get_source_segment(text,node)
parts={}
for name in ('OwnedWorker','SerialBroker'):
 old=segment(evidence/'controls-attempt01-common.py',name)
 new=segment(pkg/'common.py',name)
 assert old==new
 parts['common.'+name]=hashlib.sha256(new.encode()).hexdigest()
for path,name in [('launch.py','Archive'),('worker.py','synthetic')]:
 old=segment(evidence/('controls-attempt01-'+path),name)
 new=segment(pkg/path,name)
 assert old==new
 parts[path+':'+name]=hashlib.sha256(new.encode()).hexdigest()
assert hashlib.sha256((pkg/'controls.py').read_bytes()).hexdigest()==oldlock['files']['controls.py']
checks['original_14_control_code_paths_unchanged']=parts
guardlock=json.loads((evidence/'guard-controls-attempt01-source-lock.json').read_text())
for name in ('common.py','launch.py','guard_controls.py','controls.py'):
 assert hashlib.sha256((pkg/name).read_bytes()).hexdigest()==guardlock['files'][name]
checks['guard_7_control_implementation_unchanged']=True
cpu=tomllib.loads((pkg/'cpu-config.toml').read_text());gpu=tomllib.loads((pkg/'gpu-config.toml').read_text())
assert gpu['runtime']['provider_priority']==['CUDAExecutionProvider','CPUExecutionProvider']
gpu['runtime']['provider_priority']=cpu['runtime']['provider_priority']
assert gpu==cpu
checks['provider_priority_only_configuration_change']=True
worker=ast.parse((pkg/'worker.py').read_text())
factory=next(n for n in ast.walk(worker) if isinstance(n,ast.FunctionDef) and n.name=='session_factory')
guards=[n for n in factory.body if isinstance(n,ast.If) and 'session_attempts' in ast.unparse(n.test)]
assert len(guards)==1 and '>= 3' in ast.unparse(guards[0].test)
construct=next(n for n in ast.walk(factory) if isinstance(n,ast.Call) and ast.unparse(n.func)=='original_session_factory')
assert guards[0].lineno<construct.lineno
checks['three_session_attempt_hard_guard_before_constructor']=True
deps=json.loads((pkg/'dependencies.lock.json').read_text())
lines=[line for name in ('requirements.lock','opencv.lock') for line in (pkg/name).read_text().splitlines() if line.strip() and not line.startswith('#')]
assert len(lines)==len(deps['packages'])==16
for item in deps['packages']:
 assert sum(item['url'] in line and item['sha256'] in line for line in lines)==1
 assert item['wheel_downloaded'] is False
checks['all_16_wheel_urls_and_hashes_pinned_no_download']=True
assert plan['profile_uncompressed_max_bytes']==16*1024**2
assert plan['profile_temporary_files_max_bytes']==48*1024**2
assert plan['session_constructions']==3 and plan['zero_warmups']==3 and plan['ready_calls']==1
assert plan['hard_total_ort_max']==5247 and plan['hard_yunet_max']==138
assert plan['execution_authorized'] is False and plan['cpu_quality']['passed'] is False
assert len(corpus['rows'])==100 and len({row['sha256'] for row in corpus['rows']})==100
checks['fixed_resource_workload_and_failure_gates_preserved']=True
print(json.dumps({'passed':True,'checks':checks,'plan_sha256':lock['plan_sha256'],
 'source_lock_sha256':hashlib.sha256((pkg/'file-lock.json').read_bytes()).hexdigest(),
 'model_sessions':0,'model_forwards':0,'modal_account_calls':0,'model_or_image_assets_read':0,
 'binary_downloads':0,'scope':'Compilation, exact tested-code-path comparison, manifest/configuration/source gates only'},indent=2))
