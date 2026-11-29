import pathlib,subprocess,json,time,datetime,os
root=pathlib.Path('/mnt/development/projects/pureline-headerless-mime-20261129/tools/filter-quality');out=pathlib.Path('/tmp/pureline-mime-prefix-controls-20261129-03');rows=[]
for name in ['check_mime_prefix.py','check_mime_prefix_hooks.py','check_image_destination.py','check_service_budget_hooks.py']:
 start=time.monotonic();p=subprocess.run(['/srv/pureline-poc/.venv/bin/python',str(root/name)],cwd=root,env={**os.environ,'PYTHONPATH':str(root)},capture_output=True,text=True,timeout=75)
 (out/(name+'.log')).write_text(p.stdout+p.stderr);rows.append({'name':name,'exit':p.returncode,'seconds':time.monotonic()-start,'summary':p.stdout[-1000:]})
 (out/'receipt.json').write_text(json.dumps({'rows':rows,'passed':all(r['exit']==0 for r in rows),'models':0,'network':0},indent=2)+'\n')
print(json.dumps({'passed':all(r['exit']==0 for r in rows),'count':len(rows)}))
raise SystemExit(0 if all(r['exit']==0 for r in rows) else 1)
