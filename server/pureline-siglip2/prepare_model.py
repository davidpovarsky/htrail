"""Export Google's official SigLIP 2 weights to ONNX and encode the prompts, once, on Modal.

Run with the modal client's Python: prepare_model.py. Writes build/ next to this file.
With --prompts-only the existing siglip2_vision.onnx stays, so a change of texts keeps the tested model.
"""
import hashlib
import io
import json
import os
import sys
from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent
MODEL = "google/siglip2-base-patch16-224"
app = modal.App("pureline-siglip2-export", image=modal.Image.debian_slim(python_version="3.12").pip_install(
    "torch==2.9.1", "transformers==4.57.3", "sentencepiece", "protobuf", "onnx==1.19.1", "onnxruntime==1.23.2", "pillow"))


@app.function(cpu=4, memory=8192, timeout=600, retries=0)
def export(prompts):
    import numpy as np
    import onnxruntime
    import torch
    from huggingface_hub import HfApi
    from transformers import AutoModel, AutoProcessor
    revision = HfApi().model_info(MODEL).sha
    model = AutoModel.from_pretrained(MODEL, revision=revision, attn_implementation="eager").eval()
    processor = AutoProcessor.from_pretrained(MODEL, revision=revision)

    def unit(v):
        return v / v.norm(dim=-1, keepdim=True)
    with torch.inference_mode():
        # SigLIP was trained on lower-case text padded to 64 tokens.
        base_texts = [p[2].lower() for p in prompts["prompts"]]
        extras = prompts.get("calibration_extras", [])
        extra_texts = [e[1].lower() for e in extras]
        all_feats = unit(model.get_text_features(**processor(
            text=base_texts + extra_texts, padding="max_length", max_length=64,
            truncation=True, return_tensors="pt")))
        text = all_feats[:len(base_texts)]
        extra_feats = all_feats[len(base_texts):]
        rows, plain = [], []
        for c in prompts["classes"]:
            base_c = unit(sum(unit(text[[i for i, p in enumerate(prompts["prompts"]) if p[:2] == [d, c]]].mean(0))
                              for d in prompts["domains"]))
            plain.append(base_c)  # without the extras: how release v13 judged, kept for groups
            for idx_e, (ec, _, weight) in enumerate(extras):
                if ec == c:
                    base_c = base_c + float(weight) * extra_feats[idx_e]
            rows.append(unit(base_c))
        nudity = {name: unit(model.get_text_features(**processor(
            text=[t.lower() for t in texts], padding="max_length", max_length=64,
            truncation=True, return_tensors="pt"))).numpy().astype("float32") for name, texts in prompts["nudity"].items()}
    npz = io.BytesIO()
    np.savez(npz, class_names=np.array(prompts["classes"]), embeddings=torch.stack(rows).numpy().astype("float32"),
             before=torch.stack(plain).numpy().astype("float32"), **nudity)

    class Vision(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.model = model.vision_model

        def forward(self, pixel_values):
            return self.model(pixel_values).pooler_output
    sample = torch.rand(1, 3, 224, 224) * 2 - 1
    torch.onnx.export(Vision(), (sample,), "/tmp/v.onnx", input_names=["pixel_values"], output_names=["embedding"],
                      opset_version=17, dynamo=False)
    with torch.inference_mode():
        wanted = Vision()(sample).numpy()
    got = onnxruntime.InferenceSession("/tmp/v.onnx").run(None, {"pixel_values": sample.numpy()})[0]
    return revision, float(abs(wanted - got).max()), npz.getvalue(), Path("/tmp/v.onnx").read_bytes()


if __name__ == "__main__":
    prompts = json.loads((HERE / "prompts.json").read_text())
    with app.run():
        revision, difference, npz, onnx = export.remote(prompts)
    if difference > 1e-3:
        raise SystemExit(f"ONNX differs from the original model: {difference}")
    build = HERE / "build"
    build.mkdir(exist_ok=True)

    def write(name, data):
        # A new file, never a write into the old one: test copies share the live model by hard link.
        temporary = build / (name + ".new")
        temporary.write_bytes(data)
        os.replace(temporary, build / name)
    if "--prompts-only" in sys.argv:
        onnx = (build / "siglip2_vision.onnx").read_bytes()
    else:
        write("siglip2_vision.onnx", onnx)
    write("siglip2_prompts.npz", npz)

    def described(name, data):
        return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "file": name}
    manifest = json.loads(Path("/srv/pureline-poc/models/runtime-manifest-fully-official.json").read_text())
    vision = described("siglip2_vision.onnx", onnx)
    manifest["models"] = [m for m in manifest["models"] if m["role"] != "mobileCLIP2"] + [{
        "name": "SigLIP 2 base patch16 224 (official Google)", "role": "mobileCLIP2", "adapter": "siglip2-image",
        "runtimeFile": vision["file"], "runtimeSHA256": vision["sha256"], "bytes": vision["bytes"],
        "inputs": [{"name": "pixel_values", "type": "tensor(float)", "shape": [1, 3, 224, 224]}],
        "outputs": [{"name": "embedding", "type": "tensor(float)", "shape": [1, 768]}],
        "classNames": prompts["classes"], "artifacts": [described("siglip2_prompts.npz", npz)],
        "source": MODEL, "revision": revision, "license": "Apache-2.0"}]
    write("runtime-manifest-siglip2.json", json.dumps(manifest, indent=1).encode())
    print("exported", revision, "largest difference", difference, vision)
