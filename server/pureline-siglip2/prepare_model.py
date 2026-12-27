"""Export Google's official SigLIP 2 weights to ONNX and encode the prompts, once, on Modal.

Run with the modal client's Python: prepare_model.py. Writes build/ next to this file.
With --prompts-only the existing siglip2_vision.onnx stays, so a change of texts keeps the tested model.
--batch-crops and --fp16 create separate test builds using build/'s pinned revision and exact prompt bytes.
"""
import argparse
import hashlib
import io
import json
import os
import tempfile
from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent
MODEL = "google/siglip2-base-patch16-224"
app = modal.App("pureline-siglip2-export", image=modal.Image.debian_slim(python_version="3.12").pip_install(
    "torch==2.9.1", "transformers==4.57.3", "sentencepiece", "protobuf", "onnx==1.19.1", "onnxruntime==1.23.2", "pillow"))


@app.function(cpu=4, memory=8192, timeout=600, retries=0)
def export(prompts, revision=None, batch_crops=False, fp16=False):
    import numpy as np
    import torch
    from huggingface_hub import HfApi
    from transformers import AutoModel, AutoProcessor
    revision = revision or HfApi().model_info(MODEL).sha
    model = AutoModel.from_pretrained(MODEL, revision=revision, attn_implementation="eager").eval()
    if batch_crops or fp16:
        return export_vision(model, batch_crops, fp16)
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

    difference, onnx = export_vision(model, False, False)
    return revision, difference, npz.getvalue(), onnx


def export_vision(model, batch_crops, fp16):
    import numpy as np
    import onnxruntime
    import torch

    class Vision(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.model = model.vision_model

        def forward(self, pixel_values):
            return self.model(pixel_values).pooler_output
    sample = torch.rand(1, 3, 224, 224) * 2 - 1
    vision = Vision().eval()
    axes = {"pixel_values": {0: "batch"}, "embedding": {0: "batch"}} if batch_crops else None
    torch.onnx.export(vision, (sample,), "/tmp/v.onnx", input_names=["pixel_values"], output_names=["embedding"],
                      opset_version=17, dynamo=False, dynamic_axes=axes)
    session = onnxruntime.InferenceSession("/tmp/v.onnx")
    half_session = None
    if fp16:
        from onnxruntime.transformers.float16 import convert_float_to_float16

        # The pinned loader warms up with float32 and scores in float32.
        graph = convert_float_to_float16("/tmp/v.onnx", keep_io_types=True)
        Path("/tmp/v.onnx").write_bytes(graph.SerializeToString())
        half_session = onnxruntime.InferenceSession("/tmp/v.onnx")
    difference = half_difference = 0.0
    # A symbolic input alone is insufficient if a reshape inside the graph still assumes one crop.
    for count in ((1, 3, 22) if batch_crops else (1,)):
        inputs = torch.rand(count, 3, 224, 224) * 2 - 1
        with torch.inference_mode():
            wanted = vision(inputs).numpy()
        got = session.run(None, {"pixel_values": inputs.numpy()})[0]
        if got.shape != (count, 768) or not (np.isfinite(got).all() and np.isfinite(wanted).all()):
            raise RuntimeError("Invalid SigLIP 2 export")
        difference = max(difference, float(abs(wanted - got).max()))
        if half_session is not None:
            half = half_session.run(None, {"pixel_values": inputs.numpy()})[0]
            if half.shape != got.shape or not np.isfinite(half).all():
                raise RuntimeError("Invalid FP16 export")
            half_difference = max(half_difference, float(abs(got - half).max()))
    if fp16:
        print("Largest FP16 embedding difference on synthetic inputs", half_difference)
    return difference, Path("/tmp/v.onnx").read_bytes()


def main(argv=None):
    from model_build import build_path, read_build

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompts-only", action="store_true")
    parser.add_argument("--batch-crops", action="store_true")
    parser.add_argument("--fp16", action="store_true")
    args = parser.parse_args(argv)
    baseline = build_path(HERE, False, False)
    build = build_path(HERE, args.batch_crops, args.fp16)
    experimental = args.batch_crops or args.fp16
    if experimental and args.prompts_only:
        parser.error("Test builds reuse the existing prompts")
    if experimental or args.prompts_only:
        manifest, old = read_build(baseline)
        revision = old["revision"]
        if not revision or old["source"] != MODEL:
            raise ValueError("Unverified SigLIP 2 baseline")
    if experimental:
        npz = (baseline / "siglip2_prompts.npz").read_bytes()
        artifact, = old["artifacts"]
        if (artifact["file"] != "siglip2_prompts.npz"
                or hashlib.sha256(npz).hexdigest() != artifact["sha256"]):
            raise ValueError("Unverified SigLIP 2 test inputs")
        classes = old["classNames"]
        with app.run():
            difference, onnx = export.remote(None, revision, args.batch_crops, args.fp16)
    else:
        prompts = json.loads((HERE / "prompts.json").read_text())
        classes = prompts["classes"]
        if args.prompts_only:
            # Retain the verified vision graph and pair it only with text from that revision.
            onnx = (baseline / "siglip2_vision.onnx").read_bytes()
            if (old["runtimeFile"] != "siglip2_vision.onnx"
                    or hashlib.sha256(onnx).hexdigest() != old["runtimeSHA256"]):
                raise ValueError("SigLIP baseline graph changed")
            with app.run():
                _, difference, npz, _ = export.remote(prompts, revision)
        else:
            with app.run():
                revision, difference, npz, onnx = export.remote(prompts)
            manifest = json.loads(Path("/srv/pureline-poc/models/runtime-manifest-fully-official.json").read_text())
    if difference > 1e-3:
        raise SystemExit(f"ONNX differs from the original model: {difference}")
    build.mkdir(exist_ok=True)

    def write(name, data):
        # A new file, never a write into the old one: test copies share the live model by hard link.
        with tempfile.NamedTemporaryFile(dir=build, delete=False) as temporary:
            temporary.write(data)
        os.chmod(temporary.name, 0o644)  # temporary files start private; the build must stay readable as before
        os.replace(temporary.name, build / name)
    if not args.prompts_only:
        write("siglip2_vision.onnx", onnx)
    write("siglip2_prompts.npz", npz)

    def described(name, data):
        return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "file": name}
    batch_size = "batch" if args.batch_crops else 1
    vision = described("siglip2_vision.onnx", onnx)
    manifest["models"] = [m for m in manifest["models"] if m["role"] != "mobileCLIP2"] + [{
        "name": "SigLIP 2 base patch16 224 (official Google)", "role": "mobileCLIP2", "adapter": "siglip2-image",
        "runtimeFile": vision["file"], "runtimeSHA256": vision["sha256"], "bytes": vision["bytes"],
        "inputs": [{"name": "pixel_values", "type": "tensor(float)", "shape": [batch_size, 3, 224, 224]}],
        "outputs": [{"name": "embedding", "type": "tensor(float)", "shape": [batch_size, 768]}],
        "classNames": classes, "artifacts": [described("siglip2_prompts.npz", npz)],
        "source": MODEL, "revision": revision, "license": "Apache-2.0"}]
    if experimental:
        manifest["models"][-1].update(batchCrops=args.batch_crops, fp16=args.fp16)
    write("runtime-manifest-siglip2.json", json.dumps(manifest, indent=1).encode())
    print("exported", revision, "largest difference", difference, vision)


if __name__ == "__main__":
    main()
