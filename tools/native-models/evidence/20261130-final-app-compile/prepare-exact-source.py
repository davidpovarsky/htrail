from pathlib import Path
import subprocess,json,hashlib,tarfile,os,pwd
root=Path('/mnt/development/projects/pureline-integration-20261128')
source='8c8daa8b5d61d2c02e61696ccb58a80303f0df94'
art=Path('/mnt/development/artifacts/pureline-native-release-20261130/app-compile-8c8daa8b')
art.mkdir(exist_ok=False)
git=['runuser','-u','ubuntu','--','git','-C',str(root)]
assert subprocess.check_output(git+['rev-parse',source],text=True).strip()==source
paths=subprocess.check_output(git+['ls-tree','-r','--name-only',source,'Package.swift','Package.resolved','Sources','Packages','Resources','iosapp','scripts'],text=True).splitlines()
tree=subprocess.check_output(git+['ls-tree','-r',source,'Package.swift','Package.resolved','Sources','Packages','Resources','iosapp','scripts'],text=True).splitlines()
modes={row.split('\t',1)[1]:row.split()[0] for row in tree}
regular=[p for p in paths if modes[p]=='100644' or modes[p]=='100755']
links=[p for p in paths if modes[p]=='120000']
remote="""from pathlib import Path
import json,hashlib,os
root=Path('/Users/m1/builds/pureline-wireguard-app-20261127')
paths=PATHS
rows=[]
for rel in paths:
 p=root/rel
 if p.is_symlink():rows.append({'path':rel,'symlink':os.readlink(p)})
 elif p.is_file():rows.append({'path':rel,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
 elif not p.exists():rows.append({'path':rel,'missing':True})
 else:raise RuntimeError('non-file:'+rel)
stage=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130')
old=stage/'source-plan-v3.json'
print(json.dumps({'files':rows,'native80SourcePlan':json.loads(old.read_text()),'native80SourcePlanSHA256':hashlib.sha256(old.read_bytes()).hexdigest()}))
""".replace('PATHS',repr(regular+links))
current=json.loads(subprocess.run(['runuser','-u','ubuntu','--','ssh','-o','BatchMode=yes','scaleway-mac','python3','-'],input=remote,capture_output=True,text=True,check=True,timeout=60).stdout)
(art/'mac-before-inventory.json').write_text(json.dumps(current,indent=2,sort_keys=True)+'\n')
old={r['path']:r for r in current['files']}
sha=lambda b:hashlib.sha256(b).hexdigest()
rows=[]
source_root=art/'source'
for rel in regular:
 data=subprocess.check_output(git+['show',source+':'+rel])
 assert 'symlink' not in old[rel]
 rows.append({'path':rel,'bytes':len(data),'sha256':sha(data),'baseSHA256':old[rel].get('sha256'),'mode':modes[rel]})
 if sha(data)!=old[rel].get('sha256'):
  p=source_root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);os.chmod(p,int(modes[rel][-3:],8))
for rel in links:assert old[rel].get('symlink')==subprocess.check_output(git+['show',source+':'+rel],text=True)
archive=art/'source-delta.tar.gz'
with tarfile.open(archive,'x:gz') as t:
 for row in rows:
  if row['sha256']!=row['baseSHA256']:t.add(source_root/row['path'],arcname=row['path'],recursive=False)
prior=current['native80SourcePlan']
unchanged=[]
for row in prior['unchangedClassifierAndAssets']:
 data=subprocess.check_output(git+['show',source+':'+row['path']])
 assert sha(data)==row['sha256']
 unchanged.append(row)
static='iosapp/ImageFilterIntegration/Core/PurelineImageRepresentation.swift'
assert sha(subprocess.check_output(git+['show',source+':'+static]))=='51c3ef7f4923b538f7be9bc5fe63d3372e50d7ce2c811c6edfe431c63e9cba8c'
plan={'schema':1,'sourceCommit':source,'root':'/Users/m1/builds/pureline-wireguard-app-20261127','files':rows,'existingSymlinks':[old[p] for p in links],
 'vendorFiles':prior['vendorFiles'],'vendorGitlink':subprocess.check_output(git+['ls-tree',source,'Vendor/AI-Image-Classifier'],text=True).strip(),
 'unchangedClassifierAndAssets':unchanged,'staticRepresentationSourceSHA256':'51c3ef7f4923b538f7be9bc5fe63d3372e50d7ce2c811c6edfe431c63e9cba8c',
 'native80SourcePlanSHA256':current['native80SourcePlanSHA256'],'native80QualifiedSource':'46efe772828dd88719905989214d8ad4876e7637',
 'native80QualifiedBinaryWitness':'/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130/qualified-binary-46efe772/ImageFilterRuntimeHost.app',
 'archive':{'name':archive.name,'bytes':archive.stat().st_size,'sha256':sha(archive.read_bytes())},
 'modelInferenceAuthorized':False,'signedArchiveAuthorized':False,'scope':'one Debug arm64 Simulator complete HTTrailiOS app and PacketTunnel dependency graph'}
p=art/'source-plan.json';p.write_text(json.dumps(plan,indent=2,sort_keys=True)+'\n')
u=pwd.getpwnam('ubuntu')
for p in [art]+list(art.rglob('*')):os.chown(p,u.pw_uid,u.pw_gid)
dest='/Users/m1/builds/_artifacts/pureline-fixes-20261128/app-compile-8c8daa8b-20261130'
subprocess.run(['runuser','-u','ubuntu','--','ssh','-o','BatchMode=yes','scaleway-mac','mkdir',dest],check=True,timeout=30)
subprocess.run(['runuser','-u','ubuntu','--','scp','-q','-o','BatchMode=yes',str(archive),str(art/'source-plan.json'),'scaleway-mac:'+dest+'/'],check=True,timeout=60)
print(json.dumps({'sourceCommit':source,'runtimeFiles':len(rows),'changedFiles':[r['path'] for r in rows if r['sha256']!=r['baseSHA256']],'vendorFiles':len(plan['vendorFiles']),'unchangedClassifierAndAssets':len(unchanged),'planSHA256':sha((art/'source-plan.json').read_bytes()),'archive':plan['archive'],'macStage':dest},indent=2))
