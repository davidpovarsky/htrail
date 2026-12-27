"""Select the verified artifact directory on the Modal client, before image creation."""
import json


def build_path(root, batch, half):
    build = root / ("build" + ("-batch" if batch else "") + ("-fp16" if half else ""))
    if build.is_symlink():
        raise ValueError("SigLIP build directories must be separate")
    return build


def read_build(build, batch=False, half=False):
    manifest = json.loads((build / "runtime-manifest-siglip2.json").read_text())
    vision, = [m for m in manifest["models"] if m["role"] == "mobileCLIP2"]
    if vision.get("batchCrops", False) is not batch or vision.get("fp16", False) is not half:
        raise ValueError("SigLIP export does not match selected mode")
    return manifest, vision


def select_build(root, app_name, env):
    batch, half = (env.get(key, "0") for key in ("PURELINE_BATCH_CROPS", "PURELINE_FP16"))
    if batch not in ("0", "1") or half not in ("0", "1"):
        raise ValueError("Expected 0 or 1 for SigLIP experiments")
    batch, half = batch == "1", half == "1"
    if (batch or half) and not app_name.startswith("pureline-speed-test-"):
        raise ValueError("Experimental exports require a separate pureline-speed-test- app")
    build = build_path(root, batch, half)
    _, vision = read_build(build, batch, half)
    if batch or half:
        _, original = read_build(build_path(root, False, False))
        for key in ("source", "revision", "classNames", "artifacts"):
            if vision.get(key) != original.get(key):
                raise ValueError("SigLIP experiment does not match current baseline")
    return build
