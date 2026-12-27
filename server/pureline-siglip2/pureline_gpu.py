"""Private Modal inference with SigLIP 2 instead of MobileCLIP2. No public endpoint."""
from pathlib import Path
import hashlib
import json
import os
import sys
import threading
import time
import modal

from model_build import select_build

ROOT=Path("/srv/pureline-poc")
RELEASE=ROOT/"releases/20261224-v6-cold-start-catalog"
HERE=ROOT/"modal-client"
REMOTE="/opt/pureline-v6"
# A test copy gets its own app name, so deploying it can never replace the live engine.
# Each engine release has a new name too: the previous release goes back to its own engine.
NAME=os.environ.get("PURELINE_ENGINE_APP","pureline-siglip2-private-t4-updates-20261226")
SIGLIP=Path(__file__).resolve().parent
BUILD=select_build(SIGLIP, NAME, os.environ)
DOWNSTREAM=("siglip2_model.py","runtime_factory.py","svg_worker.py","exact_inputs.py")
ARTIFACTS=("siglip2_vision.onnx","siglip2_prompts.npz","runtime-manifest-siglip2.json")
FAST=Path(os.environ.get("PURELINE_FAST_DOWNSTREAM",SIGLIP.parent/"pureline-image-speed/downstream"))
BASE="nvidia/cuda@sha256:4d242f206abc4b9588a6506cce2d88932cc879849395aae3785075179718cc49"
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
contract=json.loads((RELEASE/"runtime-contract.json").read_text())
manifest=json.loads((ROOT/"models/runtime-manifest-fully-official.json").read_text())
# The licence of MobileCLIP2 forbids commercial use, so its files never enter this image.
manifest["models"]=[m for m in manifest["models"] if m["role"]!="mobileCLIP2"]
image=(modal.Image.from_registry(BASE,add_python="3.12")
    .entrypoint([])
    .apt_install("libcairo2=1.18.0-3build1")
    .pip_install_from_requirements(str(SIGLIP/"requirements-gpu.lock"),extra_options="--require-hashes --no-deps --only-binary=:all:")
    .pip_install_from_requirements(str(HERE/"v6-modal-20261204-opencv.lock"),extra_options="--require-hashes --no-deps --only-binary=:all: --target /srv/pureline-poc/official-candidate/vendor"))
files={}
for rel, expected in contract["classifier_files"].items():
    path=ROOT/"source"/rel
    if sha(path)!=expected: raise RuntimeError("classifier identity mismatch")
    files[str(path)]=str(path)
for rel, expected in contract["external_files"].items():
    if rel.startswith("official-candidate/vendor/"): continue
    path=ROOT/rel
    if sha(path)!=expected: raise RuntimeError("external identity mismatch")
    files[str(path)]=str(path)
for model in manifest["models"]:
    path=ROOT/"models"/model["runtimeFile"]
    if sha(path)!=model["runtimeSHA256"]: raise RuntimeError("model identity mismatch")
    files[str(path)]=str(path)
    for art in model.get("artifacts",[]):
        path=ROOT/"models"/art["file"]
        if sha(path)!=art["sha256"]: raise RuntimeError("model artifact identity mismatch")
        files[str(path)]=str(path)
for rel in ["runtime_contract.py","runtime-contract.json","approved-ui-rasters.json","downstream/animation_pipeline.py","downstream/face_fallback.py","downstream/svg_pipeline.py","downstream/worker_protocol.py","downstream/http_input.py"]:
    files[str(RELEASE/rel)]=REMOTE+"/"+rel
for local,remote in sorted(files.items()):
    image=image.add_local_file(local,remote,copy=True)
image=image.add_local_file(str(SIGLIP/"gpu.toml"),REMOTE+"/gpu.toml",copy=True)
for name in DOWNSTREAM:
    image=image.add_local_file(str(SIGLIP/"downstream"/name),REMOTE+"/downstream/"+name,copy=True)
for name in ARTIFACTS:
    image=image.add_local_file(str(BUILD/name),str(ROOT/"models"/name),copy=True)
image=image.env({"PURELINE_CLASSIFIER_SOURCE":"/srv/pureline-poc/source","PURELINE_RUNTIME_ROOT":"/srv/pureline-poc","OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1","MKL_NUM_THREADS":"1","PYTHONDONTWRITEBYTECODE":"1","PYTHONPATH":REMOTE})
for name in ("strong_blur.py","fast_decode.py","gpu_turn.py"):
    image=image.add_local_file(str(FAST/name),REMOTE+"/downstream/"+name,copy=True)
# Answers are remembered per engine, so everything that can change an answer must be in
# this fingerprint: models, thresholds, prompts, code and pinned libraries.
sources={**files,str(SIGLIP/"gpu.toml"):"gpu.toml",str(Path(__file__).resolve()):"pureline_gpu.py"}
sources[str(SIGLIP/"model_build.py")]="model_build.py"
sources.update({str(SIGLIP/"downstream"/n):"siglip2/"+n for n in DOWNSTREAM})
sources.update({str(BUILD/n):"build/"+n for n in ARTIFACTS})
sources.update({str(FAST/n):"fast/"+n for n in ("strong_blur.py","fast_decode.py","gpu_turn.py")})
sources.update({str(SIGLIP/"requirements-gpu.lock"):"requirements-gpu.lock",str(HERE/"v6-modal-20261204-opencv.lock"):"v6-modal-20261204-opencv.lock"})
ENGINE=hashlib.sha256(json.dumps([BASE,sorted((name,sha(Path(path))) for path,name in sources.items())]).encode()).hexdigest()
app=modal.App(NAME,include_source=False)

