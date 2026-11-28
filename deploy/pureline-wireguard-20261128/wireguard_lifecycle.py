"""Bounded native transport shutdown for the reviewed mitmproxy runtime.

mitmproxy 12.2.3 awaits DoneHook while its asyncio loop is still running. Its
Proxyserver has no done handler and generic server stop omits wait_closed.
Keep the Rust handles alive until their real close acknowledgements arrive.
No signal or process exit status is overridden by this addon.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import time
import uuid

import mitmproxy
import mitmproxy_rs
from mitmproxy import ctx

EXPECTED_SOURCES = {
    "master.py": "fe872b7d4484ccbeecb532672859bddb560e62f327c1fc3e1eeee5685f44d30d",
    "addonmanager.py": "1dc72e4f560c8873a587a750ca6253b32bdff5a07cc1bb4aa574eabede923a78",
    "proxy/mode_servers.py": "1b980ec81b97843fa37ca182c2bcabef0d3eb3a685af8aecf1e5d5f7964abd7d",
    "proxy/server.py": "8e7a49721801ffc20acfe9e8dd723a0c65dfb14933832bca70137c17e352bcbe",
    "addons/proxyserver.py": "a49266a3774fbb9eba48b364adf4dd166532eeadef62eaff04a5031aaf52f6cc",
}
NATIVE_SERVERS = (mitmproxy_rs.wireguard.WireGuardServer, mitmproxy_rs.udp.UdpServer)


def verify_lifecycle_sources():
    root = Path(mitmproxy.__file__).resolve().parent
    return (importlib.metadata.version("mitmproxy") == "12.2.3"
            and importlib.metadata.version("mitmproxy_rs") == "0.12.15"
            and all(hashlib.sha256((root / name).read_bytes()).hexdigest() == sha
                    for name, sha in EXPECTED_SOURCES.items()))


def _consume(task):
    if not task.cancelled():
        task.exception()


async def close_proxy_transports(manager, timeout=4.0):
    """Close only transports registered to this mitmproxy process.

    A single deadline covers native joins, handler cancellation and disconnect
    hooks. A timeout remains a failure in the receipt; it is never called a
    successful native close or translated into a successful process exit.
    """
    loop = asyncio.get_running_loop()
    began, deadline = loop.time(), loop.time() + timeout
    report = {"loop_running": loop.is_running(), "listeners_closed": 0,
              "native_servers": 0, "native_streams": 0,
              "handler_tasks_cancelled": 0, "native_waits_completed": 0,
              "close_errors": 0, "wait_errors": 0,
              "connections_start": len(manager.connections),
              "connections_end": None, "pending_tasks": None, "success": False}
    # Retain these native objects until their asynchronous close has completed.
    listeners = [listener for instance in list(manager.servers)
                 for listener in list(getattr(instance, "_servers", []))]
    native = [listener for listener in listeners if isinstance(listener, NATIVE_SERVERS)]
    report["native_servers"] = len(native)
    pending, seen_tasks, seen_writers, native_waits = set(), set(), set(), set()

    def add_wait(awaitable, is_native=False):
        task = asyncio.ensure_future(awaitable)
        pending.add(task)
        seen_tasks.add(task)
        if is_native:
            native_waits.add(task)

    # Stop new accepts first. Public close() is synchronous and idempotent.
    # asyncio.Server.wait_closed is deliberately not used: the pinned upstream
    # excludes it for a CPython issue. Existing client writers are closed below.
    for listener in listeners:
        try:
            listener.close()
            report["listeners_closed"] += 1
        except Exception:
            report["close_errors"] += 1
    for listener in native:
        add_wait(listener.wait_closed(), is_native=True)

    def close_connections():
        for handler in list(manager.connections.values()):
            for io in list(handler.transports.values()):
                writer = io.writer
                if writer is not None and id(writer) not in seen_writers:
                    seen_writers.add(id(writer))
                    try:
                        writer.close()
                    except Exception:
                        report["close_errors"] += 1
                    if isinstance(writer, mitmproxy_rs.Stream):
                        report["native_streams"] += 1
                        add_wait(writer.wait_closed(), is_native=True)
                task = io.handler
                if task is not None and task is not asyncio.current_task() and task not in seen_tasks:
                    seen_tasks.add(task)
                    if not task.done():
                        task.cancel("Pureline transport shutdown")
                        report["handler_tasks_cancelled"] += 1
                    pending.add(task)

    # Close handlers already registered and callbacks accepted just before the
    # listener closed. The listener cannot admit an unbounded new stream set.
    while loop.time() < deadline:
        close_connections()
        if pending:
            finished, waiting = await asyncio.wait(pending, timeout=min(0.05, deadline - loop.time()))
            pending = set(waiting)
            for task in finished:
                if task.cancelled():
                    continue
                if task.exception() is not None:
                    report["wait_errors"] += 1
                elif task in native_waits:
                    report["native_waits_completed"] += 1
        if not pending and not manager.connections:
            break
        await asyncio.sleep(min(0.01, max(0.0, deadline - loop.time())))
    # Do not await cancellation without a bound, and do not claim pending joins
    # completed. Cancellation callbacks consume late task exceptions privately.
    for task in pending:
        if not task.done():
            task.cancel("Pureline shutdown deadline")
        task.add_done_callback(_consume)
    report["connections_end"] = len(manager.connections)
    report["pending_tasks"] = len(pending)
    report["native_waits_requested"] = len(native_waits)
    report["elapsed_ms"] = round(1000 * (loop.time() - began))
    report["success"] = (not pending and not manager.connections and not report["close_errors"]
                         and not report["wait_errors"]
                         and report["native_waits_completed"] == len(native_waits))
    return report


class PurelineWireGuardLifecycle:
    def __init__(self, target=None):
        self.target = Path(target or os.environ.get("PURELINE_TRANSPORT_LIFECYCLE_PATH",
                           "/srv/pureline-poc/diagnostics/transport-lifecycle-v1.json"))
        self.epoch = uuid.uuid4().hex
        self.started = time.time()
        self.completed = False

    def load(self, loader):
        if not verify_lifecycle_sources():
            raise SystemExit(78)

    def _write(self, phase, **fields):
        self.target.parent.mkdir(parents=True, exist_ok=True)
        if self.target.exists():
            try:
                existing = json.loads(self.target.read_text())
                if existing.get("started_unix", 0) > self.started:
                    return
            except (OSError, ValueError):
                pass
        data = {"schema": 1, "epoch_id": self.epoch, "pid": os.getpid(),
                "started_unix": self.started, "phase": phase,
                "utc": datetime.now(timezone.utc).isoformat(), **fields}
        temporary = self.target.with_name(self.target.name + "." + self.epoch + ".tmp")
        descriptor = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(data, stream, sort_keys=True)
            stream.write("\n")
        temporary.replace(self.target)

    def running(self):
        self._write("running")

    async def done(self):
        if self.completed:
            return
        manager = ctx.master.addons.get("proxyserver")
        if manager is None:
            self._write("stopped", success=True, no_proxyserver=True)
            self.completed = True
            return
        self._write("stopping", loop_running=asyncio.get_running_loop().is_running())
        report = await close_proxy_transports(manager)
        self._write("stopped" if report["success"] else "shutdown_failed", **report)
        self.completed = True
        if not report["success"]:
            logging.error("Pureline native transport shutdown did not complete within its verified contract")


addons = [PurelineWireGuardLifecycle()]
