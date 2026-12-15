#!/usr/bin/env python3
"""One loopback HTTP / real managed-worker cancellation and delivery stage."""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import threading
import time


def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def resources():
    relative = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
                    if line.startswith("0::"))
    root = Path("/sys/fs/cgroup") / relative.lstrip("/")
    return {name: (root / name).read_text().strip() for name in
            ["cpu.max", "cpu.stat", "memory.max", "memory.peak", "memory.current", "memory.events"]}


async def wait_json(path, condition, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            try:
                value = json.loads(path.read_text())
                if condition(value):
                    return value
            except json.JSONDecodeError:
                pass
        await asyncio.sleep(0.01)
    raise TimeoutError("bounded-observation-timeout")


async def run(args, plan):
    from PIL import Image
    output = Path(plan["output"])
    output.mkdir(exist_ok=False)
    before = resources()
    assert before["cpu.max"] == "200000 100000" and before["memory.max"] == "1073741824"
    report = {"schema": 1, "passed": False, "started_at": time.time(), "plan_sha256": args.plan_sha256,
              "resources_before": before, "cases": [], "production_activation": False,
              "physical_device_or_public_network": False}
    content = {key: Path(item["path"]).read_bytes() for key, item in plan["inputs"].items()}
    origin_requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            label = {"/pangea.gif": "pangea", "/late-blocked.gif": "late-blocked"}.get(self.path)
            if label is None:
                self.send_error(404)
                return
            origin_requests.append({"label": label, "at": time.time()})
            body = content[label]
            self.send_response(200)
            self.send_header("Content-Type", "image/gif")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("ETag", "frozen-fixture")
            self.send_header("Last-Modified", "Tue, 01 Dec 2026 00:00:00 GMT")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-MD5", "frozen-test-marker")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args):
            pass

    origin = ThreadingHTTPServer(("127.0.0.1", plan["origin_port"]), Handler)
    origin.daemon_threads = True
    origin_thread = threading.Thread(target=origin.serve_forever, daemon=True)
    origin_thread.start()
    proxy = None
    log = (output / "proxy.log").open("xb")
    try:
        environment = os.environ.copy()
        environment.update(PURELINE_MANAGED_PLAN=str(args.plan), PURELINE_MANAGED_PLAN_SHA256=args.plan_sha256)
        command = [plan["mitmdump"], "--mode", "regular", "--listen-host", "127.0.0.1", "--listen-port", str(plan["proxy_port"]),
                   "--set", "block_global=false", "--set", "connection_strategy=lazy", "--set", "termlog_verbosity=warn",
                   "--set", "confdir=" + str(output / "ephemeral-proxy-config"),
                   "--set", "local_image_filter_config=" + plan["config"], "-s", plan["addon"]]
        proxy = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=environment)
        report["proxy_pid"] = proxy.pid
        ready = await wait_json(output / "proxy-state.json", lambda value: len(value.get("workers", [])) == 1 and
                                value["workers"][0]["supports_cancel"], 20)
        worker = ready["workers"][0]
        assert worker["spawn_count"] == 1 and worker["pid"] is not None
        report["initial_worker"] = worker
        # A real client reset during the first CLIP call must cause an owned
        # cancel ACK; no completed result is delivered or admitted to cache.
        reader, writer = await asyncio.open_connection("127.0.0.1", plan["proxy_port"])
        request = (f"GET http://127.0.0.1:{plan['origin_port']}/pangea.gif HTTP/1.1\r\n"
                   f"Host: 127.0.0.1:{plan['origin_port']}\r\nConnection: close\r\n\r\n").encode()
        writer.write(request)
        await writer.drain()
        first_byte = asyncio.create_task(reader.read(1))
        marker = await wait_json(output / "cancel-boundary.json", lambda value: value.get("request_id") == 1, 5)
        # This diagnostic is pinned to Python3.12 StreamReader. Include bytes
        # already received into its buffer, even if the reader task has not run.
        received_bytes = len(reader._buffer)
        if first_byte.done():
            received_bytes += len(first_byte.result())
            raise AssertionError("response-started-before-full-inspection")
        assert received_bytes == 0, "response-buffered-before-full-inspection"
        sock = writer.get_extra_info("socket")
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        cancelled_at = time.monotonic()
        writer.transport.abort()
        # No await occurs between the measured application-receive state and
        # the reset. Join/cancel the pending read only after the actual abort.
        first_byte.cancel()
        await asyncio.gather(first_byte, return_exceptions=True)
        drained = await wait_json(output / "proxy-state.json", lambda value:
            value.get("metrics", {}).get("cancel_terminal_acks", 0) == 1
            and value.get("metrics", {}).get("draining", 0) == 0
            and value.get("admitted") == 0 and value.get("active_inspections") == 0, 5)
        assert drained["metrics"].get("cancel_hard_fallbacks", 0) == 0
        assert drained["metrics"].get("recovery_attempts", 0) == 0
        assert drained["cache_entries"] == 0
        assert drained["workers"][0]["pid"] == worker["pid"] and drained["workers"][0]["spawn_count"] == 1
        audit = json.loads((output / "worker-audit.json").read_text())
        assert audit["requests"][0]["error_type"] == "InspectionCancelled"
        assert audit["requests"][0]["completed"] is False
        interrupted = [row for row in audit["native_forwards"] if row["request_id"] == 1
                       and row["model"] == "official_mobileclip2_s2_image_encoder.onnx"]
        assert len(interrupted) == 1 and interrupted[0]["completed"] is False
        assert interrupted[0].get("native_exception_type") and interrupted[0].get("run_options_terminated_on_error") is True
        interrupted_index = next(index for index, row in enumerate(audit["native_forwards"]) if row is interrupted[0])
        report["cancellation"] = {"passed": True, "native_boundary": marker,
                                  "drain_seconds": time.monotonic() - cancelled_at,
                                  "state": drained, "observed_application_response_bytes_before_abort": received_bytes,
                                  "observation_scope": "Application receive state, not packet-capture proof",
                                  "interrupted_native_call": interrupted[0], "native_call_index": interrupted_index}

        def fetch(label):
            connection = http.client.HTTPConnection("127.0.0.1", plan["proxy_port"], timeout=18)
            began = time.perf_counter()
            try:
                connection.request("GET", f"http://127.0.0.1:{plan['origin_port']}/{label}.gif",
                                   headers={"Connection": "close"})
                response = connection.getresponse()
                body = response.read(4 * 1024 * 1024 + 1)
                return response.status, dict((k.lower(), v) for k, v in response.getheaders()), body, time.perf_counter()-began
            finally:
                connection.close()

        for label in ["pangea", "late-blocked"]:
            row = {"id": label, "passed": False}
            report["cases"].append(row)
            status, headers, body, elapsed = await asyncio.to_thread(fetch, label)
            row.update(http_status=status, headers=headers, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(), delivery_seconds=elapsed)
            assert status == 200 and elapsed < 18
            assert headers["content-length"] == str(len(body))
            if label == "pangea":
                assert headers["x-local-image-filter"] == "allow" and headers["content-type"] == "image/gif"
                assert body == content[label]
            else:
                assert headers["x-local-image-filter"] == "blur" and headers["content-type"] == "image/png"
                assert body != content[label] and headers["cache-control"] == "no-store"
                assert not any(key in headers for key in ["content-encoding", "content-range", "accept-ranges", "etag", "content-md5", "last-modified"])
                with Image.open(io.BytesIO(body)) as image:
                    image.load()
                    assert image.format == "PNG" and image.n_frames == 1 and image.size == (128, 128)
                assert row["sha256"] == plan["expected_blur_sha256"]
            row["passed"] = True
        final = await wait_json(output / "proxy-state.json", lambda value: value.get("admitted") == 0 and value.get("active_inspections") == 0, 3)
        audit = json.loads((output / "worker-audit.json").read_text())
        assert len(audit["requests"]) == 3
        assert not any(row["request_id"] == 1 for row in audit["native_forwards"][interrupted_index + 1:])
        pangea, positive = audit["requests"][1:]
        assert pangea["completed"] and pangea["action"] == "allow" and pangea["model_evidence_complete"]
        assert pangea["animation"]["complete"] is True and pangea["animation"]["framesInspected"] == pangea["animation"]["uniqueFramesInspected"] == 38
        assert len(audit["pangea_parity"]) == 38 and all(item["bitwise_equal"] for item in audit["pangea_parity"])
        assert positive["completed"] and positive["action"] == "blur" and positive["model_evidence_complete"]
        assert positive["animation"]["complete"] is False and positive["animation"]["framesInspected"] == positive["animation"]["uniqueFramesInspected"] == 2
        assert [row["action"] for row in audit["frames"] if row["request_id"] == 3] == ["allow", "blur"]
        assert len(audit["vendor_constructors"]) == len(audit["native_constructors"]) == len(audit["native_initializations"]) == 3
        assert len(audit["native_forwards"]) <= 256 and final["workers"][0]["spawn_count"] == 1
        assert final["workers"][0]["pid"] == worker["pid"] and final["workers"][0]["generation"] == worker["generation"]
        assert not final["metrics"].get("cancel_hard_fallbacks") and not final["metrics"].get("recovery_attempts")
        assert [item["label"] for item in origin_requests] == ["pangea", "pangea", "late-blocked"]
        report.update(passed=True, pool_before_close=final, worker_audit_sha256=sha(output / "worker-audit.json"))
    except BaseException as error:
        report.update(error_type=type(error).__name__, error_message=str(error)[:160])
    finally:
        if proxy is not None:
            if proxy.poll() is None:
                proxy.send_signal(signal.SIGINT)
                try:
                    await asyncio.to_thread(proxy.wait, timeout=8)
                except subprocess.TimeoutExpired:
                    report["passed"] = False
                    report["forced_proxy_kill"] = True
                    proxy.kill()
                    await asyncio.to_thread(proxy.wait, timeout=3)
            report["proxy_exit_code"] = proxy.returncode
            if proxy.returncode != 0:
                report["passed"] = False
        origin.shutdown()
        origin.server_close()
        origin_thread.join(timeout=2)
        log.close()
        state = output / "proxy-state.json"
        if state.exists():
            report["pool_after_close"] = json.loads(state.read_text())
            if not report["pool_after_close"].get("closed") or any(item["pid"] is not None for item in report["pool_after_close"].get("workers", [])):
                report["passed"] = False
        else:
            report["passed"] = False
        report.update(origin_requests=origin_requests, resources_after=resources(), finished_at=time.time())
        (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report.get(key) for key in ["passed", "error_type", "error_message", "cases", "proxy_exit_code"]}))
    return 0 if report["passed"] else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    args = parser.parse_args()
    assert sha(args.plan) == args.plan_sha256
    plan = json.loads(args.plan.read_text())
    for path, expected in plan["files"].items():
        assert sha(path) == expected, path
    assert plan["maximum_sessions"] == 3 and plan["maximum_forwards"] == 256 and plan["candidate_attempts"] == 1
    assert plan["workers"] == 1 and plan["deadline_seconds"] == 18
    return asyncio.run(run(args, plan))


if __name__ == "__main__":
    raise SystemExit(main())
