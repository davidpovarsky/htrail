"""Labelled images through one detection engine; prints misses and wrong blocks.

Run with the modal client's Python:
  check_quality.py <modal app> <labels.json> <result.json> <image folder>...
labels.json maps the SHA-256 of an image to {"id", "set", "cat", "exp": "block"|"allow"}.
"""
import hashlib
import json
import pathlib
import statistics
import sys
import threading
import time
from collections import Counter

import modal

TYPES = {b"\x89PNG": "image/png", b"GIF8": "image/gif", b"RIFF": "image/webp"}


def main(app, labels, result, folders):
    labels = json.loads(pathlib.Path(labels).read_text())
    images = {}
    for path in (p for folder in folders for p in pathlib.Path(folder).rglob("*") if p.is_file()):
        if path.stat().st_size < 1_600_000:
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest in labels:
                images[digest] = data
    gpu = modal.Cls.from_name(app, "PurelineGPU").with_options(
        region="eu", routing_region="eu-west", max_containers=1, scaledown_window=45)()
    gpu.ready.remote()
    left, rows, lock = sorted(images.items()), {}, threading.Lock()

    def work():
        while True:
            with lock:
                if not left:
                    return
                digest, data = left.pop()
            try:
                rows[digest] = gpu.inspect_batch.remote(
                    [(data, TYPES.get(data[:4], "image/jpeg"), time.time() + 30)])["rows"][0]
            except Exception as error:
                rows[digest] = {"ok": False, "error": type(error).__name__}
    threads = [threading.Thread(target=work) for _ in range(4)]
    started = time.time()
    [t.start() for t in threads]
    [t.join() for t in threads]
    seconds, out = time.time() - started, []
    for digest, row in rows.items():
        item = dict(labels[digest], sha=digest, action="error", ms=None)
        if row["ok"]:
            response = row["outcome"]["response"]
            item.update(action=row["outcome"]["decision"]["action"], ms=row["model_ms"],
                        reasons=row["outcome"]["decision"]["reasons"],
                        people=[(p["detection"]["source"], (p["mobileCLIP2"] or {}).get("scores"))
                                for p in response.get("people", [])])
        out.append(item)
    pathlib.Path(result).write_text(json.dumps(out))
    times = sorted(i["ms"] for i in out if i["ms"] is not None)
    print(json.dumps({
        "app": app, "images": len(out), "expected": Counter(i["exp"] for i in out),
        "missed": sorted(i["id"] for i in out if i["exp"] == "block" and i["action"] == "allow"),
        "wrongly blocked": sorted(i["id"] for i in out if i["exp"] == "allow" and i["action"] != "allow"),
        "errors": Counter(i["id"] for i in out if i["action"] == "error"),
        "model ms, median and 95%": [statistics.median(times), times[int(len(times) * .95)]] if times else None,
        "images per second": round(len(out) / seconds, 1)}, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4], sys.argv[4:])
