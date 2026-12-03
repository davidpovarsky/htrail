import sys,runpy,json,pathlib,datetime,resource
root=pathlib.Path('/mnt/development/projects/pureline-performance-v5-20261128/tools/filter-quality')
base=pathlib.Path(__file__).parent
sys.path.insert(0,str(root))
from runtime_contract import prepare_runtime
prepare_runtime()
import onnxruntime as ort
import cv2
attempts=[]
def prohibited(*args,**kwargs):
 attempts.append('prohibited-model-load')
 raise RuntimeError('Real model creation prohibited in synthetic geometry controls')
ort.InferenceSession=prohibited
cv2.FaceDetectorYN_create=prohibited
started=datetime.datetime.now(datetime.timezone.utc).isoformat()
sys.argv=[str(root/'check_input_coverage.py'),'--output',str(base/'controls.json')]
code=0
try:
 runpy.run_path(str(root/'check_input_coverage.py'),run_name='__main__')
except BaseException as error:
 code=1
 (base/'error.json').write_text(json.dumps({'type':type(error).__name__,'detail':str(error)},indent=2)+'\n')
 raise
finally:
 (base/'runner-receipt.json').write_text(json.dumps({'schema':1,'started_utc':started,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':code,'model_load_attempts':attempts,'model_sessions':0,'model_forwards':0,'ru_maxrss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},indent=2)+'\n')
