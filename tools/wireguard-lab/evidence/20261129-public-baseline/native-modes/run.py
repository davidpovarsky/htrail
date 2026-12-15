import json,pathlib,subprocess,datetime,time,os
out=pathlib.Path('/mnt/development/projects/pureline-webkit-public-modes-20261129-02')
runner='/mnt/development/projects/pureline-integration-20261128/tools/wireguard-lab/webkit-lab/run_webkit_lab.py'
record={'source_commit':'133fc026438286a0e981b0dee1c22fcb10a23c48','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'model_calls':0,'public_requests':0,'phases':[]}
for action in ['build','controls']:
 args=['python3',runner,'--action',action,'--tag','publicModes2','--output',str(out/(action+'.json'))]
 if action=='controls':args+=['--control-modes','trust,comparison-controls,health-control,proxy-health-control,proxy-negative']
 started=time.monotonic()
 with (out/(action+'.log')).open('x') as log:
  try:p=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=300);code=p.returncode
  except subprocess.TimeoutExpired:code=124
 record['phases'].append({'action':action,'exit_code':code,'elapsed_seconds':time.monotonic()-started})
 (out/'runner-receipt.json').write_text(json.dumps(record,indent=2)+'\n')
 if code!=0:break
record['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
record['passed']=len(record['phases'])==2 and all(p['exit_code']==0 for p in record['phases'])
(out/'runner-receipt.json').write_text(json.dumps(record,indent=2)+'\n')
