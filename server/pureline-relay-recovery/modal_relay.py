"""Private bounded microbatch relay. No URLs, image bytes or digests in telemetry."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from dataclasses import dataclass
from concurrent.futures import Future, TimeoutError as FutureTimeout
import base64, hashlib, hmac, json, os, queue, threading, time
import modal
from relay_recovery import direct_with_deadline, HardDeadlineWatchdog, watchdog_status

NAME="pureline-v6-private-t4-opt-20261205"
BACKEND="modal-t4-v6-opt"
ROOT=Path("/srv/pureline-poc/modal-client")
TOKEN=(ROOT/"relay.token").read_text().strip()
if len(TOKEN)<32:raise RuntimeError("invalid relay credential")
MAX_INPUT=4194304
MAX_BATCH_BYTES=8388608
TARGET_INLINE_BYTES=1700000
MAX_BATCH_ITEMS=4
MAX_RESPONSE=32*1024*1024
DEADLINE_SECONDS=22.0
HARD_RPC_SECONDS=36.0
STARTUP_SECONDS=115.0
HARD_STARTUP_SECONDS=128.0
# Must stay below scaledown_window: after this idle time the GPU may be gone,
# so readiness is awaited on its own clock before any image deadline starts.
WARM_IDLE_SECONDS=35.0
# How long one image may wait here, cold start included. Browsers abandon an
# image after about 60 s, so the relay answers before that.
JOB_SECONDS=52.0
SLOT_WAIT_SECONDS=5.0
GPU=modal.Cls.from_name(NAME,"PurelineGPU").with_options(region="eu",routing_region="eu-west",max_containers=1,scaledown_window=45)()
SLOTS=threading.BoundedSemaphore(4)

def emit(event,**fields):
    print(json.dumps({"event":event,"backend":BACKEND,**fields},separators=(",",":"),allow_nan=False),flush=True)

def ready_gpu():
    started=time.monotonic()
    res=direct_with_deadline(GPU.ready.remote, (), started+STARTUP_SECONDS)
    if res.get("backend")!=BACKEND or res.get("ready") is not True or not res.get("providers") or not all(v and v[0]=="CUDAExecutionProvider" for v in res["providers"].values()):
        raise RuntimeError("remote readiness rejected")
    emit("gpu_ready",ms=round((time.monotonic()-started)*1000,2))

def verify(row,body,mime):
    if not isinstance(row,dict) or row.get("ok") is not True or row.get("backend")!=BACKEND:
        raise ValueError("remote error")
    out=row.get("outcome",{})
    if out.get("content_hash")!=hashlib.sha256(body).hexdigest():
        raise ValueError("identity mismatch")
    action=out.get("decision",{}).get("action")
    replacement=out.get("replacement")
    if action not in {"allow","blur","replace"}:raise ValueError("invalid verdict")
    if action=="allow":
        if out["decision"].get("modelEvidenceComplete") is not True:
            raise ValueError("unsafe allow")
        if replacement is not None:
            pipeline=out["response"].get("pipeline",{})
            if mime.split(";",1)[0].strip().lower()!="image/svg+xml" or pipeline.get("svgPresentation")!="rasterized_allow" or out.get("replacement_mime_type")!="image/png":
                raise ValueError("unexpected allow replacement")
            png=base64.b64decode(replacement,validate=True)
            if not png.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(png).hexdigest()!=pipeline.get("svgInspectedRasterSHA256"):
                raise ValueError("invalid raster evidence")
    else:
        if not isinstance(replacement,str) or not replacement:raise ValueError("missing replacement")
        decoded=base64.b64decode(replacement,validate=True)
        if not decoded or decoded==body or out.get("replacement_mime_type") not in {"image/png","image/jpeg","image/webp","image/gif"}:
            raise ValueError("unsafe replacement")
    return out

@dataclass
class Job:
    body:bytes
    mime:str
    expires:float
    created:float
    future:Future

WARM=object()

class Batcher:
    """One bounded outstanding RPC, short coalescing window, per-input expiry."""
    def __init__(self,remote,ready=None,window=.012):
        self.remote=remote
        self.ready=ready
        self.warming=False
        self.warm_queued=False
        self.last_ok=time.monotonic()
        self.window=window
        self.q=queue.Queue(maxsize=16)
        self.last_start=0.0
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()
    def healthy(self):
        limit=HARD_STARTUP_SECONDS if self.warming else HARD_RPC_SECONDS
        started=self.last_start
        return self.thread.is_alive() and (not started or time.monotonic()-started<limit)
    def cold(self):
        return self.ready is not None and time.monotonic()-self.last_ok>=WARM_IDLE_SECONDS
    def prewarm(self):
        """Start loading the GPU for a page that is only now opening."""
        if self.warm_queued or self.warming or not self.cold():return False
        self.warm_queued=True
        try:self.q.put_nowait(WARM)
        except queue.Full:
            self.warm_queued=False
            return False
        return True
    def warm(self):
        started=time.monotonic()
        self.warming=True
        self.last_start=started
        try:
            self.ready()
            self.last_ok=time.monotonic()
        finally:
            self.last_start=0.0
            self.warming=False
    def submit(self,body,mime):
        j=Job(body,mime,time.time()+JOB_SECONDS,time.monotonic(),Future())
        self.q.put_nowait(j)
        try:return j.future.result(timeout=max(0,j.expires-time.time()))
        except FutureTimeout:
            j.future.cancel()
            raise
    def run(self):
        carry=None
        while True:
            first=carry or self.q.get()
            carry=None
            if first is WARM:
                try:
                    if self.cold():self.warm()
                except Exception as e:emit("warm_error",reason=type(e).__name__)
                finally:self.warm_queued=False
                continue
            jobs=[first];size=len(first.body);until=time.monotonic()+self.window
            while len(jobs)<MAX_BATCH_ITEMS:
                remaining=until-time.monotonic()
                if remaining<=0:break
                try:j=self.q.get(timeout=remaining)
                except queue.Empty:break
                if j is WARM:
                    self.warm_queued=False
                    continue
                if size+len(j.body)>min(MAX_BATCH_BYTES,TARGET_INLINE_BYTES):
                    carry=j;break
                jobs.append(j);size+=len(j.body)
            if self.cold():
                try:self.warm()
                except Exception as e:
                    emit("warm_error",reason=type(e).__name__)
                    for j in jobs:
                        if j.future.set_running_or_notify_cancel():j.future.set_exception(ValueError("remote unavailable"))
                    continue
            eligible=[]
            for j in jobs:
                if j.expires<=time.time():
                    j.future.cancel()
                    continue
                if j.future.set_running_or_notify_cancel():eligible.append(j)
            if not eligible:continue
            started=time.monotonic()
            self.last_start=started
            try:
                # The GPU worker refuses deadlines more than 35 s ahead, so it
                # gets the short inspection limit, never the full waiting time.
                remaining=min(DEADLINE_SECONDS,min(j.expires-time.time() for j in eligible))
                expires=time.time()+remaining
                res=direct_with_deadline(self.remote, ([(j.body,j.mime,expires) for j in eligible],),
                                         time.monotonic()+remaining)
                rpc_ms=round((time.monotonic()-started)*1000,2)
                rows=res.get("rows") if isinstance(res,dict) and res.get("backend")==BACKEND else None
                if not isinstance(rows,list) or len(rows)!=len(eligible):raise ValueError("bad batch response")
                self.last_ok=time.monotonic()
                for j,row in zip(eligible,rows):
                    try:
                        if j.expires<=time.time():raise TimeoutError("late result")
                        out=verify(row,j.body,j.mime)
                        model_ms=float(row["model_ms"])
                        queue_ms=round((started-j.created)*1000,2)
                        j.future.set_result({"ok":True,"outcome":out,"model_ms":model_ms,"backend":BACKEND,"rpc_ms":rpc_ms,"relay_queue_ms":queue_ms,"batch_size":len(eligible)})
                        emit("image_result",action=out["decision"]["action"],model_ms=model_ms,rpc_ms=rpc_ms,queue_ms=queue_ms,batch_size=len(eligible))
                    except Exception as e:
                        j.future.set_exception(ValueError("remote image failed"))
                        emit("image_error",reason=type(e).__name__,remote_reason=row.get("error","validation") if isinstance(row,dict) and row.get("ok") is False else "validation",rpc_ms=rpc_ms,batch_size=len(eligible))
            except Exception as e:
                self.last_ok=float("-inf")  # Recheck readiness before the next image.
                emit("batch_error",reason=type(e).__name__,batch_size=len(eligible),rpc_ms=round((time.monotonic()-started)*1000,2))
                for j in eligible:
                    if not j.future.done():j.future.set_exception(ValueError("remote batch failed"))
            finally:self.last_start=0.0

class BoundedHTTP(ThreadingHTTPServer):
    daemon_threads=True
    request_queue_size=16
    capacity=threading.BoundedSemaphore(8)
    def process_request(self,request,address):
        if not self.capacity.acquire(blocking=False):
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except BaseException:
            self.capacity.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.capacity.release()

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def setup(self):
        super().setup()
        self.connection.settimeout(3)
    def log_message(self,*args):pass
    def send_obj(self,status,value):
        body=json.dumps(value,separators=(",",":"),allow_nan=False).encode()
        if len(body)>MAX_RESPONSE:raise ValueError("response too large")
        self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.send_header("Connection","close");self.end_headers();self.wfile.write(body);self.close_connection=True
    def authorized(self):return hmac.compare_digest(self.headers.get("X-Pureline-Token",""),TOKEN)
    def do_GET(self):
        if self.path!="/health" or not self.authorized():
            self.send_obj(403,{"ready":False});return
        ready=BATCHER.healthy()
        self.send_obj(200 if ready else 503,{"ready":ready,"backend":BACKEND})
    def do_POST(self):
        if self.path=="/warm" and self.authorized():
            self.send_obj(202,{"ok":True,"started":BATCHER.prewarm()});return
        if self.path!="/filter" or not self.authorized():
            self.send_obj(403,{"ok":False});return
        if not BATCHER.healthy() or not SLOTS.acquire(timeout=SLOT_WAIT_SECONDS):
            self.send_obj(503,{"ok":False});return
        try:
            if self.headers.get("Transfer-Encoding") is not None:raise ValueError("unsupported transfer")
            length=int(self.headers.get("Content-Length","0"));mime=self.headers.get("X-Image-Mime","")
            if not 0<length<=MAX_INPUT or not mime.startswith("image/") or len(mime)>100:raise ValueError("invalid image request")
            body=self.rfile.read(length)
            if len(body)!=length:raise ValueError("short body")
            self.send_obj(200,BATCHER.submit(body,mime))
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as e:
            emit("relay_error",reason=type(e).__name__)
            try:self.send_obj(503,{"ok":False})
            except OSError:pass
        finally:SLOTS.release()

if __name__=="__main__":
    boot_started=time.monotonic()
    BATCHER=None
    watchdog=HardDeadlineWatchdog(lambda:watchdog_status(
        BATCHER,boot_started,startup_limit=HARD_STARTUP_SECONDS,rpc_limit=HARD_RPC_SECONDS),emit=emit)
    watchdog.start()
    ready_gpu()
    BATCHER=Batcher(GPU.inspect_batch.remote,ready=ready_gpu)
    server=BoundedHTTP(("127.0.0.1",int(os.environ.get("PURELINE_RELAY_PORT","18220"))),Handler)
    emit("relay_ready")
    server.serve_forever(poll_interval=.2)
