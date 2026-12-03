#!/usr/bin/env python3
"""Acquire only the frozen public CPU inputs and install offline in one private venv."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--lock-sha256", required=True)
    args = parser.parse_args()
    root = args.directory.resolve()
    lock_file = root / "acquisition-lock.json"
    assert hashlib.sha256(lock_file.read_bytes()).hexdigest() == args.lock_sha256
    lock = json.loads(lock_file.read_text())
    assert lock["preparation_only"] and lock["cpu_only"]
    assert not (root / "export-venv").exists()
    measured = shutil.disk_usage(root).free
    assert measured > lock["resources"]["estimated_peak_disk_bytes"]
    files = []
    for item in lock["wheels"]:
        assert not item["name"].startswith(("nvidia-", "cuda", "triton"))
        files.append({**item, "relative": "wheelhouse/" + item["filename"]})
    for source in lock["sources"]:
        for item in source["files"]:
            files.append({**item, "relative": "sources/" + source["name"] + "/" + item["path"]})
    files.append({**lock["checkpoint"], "relative": "checkpoint/" + lock["checkpoint"]["filename"]})
    log = root / "acquisition-events.jsonl"
    assert not log.exists()
    started = time.time()

    def acquire(item):
        target = root / item["relative"]
        assert target.resolve().is_relative_to(root)
        assert not target.exists()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".partial")
        assert not temporary.exists()
        digest = hashlib.sha256()
        blob = hashlib.sha1(b"blob " + str(item["bytes"]).encode() + b"\0")
        received = 0
        request = urllib.request.Request(item["url"], headers={"User-Agent": "Pureline-pinned-preparation/1.0"})
        with urllib.request.urlopen(request, timeout=40) as response, temporary.open("xb") as stream:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                received += len(chunk)
                if received > item["bytes"]:
                    raise RuntimeError("download-exceeded-pinned-size")
                stream.write(chunk)
                digest.update(chunk)
                blob.update(chunk)
        if received != item["bytes"]:
            raise RuntimeError("download-size-mismatch")
        if "sha256" in item and digest.hexdigest() != item["sha256"]:
            raise RuntimeError("download-sha256-mismatch")
        if "git_blob_sha1" in item and blob.hexdigest() != item["git_blob_sha1"]:
            raise RuntimeError("source-git-blob-mismatch")
        temporary.rename(target)
        return {"relative": item["relative"], "bytes": received, "sha256": digest.hexdigest()}

    receipts = []
    with log.open("x") as stream:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for receipt in pool.map(acquire, files):
                receipts.append(receipt)
                stream.write(json.dumps(receipt) + "\n")
                stream.flush()
    expansion = sum(sum(member.file_size for member in zipfile.ZipFile(root / "wheelhouse" / wheel["filename"]).infolist())
                    for wheel in lock["wheels"])
    remaining_needed = expansion + 2 * 143048878 + 64 * 1024 * 1024
    free_before_install = shutil.disk_usage(root).free
    assert free_before_install > remaining_needed
    requirements = root / "requirements.lock.txt"
    requirements.write_text("\n".join(f"{wheel['name']}=={wheel['version']} --hash=sha256:{wheel['sha256']}"
                                      for wheel in lock["wheels"]) + "\n")
    subprocess.run([sys.executable, "-m", "venv", str(root / "export-venv")], check=True, timeout=45)
    python = root / "export-venv/bin/python"
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PIP_NO_CACHE_DIR": "1",
                   "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INDEX": "1"}
    install = subprocess.run([str(python), "-m", "pip", "install", "--no-index", "--no-deps", "--no-compile",
                              "--require-hashes", "--find-links", str(root / "wheelhouse"), "-r", str(requirements)],
                             env=environment, text=True, capture_output=True, timeout=180)
    (root / "offline-install.log").write_text(install.stdout + install.stderr)
    if install.returncode:
        raise RuntimeError("offline-wheel-install-failed")
    checked = subprocess.run([str(python), "-m", "pip", "check"], env=environment,
                             text=True, capture_output=True, timeout=30)
    (root / "offline-package-check.log").write_text(checked.stdout + checked.stderr)
    if checked.returncode:
        raise RuntimeError("offline-dependency-check-failed")
    report = {"schema": 1, "complete": True, "lock_sha256": args.lock_sha256,
              "model_imports": 0, "model_forwards": 0, "files": receipts,
              "wheel_expansion_bytes": expansion, "free_before_acquisition": measured,
              "free_before_install": free_before_install, "free_after": shutil.disk_usage(root).free,
              "package_check": checked.stdout.strip(), "elapsed_seconds": time.time() - started,
              "source_patch_applied": False, "environment": str(root / "export-venv")}
    (root / "acquisition-complete.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report[key] for key in ["complete", "model_imports", "model_forwards", "wheel_expansion_bytes", "free_after", "elapsed_seconds"]}))


if __name__ == "__main__":
    main()
