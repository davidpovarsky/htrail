import pathlib,json,hashlib,stat,zipfile,shutil,datetime,os
base=pathlib.Path('/Users/m1/builds/pureline-wireguard-app-20261127/Vendor/AI-Image-Classifier/AI-Image-Classifier/Models')
cache=pathlib.Path('/Users/m1/caches/pureline-mobileclip2s2-72424e7')
out=pathlib.Path('/Users/m1/builds/_artifacts/pureline-ci-qualified-mobileclip-20261202-convcab85')
expected=sorted([{"path":"MobileCLIP2S2-MODEL-LICENSE.md","bytes":6141,"sha256":"b939e6c51a3e6c4fd7ceb2d74e8a6e7dc4cb0a9cd995c08493031251914b0bef"},{"path":"MobileCLIP2S2ConversionReport.json","bytes":277,"sha256":"38db92db33e34a50b688e5b41369baf12e18e11ee9ab2f2edbae3ce55a0f90ce"},{"path":"MobileCLIP2S2ImageEncoder.mlpackage/Data/com.apple.CoreML/model.mlmodel","bytes":336826,"sha256":"b664729faa99f8c8ecdaac2f729435ff11d370abb2b3ee469e78a439bc21a5ad"},{"path":"MobileCLIP2S2ImageEncoder.mlpackage/Data/com.apple.CoreML/weights/weight.bin","bytes":71397632,"sha256":"aeddb3adbdfe179261639817572e49d1d1c19213f84a3bd913a7736e075388a9"},{"path":"MobileCLIP2S2ImageEncoder.mlpackage/Manifest.json","bytes":617,"sha256":"e57ac590814c8ba5b6606e457b6171a4d1ec11dfaa04dd7f9860d44cb9179412"},{"path":"MobileCLIP2S2ModelManifest.json","bytes":943,"sha256":"ccdfeb440160c94a7c9e694011f1e4b3a4dd6d42f7141a1cb6b4ad6359c2a8ac"},{"path":"MobileCLIP2S2PromptEmbeddings.json","bytes":59054,"sha256":"8f411353a134d8c32fd9d6e309bc228481fce5b8dd46e867a864c0f4d139aedf"}],key=lambda r:r['path'])
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def inv():
 rows=[]
 for row in expected:
  p=base/row['path'];s=p.lstat()
  assert stat.S_ISREG(s.st_mode) and not p.is_symlink(),str(p)
  got={'path':row['path'],'bytes':s.st_size,'sha256':sha(p)}
  assert got==row,(got,row)
  rows.append(dict(got,mtime_ns=s.st_mtime_ns))
 return rows
free_before=shutil.disk_usage(out.parent).free
before=inv()
out.mkdir(exist_ok=False)
archive=out/'pureline-mobileclip2-s2-source-qualified-v1.zip'
with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_STORED,allowZip64=False) as z:
 for row in expected:
  info=zipfile.ZipInfo(row['path'],date_time=(1980,1,1,0,0,0))
  info.create_system=3;info.external_attr=(stat.S_IFREG|0o644)<<16;info.compress_type=zipfile.ZIP_STORED
  with z.open(info,'w') as target,(base/row['path']).open('rb') as source:
   shutil.copyfileobj(source,target,1024*1024)
restored=[]
with zipfile.ZipFile(archive) as z:
 assert [r.filename for r in z.infolist()]==[r['path'] for r in expected]
 for row in expected:
  info=z.getinfo(row['path']);assert info.compress_type==zipfile.ZIP_STORED
  h=hashlib.sha256();size=0
  with z.open(info) as f:
   for b in iter(lambda:f.read(1024*1024),b''):h.update(b);size+=len(b)
  got={'path':row['path'],'bytes':size,'sha256':h.hexdigest()};assert got==row
  restored.append(got)
after=inv();assert before==after
provenance={}
for name in ['qualification-receipt.json','environment-receipt.json','conversion-receipt.json','input-receipt.json']:
 p=cache/name;raw=p.read_bytes();(out/name).write_bytes(raw);provenance[name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'source':str(p)}
receipt={'schema':1,'status':'PREPARED_NOT_PUBLISHED','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'archive':str(archive),'bytes':archive.stat().st_size,'sha256':sha(archive),'files':restored,'source_root':str(base),'source_before':before,'source_after':after,'source_unchanged':before==after,'source_manifest_sha256':'5f055ef9c666c99ef9c41b8b3603d49b606652701e84e0c3ba45c22b5cd059db','zip_format':{'compression':'ZIP_STORED','timestamp':'1980-01-01T00:00:00','mode':'100644','order':'lexicographic'},'provenance':provenance,'target':{'repository':'davidpovarsky/htrail','release_id':463435210,'tag':'pureline-native-assets-20261130','asset_name':archive.name,'new_unique_asset':True},'free_before_bytes':free_before,'free_after_bytes':shutil.disk_usage(out).free,'modelInferenceCalls':0,'modelConversions':0,'ciRuns':0,'publicationCalls':0,'archiveWriteCalls':0}
(out/'package-receipt.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
print(json.dumps(receipt))
