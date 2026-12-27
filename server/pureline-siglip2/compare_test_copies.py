"""Compare two already deployed private *test* copies. No deploy, relay or verdict store.

Requires the Modal client. Without --run, show just an estimated budget.
"""
import argparse
import asyncio
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import tarfile
import time

BACKEND = "modal-t4-v6-opt"
EXAM_BYTES = 83_343_360
VOLATILE = {"requestId", "timestamp", "durationMs", "totalDurationMs", "manifestFingerprint"}


def pictures(path):
    if path.stat().st_size != EXAM_BYTES:
        raise ValueError("Expected complete images_1600.tar")
    manifest = json.loads(path.with_name("manifest_1600.json").read_text())
    expected = {m["arcname"]: m for m in manifest}
    if len(expected) != 1600 or len(manifest) != 1600:
        raise ValueError("Wrong picture manifest")
    with tarfile.open(path, "r:") as archive:
        members = [m for m in archive if m.isfile()]
        if len(members) != 1600 or len({m.name for m in members}) != 1600:
            raise ValueError("Expected 1,600 distinct members")
        for member in members:
            if not 0 < member.size <= 4_194_304:
                raise ValueError("Out-of-bounds picture")
            data = archive.extractfile(member).read()
            meta = expected[member.name]
            if hashlib.sha256(data).hexdigest() != meta["orig_sha256"] or not meta["mime"].startswith("image/"):
                raise ValueError("Picture identity mismatch")
            yield data, meta["mime"]


def check_names(old, new):
    if old == new or not all(re.fullmatch(r"pureline-speed-test-[a-z0-9-]+", n) for n in (old, new)):
        raise ValueError("Two distinct pureline-speed-test- names required")


def evidence(value):
    if isinstance(value, list):
        return [evidence(v) for v in value]
    if isinstance(value, dict):
        return {k: evidence(v) for k, v in value.items() if k not in VOLATILE}
    return value


def scores(outcome):
    response = outcome["response"]
    result = {}
    for i, person in enumerate(response["people"]):
        key = (i, person["personId"])
        result[key, "detector"] = person["detection"]["confidence"]
        classification = person["mobileCLIP2"]
        if classification:
            for name, val in classification["scores"].items():
                result[key, name] = val
    for i, box in enumerate(response["nudity"]["allRawDetections"]):
        result[i, box["detectionId"], box["rawLabel"]] = box["confidence"]
    if not all(math.isfinite(v) for v in result.values()):
        raise ValueError("Non-finite score")
    return result


def compare(old, new):
    a, b = scores(old), scores(new)
    return {
        "action": old["decision"]["action"] != new["decision"]["action"],
        "decision": old["decision"] != new["decision"],
        "score_keys": a.keys() != b.keys(),
        "max_delta": max((abs(a[k] - b[k]) for k in a.keys() & b.keys()), default=0.0),
        "evidence": evidence(old["response"]) != evidence(new["response"]),
        "replacement": any(old[k] != new[k] for k in ("replacement", "replacement_mime_type")),
    }


def stats(values):
    if values:
        return [round(median(values), 3), round(sorted(values)[math.ceil(.95 * len(values)) - 1], 3)]


async def measure(gpu, images, parallel):
    start = time.monotonic()
    ready = await gpu.ready.remote.aio()
    wake = time.monotonic() - start
    if (ready.get("ready") is not True or ready["backend"] != BACKEND or not ready["providers"]
            or not all(p and p[0] == "CUDAExecutionProvider" for p in ready["providers"].values())
            or not ready["engine"]):
        raise RuntimeError("Test copy not ready on CUDA")
    results = [None] * len(images)
    times = defaultdict(list)
    pending = iter(enumerate(images))

    async def worker():
        for i, (body, kind) in pending:
            response = await gpu.inspect_batch.remote.aio([(body, kind, time.time() + 30)])
            row, = response["rows"]
            if response["backend"] != BACKEND:
                raise RuntimeError("Wrong backend")
            if row["ok"]:
                out = row["outcome"]
                if (row["engine"] != ready["engine"] or out["cache_hit"]
                        or out["content_hash"] != hashlib.sha256(body).hexdigest()
                        or not out["decision"]["modelEvidenceComplete"]
                        or out["response"]["pipeline"]["partialFailure"]):
                    raise RuntimeError("Unverified or incomplete outcome")
                times["engine"].append(row["model_ms"])
                for name, module in out["response"]["pipeline"]["modules"].items():
                    times[name].append(module["durationMs"])
            results[i] = row

    started = time.monotonic()
    await asyncio.gather(*(worker() for _ in range(parallel)))
    elapsed = time.monotonic() - started
    return results, {"engine": ready["engine"], "ready_s": round(wake, 3),
                     "elapsed_s": round(elapsed, 3), "successful_per_s": round(len(times["engine"]) / elapsed, 3),
                     "median_p95_ms": {k: stats(v) for k, v in times.items()}}


def compare_rows(left, right):
    counts = Counter()
    delta = 0.0
    differences = []
    for index, (old, new) in enumerate(zip(left, right, strict=True), start=1):
        if not old["ok"] or not new["ok"]:
            same = not old["ok"] and not new["ok"] and old["error"] == new["error"]
            counts["matched_errors" if same else "different_errors"] += 1
            differences.append(index)
            continue
        diff = compare(old["outcome"], new["outcome"])
        delta = max(delta, diff.pop("max_delta"))
        if any(diff.values()):
            differences.append(index)
        counts["compared"] += 1
        counts.update(k for k, v in diff.items() if v)
    return dict(counts, max_score_delta=delta, review_indices=differences), bool(delta or set(counts) - {"compared"} or not counts["compared"])


async def run(args):
    check_names(args.old, args.new)
    images = list(pictures(args.archive))[:args.limit]
    import modal
    copies = [modal.Cls.from_name(n, "PurelineGPU").with_options(
        region="eu", routing_region="eu-west", max_containers=1, scaledown_window=45)()
        for n in (args.old, args.new)]
    failed = False
    engines = None
    for iteration in range(args.rounds):
        sides = [None, None]
        for i in (range(2) if iteration % 2 == 0 else (1, 0)):
            sides[i] = await measure(copies[i], images, args.parallel)
        (left, old), (right, new) = sides
        if old["engine"] == new["engine"]:
            raise RuntimeError("Both apps have the same engine fingerprint")
        pair = old["engine"], new["engine"]
        if engines and pair != engines:
            raise RuntimeError("Engine changed between rounds")
        engines = pair
        result, bad = compare_rows(left, right)
        failed |= bad
        print(json.dumps(dict(round=iteration+1, old=old, new=new, differences=result)), flush=True)
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--limit", type=int, default=1600)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--usd-hour", type=float, default=1., help="assumed all-in T4 container hourly rate")
    parser.add_argument("--seconds-per-image", type=float, default=.4, help="assumed billed seconds per image")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    check_names(args.old, args.new)
    if not 1 <= args.limit <= 1600 or args.rounds < 1 or min(args.usd_hour, args.seconds_per_image) <= 0:
        parser.error("Invalid size, rounds or cost parameters")
    seconds = 2 * args.rounds * (10 + args.limit * args.seconds_per_image + 45)
    print(json.dumps({"estimated_container_seconds": seconds, "assumed_usd_hour": args.usd_hour,
                      "estimated_usd_excluding_transfer_and_build": round(seconds * args.usd_hour / 3600, 3)}))
    if args.run:
        return asyncio.run(run(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
