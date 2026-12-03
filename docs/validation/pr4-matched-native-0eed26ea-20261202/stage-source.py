import pathlib,json,hashlib,tarfile,shutil,datetime,os,subprocess
w=pathlib.Path('/Users/m1/builds/pureline-wireguard-app-20261127');a=pathlib.Path('/Users/m1/builds/_artifacts/pureline-pr4-matched-0eed26ea-20261202-convcab85');old=pathlib.Path('/Users/m1/builds/_artifacts/pureline-release-20261202-convcab85')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,data):(a/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
receipt={'schema':1,'owner':'native_release','state':'checking','started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'head':'0eed26eae597e7dec8901fe72d2ceaeabb7513f5','tree':'6ec21ceee7d19f6c09c12913442349c9f0df3cfc','workspace':str(w),'changed':[],'removed':[],'preserved_r3_binaries':[]}
assert not (a/'staging-receipt.json').exists()
save('staging-receipt.json',receipt)
mp=a/'frozen-native-input-manifest-0eed26ea.json';assert sha(mp)=='0cb1e47939293893dbd02b030080f07ace4c975df4e7739093a56a0ca7d7cd25'
m=json.loads(mp.read_text());assert (m['head'],m['tree'])==(receipt['head'],receipt['tree'])
tar=a/m['archive']['name'];assert tar.stat().st_size==m['archive']['bytes'] and sha(tar)==m['archive']['sha256']
prior=json.loads((old/'integrated-input-manifest-0f31f9c.json').read_text());oldfiles={f['path']:f for f in prior['files']};newfiles={f['path']:f for f in m['files']}
bad=[]
for f in prior['files']:
 p=w/f['path']
 if f.get('symlink_target') is not None:ok=p.is_symlink() and str(p.readlink())==f['symlink_target']
 else:ok=p.is_file() and sha(p)==f['sha256']
 if not ok and f['path']=='iosapp/Info.plist':ok=p.is_file() and sha(p)=='ec352743b740e8bb409ba53c874650f183a3951cdb77aa90e2814a94b75ef0a4'
 if not ok:bad.append(f['path'])
assert not bad,('unowned source differences',bad)
unknown=[]
for root in ['Sources','Packages','iosapp']:
 for p in (w/root).rglob('*'):
  if p.suffix in ['.swift','.m','.mm','.c','.h'] and p.is_file() and str(p.relative_to(w)) not in oldfiles and str(p.relative_to(w)) not in newfiles:
   unknown.append(str(p.relative_to(w)))
assert not unknown,('unbound native source',unknown)
assert shutil.disk_usage(w).free >= 5*1024**3,'insufficient space for concrete 3GiB work plus 2GiB margin'
ref=pathlib.Path('/Users/m1/builds/_artifacts/pureline-ui-criteria-20261202-convcab85/binaries-before.json');rb=json.loads(ref.read_text())
prod=pathlib.Path('/Users/m1/caches/managed/derived/dba988bf1f980ff6fe2eb301/Build/Products/Debug-iphonesimulator')
for rel,v in rb.items():
 p=prod/rel;assert p.is_file() and p.stat().st_size==v['size'] and sha(p)==v['sha256'],('r3 witness mismatch',rel)
 dst=a/'retained-r3-binaries'/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst);assert sha(dst)==v['sha256']
 receipt['preserved_r3_binaries'].append({'source':str(p),'preserved':str(dst.relative_to(a)),'bytes':v['size'],'sha256':v['sha256']})
shutil.copy2(ref,a/'r3-binaries-before.json')
backup=a/'previous-source';backup.mkdir()
with tarfile.open(tar) as tf:
 payload={t.name:t for t in tf.getmembers() if t.isfile() or t.issym()}
 assert set(payload)==set(newfiles)
 for name,f in sorted(newfiles.items()):
  rel=pathlib.PurePosixPath(name);assert not rel.is_absolute() and '..' not in rel.parts
  p=w/name;member=payload[name];b=member.linkname.encode() if member.issym() else tf.extractfile(member).read()
  assert len(b)==f['bytes'] and hashlib.sha256(b).hexdigest()==f['sha256']
  symlink=f.get('symlink_target')
  if symlink is not None:assert (p.parent/symlink).resolve().is_relative_to(w.resolve())
  exists=p.exists() or p.is_symlink()
  same=(p.is_symlink() and str(p.readlink())==symlink) if symlink is not None else (p.is_file() and not p.is_symlink() and sha(p)==f['sha256'])
  if same:continue
  if exists:
   assert name in oldfiles,('unexpected existing input',name)
   bp=backup/name;bp.parent.mkdir(parents=True,exist_ok=True)
   if p.is_symlink():bp.with_suffix(bp.suffix+'.symlink-target').write_text(str(p.readlink()));p.unlink()
   else:shutil.copy2(p,bp)
  p.parent.mkdir(parents=True,exist_ok=True);assert p.parent.resolve().is_relative_to(w.resolve())
  if symlink is not None:
   if p.exists():p.unlink()
   p.symlink_to(symlink)
  else:p.write_bytes(b);p.chmod(0o755 if f['git_mode']=='100755' else 0o644)
  receipt['changed'].append({'path':name,'new_sha256':f['sha256'],'prior_preserved':exists})
 for name in sorted(set(oldfiles)-set(newfiles)):
  p=w/name
  if p.exists() or p.is_symlink():
   bp=backup/name;bp.parent.mkdir(parents=True,exist_ok=True);shutil.move(str(p),str(bp));receipt['removed'].append(name)
for f in m['files']:
 p=w/f['path'];actual=hashlib.sha256(str(p.readlink()).encode()).hexdigest() if f.get('symlink_target') is not None else sha(p)
 assert actual==f['sha256'],f['path']
receipt.update(state='staged',verified_files=len(m['files']),manifest_sha256=sha(mp),free_after=shutil.disk_usage(w).free,finished_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),generation_command=json.loads((old/'release-receipt.json').read_text())['phases'][4]['command'])
save('staging-receipt.json',receipt)
print(json.dumps({k:v for k,v in receipt.items() if k!='preserved_r3_binaries'}))
