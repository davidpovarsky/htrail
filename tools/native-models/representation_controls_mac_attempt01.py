import pathlib,subprocess,json,hashlib,tarfile,os,signal,time,datetime,shutil
root=pathlib.Path('/Users/m1/builds/pureline-native-representation-support-20261129')
phase=root/'attempt01'
assert not phase.exists()
phase.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt={'schema':1,'source_commit':'a1b26b2a013a9fc8530b1600fe34405b08b7839b','started_at':now(),'model_calls':0,'public_requests':0,'passed':False,'complete':False,'reaped':False,'free_before':shutil.disk_usage(root).free}
active=None
def run(command,name,deadline):
 global active
 with (phase/(name+'.log')).open('wb') as log:
  active=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  receipt[name]={'pid':active.pid,'started_at':now(),'command':command}
  (phase/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
  rc=active.wait(timeout=deadline);receipt[name].update(returncode=rc,ended_at=now());active=None
  return rc
def unpack(archive,target,strip=False):
 assert not target.exists();target.mkdir()
 total=0
 with tarfile.open(archive) as t:
  for m in t.getmembers():
   if m.isdir():continue
   assert m.isfile(),'dependency link rejected'
   parts=pathlib.PurePosixPath(m.name).parts
   if strip:parts=parts[1:]
   assert parts and '..' not in parts and not pathlib.PurePosixPath(*parts).is_absolute()
   total+=m.size;assert total<=64*1024*1024
   p=target.joinpath(*parts);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(t.extractfile(m).read())
 return total
try:
 assert sha(root/'source-v1.tar.gz')=='494427f3966ac6ad7d7a8906a0fa12bcdbd1f1498fb1328e5b177a33b9c9c323'
 assert sha(root/'fixtures-v1.tar.gz')=='7cd306ddd37877519ee3c639fbb7f8f90710e9fae331694c8e8b127804af63bd'
 assert sha(root/'SwiftDraw-184372f.tar.gz')=='4670fc4193ff938e423d9307ae988ec77865707312b74bec6818121ba6c753aa'
 receipt['source_unpacked_bytes']=unpack(root/'source-v1.tar.gz',root/'source')
 receipt['fixture_unpacked_bytes']=unpack(root/'fixtures-v1.tar.gz',root/'fixtures')
 receipt['dependency_unpacked_bytes']=unpack(root/'SwiftDraw-184372f.tar.gz',root/'SwiftDraw',True)
 plan=root/'source/execution-plan.json'
 assert sha(plan)=='8a06e91a0fecde02abd320d1f48d4059f9c512564d712fc568e8412d387419d7'
 receipt['plan_sha256']=sha(plan);receipt['fixture_manifest_sha256']=sha(root/'fixtures/manifest.json')
 for item in json.loads(plan.read_text())['source_files']:assert sha(root/'source'/item['staged'])==item['sha256']
 assert sha(root/'SwiftDraw/Package.swift')=='3305cba215aaedc531a1714530492fab28af9a4c27797109fd9a164a071072f1'
 assert not [x for x in subprocess.check_output(['ps','-axo','pid=,command='],text=True).splitlines() if str(root) in x and ('swift-build' in x or 'swift build' in x or 'PurelineRepresentationControls ' in x)]
 receipt['toolchain']=subprocess.check_output(['xcrun','swift','--version'],text=True).strip()
 command=['xcrun','swift','build','--package-path',str(root/'source'),'--scratch-path',str(root/'build'),'--jobs','2','-c','release','--disable-automatic-resolution','--disable-dependency-cache','--skip-update']
 rc=run(command,'build',180)
 if rc==0:
  binary=root/'build/arm64-apple-macosx/release/PurelineRepresentationControls'
  assert binary.is_file();receipt['binary_sha256']=sha(binary)
  rc=run([str(binary),str(root/'fixtures'),'69ab8c49816d664ee4d44982a3e6403f2d0cbeffbe36a4bbd1206e4865cf3494',str(phase/'controls.json')],'controls',90)
  if (phase/'controls.json').exists():
   result=json.loads((phase/'controls.json').read_text())
   receipt['controls_sha256']=sha(phase/'controls.json')
   receipt['control_count']=len(result['tests'])
   receipt['control_failures']=[x for x in result['tests'] if not x['passed']]
   receipt['known_svg_rasterized']=sum(bool(x.get('rasterized')) for x in result['knownSVGInventory'])
   receipt['known_svg_unsupported']=[{'id':x['id'],'category':x.get('unsupportedCategory')} for x in result['knownSVGInventory'] if not x.get('rasterized')]
   receipt['passed']=rc==0 and result['passed'] and len(result['tests'])==56
 receipt['complete']=True
except Exception as e:
 receipt['error_type']=type(e).__name__;receipt['error']=str(e)[:400]
finally:
 if active is not None and active.poll() is None:
  os.killpg(active.pid,signal.SIGTERM)
  try:active.wait(timeout=10)
  except subprocess.TimeoutExpired:os.killpg(active.pid,signal.SIGKILL);active.wait(timeout=10)
 receipt['reaped']=active is None or active.poll() is not None
 receipt['ended_at']=now();receipt['free_after']=shutil.disk_usage(root).free
 receipt['owned_sizes_kiB']={}
 for p in [root/'source',root/'fixtures',root/'SwiftDraw',root/'build',phase]:
  if p.exists():receipt['owned_sizes_kiB'][p.name]=int(subprocess.check_output(['du','-sk',str(p)],text=True).split()[0])
 (phase/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
 with tarfile.open(root/'attempt01-evidence.tar.gz','w:gz') as t:
  for p in sorted(phase.rglob('*')):
   if p.is_file():t.add(p,arcname=p.relative_to(phase))
 print(json.dumps(receipt))

