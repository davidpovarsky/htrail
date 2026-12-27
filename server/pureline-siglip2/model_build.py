"""Select the verified artifact directory on the Modal client, before image creation."""
import json


def select_build(root, app_name, env):
    batch, half = (env.get(key, "0") for key in ("PURELINE_BATCH_CROPS", "PURELINE_FP16"))
    if batch not in ("0", "1") or half not in ("0", "1"):
        raise ValueError("Expected 0 or 1 for SigLIP experiments")
    batch, half = batch == "1", half == "1"
    if (batch or half) and not app_name.startswith("pureline-speed-test-"):
        raise ValueError("Experimental exports require a separate pureline-speed-test- app")
    build = root / ("build" + ("-batch" if batch else "") + ("-fp16" if half else ""))
    manifest = json.loads((build / "runtime-manifest-siglip2.json").read_text())
    vision, = [m for m in manifest["models"] if m["role"] == "mobileCLIP2"]
    if vision.get("batchCrops", False) is not batch or vision.get("fp16", False) is not half:
        raise ValueError("SigLIP export does not match selected mode")
    return build
