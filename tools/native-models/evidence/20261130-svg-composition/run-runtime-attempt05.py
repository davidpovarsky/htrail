import pathlib,json,subprocess,hashlib,os,datetime,shutil,signal
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
root=pathlib.Path('/Users/m1/builds/pureline-native-representation-support-20261129')
phase=root/'attempt05-20261130'
binary=root/'build/out/Products/Release/PurelineRepresentationControls'
refroot=pathlib.Path('/Users/m1/builds/pureline-svg-reference-20261130')
reference_proof=refroot/'reference-complete-v1.json'
assert sha(reference_proof)=='c7f3598978353ac3bc08423e8382ad677ddead15105cbd91af107f4b26ae8b61'
plan=json.loads((root/'source-06d8c5d.json').read_text())
assert all(sha(root/'source'/x['staged'])==x['sha256'] for x in plan['files'])
assert sha(binary)=='eb710388b465c1643c26b9aa81afa44f0eaedac26ae661982846d0f52766a96a'
assert sha(root/'fixtures/manifest.json')=='69ab8c49816d664ee4d44982a3e6403f2d0cbeffbe36a4bbd1206e4865cf3494'
assert sha(pathlib.Path('/Users/m1/builds/pureline-svg-composition-20261130/reference-inputs-v1/manifest.json'))=='b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003'
audit=json.loads((phase/'pre-runtime-marker-audit.json').read_text())
assert all(audit[x] for x in ['installedMarkerAbsent','builtMarkerAbsent','sourceMarkersAbsent','originalReceiptUnmodified']) and not audit['remainingHosts']
receipt={'schema':1,'sourceCommit':plan['source_commit'],'startedUTC':now(),'models':0,'publicRequests':0,
 'binarySHA256':sha(binary),'independentReferenceProofSHA256':sha(reference_proof),'referenceFrozenBeforeCandidateRuntime':True,
 'freeBefore':shutil.disk_usage(root).free,'phases':[],'complete':False,'passed':False}
out=phase/'runtime-receipt.json';assert not out.exists()
def save():out.write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')
def run(name,command,seconds):
 row={'name':name,'command':command,'startedUTC':now()};receipt['phases'].append(row);save()
 with (phase/(name+'.log')).open('x') as log:
  p=subprocess.Popen(command,cwd=root,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  row['pid']=p.pid;save()
  try:rc=p.wait(timeout=seconds)
  except subprocess.TimeoutExpired:
   row['timeout']=True;os.killpg(p.pid,signal.SIGTERM)
   try:p.wait(timeout=5)
   except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
   rc=p.returncode
 row.update({'returnCode':rc,'reaped':p.poll()is not None,'finishedUTC':now()});save()
 if rc!=0:raise RuntimeError(name+' process failed')
try:
 assert receipt['freeBefore']>2*1024**3+64*1024**2,'measured no-model runtime storage shortfall'
 run('legacy-controls',[str(binary),str(root/'fixtures'),'69ab8c49816d664ee4d44982a3e6403f2d0cbeffbe36a4bbd1206e4865cf3494',str(phase/'controls.json')],90)
 legacy=json.loads((phase/'controls.json').read_text())
 receipt['legacyControls']=len(legacy['tests'])
 receipt['legacyRawFailures']=[x for x in legacy['tests'] if not x['passed']]
 receipt['knownSVGRasterized']=sum(x['rasterized'] for x in legacy['knownSVGInventory'])
 receipt['knownSVGCount']=len(legacy['knownSVGInventory'])
 run('composition-controls',[str(binary),'composition','/Users/m1/builds/pureline-svg-composition-20261130/reference-inputs-v1','b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003',str(phase/'composition')],90)
 composition=json.loads((phase/'composition/controls.json').read_text())
 receipt['compositionControls']=len(composition['tests'])
 receipt['compositionFailures']=[x for x in composition['tests'] if not x['passed']]
 receipt['passed']=composition['passed'] and len(legacy['tests'])==64 and {x['name'] for x in receipt['legacyRawFailures']}=={'svg-independent-reference-nested-clips','svg-independent-reference-embedded-png'}
 receipt['pixelQualificationPending']=True
 receipt['sourcePostCheckPassed']=all(sha(root/'source'/x['staged'])==x['sha256'] for x in plan['files'])
except Exception as e:receipt['failure']=str(e)[:700]
finally:
 receipt.update({'complete':True,'finishedUTC':now(),'freeAfter':shutil.disk_usage(root).free});save()
print(json.dumps(receipt))
