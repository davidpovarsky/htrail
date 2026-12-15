#!/usr/bin/env python3
"""Single two-worker overlap stage in the measured production CPU/memory envelope."""
from __future__ import annotations
import argparse
import asyncio
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import threading
import time

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
from managed_http_candidate.probe_managed_http import sha, resources, wait_json
from capacity_contract import accept_audits, accept_events


def capacity_resources():
    result = resources()
    relative = next(line.split(":", 2)[2] for line in Path("/proc/self/cgroup").read_text().splitlines()
                    if line.startswith("0::"))
    root = Path("/sys/fs/cgroup") / relative.lstrip("/")
    for name in ("cpuset.cpus.effective", "memory.swap.current", "memory.swap.max", "pids.max", "pids.current"):
        result[name] = (root / name).read_text().strip()
    for name in ("memory.swap.peak", "memory.swap.events", "pids.peak"):
        result[name] = (root / name).read_text().strip() if (root / name).exists() else None
    result["affinity"] = sorted(os.sched_getaffinity(0))
    result["physical_cores"] = {str(cpu): (Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/core_id").read_text().strip(),
        Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/physical_package_id").read_text().strip())
        for cpu in result["affinity"]}
    return result


async def run(args, plan):
    from PIL import Image
    output = Path(plan["output"])
    output.mkdir(exist_ok=False)
    before = capacity_resources()
    assert platform.machine() == "x86_64"
    assert before["cpu.max"] == "150000 100000" and before["memory.max"] == "2147483648"
    assert before["affinity"] == [0, 1] and len(set(before["physical_cores"].values())) == 2
    assert before["memory.swap.current"] == before["memory.swap.max"] == "0"
    assert before["pids.max"] == "128"
    report = {"schema": 1, "passed": False, "started_at": time.time(), "plan_sha256": args.plan_sha256,
              "resources_before": before, "cases": [], "production_activation": False,
              "scope": "Google x86_64 lab, 1.5 CPU / 2 workers / 2 GiB; no ARM/public-WG/physical-device claim"}
    content = {key: Path(item["path"]).read_bytes() for key, item in plan["inputs"].items()}
    origin_requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            label = {"/pangea.gif": "pangea", "/late-blocked.gif": "late-blocked"}.get(self.path)
            if label is None:
                self.send_error(404)
                return
            origin_requests.append({"label": label, "at": time.time(), "monotonic": time.monotonic()})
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
    tasks = []
    log = (output / "proxy.log").open("xb")

    async def fetch(label):
        row = {"id": label, "passed": False, "started_monotonic": time.monotonic()}
        report["cases"].append(row)
        writer = None
        try:
            # This is one total deadline from before connect through the last
            # response byte and EOF, not an 18-second timeout per socket read.
            async with asyncio.timeout(18):
                reader, writer = await asyncio.open_connection("127.0.0.1", plan["proxy_port"])
                writer.write((f"GET http://127.0.0.1:{plan['origin_port']}/{label}.gif HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{plan['origin_port']}\r\nConnection: close\r\n\r\n").encode())
                await writer.drain()
                header_bytes = await reader.readuntil(b"\r\n\r\n")
                lines = header_bytes[:-4].decode("iso-8859-1").split("\r\n")
                protocol, status, _ = lines[0].split(" ", 2)
                assert protocol in ("HTTP/1.0", "HTTP/1.1")
                headers = {}
                for line in lines[1:]:
                    name, value = line.split(":", 1)
                    name = name.lower()
                    assert name not in headers, "duplicate-response-header"
                    headers[name] = value.strip()
                row.update(http_status=int(status), headers=headers)
                assert "transfer-encoding" not in headers
                length = int(headers["content-length"])
                assert 0 < length <= 4 * 1024 * 1024
                body = await reader.readexactly(length)
                assert await reader.read(1) == b"", "unexpected-response-trailer"
                elapsed = time.monotonic() - row["started_monotonic"]
                row.update(bytes=len(body), sha256=hashlib.sha256(body).hexdigest(),
                           delivery_seconds=elapsed, finished_monotonic=time.monotonic())
                assert int(status) == 200 and elapsed < 18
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
        except BaseException as error:
            row.update(error_type=type(error).__name__, error_message=str(error)[:160],
                       elapsed_at_failure=time.monotonic() - row["started_monotonic"])
        finally:
            if writer is not None:
                writer.close()
                try:
                    await asyncio.wait_for(writer.wait_closed(), timeout=2)
                except (OSError, asyncio.TimeoutError):
                    pass
        return row

    try:
        environment = os.environ.copy()
        environment.update(PURELINE_CAPACITY_PLAN=str(args.plan), PURELINE_CAPACITY_PLAN_SHA256=args.plan_sha256)
        command = [plan["mitmdump"], "--mode", "regular", "--listen-host", "127.0.0.1", "--listen-port", str(plan["proxy_port"]),
                   "--set", "block_global=false", "--set", "connection_strategy=lazy", "--set", "termlog_verbosity=warn",
                   "--set", "confdir=" + str(output / "ephemeral-proxy-config"),
                   "--set", "local_image_filter_config=" + plan["config"], "-s", plan["addon"]]
        proxy = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=environment)
        report["proxy_pid"] = proxy.pid
        ready = await wait_json(output / "proxy-state.json", lambda value: len(value.get("workers", [])) == 2 and
            all(item["supports_cancel"] and item["spawn_count"] == 1 and item["pid"] is not None for item in value["workers"]), 60)
        assert ready["qualified_prompt_bank"] == "original" and ready["available"] == 2
        report["initial_pool"] = ready
        tasks.append(asyncio.create_task(fetch("pangea")))
        marker = await wait_json(output / "pangea-first-native.json", lambda value: value.get("slot") == 0 and
            value.get("request_id") == 1 and value.get("frame") == 0, 5)
        report["overlap_trigger"] = marker
        tasks.append(asyncio.create_task(fetch("late-blocked")))
        await asyncio.gather(*tasks)
        assert len(report["cases"]) == 2 and all(row["passed"] for row in report["cases"]), "complete-http-delivery-gate"
        final = await wait_json(output / "proxy-state.json", lambda value: value.get("admitted") == 0 and
            value.get("active_inspections") == 0 and value.get("reserved_images") == 0, 3)
        audits = {slot: json.loads((output / f"worker-audit-{slot}.json").read_text()) for slot in (0, 1)}
        events = [json.loads(line) for line in (output / "proxy-events.jsonl").read_text().splitlines()]
        accepted = accept_audits(audits, plan, ready, final, events)
        assert audits[1]["requests"][0]["started_monotonic"] >= marker["monotonic"]
        for slot, audit in audits.items():
            native_events = [json.loads(line) for line in (output / f"native-events-{slot}.jsonl").read_text().splitlines()]
            accept_events(native_events, audit)
        assert [item["label"] for item in origin_requests] == ["pangea", "late-blocked"]
        report.update(passed=True, accepted=accepted, pool_before_close=final,
            worker_audit_sha256={str(slot): sha(output / f"worker-audit-{slot}.json") for slot in (0, 1)})
    except BaseException as error:
        report.update(error_type=type(error).__name__, error_message=str(error)[:160])
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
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
            closed = report["pool_after_close"] = json.loads(state.read_text())
            if (not closed.get("closed") or closed.get("admitted") != 0 or
                    closed.get("active_inspections") != 0 or closed.get("reserved_images") != 0 or
                    any(item["pid"] is not None for item in closed.get("workers", []))):
                report["passed"] = False
        else:
            report["passed"] = False
        after = capacity_resources()
        counters = lambda value: dict((key, int(count)) for key, count in (line.split() for line in value.splitlines()))
        delta = {key: value - counters(before["memory.events"])[key] for key, value in counters(after["memory.events"]).items()}
        if (after["cpu.max"] != before["cpu.max"] or after["memory.max"] != before["memory.max"] or
                after["affinity"] != [0, 1] or after["memory.swap.current"] != "0" or
                after["memory.swap.max"] != "0" or after["pids.max"] != "128" or
                after["memory.swap.peak"] not in (None, "0") or any(delta.values())):
            report["passed"] = False
        pids = [item["pid"] for item in report.get("initial_pool", {}).get("workers", [])]
        report["worker_pids_still_present"] = [pid for pid in pids if Path(f"/proc/{pid}").exists()]
        if report["worker_pids_still_present"]:
            report["passed"] = False
        report.update(origin_requests=origin_requests, resources_after=after, memory_events_delta=delta, finished_at=time.time())
        (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: report.get(key) for key in ["passed", "error_type", "error_message", "cases", "accepted", "proxy_exit_code"]}))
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
    assert plan["source_base"] == "e9d5cf55d26b743a44a2da9edfffd9900beade6d"
    assert plan["maximum_sessions"] == 6 and plan["maximum_forwards"] == 126 and plan["candidate_attempts"] == 1
    assert plan["workers"] == 2 and plan["deadline_seconds"] == 18 and plan["qualified_prompt_bank"] == "original"
    return asyncio.run(run(args, plan))


if __name__ == "__main__":
    raise SystemExit(main())
