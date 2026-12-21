import pathlib,json,hashlib,shutil,subprocess,time,datetime,os,signal
source=pathlib.Path('/Users/m1/builds/pureline-svg-composition-20261130/reference-inputs-v1')
manifest_path=source/'manifest.json'
manifest_sha=hashlib.sha256(manifest_path.read_bytes()).hexdigest()
assert manifest_sha=='b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003'
manifest=json.loads(manifest_path.read_text())
assert len(manifest['cases'])==14 and manifest['rendersPerCase']==2 and manifest['background']=='white' and manifest['pixelFormat']=='RGBA8-sRGB'
renderer=pathlib.Path('/Users/m1/builds/pureline-placeholder-calibration-20261130')
binary=renderer/'CalibrateOfflinePixels.app/Contents/MacOS/CalibrateOfflinePixels'
source_sha=hashlib.sha256((renderer/'CalibrateOfflinePixels.swift').read_bytes()).hexdigest()
binary_sha=hashlib.sha256(binary.read_bytes()).hexdigest()
assert source_sha=='c29d45900e423a00027b05513a250247630d3edc5123c82874a57185d9b22566'
assert binary_sha=='199d360e2eca36529f6c569c1bdd703c01a36752eb1bfc30ba4e633339501d57'
root=pathlib.Path('/Users/m1/builds/pureline-svg-reference-20261130');root.mkdir()
inputs=root/'inputs';inputs.mkdir()
shutil.copyfile(manifest_path,root/'source-manifest.json')
shutil.copyfile(renderer/'CalibrateOfflinePixels.swift',root/'CalibrateOfflinePixels.swift')
shutil.copyfile(renderer/'build-receipt.json',root/'existing-renderer-build-receipt.json')
fixtures=[]
for item in manifest['cases']+[{'id':'known-svg-00',**manifest['knownSource']}]:
 p=pathlib.Path(item['path'])
 p=p if p.is_absolute() else source/p
 raw=p.read_bytes()
 assert hashlib.sha256(raw).hexdigest()==item['sha256']
 if 'bytes' in item:assert len(raw)==item['bytes']
 dest=inputs/(item['id']+'.svg');dest.write_bytes(raw)
 fixtures.append({'label':item['id'],'path':str(dest),'sha256':item['sha256'],'mime':'image/svg+xml','width':item['width'],'height':item['height'],'background':'white','repeats':2,'retainPixels':True})
plans=[]
for index,subset in enumerate([fixtures[:8],fixtures[8:]],1):
 plan=root/('plan-'+str(index)+'.json')
 plan.write_text(json.dumps({'fixtures':subset},indent=2,sort_keys=True)+chr(10))
 plans.append({'path':str(plan),'sha256':hashlib.sha256(plan.read_bytes()).hexdigest(),'labels':[x['label'] for x in subset]})
prepared={'schema':1,'prepared_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_manifest_sha256':manifest_sha,'renderer_source_sha256':source_sha,'renderer_binary_sha256':binary_sha,'plans':plans,'candidate_outputs_inspected':0,'model_calls':0,'public_requests':0,'scope':'independent offline decode before candidate output comparison'}
(root/'prepared.json').write_text(json.dumps(prepared,indent=2,sort_keys=True)+chr(10))
results=[]
for index,item in enumerate(plans,1):
 out=root/('render-attempt-'+str(index));out.mkdir()
 cmd=[str(binary),'--plan',item['path'],'--output',str(out)]
 started=time.monotonic()
 p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
 start={'pid':p.pid,'command':cmd,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
 (root/('process-start-'+str(index)+'.json')).write_text(json.dumps(start,indent=2)+chr(10))
 try:stdout,stderr=p.communicate(timeout=45)
 except subprocess.TimeoutExpired:
  os.killpg(p.pid,signal.SIGTERM)
  try:stdout,stderr=p.communicate(timeout=5)
  except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);stdout,stderr=p.communicate(timeout=5)
 receipt=json.loads((out/'receipt.json').read_text()) if (out/'receipt.json').exists() else None
 result={'schema':1,'plan_sha256':item['sha256'],'pid':p.pid,'returncode':p.returncode,'elapsed_seconds':time.monotonic()-started,'owned_process_reaped':p.poll() is not None,'stdout':stdout,'stderr':stderr,'receipt':receipt}
 (root/('process-receipt-'+str(index)+'.json')).write_text(json.dumps(result,indent=2)+chr(10))
 results.append(result)
 assert p.returncode==0 and receipt and receipt['passed'] and receipt['complete']
 assert receipt['model_calls']==0 and receipt['blocked_navigations']==0
 assert len(receipt['rows'])==len(item['labels'])*2
 for label in item['labels']:
  rows=[x for x in receipt['rows'] if x['label']==label]
  assert len(rows)==2 and {x['repeat'] for x in rows}=={1,2}
  assert rows[0]['pixel_sha256']==rows[1]['pixel_sha256']
  for row in rows:
   assert row['passed'] and row['resource_entries']==0
   assert hashlib.sha256((out/row['rgba_file']).read_bytes()).hexdigest()==row['pixel_sha256']
   assert hashlib.sha256((out/row['png_file']).read_bytes()).hexdigest()==row['png_sha256']
   assert (out/row['rgba_file']).stat().st_size==row['width']*row['height']*4
summary={'schema':1,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_manifest_sha256':manifest_sha,'renderer_source_sha256':source_sha,'renderer_binary_sha256':binary_sha,'plans':plans,'renders':sum(len(x['receipt']['rows']) for x in results),'cases':len(fixtures),'all_repeats_pixel_identical':True,'all_owned_processes_reaped':all(x['owned_process_reaped'] for x in results),'model_calls':0,'public_requests':0,'candidate_outputs_inspected':0,'rows':[{'label':x['label'],'input_sha256':x['encoded_sha256'],'width':x['width'],'height':x['height'],'pixel_sha256':x['pixel_sha256'],'png_sha256':x['png_sha256'],'output_directory':str(root/('render-attempt-'+str(index)))} for index,result in enumerate(results,1) for x in result['receipt']['rows'] if x['repeat']==1],'elapsed_seconds':sum(x['elapsed_seconds'] for x in results)}
(root/'verified-summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+chr(10))
files={str(p.relative_to(root)):{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in root.rglob('*') if p.is_file()}
(root/'archive-manifest.json').write_text(json.dumps({'schema':1,'files':files},indent=2,sort_keys=True)+chr(10))
print(json.dumps(summary))
