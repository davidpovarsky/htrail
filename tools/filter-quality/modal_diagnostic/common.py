"""Source-only import is safe: stdlib, no Modal or model dependencies."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import queue
import select
import signal
import struct
import subprocess
import threading
import time
import uuid

MAX_MESSAGE = 32 * 1024 * 1024
ROOT = Path(__file__).resolve().parent


def digest_file(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def json_write(path, value):
    path = Path(path)
    data = (json.dumps(value, indent=2, allow_nan=False) + "\n").encode()
    temporary = path.with_name(path.name + ".pending")
    temporary.write_bytes(data)
    temporary.replace(path)


def encode(value):
    data = json.dumps(value, separators=(",", ":"), allow_nan=False).encode()
    if len(data) > MAX_MESSAGE:
        raise RuntimeError("protocol-message-limit")
    return struct.pack("!I", len(data)) + data


def write_fd(fd, value):
    value = encode(value)
    while value:
        count = os.write(fd, value)
        if count <= 0:
            raise RuntimeError("protocol-write")
        value = value[count:]


def read_exact(fd, count, deadline):
    parts = []
    while count:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise TimeoutError("owned-worker-deadline")
        piece = os.read(fd, min(count, 1024 * 1024))
        if not piece:
            raise EOFError("owned-worker-eof")
        parts.append(piece)
        count -= len(piece)
    return b"".join(parts)


def read_fd(fd, deadline):
    size = struct.unpack("!I", read_exact(fd, 4, deadline))[0]
    if not 2 <= size <= MAX_MESSAGE:
        raise RuntimeError("protocol-message-limit")
    return json.loads(read_exact(fd, size, deadline))


def process_identity(pid):
    try:
        fields = Path("/proc", str(pid), "stat").read_text().rsplit(")", 1)[1].split()
        return {"pid": pid, "start_ticks": int(fields[19])}
    except (FileNotFoundError, ProcessLookupError):
        return None


def nearest_rank(values, percentile):
    import math
    values = sorted(values)
    return None if not values else values[max(0, math.ceil(percentile * len(values)) - 1)]


def load_frozen(directory=ROOT):
    directory = Path(directory)
    plan = json.loads((directory / "executable-plan.json").read_text())
    lock = json.loads((directory / "file-lock.json").read_text())
    for relative, expected in lock["files"].items():
        if digest_file(directory / relative) != expected:
            raise RuntimeError("harness-file-identity")
    if digest_file(directory / "executable-plan.json") != lock["plan_sha256"]:
        raise RuntimeError("executable-plan-identity")
    corpus = json.loads((directory / "public-inputs.json").read_text())
    if len(corpus["rows"]) != 100 or len({r["sha256"] for r in corpus["rows"]}) != 100:
        raise RuntimeError("public-membership")
    rows = corpus["rows"] + [corpus["pangea"]]
    if len({r["id"] for r in rows}) != 101:
        raise RuntimeError("public-identities")
    return plan, corpus, lock


def verify_approval(path, directory=ROOT):
    plan, corpus, lock = load_frozen(directory)
    approval = json.loads(Path(path).read_text())
    if approval.get("plan_sha256") != lock["plan_sha256"]:
        raise RuntimeError("approval-plan-mismatch")
    if approval.get("file_lock_sha256") != digest_file(Path(directory) / "file-lock.json"):
        raise RuntimeError("approval-source-mismatch")
    for name in ("root_launch_authorized", "saved_caps_verified",
                 "remaining_credits_verified", "physical_browsing_verified"):
        if approval.get(name) is not True:
            raise RuntimeError("unmet-launch-prerequisite:" + name)
    for name in ("budget_evidence", "physical_browsing_evidence"):
        receipt = approval[name]
        if digest_file(receipt["path"]) != receipt["sha256"]:
            raise RuntimeError("prerequisite-evidence-identity")
    identity = approval.get("production_identity")
    if (not isinstance(identity, dict) or set(identity) != {"pid", "start_ticks", "nrestarts"}
            or any(type(value) is not int for value in identity.values())):
        raise RuntimeError("missing-current-production-identity")
    return plan, corpus, approval


def initialization_binding(run_id, plan_sha256, source_lock_sha256, model_upload_manifest_sha256):
    fields = {"run_id": run_id, "plan_sha256": plan_sha256,
              "source_lock_sha256": source_lock_sha256,
              "model_upload_manifest_sha256": model_upload_manifest_sha256}
    for name, value in fields.items():
        size = 32 if name == "run_id" else 64
        if not isinstance(value, str) or len(value) != size or any(c not in "0123456789abcdef" for c in value):
            raise RuntimeError("initialization-binding-identity")
    data = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
    return dict(fields, binding_sha256=hashlib.sha256(data).hexdigest())


def consume_initialization_claim(store, binding):
    # Atomic remote insert, never read-then-write. One key is never reset/deleted.
    # A missing/expired store, ambiguous write or replay fails before any child.
    expected = initialization_binding(binding["run_id"], binding["plan_sha256"],
                                      binding["source_lock_sha256"], binding["model_upload_manifest_sha256"])
    if binding != expected:
        raise RuntimeError("initialization-binding-identity")
    added = store.put("model-worker", binding["binding_sha256"], skip_if_exists=True)
    if added is not True:
        raise RuntimeError("initialization-claim-consumed")
    return dict(binding, key="model-worker", value_bytes=64, atomic_insert_confirmed=True)


class WorkerStartupFailure(RuntimeError):
    def __init__(self, receipt):
        super().__init__("owned-worker-startup-failed")
        self.receipt = receipt


class OwnedWorker:
    """One serial child with exact PID/start identity and independent cancel pipe."""
    def __init__(self, command, environment, *, startup_seconds=90, grace_seconds=1):
        self.generation = uuid.uuid4().hex
        self.request_id = 0
        self.grace = grace_seconds
        self.closed = False
        self._close_lock = threading.RLock()
        self.last_terminal = None
        self.cleanup = None
        cancel_read, self.cancel_write = os.pipe()
        env = dict(environment, PURELINE_WORKER_GENERATION=self.generation,
                   PURELINE_CANCEL_FD=str(cancel_read), PYTHONUNBUFFERED="1")
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, env=env, pass_fds=(cancel_read,))
        except BaseException:
            os.close(self.cancel_write)
            raise
        finally:
            os.close(cancel_read)
        self.identity = process_identity(self.process.pid)
        if self.identity is None:
            self.close()
            raise RuntimeError("owned-worker-start-identity")
        try:
            deadline = time.monotonic() + startup_seconds
            self.startup = read_fd(self.process.stdout.fileno(), deadline)
            if self.startup.get("type") != "benchmark-startup" or self.startup.get("ok") is not True:
                raise RuntimeError("worker-preflight-failed")
            ready = read_fd(self.process.stdout.fileno(), deadline)
            if (ready.get("ready") is not True or ready.get("protocol") != 2
                    or ready.get("generation") != self.generation or ready.get("cancel_ack") is not True):
                raise RuntimeError("worker-handshake")
        except BaseException as error:
            cleanup = self.close()
            raise WorkerStartupFailure({"startup": getattr(self, "startup", None),
                                        "failure_type": type(error).__name__, "cleanup": cleanup}) from None

    def inspect(self, body, mime, deadline):
        if self.closed or process_identity(self.process.pid) != self.identity:
            raise RuntimeError("owned-worker-unavailable")
        self.request_id += 1
        identity = {"generation": self.generation, "id": self.request_id}
        write_fd(self.process.stdin.fileno(),
                 dict(identity, type="inspect", body=base64.b64encode(body).decode(), mime=mime))
        try:
            reply = read_fd(self.process.stdout.fileno(), deadline)
        except TimeoutError:
            write_fd(self.cancel_write, dict(identity, type="cancel"))
            try:
                reply = read_fd(self.process.stdout.fileno(), time.monotonic() + self.grace)
                self._terminal(reply, identity)
                self.last_terminal = {"phase": "inspection-timeout", "terminal": reply.get("type")}
            except (TimeoutError, EOFError, RuntimeError, ValueError):
                self.last_terminal = {"phase": "inspection-timeout", "terminal": "unacknowledged"}
            finally:
                self.close()
            raise TimeoutError("inspection-timeout") from None
        self._terminal(reply, identity)
        self.last_terminal = {"phase": "complete", "terminal": reply["type"]}
        if reply["type"] != "result" or reply.get("ok") is not True:
            raise RuntimeError("worker-" + str(reply["type"]))
        return reply["outcome"]

    @staticmethod
    def _terminal(reply, identity):
        if (reply.get("generation") != identity["generation"] or reply.get("id") != identity["id"]
                or reply.get("type") not in {"result", "cancelled", "rejected", "failure"}):
            raise RuntimeError("worker-terminal-identity")

    def close(self):
        with self._close_lock:
            return self._close()

    def _close(self):
        if self.closed:
            return self.cleanup
        self.closed = True
        if hasattr(self, "process"):
            process = self.process
            if process.poll() is None:
                if process_identity(process.pid) != self.identity:
                    raise RuntimeError("refuse-unowned-worker-termination")
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    if process_identity(process.pid) != self.identity:
                        raise RuntimeError("refuse-unowned-worker-kill")
                    process.kill()
                    process.wait(timeout=2)
            else:
                process.wait()
            for stream in (process.stdin, process.stdout):
                if stream is not None:
                    stream.close()
            self.cleanup = {"owned_identity": self.identity, "returncode": process.returncode,
                            "reaped": process.poll() is not None,
                            "proc_absent": process_identity(process.pid) is None,
                            "last_terminal": self.last_terminal}
        os.close(self.cancel_write)
        return self.cleanup


class SerialBroker:
    """Bounded six-input admission around one immutable, serial product worker."""
    def __init__(self, worker, rows, *, deadline_seconds=18, wall_seconds=180, capacity=6):
        self.worker = worker
        self.rows = {row["id"]: row for row in rows}
        self.deadline_seconds = deadline_seconds
        self.wall_seconds = wall_seconds
        self.started = None
        self.slots = threading.BoundedSemaphore(capacity)
        self.jobs = queue.Queue(capacity)
        self.lock = threading.Lock()
        self.seen = set()
        self.failed = None
        self.completed = {}
        self.closed = False
        self.thread = threading.Thread(target=self._serve, daemon=True, name="one-product-worker")
        self.thread.start()

    def submit(self, case_id, body, mime):
        received = time.monotonic()
        with self.lock:
            row = self.rows.get(case_id)
            if (row is None or case_id in self.seen or row["sha256"] != hashlib.sha256(body).hexdigest()
                    or row["mime"] != mime or row["bytes"] != len(body)):
                self.failed = "input-identity"
                raise RuntimeError(self.failed)
            if self.failed or self.closed:
                raise RuntimeError("benchmark-aborted")
            if case_id == "pangea-original-38" and len(self.completed) != 100:
                self.failed = "animation-order"
                raise RuntimeError(self.failed)
            if not self.slots.acquire(blocking=False):
                self.failed = "admission-capacity"
                raise RuntimeError(self.failed)
            self.seen.add(case_id)
            if self.started is None:
                self.started = received
            deadline = min(received + self.deadline_seconds, self.started + self.wall_seconds)
            job = {"case_id": case_id, "body": body, "mime": mime, "received": received,
                   "deadline": deadline, "event": threading.Event()}
            self.jobs.put_nowait(job)
        # The worker/controller, not an unjoined timer, owns terminal completion.
        if not job["event"].wait(max(0, deadline - time.monotonic()) + self.worker.grace + 3):
            with self.lock:
                self.failed = "controller-deadline"
            self.worker.close()
            raise TimeoutError("controller-deadline")
        self.slots.release()
        if "error" in job:
            raise RuntimeError(job["error"])
        return job["result"]

    def _serve(self):
        while True:
            job = self.jobs.get()
            if job is None:
                return
            began = time.monotonic()
            try:
                if self.failed or self.closed:
                    raise RuntimeError("benchmark-aborted")
                if began >= job["deadline"]:
                    raise TimeoutError("queue-timeout")
                outcome = self.worker.inspect(job["body"], job["mime"], job["deadline"])
                result = {"case_id": job["case_id"], "outcome": outcome,
                          "server_queue_ms": (began - job["received"]) * 1000,
                          "server_pipeline_and_ipc_ms": (time.monotonic() - began) * 1000,
                          "server_total_ms": (time.monotonic() - job["received"]) * 1000,
                          "worker_identity": self.worker.identity, "generation": self.worker.generation}
                with self.lock:
                    self.completed[job["case_id"]] = {"terminal": "result"}
                job["result"] = result
            except BaseException as error:
                category = str(error) if str(error) in {
                    "queue-timeout", "inspection-timeout", "worker-terminal-identity",
                    "worker-failure", "worker-rejected", "worker-cancelled",
                    "owned-worker-eof", "benchmark-aborted"} else type(error).__name__
                with self.lock:
                    self.failed = self.failed or category
                job["error"] = category
                self.worker.close()
            finally:
                job["body"] = None
                job["event"].set()

    def close(self):
        with self.lock:
            self.closed = True
        cleanup = self.worker.close()
        self.jobs.put(None, timeout=3)
        self.thread.join(timeout=3)
        return {"worker": cleanup, "controller_thread_exited": not self.thread.is_alive(),
                "seen": len(self.seen), "completed": len(self.completed), "failure": self.failed}
