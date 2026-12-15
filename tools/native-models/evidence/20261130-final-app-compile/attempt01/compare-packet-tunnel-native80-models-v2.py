from pathlib import Path
import json,hashlib
OLD=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/native-prospective80-stage-7405261-20261130/qualified-binary-46efe772/ImageFilterRuntimeHost.app')
NEW=Path('/Users/m1/caches/managed/derived/dba988bf1f980ff6fe2eb301/Build/Products/Debug-iphonesimulator/HTTrailiOS.app/PlugIns/PacketTunnel.appex')
OUT=Path('/Users/m1/builds/_artifacts/pureline-fixes-20261128/app-compile-8c8daa8b-20261130/attempt01/packet-tunnel-native80-model-equivalence-v2.json')
def sha(b):return hashlib.sha256(b).hexdigest()
def vint(b,i):
 value=0;shift=0
 for _ in range(10):
  assert i<len(b);byte=b[i];i+=1;value|=(byte&127)<<shift
  if byte<128:return value,i
  shift+=7
 raise ValueError('varint-limit')
def map_run(b,start):
 pos=start;entries=[]
 while b[pos:pos+2]==b'\xa2\x06':
  length,begin=vint(b,pos+2);end=begin+length
  assert 0<length<=4096 and end<=len(b)
  entry=b[begin:end];assert entry[0]==10
  keysize,j=vint(entry,1);key=entry[j:j+keysize].decode('utf-8');j+=keysize
  assert entry[j]==18;value_size,j=vint(entry,j+1)
  value=entry[j:j+value_size].decode('utf-8');assert j+value_size==len(entry)
  assert key and key.isascii()
  entries.append((key,value,b[pos:end]));pos=end
 assert len(entries)>1 and len({x[0]for x in entries})==len(entries)
 return pos,entries
def normalize_metadata_map(b,permitted_keys=None):
 candidates=[]
 for start in range(len(b)-2):
  if b[start:start+2]!=b'\xa2\x06':continue
  try:
   end,entries=map_run(b,start)
   if any(x[0].startswith('com.github.apple.coremltools.') for x in entries) or (permitted_keys is not None and {x[0] for x in entries}==permitted_keys):
    candidates.append((start,end,entries))
  except (AssertionError,UnicodeDecodeError,IndexError,ValueError):pass
 assert candidates
 start,end,entries=max(candidates,key=lambda x:len(x[2]))
 canonical=b[:start]+b''.join(x[2]for x in sorted(entries))+b[end:]
 return canonical,{'prefixBytes':start,'suffixBytes':len(b)-end,'entryCount':len(entries),
  'prefixSHA256':sha(b[:start]),'suffixSHA256':sha(b[end:]),'entries':sorted((x[0],x[1])for x in entries)}
old=json.loads((OLD/'PurelineNativeCompiledAssets.json').read_text())
new=json.loads((NEW/'PurelineNativeCompiledAssets.json').read_text())
assert {k:v for k,v in old.items()if k!='models'}=={k:v for k,v in new.items()if k!='models'}
rows=[]
for model in old['models']:
 resource=model['resource'];selected=next(x for x in new['models']if x['resource']==resource)
 assert {x['path']for x in model['files']}=={x['path']for x in selected['files']}
 for file in model['files']:
  rel=file['path'];a=(OLD/(resource+'.mlmodelc')/rel).read_bytes();b=(NEW/(resource+'.mlmodelc')/rel).read_bytes()
  row={'resource':resource,'path':rel,'oldSHA256':sha(a),'newSHA256':sha(b),'bytes':len(a)}
  assert len(a)==len(b)
  if a==b:row.update(equivalent=True,kind='byte-identical')
  elif rel=='metadata.json':
   assert json.loads(a)==json.loads(b)
   row.update(equivalent=True,kind='JSON-object-identical-key-order-only',
    canonicalSHA256=sha(json.dumps(json.loads(a),sort_keys=True,separators=(',',':')).encode()))
  elif rel.endswith('coremldata.bin'):
   allowed={'Confidence threshold','IoU threshold'} if resource=='NudeNet320n' and rel=='coremldata.bin' else None
   ca,pa=normalize_metadata_map(a,allowed);cb,pb=normalize_metadata_map(b,allowed)
   if allowed is not None:
    for data,proof in [(a,pa),(b,pb)]:
     # This exact wrapper contains a Metadata field100 enclosing two unique
     # string key/value userDefined field100 entries. Confirm that framing.
     start=proof['prefixBytes'];assert start==523 and data[start-3:start-1]==b'\xa2\x06'
     length,begin=vint(data,start-1);assert begin==start and begin+length==len(data)-proof['suffixBytes']
     assert proof['entryCount']==2 and {x[0] for x in proof['entries']}==allowed
   assert ca==cb and pa==pb
   row.update(equivalent=True,kind='exact-unique-field100-key-value-records-reordered-only',
    canonicalSHA256=sha(ca),mapProof=pa)
  else:raise RuntimeError('unexpected-compiled-model-delta:'+resource+'/'+rel)
  rows.append(row)
result={'schema':2,'passed':True,'metadataGrammarReference':'https://apple.github.io/coremltools/mlmodel/Format/Model.html#metadata','additionalScopedMap':'NudeNet320n/coremldata.bin: exact unique Confidence threshold and IoU threshold metadata records only','modelCalls':0,'filesModified':False,
 'oldCompiledManifestSHA256':sha((OLD/'PurelineNativeCompiledAssets.json').read_bytes()),
 'newCompiledManifestSHA256':sha((NEW/'PurelineNativeCompiledAssets.json').read_bytes()),
 'sameBuildSourceIdentity':True,'sameMILAndWeightBytes':True,
 'allOtherBytesOutsideExactMapRunsUnchanged':True,'files':rows,
 'scope':'Compiled package semantic equivalence under serialization map/key ordering only; raw manifests and every raw file hash remain distinct and retained'}
assert not OUT.exists();OUT.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
print(json.dumps({'passed':True,'files':len(rows),'changed':[{k:v for k,v in x.items()if k!='mapProof'}for x in rows if x['kind']!='byte-identical'],'reportSHA256':sha(OUT.read_bytes())}))
