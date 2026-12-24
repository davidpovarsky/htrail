"""Process-pool protocol adapter for authenticated local Modal relay."""
from pathlib import Path
import base64, hashlib, json, os, sys, urllib.request
PACKAGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PACKAGE))
from downstream.worker_protocol import read_message, encode_message
TOKEN=Path("/srv/pureline-poc/modal-client/relay.token").read_text().strip()
URL="http://127.0.0.1:"+os.environ.get("PURELINE_RELAY_PORT","18220")
def request(path,body=None,mime=None):
    headers={"X-Pureline-Token":TOKEN,"Connection":"close"}
    if mime:headers["X-Image-Mime"]=mime;headers["Content-Type"]="application/octet-stream"
    req=urllib.request.Request(URL+path,data=body,headers=headers)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req,timeout=54.0) as r:
        data=r.read(32*1024*1024+1)
        if r.status!=200 or len(data)>32*1024*1024:raise ValueError("relay response invalid")
    return json.loads(data)
def send(value):
    sys.stdout.buffer.write(encode_message(value));sys.stdout.buffer.flush()
if __name__=="__main__":
    health=request("/health")
    if health.get("ready") is not True or health.get("backend")!="modal-t4-v6-opt":raise RuntimeError("backend not ready")
    send({"ready":True,"providers":{"execution":["CUDAExecutionProvider"]}})
    while True:
        req=read_message(sys.stdin.buffer)
        if req is None:break
        try:
            body=base64.b64decode(req["body"],validate=True)
            if not 0<len(body)<=4194304:raise ValueError("input bounds")
            value=request("/filter",body,req["mime"])
            if value.get("ok") is not True or value.get("backend")!="modal-t4-v6-opt" or value["outcome"]["content_hash"]!=hashlib.sha256(body).hexdigest():raise ValueError("unverified result")
            out=value["outcome"]
            out["remote_timings"]={k:value[k] for k in ("model_ms","rpc_ms","relay_queue_ms","batch_size") if k in value}
            send({"ok":True,"outcome":out})
        except Exception:send({"ok":False,"error":"RemoteInferenceFailure"})
