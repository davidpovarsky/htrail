from pathlib import Path
import datetime,hashlib,json,subprocess,time
root=Path('/mnt/development/projects/pureline-webkit-article-20261129-01')
runner=Path('/mnt/development/projects/pureline-integration-20261128/tools/wireguard-lab/webkit-lab/run_webkit_lab.py')
expected='29c4b7b84b0969638087f42f928fbeb1925901c496d7df33de1267df4f7d6e1d'
r={'schema':1,'source_commit':'e0339ff3318e4d4d48925041efcabb54dfe2460e','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'model_calls':0,'phases':[],'complete':False}
def save(): (root/'runner-receipt.json').write_text(json.dumps(r,indent=2)+'\n')
save()
try:
    phases=[('build',['--action','build','--tag','article29a'],300),('controls',['--action','controls','--tag','article29a','--control-modes','comparison-controls,navigation-replacement-control,document-token-control,gallery-control,stale-navigation'],300)]
    phases += [(label,['--action','browse','--comparison','direct','--tests',label,'--repeats','1','--timeout','50','--gallery-timeout','120','--tag','article29a'+label.replace('_','')],260) for label in ['wikipedia','google_images_query']]
    for name,args,limit in phases:
        assert hashlib.sha256(runner.read_bytes()).hexdigest()==expected
        start=time.monotonic()
        with (root/(name+'.log')).open('w') as log:
            p=subprocess.run(['/usr/bin/python3',str(runner),*args,'--output',str(root/(name+'.json'))],stdout=log,stderr=subprocess.STDOUT,timeout=limit)
        r['phases'].append({'phase':name,'exit_code':p.returncode,'elapsed_seconds':time.monotonic()-start,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()});save()
        if name in ['build','controls'] and p.returncode:raise RuntimeError('source_control_failed')
    r['complete']=True
except Exception as e:
    r['error_type']=type(e).__name__;r['error']=str(e)[:300]
finally:
    r['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();save()
