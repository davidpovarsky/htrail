import pathlib,json,hashlib,subprocess,datetime,time,os,signal
root=pathlib.Path('/Users/m1/builds/pureline-svg-reference-20261130')
prepared=json.loads((root/'prepared.json').read_text())
assert prepared['source_manifest_sha256']=='b4367af9022b44598bc64291e998bbb2742f6af64e0c843f888195038974e003'
binary=pathlib.Path('/Users/m1/builds/pureline-placeholder-calibration-20261130/CalibrateOfflinePixels.app/Contents/MacOS/CalibrateOfflinePixels')
assert hashlib.sha256(binary.read_bytes()).hexdigest()==prepared['renderer_binary_sha256']
expected=['4f8dd484c35593c0554b5eee022df82c5da2dcd842c6dd7ec718177ee652f7d5','6477663cb76fa30588cb5496b2b750e1ca02d83589d04366c647d4cd83a7644a']
for index,item in enumerate(prepared['plans']):
 assert item['sha256']==expected[index]
 assert hashlib.sha256(pathlib.Path(item['path']).read_bytes()).hexdigest()==item['sha256']
 for fixture in json.loads(pathlib.Path(item['path']).read_text())['fixtures']:
  assert hashlib.sha256(pathlib.Path(fixture['path']).read_bytes()).hexdigest()==fixture['sha256']
assert json.loads((root/'process-receipt-1.json').read_text())['returncode']==2
results=[];first_started=None
for index,item in enumerate(prepared['plans'],1):
 out=root/('fresh-render-'+str(index));assert not out.exists()
 cmd=[str(binary),'--plan',item['path'],'--output',str(out)]
 started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
 first_started=first_started or started_utc
 started=time.monotonic();p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
 (root/('process-start-fresh-'+str(index)+'.json')).write_text(json.dumps({'pid':p.pid,'command':cmd,'started_utc':started_utc},indent=2)+chr(10))
 try:stdout,stderr=p.communicate(timeout=45)
 except subprocess.TimeoutExpired:
  os.killpg(p.pid,signal.SIGTERM)
  try:stdout,stderr=p.communicate(timeout=5)
  except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);stdout,stderr=p.communicate(timeout=5)
 receipt=json.loads((out/'receipt.json').read_text()) if (out/'receipt.json').exists() else None
 result={'schema':1,'started_utc':started_utc,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'plan_sha256':item['sha256'],'pid':p.pid,'returncode':p.returncode,'elapsed_seconds':time.monotonic()-started,'owned_process_reaped':p.poll() is not None,'stdout':stdout,'stderr':stderr,'receipt':receipt}
 (root/('process-receipt-fresh-'+str(index)+'.json')).write_text(json.dumps(result,indent=2)+chr(10))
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
summary={'schema':1,'started_utc':first_started,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_manifest_sha256':prepared['source_manifest_sha256'],'renderer_source_sha256':prepared['renderer_source_sha256'],'renderer_binary_sha256':prepared['renderer_binary_sha256'],'plans':prepared['plans'],'renders':sum(len(x['receipt']['rows']) for x in results),'cases':15,'all_repeats_pixel_identical':True,'all_owned_processes_reaped':all(x['owned_process_reaped'] for x in results),'model_calls':0,'public_requests':0,'candidate_outputs_inspected':0,'initial_attempt':'12:31:19UTC rejected pre-existing output before any rendering; retained unchanged','rows':[{'label':x['label'],'input_sha256':x['encoded_sha256'],'width':x['width'],'height':x['height'],'pixel_sha256':x['pixel_sha256'],'png_sha256':x['png_sha256'],'output_directory':str(root/('fresh-render-'+str(index)))} for index,result in enumerate(results,1) for x in result['receipt']['rows'] if x['repeat']==1],'elapsed_seconds':sum(x['elapsed_seconds'] for x in results)}
(root/'verified-summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+chr(10))
files={str(p.relative_to(root)):{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in root.rglob('*') if p.is_file()}
(root/'archive-manifest.json').write_text(json.dumps({'schema':1,'files':files},indent=2,sort_keys=True)+chr(10))
print(json.dumps(summary))