@app.cls(image=image,gpu="T4",cpu=(2,2),memory=(4096,4096),max_containers=1,min_containers=0,buffer_containers=0,scaledown_window=45,retries=0,startup_timeout=120,timeout=18,serialized=True,include_source=False)
# Same single container and the same cost per second. Several calls share it, so the
# GPU works on one image while another is decoded, blurred or still on the network.
# GPU computations themselves take turns, see downstream/gpu_turn.py.
@modal.concurrent(max_inputs=4)
class PurelineGPU:
    @modal.enter()
    def setup(self):
        import onnxruntime as ort
        if "CUDAExecutionProvider" not in ort.get_available_providers():
            raise RuntimeError("CUDA unavailable")
        # Preserve the exact existing source, while preventing silent automatic provider recovery.
        original=ort.InferenceSession
        def session(*args,**kwargs):
            kwargs["enable_fallback"]=False
            result=original(*args,**kwargs)
            result.disable_fallback()
            if not result.get_providers() or result.get_providers()[0]!="CUDAExecutionProvider":
                raise RuntimeError("CUDA not selected")
            return result
        ort.InferenceSession=session
        sys.path.insert(0,"/opt/pureline-v6")
        from runtime_contract import prepare_runtime
        prepare_runtime()
        from local_image_filter.config import load_settings
        from downstream.runtime_factory import build_verified_runtime
        self.runtime=build_verified_runtime(load_settings("/opt/pureline-v6/gpu.toml"))
        from downstream import fast_decode,gpu_turn
        gpu_turn.install(self.runtime.pipeline)
        fast_decode.install(self.runtime.pipeline)
        self.providers=self.runtime.selected_providers
        if not self.providers or not all(v and v[0]=="CUDAExecutionProvider" for v in self.providers.values()):
            raise RuntimeError("provider mismatch")
    # "modal-t4-v6-opt" names the answer format that the relay and the proxy check, not the
    # model. Keeping it means a release changes engines by the app name alone.
    @modal.method()
    def ready(self):
        return {"ready":True,"backend":"modal-t4-v6-opt","engine":ENGINE,"providers":self.providers}
    def _inspect_one(self,body,mime,deadline):
        import base64
        from downstream.worker_protocol import encode_outcome
        if type(body) is not bytes or not 0<len(body)<=4194304 or type(mime) is not str or len(mime)>100 or not mime.startswith("image/"):
            raise ValueError("bounded image input required")
        if type(deadline) not in (float,int) or not 0 < deadline-time.time() <= 35:
            raise TimeoutError("expired input")
        start=time.monotonic()
        result=self.runtime.pipeline.filter_bytes(body,mime,None)
        encoded=encode_outcome(result)
        if encoded["content_hash"]!=hashlib.sha256(body).hexdigest():
            raise RuntimeError("transport identity mismatch")
        action=encoded["decision"]["action"]
        replacement=encoded["replacement"]
        pipeline=encoded["response"].get("pipeline",{})
        if action not in ("allow","blur","replace"):
            raise RuntimeError("invalid action")
        if action=="allow":
            if encoded["decision"].get("modelEvidenceComplete") is not True:
                raise RuntimeError("incomplete allow")
            if replacement is not None:
                if mime.split(";",1)[0].strip().lower()!="image/svg+xml" or pipeline.get("svgPresentation")!="rasterized_allow" or encoded["replacement_mime_type"]!="image/png":
                    raise RuntimeError("unexpected allow replacement")
                png=base64.b64decode(replacement,validate=True)
                if not png.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(png).hexdigest()!=pipeline.get("svgInspectedRasterSHA256"):
                    raise RuntimeError("normalized raster identity mismatch")
        elif not replacement:
            raise RuntimeError("missing replacement")
        if time.time()>=deadline:
            raise TimeoutError("expired outcome")
        return {"ok":True,"outcome":encoded,"backend":"modal-t4-v6-opt","engine":ENGINE,"model_ms":round((time.monotonic()-start)*1000,2)}

    @modal.method()
    def inspect_batch(self,items):
        if not isinstance(items,list) or not 1<=len(items)<=4:
            raise ValueError("batch count")
        if any(not isinstance(item,tuple) or len(item)!=3 or type(item[0]) is not bytes for item in items) or sum(len(item[0]) for item in items)>8388608:
            raise ValueError("batch bytes")
        rows=[]
        for body,mime,deadline in items:
            try:
                rows.append(self._inspect_one(body,mime,deadline))
            except Exception as e:
                rows.append({"ok":False,"error":type(e).__name__})
        from downstream.gpu_turn import broken
        if broken.is_set():
            # A failed CUDA context never recovers. Exit so the next call gets a new one;
            # the relay fails these images closed and waits for readiness again.
            import os
            os._exit(1)
        return {"backend":"modal-t4-v6-opt","rows":rows}
