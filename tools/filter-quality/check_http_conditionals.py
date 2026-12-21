#!/usr/bin/env python3
"""Three frozen conditional-image loopback cases; no models or external traffic."""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import signal
import socket
import sys
import time

from check_http_network_bounds import GIF, free_port, read_response

CASES = ("image-revalidation", "image-range", "unsolicited-image-206")
CONDITIONAL = ("if-none-match", "if-modified-since", "range", "if-range")
SYNTHETIC = {
    label: GIF[:13] + bytes(rgb) + GIF[16:]
    for label, rgb in zip(CASES, ((0, 0, 64), (0, 64, 0), (64, 0, 0)), strict=True)
}

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def require(value, message):
    if not value:
        raise RuntimeError(message)

async def exercise(plan, output, report):
    origin_rows, origin_writers, origin_tasks = [], set(), set()
    server = proxy = log = None
    report["origin"] = origin_rows
    rows = report["rows"]
    proxy_port = free_port()

    async def origin(reader, writer):
        task = asyncio.current_task()
        origin_tasks.add(task); origin_writers.add(writer)
        try:
            raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 4)
            require(len(raw) <= 8192, "origin-header-cap")
            lines = raw.decode("latin1").split("\r\n")
            method, path, version = lines[0].split(" ")
            label = path.lstrip("/").removesuffix(".gif")
            require(method == "GET" and label in CASES, "unexpected-origin-request")
            fields = {k.lower(): v.strip() for line in lines[1:] if ":" in line
                      for k, v in [line.split(":", 1)]}
            body = SYNTHETIC[label]
            status = 200
            if label == "image-revalidation" and any(k in fields for k in CONDITIONAL[:2]):
                status, body = 304, b""
            elif label == "unsolicited-image-206" or (label == "image-range" and "range" in fields):
                status, body = 206, body[:16]
            row = {"case": label, "method": method, "request_headers": fields,
                   "origin_status": status, "body_bytes": len(body),
                   "body_sha256": hashlib.sha256(body).hexdigest()}
            origin_rows.append(row)
            headers = {"Content-Type": "image/gif", "Content-Length": str(len(body)),
                       "Connection": "close", "ETag": '"synthetic-v1"', "Accept-Ranges": "bytes"}
            if status == 206:
                headers["Content-Range"] = f"bytes 0-{len(body)-1}/{len(SYNTHETIC[label])}"
            reason = {200: "OK", 206: "Partial Content", 304: "Not Modified"}[status]
            response = f"HTTP/1.1 {status} {reason}\r\n" + "".join(f"{k}: {v}\r\n" for k,v in headers.items()) + "\r\n"
            writer.write(response.encode("ascii") + body)
            await writer.drain()
            row["completed"] = True
        except (ConnectionError, asyncio.IncompleteReadError, asyncio.CancelledError):
            pass
        except Exception as error:
            origin_rows.append({"origin_error": type(error).__name__, "detail": str(error)})
        finally:
            writer.close()
            try: await writer.wait_closed()
            except ConnectionError: pass
            origin_writers.discard(writer); origin_tasks.discard(task)

    async def fetch(path, headers=None):
        writer = None
        try:
            async with asyncio.timeout(8):
                reader, writer = await asyncio.open_connection("127.0.0.1", proxy_port)
                lines = [f"GET http://127.0.0.1:{origin_port}{path} HTTP/1.1",
                         f"Host: 127.0.0.1:{origin_port}", "Connection: close"]
                for name, value in (headers or {}).items():
                    lines.append(f"{name}: {value}")
                writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("ascii"))
                await writer.drain()
                return await read_response(reader)
        finally:
            if writer is not None:
                writer.close()
                try: await writer.wait_closed()
                except ConnectionError: pass

    async def metrics():
        status, _, body = await fetch("/__pureline_boundary_metrics", {"Accept": "application/json"})
        require(status == 200 and len(body) < 65536, "metrics-response")
        return json.loads(body)

    try:
        server = await asyncio.start_server(origin, "127.0.0.1", 0, limit=8192)
        origin_port = server.sockets[0].getsockname()[1]
        command = [plan["mitmdump"], "-q", "--listen-host", "127.0.0.1",
                   "--listen-port", str(proxy_port), "--set", "connection_strategy=lazy",
                   "--set", "flow_detail=0", "--set", "confdir=" + str(output / "confdir"),
                   "--set", "local_image_filter_config=" + plan["fixture_config"],
                   "-s", plan["boundary_addon"]]
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PURELINE_TEST_START_DELAY="0")
        environment.pop("PURELINE_TEST_BAD_PIN", None)
        log = (output / "proxy.log").open("xb")
        proxy = await asyncio.create_subprocess_exec(*command, stdout=log, stderr=log,
                                                    env=environment, start_new_session=True)
        report["proxy_pid"] = proxy.pid
        began = time.monotonic()
        while True:
            require(proxy.returncode is None, "proxy-exited-before-readiness")
            try:
                current = await metrics()
                if current.get("ready") and current.get("workers"):
                    report["metrics_before"] = current
                    commands = [Path(f"/proc/{pid}/cmdline").read_bytes().decode().split("\0")[:-1]
                                for pid in current["workers"]]
                    require(len(commands) == 1 and all(command[-1] == plan["fake_worker"] for command in commands),
                            "only-original-fake-worker")
                    report["worker_commands"] = commands
                    break
            except (ConnectionError, asyncio.IncompleteReadError, OSError):
                pass
            require(time.monotonic() - began < 20, "readiness-deadline")
            await asyncio.sleep(0.05)

        for row in rows:
            label = row["id"]
            headers = {"Accept": "image/gif", "Sec-Fetch-Dest": "image"}
            if label == "image-revalidation":
                headers.update({"If-None-Match": '"synthetic-v1"',
                                "If-Modified-Since": "Wed, 01 Jan 2020 00:00:00 GMT"})
            elif label == "image-range":
                headers.update({"Range": "bytes=0-15", "If-Range": '"synthetic-v1"'})
            started = time.monotonic()
            try:
                status, response_headers, body = await fetch("/" + label + ".gif", headers)
                (output / (label + ".body")).write_bytes(body)
                origins = [x for x in origin_rows if x.get("case") == label]
                row.update(status="OBSERVED", http_status=status, response_headers=response_headers,
                           body_bytes=len(body), body_sha256=hashlib.sha256(body).hexdigest(),
                           origin_requests=len(origins))
                require(len(origins) == 1 and origins[0].get("completed"), "one-completed-origin-request")
                if label != "unsolicited-image-206":
                    require(not any(k in origins[0]["request_headers"] for k in CONDITIONAL),
                            "conditional-image-header-reached-origin")
                    require(status == 200 and body == SYNTHETIC[label], "whole-image-not-preserved")
                    require(response_headers.get("x-local-image-filter") == "allow", "missing-verified-fixture-allow")
                    require("content-range" not in response_headers, "stale-content-range")
                    require(int(response_headers["content-length"]) == len(body), "content-length")
                else:
                    require(origins[0]["origin_status"] == 206, "missing-partial-origin-control")
                    require(status == 200 and response_headers.get("x-local-image-filter") == "replace",
                            "unsolicited-range-not-contained")
                    require(response_headers.get("cache-control") == "no-store", "replacement-cache-policy")
                    require(body != SYNTHETIC[label][:16] and body != SYNTHETIC[label], "original-body-delivered")
                    require(not any(k in response_headers for k in ("content-range", "etag", "accept-ranges")),
                            "stale-range-or-validator")
                    from PIL import Image
                    with Image.open(io.BytesIO(body)) as image:
                        image.verify()
                    require(int(response_headers["content-length"]) == len(body), "replacement-content-length")
                row.update(passed=True, status="PASS")
            except Exception as error:
                row.update(passed=False, status="FAIL", error_type=type(error).__name__, error=str(error))
            finally:
                row["elapsed_ms"] = round((time.monotonic() - started) * 1000, 3)
                (output / "progress.json").write_text(json.dumps(report, indent=2) + "\n")
                print(json.dumps(row), flush=True)
        report["metrics_after"] = await metrics()
        require(report["metrics_after"]["reserved"] == 0 and report["metrics_after"]["waiting"] == 0,
                "unreleased-admission")
    finally:
        if proxy is not None and proxy.returncode is None:
            proxy.terminate()
            try: await asyncio.wait_for(proxy.wait(), 8)
            except asyncio.TimeoutError:
                try: os.killpg(proxy.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                await proxy.wait()
        report["proxy_exit"] = proxy.returncode if proxy is not None else None
        if log is not None: log.close()
        if server is not None:
            server.close(); await server.wait_closed()
        for writer in tuple(origin_writers): writer.close()
        for task in tuple(origin_tasks): task.cancel()
        await asyncio.gather(*tuple(origin_tasks), return_exceptions=True)
        report["origin_cleanup"] = {"active_tasks": len(origin_tasks), "active_writers": len(origin_writers)}
        report["worker_survivors_after_proxy_exit"] = [pid for pid in report.get("metrics_before", {}).get("workers", [])
                                                       if Path(f"/proc/{pid}").exists()]

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--plan-sha256", required=True)
    args = parser.parse_args()
    require(digest(args.plan) == args.plan_sha256, "plan-binding")
    plan = json.loads(args.plan.read_text())
    require(plan["case_ids"] == list(CASES), "frozen-three-case-list")
    require(plan["maximum_model_calls"] == 0 and plan["maximum_cases"] == 3, "scope-budget")
    require(plan["expected_semantics_version"] == "conditional-image-v1", "semantics")
    require(os.readlink("/proc/self/ns/net") != plan["host_network_namespace"], "private-network-required")
    require({name for _,name in socket.if_nameindex()} == {"lo"}, "loopback-interface-only")
    require(set(os.sched_getaffinity(0)).issubset({2,3}), "cpu-placement")
    relative = Path("/proc/self/cgroup").read_text().strip().split("::", 1)[1].lstrip("/")
    cgroup = Path("/sys/fs/cgroup") / relative
    for name, expected in plan["cgroup_contract"].items():
        require((cgroup / name).read_text().strip() == expected, "cgroup-" + name)
    for path, expected in plan["input_files"].items():
        require(digest(path) == expected, "input-binding:" + path)
    require(importlib.metadata.version("mitmproxy") == "12.2.3", "mitmproxy-version")
    output = Path(plan["result_directory"])
    output.mkdir(mode=0o700, exist_ok=False)
    report = {"schema":1, "phase":plan["phase"], "plan_sha256":args.plan_sha256,
              "started_at":time.time(), "passed":False, "actual_mitmproxy":True,
              "real_loopback_sockets":True, "actual_models":False, "accuracy_samples_added":0,
              "external_traffic":False, "production_changes":False,
              "rows":[{"id":name,"status":"NOT_RUN","passed":False} for name in CASES],
              "net_namespace":os.readlink("/proc/self/ns/net"), "cpu_affinity":sorted(os.sched_getaffinity(0))}
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        async with asyncio.timeout(105):
            await exercise(plan, output, report)
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error))
    finally:
        changed = []
        for path, expected in plan["input_files"].items():
            try:
                if digest(path) != expected: changed.append(path)
            except OSError: changed.append(path)
        report["changed_inputs"] = changed
        report["passed"] = (all(row["passed"] for row in report["rows"])
                            and not changed and "error_type" not in report
                            and report.get("origin_cleanup") == {"active_tasks": 0, "active_writers": 0}
                            and report.get("worker_survivors_after_proxy_exit") == [])
        report["finished_at"] = time.time()
        (output / "receipt.json").write_text(json.dumps(report,indent=2) + "\n")
        print(json.dumps({k:v for k,v in report.items() if k not in ("origin","input_files","rows")}), flush=True)
    return 0 if report["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
