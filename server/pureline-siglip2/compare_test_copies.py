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
ARCHIVE_SHA256 = "a2790cda55fb99b3a7872c0fc51a47cd77176b5ac46ffa1fcbb22265c88afad1"
MANIFEST_SHA256 = "0136f694d104a414d2574b2374f0303ec0a904697273bae05b38be8298b2ec33"
VOLATILE = {"requestId", "timestamp", "durationMs", "totalDurationMs"}
# Modal Functions list prices (2026-12-27). One T4, two cores, 4096 MiB, broad EU.
USD_HOUR = (.000150 + 2 * .0000131 + 4 * .00000222) * 1.15 * 3600


def pictures(path, indices=None):
    if path.stat().st_size != EXAM_BYTES:
        raise ValueError("Expected complete images_1600.tar")
    raw = path.with_name("manifest_1600.json").read_bytes()
    with path.open("rb") as stream:
        if (hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256
                or hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA256):
            raise ValueError("Wrong exam archive or manifest")
    manifest = json.loads(raw)
    expected = {m["arcname"]: m for m in manifest}
    if len(expected) != 1600 or len(manifest) != 1600:
        raise ValueError("Wrong picture manifest")
    with tarfile.open(path, "r:") as archive:
        members = [m for m in archive if m.isfile()]
        if len(members) != 1600 or len({m.name for m in members}) != 1600:
            raise ValueError("Expected 1,600 distinct members")
        selected = set(indices) if indices is not None else None
        for i, member in enumerate(members, 1):
            if selected is not None and i not in selected:
                continue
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
            result[key, "classification"] = classification["confidence"]
            for name, val in classification["scores"].items():
                result[key, name] = val
    for i, box in enumerate(response["nudity"]["allRawDetections"]):
        result[i, box["detectionId"], box["rawLabel"]] = box["confidence"]
    if not all(math.isfinite(v) for v in result.values()):
        raise ValueError("Non-finite score")
    return result


def canonical(value):
    # Python equates True and 1, or -0.0 and 0.0, even though stored JSON differs.
    return json.dumps(value, sort_keys=True, allow_nan=False)


def compare(old, new):
    a, b = scores(old), scores(new)
    return {
        "action": old["decision"]["action"] != new["decision"]["action"],
        "decision": canonical(old["decision"]) != canonical(new["decision"]),
        "score_keys": a.keys() != b.keys(),
        "max_delta": max((abs(a[k] - b[k]) for k in a.keys() & b.keys()), default=0.0),
        "evidence": canonical(evidence(old["response"])) != canonical(evidence(new["response"])),
        "replacement": any(old[k] != new[k] for k in ("replacement", "replacement_mime_type")),
    }


def stats(values):
    if values:
        return [round(median(values), 3), round(sorted(values)[math.ceil(.95 * len(values)) - 1], 3)]


