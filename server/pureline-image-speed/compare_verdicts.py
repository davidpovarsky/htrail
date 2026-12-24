"""Same images through the live GPU app and the new one: every verdict must match.

Run with the modal client's Python: compare_verdicts.py <image folder> [limit]
Prints counts only.
"""
import hashlib
import json
import pathlib
import sys
import threading
import time
from collections import Counter

import modal

OLD, NEW = "pureline-v6-private-t4-opt-20261205", "pureline-v6-private-t4-fast-20261224"


def app(name):
    return modal.Cls.from_name(name, "PurelineGPU").with_options(
        region="eu", routing_region="eu-west", max_containers=1, scaledown_window=45)()


def verdicts(gpu, images, parallel):
    gpu.ready.remote()
    left, out, lock = list(enumerate(images)), {}, threading.Lock()

    def work():
        while True:
            with lock:
                batch, size = [], 0
                while left and len(batch) < 4 and size + len(left[-1][1]) < 1_700_000:
                    batch.append(left.pop())
                    size += len(batch[-1][1])
            if not batch:
                return
            res = gpu.inspect_batch.remote([(b, "image/jpeg", time.time() + 30) for _, b in batch])
            for (i, _), row in zip(batch, res["rows"]):
                out[i] = row
    threads = [threading.Thread(target=work) for _ in range(parallel)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


def scores(row):
    r = row["outcome"]["response"]
    return ([(p["detection"]["confidence"], *((p["mobileCLIP2"] or {}).get("scores") or {}).values())
             for p in r["people"]],
            [(d["rawLabel"], d["confidence"]) for d in r["nudity"]["mergedDetections"]] if r["nudity"]["mergedDetections"]
            and "rawLabel" in r["nudity"]["mergedDetections"][0] else len(r["nudity"]["mergedDetections"]))


unique = {}
for path in sorted(pathlib.Path(sys.argv[1]).rglob("*.jpg")):
    data = path.read_bytes()
    if len(data) < 1_600_000:
        unique.setdefault(hashlib.sha256(data).digest(), data)
images = list(unique.values())[:int(sys.argv[2]) if len(sys.argv) > 2 else None]
results = {}
threads = [threading.Thread(target=lambda n=n, p=p: results.update({n: verdicts(app(n), images, p)}))
           for n, p in ((OLD, 2), (NEW, 4))]
[t.start() for t in threads]
[t.join() for t in threads]
pairs = [(results[OLD].get(i), results[NEW].get(i)) for i in range(len(images))]
kind = lambda row: row["outcome"]["decision"]["action"] if row and row["ok"] else "error"
print(json.dumps({"images": len(images), "old": Counter(kind(a) for a, _ in pairs),
                  "new": Counter(kind(b) for _, b in pairs),
                  "different_verdict": [(i, kind(a), kind(b)) for i, (a, b) in enumerate(pairs) if kind(a) != kind(b)],
                  "identical_scores": sum(kind(a) != "error" and kind(b) != "error" and scores(a) == scores(b)
                                          for a, b in pairs)}))
