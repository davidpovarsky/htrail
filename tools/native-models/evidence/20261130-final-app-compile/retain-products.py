import pathlib,json,hashlib,subprocess,os,shutil,datetime,tarfile
r=pathlib.Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/app-compile-8c8daa8b-20261130')
out=r/'attempt01'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
receipt=json.loads((out/'receipt.json').read_text());assert receipt['passed'] and receipt['complete']
inv=json.loads((out/'app-bundle-inventory.json').read_text())
source=pathlib.Path(inv['bundle']);retained=r/'retained-product-8c8daa8b';assert not retained.exists()
assert shutil.disk_usage(r).free>2*1024**3+64*1024**2
retained.mkdir();subprocess.run(['cp','-c','-R',str(source),str(retained)],check=True,timeout=60)
app=retained/source.name
for row in inv['files']:
 p=app/row['path']
 if 'symlink' in row:assert p.is_symlink() and os.readlink(p)==row['symlink']
 else:assert p.is_file() and sha(p)==row['sha256']
assert not list(app.rglob('request.json'))
retention={'schema':1,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sourceCommit':receipt['sourceCommit'],'app':str(app),
 'inventorySHA256':sha(out/'app-bundle-inventory.json'),'fileCount':len(inv['files']),'allHashesMatch':True,'copyMethod':'APFS clone','noNewBuild':True,'modelCalls':0}
(out/'retained-product.json').write_text(json.dumps(retention,indent=2,sort_keys=True)+'\n')
summary=subprocess.run(['xcrun','xcresulttool','get','build-results','--path',str(out/'Build.xcresult')],capture_output=True,text=True,timeout=30)
if summary.returncode==0:(out/'build-summary.json').write_text(summary.stdout)
else:(out/'build-summary-command.json').write_text(json.dumps({'exitCode':summary.returncode,'stderr':summary.stderr[-1200:]}))
storage=json.loads((out/'storage-status-before.json').read_text())
(out/'storage-status-public-summary.json').write_text(json.dumps({'sourceReceiptSHA256':sha(out/'storage-status-before.json'),**{k:v for k,v in storage.items()if k!='last_maintenance'}},indent=2,sort_keys=True)+'\n')
signing=out/'signing';signing.mkdir()
for name in ['signing-readiness.json','signing-public-metadata.json','pre-app-storage-status.json','managed-pre-app-maintenance.json']:
 shutil.copy2(pathlib.Path('/Users/m1/builds/pureline-svg-composition-20261130')/name,signing/name)
archive=r/'evidence.tar.gz';assert not archive.exists();rows=[]
with tarfile.open(archive,'x:gz') as tar:
 for p in sorted(r.rglob('*')):
  relative=p.relative_to(r)
  if p.is_symlink() or not p.is_file() or 'retained-product-8c8daa8b' in relative.parts or 'Build.xcresult' in relative.parts or p==archive or p.name=='storage-status-before.json':continue
  if p.suffix not in ['.json','.log','.py','.gz','.swift','.plist','.yml','.pbxproj']:continue
  rows.append({'path':str(relative),'sha256':sha(p),'bytes':p.stat().st_size});tar.add(p,arcname=str(relative),recursive=False)
plan={'schema':1,'archiveSHA256':sha(archive),'archiveBytes':archive.stat().st_size,'files':rows}
(r/'evidence-manifest.json').write_text(json.dumps(plan,indent=2,sort_keys=True)+'\n')
print(json.dumps({'retention':retention,'buildSummaryExit':summary.returncode,'archiveSHA256':plan['archiveSHA256'],'archiveBytes':plan['archiveBytes'],'files':len(rows),'receiptSHA256':sha(out/'receipt.json'),'freeBytes':shutil.disk_usage(r).free}))