async def measure(gpu, images, parallel, expected_engine=None):
    start = time.monotonic()
    ready = await gpu.ready.remote.aio()
    wake = time.monotonic() - start
    if (ready.get("ready") is not True or ready["backend"] != BACKEND
            or set(ready["providers"]) != {"personDetector", "mobileCLIP2", "nudeNet"}
            or (expected_engine is not None and ready["engine"] != expected_engine)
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
            if type(row["ok"]) is not bool:
                raise RuntimeError("Missing result status")
            if row["ok"]:
                out = row["outcome"]
                runtime = out["response"]["runtime"]
                if (row["engine"] != ready["engine"] or row["backend"] != BACKEND or out["cache_hit"] is not False
                        or runtime["selectedProviders"] != ready["providers"] or not runtime["manifestFingerprint"]
                        or out["response"]["success"] is not True or out["response"]["errors"]
                        or out["content_hash"] != hashlib.sha256(body).hexdigest()
                        or out["decision"]["modelEvidenceComplete"] is not True
                        or out["response"]["pipeline"]["partialFailure"] is not False):
                    raise RuntimeError("Unverified or incomplete outcome")
                if not math.isfinite(row["model_ms"]) or row["model_ms"] < 0:
                    raise RuntimeError("Invalid model timing")
                times["engine"].append(row["model_ms"])
                for name, module in out["response"]["pipeline"]["modules"].items():
                    if not math.isfinite(module["durationMs"]) or module["durationMs"] < 0:
                        raise RuntimeError("Invalid module timing")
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
    errors = []
    for index, (old, new) in enumerate(zip(left, right, strict=True), start=1):
        if not old["ok"] or not new["ok"]:
            same = not old["ok"] and not new["ok"] and old["error"] == new["error"]
            counts["matched_errors" if same else "different_errors"] += 1
            # Keep exception classes for rejection checks, never message text or input bytes.
            kinds = [None if row["ok"] else row["error"] for row in (old, new)]
            if any(k is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,95}", k) for k in kinds):
                raise ValueError("Invalid error class")
            errors.append({"index": index, "old": kinds[0], "new": kinds[1]})
            differences.append(index)
            continue
        diff = compare(old["outcome"], new["outcome"])
        delta = max(delta, diff.pop("max_delta"))
        if any(diff.values()):
            differences.append(index)
        counts["compared"] += 1
        counts.update(k for k, v in diff.items() if v)
    result = dict(counts, max_score_delta=delta, review_indices=differences, errors=errors)
    return result, bool(delta or set(counts) - {"compared"} or not counts["compared"])


async def run(args):
    check_names(args.old, args.new)
    expected = args.old_engine, args.new_engine
    if (not re.fullmatch(r"speed-test(?:-[a-z0-9-]+)?", args.environment or "")
            or expected[0] == expected[1] or not all(re.fullmatch(r"[a-f0-9]{64}", e or "") for e in expected)):
        raise ValueError("Explicit speed-test environment and two distinct expected engine hashes required")
    indices = args.indices[:args.limit]
    images = list(pictures(args.archive, indices))
    if len(images) != len(indices):
        raise ValueError("Missing selected picture")
    import modal
    copies = [modal.Cls.from_name(n, "PurelineGPU", environment_name=args.environment).with_options(
        region="eu", routing_region="eu-west", max_containers=1, scaledown_window=45)()
        for n in (args.old, args.new)]
    failed = False
    for iteration in range(args.rounds):
        sides = [None, None]
        for i in (range(2) if iteration % 2 == 0 else (1, 0)):
            sides[i] = await measure(copies[i], images, args.parallel, expected[i])
        (left, old), (right, new) = sides
        result, bad = compare_rows(left, right)
        result["review_indices"] = [indices[i - 1] for i in result["review_indices"]]
        for error in result["errors"]:
            error["index"] = indices[error["index"] - 1]
        failed |= bad
        print(json.dumps(dict(round=iteration+1, old=old, new=new, differences=result)), flush=True)
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--environment", help="dedicated speed-test or speed-test-* Modal environment")
    parser.add_argument("--old-engine", help="expected SHA-256 of the old engine")
    parser.add_argument("--new-engine", help="expected SHA-256 of the new engine")
    parser.add_argument("--indices", type=Path, help="approved JSON list of increasing 1-based tar positions")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--usd-hour", type=float, default=USD_HOUR, help="T4 container USD per hour including CPU, RAM and region")
    parser.add_argument("--seconds-per-image", type=float, default=.4, help="assumed billed seconds per image")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    check_names(args.old, args.new)
    if args.run and not args.indices:
        parser.error("--run requires --indices")
    args.indices = json.loads(args.indices.read_text()) if args.indices else list(range(1, 1601))
    if (not isinstance(args.indices, list) or not args.indices
            or not all(type(i) is int and 1 <= i <= 1600 for i in args.indices)
            or args.indices != sorted(set(args.indices))):
        parser.error("Expected increasing, distinct picture indices in 1..1600")
    if args.limit is None:
        args.limit = len(args.indices)
    if (not 1 <= args.limit <= len(args.indices) or args.rounds < 1
            or not all(math.isfinite(n) and n > 0 for n in (args.usd_hour, args.seconds_per_image))):
        parser.error("Invalid size, rounds or cost parameters")
    seconds = 2 * args.rounds * (10 + args.limit * args.seconds_per_image + 45)
    print(json.dumps({"estimated_container_seconds": seconds, "assumed_usd_hour": args.usd_hour,
                      "estimated_usd_excluding_transfer_and_build": round(seconds * args.usd_hour / 3600, 3)}))
    if args.run:
        return asyncio.run(run(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
