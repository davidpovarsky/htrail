#!/usr/bin/env python3
"""Package closed, owned batch4 inputs; never upload credentials or delete data."""
import datetime
import ctypes
import ctypes.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time


BASE = Path("/mnt/development/projects/agent-workspaces/pureline-network-lab-20261202-convcab85")
SOURCE = BASE / "batch4-preparation-01"
DESTINATION = BASE / "batch4-retention-01"
REPO = Path("/mnt/development/projects/agent-workspaces/pureline-network-20261202-convcab85")


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def main():
    assert os.getuid() == SOURCE.stat().st_uid == 1000
    assert json.loads((SOURCE / "export-result/receipt.json").read_text())["passed"]
    assert json.loads((SOURCE / "parity-result/receipt.json").read_text())["passed"]
    assert json.loads((BASE / "managed-http-01/terminal.json").read_text())["owned_survivors"] == []
    DESTINATION.mkdir(exist_ok=False)
    progress = DESTINATION / "progress.json"
    progress.write_text(json.dumps({"phase": "source-inventory", "at": time.time()}) + "\n")
    code = DESTINATION / "source-code"
    code.mkdir()
    for relative in subprocess.check_output(["git", "-C", str(REPO), "ls-tree", "-r", "--name-only",
            "e989fd63f2368f987f23735664ddce4fcb858542", "tools/filter-quality/batch4_candidate"], text=True).splitlines():
        target = code / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(["git", "-C", str(REPO), "show", "e989fd63f2368f987f23735664ddce4fcb858542:" + relative]))
    lock = json.loads((REPO / "tools/filter-quality/batch4_candidate/execution-lock.json").read_text())
    for role in ["exporter", "converter"]:
        path = Path(lock["vendor_" + role + "_path"])
        assert sha(path) == lock["vendor_" + role + "_sha256"]
        target = code / "pinned-vendor" / path.name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, target)
    shutil.copyfile(__file__, code / "archive_closed_batch4.py")
    paths = []
    for root in [SOURCE, code]:
        for current, directories, names in os.walk(root, followlinks=False):
            current = Path(current)
            if current == SOURCE:
                directories[:] = [name for name in directories if name != "export-venv"]
            assert not current.is_symlink()
            assert not any((current / name).is_symlink() for name in directories)
            paths.append(current)
            for name in names:
                path = current / name
                assert path.is_file() and not path.is_symlink(), str(path)
                paths.append(path)
    inventory = {}
    for path in sorted(set(paths)):
        info = path.stat()
        relative = str(path.relative_to(BASE))
        row = {"kind": "directory" if path.is_dir() else "file", "mode": info.st_mode & 0o7777,
               "uid": info.st_uid, "gid": info.st_gid, "mtime_ns": info.st_mtime_ns}
        if path.is_file():
            row.update(bytes=info.st_size, sha256=sha(path))
            if info.st_size < 2 * 1024 * 1024 and path.suffix in {".json", ".jsonl", ".log", ".metadata", ".txt"}:
                data = path.read_bytes()
                assert b"PRIVATE KEY-----" not in data and b"X-Amz-Signature=" not in data
        inventory[relative] = row
    payload = sum(row.get("bytes", 0) for row in inventory.values())
    (DESTINATION / "inventory.json").write_text(json.dumps({"schema": 1,
        "source_commit": "e989fd63f2368f987f23735664ddce4fcb858542", "owner": "/root/network",
        "payload_bytes": payload, "entries": inventory,
        "excluded": ["batch4-preparation-01/export-venv (reconstructible from exact archived wheels/locks)"]}, indent=2) + "\n")
    restore = """# Closed batch4 reproducibility archive

The archive holds the exact newly acquired checkpoint,34 CPU wheels, source trees, exported fixed-batch4 ONNX, saved46-row input/output tensors, receipts, provenance locks and source-code snapshot. The source checkpoint and batch graph hashes are preserved in the original receipts. The896MB export virtualenv is deliberately omitted; recreate it offline using the archived wheelhouse and requirements.lock.txt, then reproduce the recorded Apple/OpenCLIP source patch. Do not silently re-export or replay any model trial.

Restore the immutable archive object with archive-object.py get into a new path and verify its recorded SHA256. Inspect the portable PAX tar container with zstd -dc; restore on an authorized Linux host with GNU tar --acls --xattrs --numeric-owner into a new empty directory. Preserve ownership only when explicitly authorized; the stored owner/group/mode/mtime metadata is in inventory.json. Verify every restored regular file's bytes/hash and all member names/modes against that inventory before reuse. The archive stores no rclone, SSH, signing, or proxy private configuration.

The original shared FP32 ONNX, original/balanced prompt banks and original runtime are external pinned dependencies, remain locally unchanged, and are not retired by this operation. This archive contains the saved original numerical outputs so the completed parity receipt remains independently inspectable. Replaying the original source exporter or parity harness requires those separately retained dependencies and reviewed relocation of absolute paths; the archive is not evidence of a new model execution.

The active repository, all shared runtime/model assets, network fixtures, parity receipts/tensors and current HTTP test data remain untouched. Only this owner's closed exporter virtualenv/wheels/checkpoint/source staging and batch4 candidate graph may later be retired after encrypted put/readback, exact archive restore proof, unchanged-source and open-file checks.
"""
    (DESTINATION / "RESTORE.md").write_text(restore)
    members = sorted(str(path.relative_to(BASE)) for path in set(paths))
    members += [str((DESTINATION / "inventory.json").relative_to(BASE)), str((DESTINATION / "RESTORE.md").relative_to(BASE))]
    list_path = DESTINATION / "members.nul"
    list_path.write_bytes(b"\0".join(name.encode() for name in members) + b"\0")
    archive = DESTINATION / "batch4-reproducibility-20261202.tar.zst"
    # This streams one output. Compare its measured tar payload/header bound
    # and zstd's own compression bound with actual current staging capacity.
    tar_bound = payload + (len(members) + 1) * 8192
    library = ctypes.CDLL(ctypes.util.find_library("zstd"))
    library.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
    library.ZSTD_compressBound.restype = ctypes.c_size_t
    output_bound = library.ZSTD_compressBound(tar_bound)
    assert shutil.disk_usage(DESTINATION).free > output_bound
    progress.write_text(json.dumps({"phase": "packing", "payload_bytes": payload, "entries": len(inventory), "at": time.time()}) + "\n")
    with archive.open("xb") as output:
        tar = subprocess.Popen(["tar", "--format=pax", "--acls", "--xattrs", "--numeric-owner", "--no-recursion",
            "-C", str(BASE), "--null", "-T", str(list_path), "-cf", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        packed = subprocess.run(["zstd", "-q", "-T1", "-1", "-c"], stdin=tar.stdout, stdout=output, stderr=subprocess.PIPE, timeout=160)
        tar.stdout.close()
        tar_error = tar.stderr.read()
        tar_code = tar.wait(timeout=5)
        assert packed.returncode == tar_code == 0, (packed.returncode, tar_code, tar_error.decode()[:200])
    # Closed source is verified again after packaging before calling it retained.
    for relative, row in inventory.items():
        if row["kind"] == "file":
            path = BASE / relative
            assert path.stat().st_size == row["bytes"] and sha(path) == row["sha256"]
    report = {"schema": 1, "passed": True, "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "owner": "/root/network", "archive": str(archive), "archive_bytes": archive.stat().st_size,
              "archive_sha256": sha(archive), "payload_bytes": payload, "inventory_entries": len(inventory),
              "inventory_sha256": sha(DESTINATION / "inventory.json"), "source_unchanged_after_pack": True,
              "metadata_container": "GNU PAX tar with ACLs/xattrs/numeric ownership and paths; zstd single thread level1",
              "encrypted_upload": False, "restore_proof": False, "local_retirement": False,
              "free_bytes_after_pack": shutil.disk_usage(DESTINATION).free}
    (DESTINATION / "pack-receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    progress.write_text(json.dumps({"phase": "packed", **report}) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
