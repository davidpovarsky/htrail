"""Puts the detection models of the screen check into the app. They are too big for Git.

models.py             before a build: downloads the official files, checks them, shrinks the big one. Needs requirements below.
models.py texts JSON  once, after a change of server/pureline-siglip2/prompts.json: writes texts.bin, which is in Git.

pip install onnx==1.19.1 onnxruntime==1.23.2 onnx-ir numpy   (and tokenizers==1.0.1 for texts)
"""
import hashlib
import json
import sys
import tempfile
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "app/src/main/assets/models"
SIGLIP = "https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/resolve/dedd1e35000301332db9d8d769b3c0f9d5af72ad/"
# Apache-2.0, Apache-2.0 and MIT: all three may be sold. NudeNet (AGPL) is left out on purpose.
FILES = {
    "yolox_nano.onnx": ("https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx",
                        "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"),
    "yunet.onnx": ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2026may.onnx",
                   "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0"),
}
VISION = (SIGLIP + "onnx/vision_model.onnx", "c0573e3f4140c3a7c4e9cc5912bd6b26a033b46a6a8e8af26cbea262b163bcad")
TEXT = (SIGLIP + "onnx/text_model.onnx", "baf12d941beabafafb14f7b4adb38dc15be18681b964a84410ec53d9d65e6293")
TOKENS = (SIGLIP + "tokenizer.json", "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322")


def fetch(source, to):
    url, wanted = source
    urllib.request.urlretrieve(url, to)
    with open(to, "rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != wanted:
            raise SystemExit(f"Unexpected content: {url}")


def models():
    import onnx
    from onnxruntime.quantization.matmul_nbits_quantizer import DefaultWeightOnlyQuantConfig, MatMulNBitsQuantizer
    OUT.mkdir(parents=True, exist_ok=True)
    for name, source in FILES.items():
        fetch(source, OUT / name)
    with tempfile.TemporaryDirectory() as folder:
        big = Path(folder) / "vision.onnx"
        fetch(VISION, big)
        # Eight bits in small blocks. The usual whole-matrix int8 changed one answer in five.
        small = MatMulNBitsQuantizer(onnx.load(big), algo_config=DefaultWeightOnlyQuantConfig(
            block_size=32, is_symmetric=True, accuracy_level=4, bits=8))
        small.process()
        small.model.save_model_to_file(str(OUT / "siglip2_vision.onnx"))


def texts(prompts):
    import numpy as np
    import onnxruntime
    from tokenizers import Tokenizer
    with tempfile.TemporaryDirectory() as folder:
        fetch(TEXT, Path(folder) / "text.onnx")
        fetch(TOKENS, Path(folder) / "tokens.json")
        tokens = Tokenizer.from_file(str(Path(folder) / "tokens.json")).compile()
        session = onnxruntime.InferenceSession(str(Path(folder) / "text.onnx"))
        names = [o.name for o in session.get_outputs()]

        def unit(v):
            return v / np.linalg.norm(v, axis=-1, keepdims=True)

        def of(words):
            # SigLIP 2 was trained on lower-case text padded to 64 tokens.
            ids = np.array([(tokens.encode(w.lower()).ids + [0] * 64)[:64] for w in words], dtype=np.int64)
            return unit(session.run(None, {"input_ids": ids})[names.index("pooler_output")])
        rows = []
        for name in ("woman", "man", "notPerson"):
            row = unit(sum(unit(of([p[2] for p in prompts["prompts"] if p[:2] == [d, name]]).mean(0)) for d in prompts["domains"]))
            for kind, text, weight in prompts["calibration_extras"]:
                if kind == name:
                    row = row + weight * of([text])[0]
            rows.append(unit(row))
        every = np.concatenate([np.stack(rows), of(prompts["nudity"]["nude"]), of(prompts["nudity"]["ordinary"])])
        del session
    (OUT / "texts.bin").write_bytes(every.astype("<f4").tobytes())
    print(every.shape)


if __name__ == "__main__":
    texts(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))) if sys.argv[1:2] == ["texts"] else models()
