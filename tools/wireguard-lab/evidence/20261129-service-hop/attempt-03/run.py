import pathlib,subprocess,json,datetime,time
out=pathlib.Path('/tmp/pureline-wk-servicehop-20261129-03')
tool='/mnt/development/projects/pureline-integration-20261128/tools/wireguard-lab/webkit-lab/run_webkit_lab.py'
rows=[];started=datetime.datetime.now(datetime.timezone.utc).isoformat()
for action in ['build','controls']:
 cmd=['/usr/bin/python3',tool,'--action',action,'--output',str(out/(action+'.json')),'--tag','servicehop29c']
 if action=='controls':cmd+=['--control-modes','comparison-controls']
 with (out/(action+'.log')).open('x') as log:
  p=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=150)
 rows.append({'phase':action,'exit':p.returncode})
 if p.returncode:break
result={'started_utc':started,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'phases':rows,'passed':len(rows)==2 and all(v['exit']==0 for v in rows),'model_calls':0,'public_browser_requests':0}
(out/'receipt.json').write_text(json.dumps(result,indent=2)+'\n')
raise SystemExit(0 if result['passed'] else 1)
