#!/usr/bin/env python3
"""Resolve official, hash-pinned CPU export inputs without installing/importing models."""
from __future__ import annotations

import datetime
from email.parser import Parser
import hashlib
import json
from pathlib import Path
import shutil
import sys
import urllib.parse
import urllib.request

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.tags import sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import InvalidVersion, Version


def main():
    destination = Path(sys.argv[1])
    inventory = json.loads((destination / "inventory.json").read_text())
    cache = {}
    requests = []

    def fetch(url, limit=8 * 1024 * 1024):
        if url in cache:
            return cache[url]
        if len(requests) >= 100:
            raise RuntimeError("metadata-request-capacity")
        request = urllib.request.Request(url, headers={"User-Agent": "Pureline-source-lock/1.0"})
        with urllib.request.urlopen(request, timeout=25) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise RuntimeError("metadata-byte-capacity")
        requests.append({"url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        cache[url] = data
        return data

    def load(url):
        return json.loads(fetch(url))

    top = {
        "torch": "2.8.0+cpu", "torchvision": "0.23.0+cpu", "numpy": "2.3.5",
        "pillow": "12.3.0", "onnx": "1.19.0", "onnxscript": "0.5.6",
        "open-clip-torch": "3.2.0", "timm": "1.0.19", "huggingface-hub": "0.34.4",
    }
    constraints = {name: [Requirement(f"{name}=={version}")] for name, version in top.items()}
    extras = {name: set() for name in top}
    resolved = {}
    queue = list(top)
    tag_rank = {tag: rank for rank, tag in enumerate(sys_tags())}
    environment = default_environment()
    cpu = {}
    for name, key in [("torch", "torch_index"), ("torchvision", "vision_index")]:
        links = inventory[key]["wheels"]
        assert len(links) == 1
        url, fragment = urllib.parse.urldefrag(links[0])
        digest = urllib.parse.parse_qs(fragment)["sha256"][0]
        request = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(request, timeout=25) as response:
            size = int(response.headers["Content-Length"])
        metadata = Parser().parsestr(fetch(url + ".metadata", 128 * 1024).decode())
        cpu[name] = {"name": name, "version": top[name], "url": url, "sha256": digest,
                     "bytes": size, "filename": urllib.parse.unquote(url.rsplit("/", 1)[1]),
                     "requires_dist": metadata.get_all("Requires-Dist") or []}
        assert Version(metadata["Version"]) == Version(top[name])

    for _ in range(100):
        if not queue:
            break
        name = queue.pop(0)
        if name.startswith(("nvidia-", "cuda", "triton")):
            raise RuntimeError("non-cpu-dependency-forbidden")
        if name in cpu:
            selected = cpu[name]
        else:
            if name in top:
                version = top[name]
            else:
                latest = load(f"https://pypi.org/pypi/{name}/json")
                versions = []
                for value in latest["releases"]:
                    try:
                        parsed = Version(value)
                    except InvalidVersion:
                        continue
                    if (not parsed.is_prerelease and not parsed.is_devrelease
                            and all(requirement.specifier.contains(parsed, prereleases=False)
                                    for requirement in constraints[name])):
                        versions.append(parsed)
                if not versions:
                    raise RuntimeError("no-pinned-compatible-version:" + name)
                version = str(max(versions))
            metadata = load(f"https://pypi.org/pypi/{name}/{version}/json")
            choices = []
            for file in metadata["urls"]:
                if file["packagetype"] != "bdist_wheel" or file.get("yanked"):
                    continue
                required_python = file.get("requires_python")
                if required_python and not Requirement("python" + required_python).specifier.contains(environment["python_full_version"]):
                    continue
                _, _, _, tags = parse_wheel_filename(file["filename"])
                matching = [tag_rank[tag] for tag in tags if tag in tag_rank]
                if matching:
                    choices.append((min(matching), file["filename"], file))
            if not choices:
                raise RuntimeError("no-compatible-binary-wheel:" + name + ":" + version)
            file = min(choices)[2]
            selected = {"name": name, "version": version, "url": file["url"],
                        "filename": file["filename"], "sha256": file["digests"]["sha256"],
                        "bytes": file["size"], "requires_dist": metadata["info"].get("requires_dist") or []}
        if not all(requirement.specifier.contains(selected["version"], prereleases=False)
                   for requirement in constraints[name]):
            raise RuntimeError("dependency-constraint-conflict:" + name)
        resolved[name] = selected
        for text in selected["requires_dist"]:
            requirement = Requirement(text)
            active = requirement.marker is None or any(
                requirement.marker.evaluate({**environment, "extra": extra})
                for extra in {"", *extras.get(name, set())}
            )
            if not active:
                continue
            dependency = canonicalize_name(requirement.name)
            constraints.setdefault(dependency, [])
            if str(requirement) not in {str(value) for value in constraints[dependency]}:
                constraints[dependency].append(requirement)
            before = set(extras.get(dependency, set()))
            extras.setdefault(dependency, set()).update(requirement.extras)
            incompatible = dependency in resolved and not all(
                value.specifier.contains(resolved[dependency]["version"], prereleases=False)
                for value in constraints[dependency]
            )
            if dependency not in resolved or incompatible or before != extras[dependency]:
                if dependency not in queue:
                    queue.append(dependency)
    else:
        raise RuntimeError("dependency-resolution-capacity")
    if queue:
        raise RuntimeError("incomplete-dependency-lock")

    source_locks = []
    for name, owner, repository, commit, prefixes in [
        ("apple-mobileclip", "apple-aiml-research", "ml-mobileclip", inventory["apple_source"]["commit"], ["mobileclip/", "mobileclip2/"]),
        ("open-clip", "mlfoundations", "open_clip", inventory["openclip_source"]["object"]["sha"], ["src/open_clip/"]),
    ]:
        data = load(f"https://api.github.com/repos/{owner}/{repository}/git/trees/{commit}?recursive=1")
        assert not data.get("truncated")
        entries = []
        for entry in data["tree"]:
            path = entry["path"]
            if entry["type"] == "blob" and (any(path.startswith(prefix) for prefix in prefixes)
                    or path in {"LICENSE", "LICENSE_MODELS", "ACKNOWLEDGEMENTS", "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt"}):
                assert entry["mode"] in {"100644", "100755"} and ".." not in Path(path).parts
                assert entry["size"] <= 10 * 1024 * 1024
                entries.append({"path": path, "bytes": entry["size"], "git_blob_sha1": entry["sha"],
                                "url": f"https://raw.githubusercontent.com/{owner}/{repository}/{commit}/{path}"})
        source_locks.append({"name": name, "git_commit": commit, "tree_sha1": data["sha"], "files": entries})

    checkpoint = inventory["checkpoint"]["files"][0]
    assert checkpoint["size"] == 398071149
    assert checkpoint["lfs"]["sha256"] == "37c2d839a856491f2fcc82c40dc28672dbd0907235b4cd4c38dfff6457f0c09f"
    checkpoint_lock = {"filename": "mobileclip2_s2.pt", "bytes": checkpoint["size"],
                       "sha256": checkpoint["lfs"]["sha256"],
                       "url": "https://huggingface.co/apple/MobileCLIP2-S2/resolve/72424e7025436db18f15c3eff6ee8c7c15ad4481/mobileclip2_s2.pt"}
    wheels = sorted(resolved.values(), key=lambda value: value["name"])
    wheel_bytes = sum(value["bytes"] for value in wheels)
    source_bytes = sum(value["bytes"] for source in source_locks for value in source["files"])
    # Includes wheelhouse + conservative6x wheel expansion + checkpoint + two
    #143MB export copies + source originals and patched source; no global cache.
    estimated_peak = 7 * wheel_bytes + checkpoint_lock["bytes"] + 2 * 143048878 + 2 * source_bytes
    free = shutil.disk_usage(destination).free
    if estimated_peak >= free:
        raise RuntimeError("insufficient-measured-disk-for-estimated-peak")
    plan = {"schema": 1, "frozen_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "preparation_only": True, "model_imports": 0, "model_forwards": 0,
            "cpu_only": True, "python": environment["python_full_version"], "wheels": wheels,
            "sources": source_locks, "checkpoint": checkpoint_lock, "metadata_requests": requests,
            "resources": {"measured_free_bytes": free, "expected_wheel_bytes": wheel_bytes,
                          "expected_source_bytes": source_bytes, "estimated_peak_disk_bytes": estimated_peak,
                          "mem_available": next(line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:"))},
            "policy": "Install only hash-verified locked wheels into a private environment; no index or dependency resolution during install. No GPU artifacts. No model import/export/inference before separate frozen candidate plan."}
    with (destination / "acquisition-lock.json").open("x") as stream:
        json.dump(plan, stream, indent=2)
        stream.write("\n")
    print(json.dumps({"packages": [(value["name"], value["version"]) for value in wheels],
                      "sources": [(value["name"], len(value["files"])) for value in source_locks],
                      "resources": plan["resources"], "lock_sha256": hashlib.sha256((destination / "acquisition-lock.json").read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()
