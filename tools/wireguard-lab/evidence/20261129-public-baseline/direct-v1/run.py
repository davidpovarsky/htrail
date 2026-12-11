from pathlib import Path
import datetime,hashlib,json,subprocess,time
root=Path('/mnt/development/projects/pureline-webkit-direct-20261129-01')
runner=Path('/mnt/development/projects/pureline-integration-20261128/tools/wireguard-lab/webkit-lab/run_webkit_lab.py')
source='133fc026438286a0e981b0dee1c22fcb10a23c48'
tests=['example','neverssl','google_search','google_images','google_images_query','wikipedia','commons','nature']
receipt={'schema':1,'source_commit':source,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'comparison':'direct','scope':'Mac WKWebView system-trust direct baseline, not iPad or network extension','tests':[],'complete':False}
def save(): (root/'runner-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
save()
for label in tests:
    assert hashlib.sha256(runner.read_bytes()).hexdigest()=='2f28d2f054d5a8b62cde3d98e2ee7c766e3943c417d4110386edd5d2b1314ec1'
    started=time.monotonic()
    record={'label':label,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    try:
        with (root/(label+'.log')).open('w') as log:
            p=subprocess.run(['/usr/bin/python3',str(runner),'--action','browse','--comparison','direct','--tests',label,'--repeats','1','--timeout','50','--gallery-timeout','120','--tag','direct29a'+label.replace('_',''),'--output',str(root/(label+'.json'))],stdout=log,stderr=subprocess.STDOUT,timeout=260)
        record['exit_code']=p.returncode
    except subprocess.TimeoutExpired:
        record['exit_code']=124;record['failure']='outer_runner_timeout'
        receipt['tests'].append(record);save();raise
    record['elapsed_seconds']=time.monotonic()-started
    record['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    receipt['tests'].append(record);save()
receipt['complete']=True
receipt['passed']=all(row['exit_code']==0 for row in receipt['tests'])
receipt['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();save()
