"""Pictures of a video through one detection engine, sampled as the live video filter does.

Run with the modal client's Python: check_video.py <modal app> <video> [<labels.json>]
labels.json: [{"id", "exp": "block"|"allow", "start", "end"}] in seconds.
"""
import json
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import modal

GAP = .45  # same as server/pureline-video-apps/cleaner.py


def main(app, video, labels=None):
    data = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", video, "-vf",
         f"fps=1/{GAP}:round=up,scale='min(960,iw)':-2", "-q:v", "4", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
        capture_output=True, check=True).stdout
    frames = [b"\xff\xd8\xff" + part for part in data.split(b"\xff\xd8\xff")[1:]]
    gpu = modal.Cls.from_name(app, "PurelineGPU").with_options(
        region="eu", routing_region="eu-west", max_containers=1, scaledown_window=45)()
    gpu.ready.remote()
    left, rows, lock, trips = list(enumerate(frames)), {}, threading.Lock(), []

    def work():
        while True:
            with lock:
                if not left:
                    return
                i, body = left.pop(0)
            sent = time.monotonic()
            rows[i] = gpu.inspect_batch.remote([(body, "image/jpeg", time.time() + 30)])["rows"][0]
            trips.append(time.monotonic() - sent)
    threads = [threading.Thread(target=work) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    action = [rows[i]["outcome"]["decision"]["action"] if rows[i]["ok"] else "error" for i in range(len(frames))]
    print(json.dumps({"app": app, "video": Path(video).name, "pictures": len(frames),
                      "timeline": "".join({"allow": ".", "error": "E"}.get(a, "X") for a in action),
                      "round trip median ms": round(statistics.median(trips) * 1000)}))
    if labels:
        shown, hidden, count = [], [], {"block": 0, "allow": 0}
        for item in json.loads(Path(labels).read_text()):
            inside = [a for i, a in enumerate(action) if item["start"] <= i * GAP < item["end"]]
            count[item["exp"]] += 1
            if item["exp"] == "block" and "allow" in inside:
                shown.append(f'{item["id"]} {inside.count("allow")}/{len(inside)}')
            if item["exp"] == "allow" and any(a != "allow" for a in inside):
                hidden.append(f'{item["id"]} {len(inside) - inside.count("allow")}/{len(inside)}')
        print(json.dumps({"scenes": count, "forbidden pictures allowed": shown, "allowed pictures hidden": hidden}))


if __name__ == "__main__":
    main(*sys.argv[1:])
