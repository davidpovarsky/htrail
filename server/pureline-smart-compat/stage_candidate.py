"""Stage candidate files, tune cold-start/queue bounds, and build runtime-manifest.json."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REL = Path("/srv/pureline-poc/releases/20261206-v6-smart-compat")
PREV_MANIFEST = Path("/srv/pureline-poc/releases/20261205-v6-modal-eu2/runtime-manifest.json")

for fname in ["tls-compatibility.json", "tls_compatibility.py", "network_policy.py", "pureline_health.py", "production.toml"]:
    src = Path("/tmp") / fname
    if src.exists():
        dst = REL / fname
        shutil.copyfile(src, dst)
        os.chown(dst, 0, 0)
        os.chmod(dst, 0o644)
        src.unlink()

mr = REL / "modal_relay.py"
t = mr.read_text()
t = t.replace("DEADLINE_SECONDS=16.0", "DEADLINE_SECONDS=22.0")
t = t.replace("self.q=queue.Queue(maxsize=8)", "self.q=queue.Queue(maxsize=16)")
t = t.replace("time.monotonic()-self.last_start<32", "time.monotonic()-self.last_start<36")
mr.write_text(t)
os.chown(mr, 0, 0)
os.chmod(mr, 0o644)

mp = REL / "downstream/modal_pipe_worker.py"
t2 = mp.read_text()
t2 = t2.replace("timeout=17.0", "timeout=23.0")
mp.write_text(t2)
os.chown(mp, 0, 0)
os.chmod(mp, 0o644)

# Create isolated cache & diagnostics directories for chatgpt-agent
import pwd, grp
uid = pwd.getpwnam("chatgpt-agent").pw_uid
gid = grp.getgrnam("chatgpt-agent").gr_gid
for d in [Path("/srv/pureline-poc/cache/20261206-v6-smart-compat"), Path("/srv/pureline-poc/diagnostics/20261206-v6-smart-compat")]:
    d.mkdir(parents=True, exist_ok=True)
    os.chown(d, uid, gid)
    os.chmod(d, 0o750)

# Compile check
py = "/srv/pureline-poc/.venv/bin/python"
subprocess.check_call([
    py, "-B", "-m", "py_compile",
    str(REL / "tls_compatibility.py"),
    str(REL / "network_policy.py"),
    str(REL / "pureline_health.py"),
    str(REL / "modal_relay.py"),
    str(REL / "downstream/modal_pipe_worker.py"),
])

# Validate policy JSON via tls_compatibility CLI
pol_out = subprocess.check_output([py, "-B", str(REL / "tls_compatibility.py"), str(REL / "tls-compatibility.json")], text=True)
print("POLICY_VALID:", pol_out.strip())

# Generate immutable runtime-manifest.json
prev = json.loads(PREV_MANIFEST.read_text())
files = {}
for p in sorted(REL.rglob("*")):
    if p.is_file() and p.name != "runtime-manifest.json" and "__pycache__" not in p.parts:
        rel = p.relative_to(REL).as_posix()
        files[rel] = hashlib.sha256(p.read_bytes()).hexdigest()

identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
pol_data = json.loads((REL / "tls-compatibility.json").read_text())
manifest = {
    "schema": 1,
    "identity": identity,
    "files": files,
    "backend": prev["backend"],
    "filter_base": prev["filter_base"],
    "gpu_app": prev["gpu_app"],
    "gpu_compute_region": prev["gpu_compute_region"],
    "routing_region": prev["routing_region"],
    "tls_compatibility": {
        "schema": pol_data["schema"],
        "revision": pol_data["revision"],
        "source": pol_data["source"],
        "opaque_hosts": sum(1 for s in pol_data["services"] for r in s["rules"] if r["mode"] == "opaque"),
        "adaptive_hosts": sum(1 for s in pol_data["services"] for r in s["rules"] if r["mode"] == "adaptive"),
        "scope": "exact TLS-only compatibility; opaque content cannot be image-inspected",
    },
}
mf = REL / "runtime-manifest.json"
mf.write_text(json.dumps(manifest, indent=2) + "\n")
os.chown(mf, 0, 0)
os.chmod(mf, 0o644)

# Run verify_release.py
env = dict(os.environ, PURELINE_RUNTIME_MANIFEST_ID=identity, PYTHONDONTWRITEBYTECODE="1")
out = subprocess.check_output([py, "-B", str(REL / "verify_release.py")], env=env, text=True)
print("VERIFY_RELEASE:", out.strip())
print("MANIFEST_IDENTITY:", identity)
