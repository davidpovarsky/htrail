"""Real-process recovery fixture; never loaded by the filtering service."""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from downstream.worker_protocol import encode_message, read_message

root = Path(sys.argv[1])
slot = int(os.environ["PURELINE_WORKER_SLOT"])


def event(name, **fields):
    value = {"event": name, "slot": slot, "pid": os.getpid(), "monotonic": time.monotonic(), **fields}
    fd = os.open(root / "events.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(value) + "\n").encode())
    finally:
        os.close(fd)


lock = os.open(root / f"slot-{slot}.lock", os.O_RDWR | os.O_CREAT, 0o600)
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    event("slot_overlap")
    raise SystemExit(90)
state_path = root / f"slot-{slot}.json"
previous = json.loads(state_path.read_text()) if state_path.exists() else {}
generation = previous.get("generation", 0) + 1
previous_exists = bool(previous.get("pid") and Path(f"/proc/{previous['pid']}").exists())
state_path.write_text(json.dumps({"pid": os.getpid(), "generation": generation}))
event("spawn", generation=generation, previous_pid_exists=previous_exists)
control = json.loads((root / "control.json").read_text())
mode = control.get("mode", "ready")
if mode == "exit":
    raise SystemExit(7)
if mode == "hang":
    time.sleep(60)
if mode == "gate":
    while not json.loads((root / "control.json").read_text()).get("permit_ready"):
        time.sleep(0.01)


def send(value):
    sys.stdout.buffer.write(encode_message(value))
    sys.stdout.buffer.flush()


event("ready")
send({"ready": True, "fixture_generation": generation})
while True:
    request = read_message(sys.stdin.buffer)
    if request is None:
        break
    body = base64.b64decode(request["body"])
    event("inspect")
    if body.startswith(b"hang:"):
        time.sleep(60)
    send({"ok": True, "outcome": {
        "pid": os.getpid(), "content_hash": hashlib.sha256(body).hexdigest(),
        "response": {"pipeline": {}}, "decision": {
            "action": "allow", "reasons": ["recovery-fixture"],
            "evidenceIds": [], "modelEvidenceComplete": True,
        }, "cache_hit": False, "replacement": None, "replacement_mime_type": None,
    }})
