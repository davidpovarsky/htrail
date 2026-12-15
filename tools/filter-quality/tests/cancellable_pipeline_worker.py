#!/usr/bin/env python3
"""Deterministic child using the actual cancellation token and worker service."""
from pathlib import Path
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from downstream.cancellation import CancellableORTSession, CancellationCheckedPipeline
from downstream.worker_service import serve_worker, RejectedInput
from downstream.worker_protocol import encode_message

root = Path(sys.argv[1])
mode = ""
calls = 0
option_instances = []


def event(kind, **values):
    with (root / "events.jsonl").open("a") as stream:
        stream.write(json.dumps({"kind": kind, "pid": os.getpid(), **values}) + "\n")


class Options:
    terminate = False


class RawSession:
    def run(self, names, feeds, *, run_options):
        global calls
        calls += 1
        option_instances.append(run_options)
        event("call", calls=calls)
        command = feeds["command"]
        if command == "provider-error-cancel-text":
            raise RuntimeError("cancelled terminate")  # Never an owned cancellation.
        delay = float(command.split(":", 1)[1]) if ":" in command else 0.0
        end = time.monotonic() + (30 if command.startswith("cleanup:") else delay)
        if command.startswith("descendant:"):
            child = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            event("descendant", child=child.pid)
        while time.monotonic() < end:
            if run_options.terminate and not command.startswith(("ignore:", "descendant:")):
                if command.startswith("cleanup:"):
                    time.sleep(delay)
                event("terminated", calls=calls)
                raise RuntimeError("fake-provider-interrupted")
            time.sleep(0.001)
        return []


session = CancellableORTSession(RawSession(), Options)


class Pipeline:
    def filter_bytes(self, content, mime, source_url):
        global mode
        mode = content.decode("ascii")
        if mode == "reject":
            raise RejectedInput("input-size")
        if mode == "fatal":
            raise RuntimeError("fixture-fatal")
        session.run(None, {"command": mode})
        return SimpleNamespace(content_hash=hashlib.sha256(content).hexdigest(),
            response={"fixturePid": os.getpid(), "fixtureCalls": calls,
                      "distinctOptions": len({id(value) for value in option_instances})},
            decision=SimpleNamespace(to_dict=lambda: {"action": "allow", "reasons": ["fixture"],
                "modelEvidenceComplete": True}), cache_hit=False, replacement_bytes=None, replacement_mime_type=None)


class Output:
    def write(self, data):
        value = json.loads(data[4:])
        if value.get("type") == "result":
            if mode == "stale-id":
                value["id"] -= 1; data = encode_message(value)
            elif mode == "stale-generation":
                value["generation"] = "0" * 32; data = encode_message(value)
            elif mode == "boolean-id":
                value["id"] = True; data = encode_message(value)
            elif mode == "unknown-rejection":
                value.update(type="rejected", ok=False, category="not-whitelisted")
                data = encode_message(value)
            elif mode == "duplicate":
                data += data
        if value.get("type") == "cancelled" and mode.startswith("bad-ack:"):
            value["id"] -= 1; data = encode_message(value)
        return sys.stdout.buffer.write(data)

    def flush(self):
        return sys.stdout.buffer.flush()


event("spawn", generation=os.environ["PURELINE_WORKER_GENERATION"])
runtime = SimpleNamespace(pipeline=CancellationCheckedPipeline(Pipeline()), selected_providers={"fixture": ["none"]})
serve_worker(runtime, sys.stdin.buffer, Output())
