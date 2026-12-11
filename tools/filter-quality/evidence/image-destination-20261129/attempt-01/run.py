import sys,os,runpy,json,time,pathlib,hashlib
r=pathlib.Path('/mnt/development/projects/pureline-mime-routing-20261129/tools/filter-quality')
sys.path[:0]=[str(r),str(r/'downstream'),'/srv/pureline-poc/source/CrossPlatformImageFilter/src']
from runtime_contract import prepare_runtime
prepare_runtime()
import onnxruntime,cv2
counts={'model_create_attempts':0}
def deny(*a,**k):
 counts['model_create_attempts']+=1
 raise RuntimeError('real model creation forbidden in pure HTTP controls')
onnxruntime.InferenceSession=deny
cv2.FaceDetectorYN_create=deny
import resource
source_hashes={str(p.relative_to(r)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [r/'downstream/http_input.py',r/'check_image_destination.py',r/'downstream/embedded_images.py',r/'downstream/embedded_http.py',r/'check_embedded_images.py',r/'check_embedded_http.py',r/'downstream/pureline_addon_v2.py',r/'downstream/pureline_addon_candidate.py']}
started=time.monotonic();rows=[]
for name in ['check_image_destination.py','check_embedded_images.py','check_embedded_http.py']:
 sys.argv=[str(r/name)]
 try:runpy.run_path(str(r/name),run_name='__main__');code=0
 except SystemExit as e:code=e.code
 rows.append({'script':name,'exit':code})
 if code:break
result={'passed':all(x['exit']==0 for x in rows) and len(rows)==3 and counts['model_create_attempts']==0,'cases':rows,'counts':counts,'elapsed_seconds':time.monotonic()-started,'source_hashes':source_hashes,'max_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
pathlib.Path('/tmp/pureline-image-destination-20261129-01/receipt.json').write_text(json.dumps(result,indent=2)+'\n')
raise SystemExit(0 if result['passed'] else 1)
