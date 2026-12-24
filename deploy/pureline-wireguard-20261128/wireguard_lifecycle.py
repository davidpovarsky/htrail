"""Bounded native transport shutdown for the reviewed mitmproxy runtime.

mitmproxy 12.2.3 awaits DoneHook while its asyncio loop is still running. Its
Proxyserver has no done handler and generic server stop omits wait_closed.
Keep owned Rust servers alive until their real shutdown acknowledgement arrives.
The pinned Stream.wait_closed API is a no-op, not an independent stream join.
No signal or process exit status is overridden by this addon.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import logging
import os
import platform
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
NATIVE_SERVERS = (mitmproxy_rs.wireguard.WireGuardServer, mitmproxy_rs.udp.UdpServer, mitmproxy_rs.tun.TunInterface)
NATIVE_EXTENSION_SHA256 = "237c6ebcae03bfbd73650d769d9d468df2981e709ea4e35eb276a0fb0a1aead8"
# Official 0.12.15 wheels are qualified separately; unknown platforms stay closed.
NATIVE_EXTENSION_SHA256_BY_PLATFORM = {
    ("Linux", "aarch64"): NATIVE_EXTENSION_SHA256,
    ("Linux", "x86_64"): "237d523892a47c14d861fb9c340c5f16a21ddeec0c07bf015eab1de14445c6cc",
}


def verify_lifecycle_sources():
    root = Path(mitmproxy.__file__).resolve().parent
    native_sha = NATIVE_EXTENSION_SHA256_BY_PLATFORM.get((platform.system(), platform.machine()))
    return (native_sha is not None and importlib.metadata.version("mitmproxy") == "12.2.3"
            and importlib.metadata.version("mitmproxy_rs") == "0.12.15"
            and hashlib.sha256((Path(mitmproxy_rs.__file__).resolve().parent /
                                "mitmproxy_rs.abi3.so").read_bytes()).hexdigest() == native_sha
            and all(hashlib.sha256((root / name).read_bytes()).hexdigest() == sha
                    for name, sha in EXPECTED_SOURCES.items()))


def _listeners(instance):
    # The TUN mode keeps one server under another name than all other modes.
    single = getattr(instance, "_server", None)
    return list(getattr(instance, "_servers", [])) + ([single] if single is not None else [])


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
              "native_server_joins_completed": 0, "native_stream_api_waits_completed": 0,
              "native_stream_api_wait_is_noop": True,
              "close_exception_count": 0, "known_server_closed_streams": 0,
              "state_observation_errors": 0, "diagnostic_events": [], "diagnostic_events_dropped": 0,
              "connections_start": len(manager.connections),
              "connections_end": None, "pending_tasks": None, "success": False}
    # Retain these native objects until their asynchronous close has completed.
    instances = list(manager.servers)
    listeners = [listener for instance in instances
                 for listener in _listeners(instance)]
    native = [listener for listener in listeners if isinstance(listener, NATIVE_SERVERS)]
    report["native_servers"] = len(native)
    pending, seen_tasks, retained_writers = set(), set(), {}
    server_waits, stream_api_waits, joined_servers, deferred_errors = {}, set(), set(), []
    native_indices = {id(listener): index for index, listener in enumerate(native)}
    owner_modes = [(getattr(instance, "mode", None),
                    {native_indices[id(listener)] for listener in _listeners(instance)
                     if id(listener) in native_indices}) for instance in instances]

    def exception_type(error):
        # No exception text, addresses, flow identities or arbitrary class names.
        return type(error).__name__ if type(error) in (OSError, RuntimeError, ValueError, TypeError) else "other"

    def diagnostic(event):
        if len(report["diagnostic_events"]) < 16:
            report["diagnostic_events"].append(event)
        else:
            report["diagnostic_events_dropped"] += 1

    def native_state(writer, stage):
        try:
            state = writer.is_closing()
            if type(state) is not bool:
                raise TypeError()
            return state
        except Exception as error:
            report["state_observation_errors"] += 1
            diagnostic({"operation": "native-stream-state", "stage": stage,
                        "exception_type": exception_type(error)})
            return None

    def add_native_wait(writer, *, server_index=None):
        try:
            task = asyncio.ensure_future(writer.wait_closed())
        except Exception as error:
            report["wait_errors"] += 1
            diagnostic({"operation": "server-join-start" if server_index is not None else "stream-api-wait-start",
                        "exception_type": exception_type(error)})
            return
        pending.add(task)
        seen_tasks.add(task)
        if server_index is None:
            stream_api_waits.add(task)
        else:
            server_waits[task] = server_index

    def native_owner_indices(handler, connection):
        # The pinned ServerInstance passes its exact self.mode to the client's
        # constructor. An upstream UDP writer is not that client and cannot
        # borrow an unrelated listener's join proof.
        client = getattr(handler, "client", None)
        # The device add-on presents TUN clients as WireGuard ones and keeps the original here.
        mode = getattr(client, "pureline_tun_mode", None) or getattr(client, "proxy_mode", None)
        if client is None or connection is not client or mode is None:
            return set()
        return set().union(*(indices for owned_mode, indices in owner_modes if mode is owned_mode))

    def close_connections(stage):
        for handler in list(manager.connections.values()):
            for connection, io in list(handler.transports.items()):
                writer = io.writer
                if writer is not None and id(writer) not in retained_writers:
                    retained_writers[id(writer)] = writer
                    is_native = isinstance(writer, mitmproxy_rs.Stream)
                    owners = native_owner_indices(handler, connection) if is_native else set()
                    before = native_state(writer, stage + "-before") if is_native else None
                    try:
                        # is_closing also means half-close: always request full
                        # close; it is not a reason to skip this operation.
                        writer.close()
                    except Exception as error:
                        report["close_exception_count"] += 1
                        after = native_state(writer, stage + "-after-error") if is_native else None
                        event = {"operation": "native-stream-close" if is_native else "python-writer-close",
                                 "stage": stage, "exception_type": exception_type(error),
                                 "is_closing_before": before, "is_closing_after": after,
                                 "owner_server_count": len(owners), "owner_server_joins_completed": 0,
                                 "resolution": "unproven-close-error"}
                        diagnostic(event)
                        # In the pinned binary, exact OSError at Stream.close
                        # is the closed receiver path, after setting Closed.
                        # It is resolved only after this client's actual owned
                        # server joins and all owned handlers/connections finish.
                        if type(error) is OSError and is_native and owners and after is True:
                            deferred_errors.append((event, owners))
                        else:
                            report["close_errors"] += 1
                    if is_native:
                        report["native_streams"] += 1
                        add_native_wait(writer)
                task = io.handler
                if task is not None and task is not asyncio.current_task() and task not in seen_tasks:
                    seen_tasks.add(task)
                    if not task.done():
                        task.cancel("Pureline transport shutdown")
                        report["handler_tasks_cancelled"] += 1
                    pending.add(task)

    # There is no await between this snapshot and stopping listeners. Closing
    # native servers first can drop their command receivers before Stream.close.
    # Close registered writers while those receivers are still available, then
    # stop all new accepts and retain bounded rescans for already queued callbacks.
    close_connections("before-listeners")
    for listener in listeners:
        try:
            listener.close()
            report["listeners_closed"] += 1
        except Exception as error:
            report["close_exception_count"] += 1
            report["close_errors"] += 1
            diagnostic({"operation": "listener-close", "stage": "stop-accepts",
                        "exception_type": exception_type(error), "resolution": "unproven-close-error"})
    for index, listener in enumerate(native):
        add_native_wait(listener, server_index=index)

    # Close handlers already registered and callbacks accepted just before the
    # listener closed. The listener cannot admit an unbounded new stream set.
    while loop.time() < deadline:
        close_connections("after-listeners")
        if pending:
            finished, waiting = await asyncio.wait(pending, timeout=min(0.05, deadline - loop.time()))
            pending = set(waiting)
            for task in finished:
                if task.cancelled():
                    continue
                if task.exception() is not None:
                    report["wait_errors"] += 1
                elif task in server_waits:
                    joined_servers.add(server_waits[task])
                    report["native_server_joins_completed"] += 1
                    report["native_waits_completed"] += 1
                elif task in stream_api_waits:
                    report["native_stream_api_waits_completed"] += 1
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
    report["native_server_joins_requested"] = len(server_waits)
    report["native_stream_api_waits_requested"] = len(stream_api_waits)
    # Backward-compatible count of API completions, never four independent
    # transport acknowledgements when three are Stream.wait_closed no-ops.
    report["native_waits_requested"] = len(server_waits) + len(stream_api_waits)
    for event, owners in deferred_errors:
        event["owner_server_joins_completed"] = len(owners & joined_servers)
        if (owners <= joined_servers and not pending and not manager.connections and
                not report["wait_errors"] and not report["state_observation_errors"]):
            event["resolution"] = "matched-owned-server-shutdown"
            report["known_server_closed_streams"] += 1
        else:
            report["close_errors"] += 1
    report["elapsed_ms"] = round(1000 * (loop.time() - began))
    report["success"] = (not pending and not manager.connections and not report["close_errors"]
                         and not report["wait_errors"] and not report["state_observation_errors"]
                         and report["native_server_joins_completed"] == len(native)
                         and report["native_waits_completed"] == report["native_waits_requested"])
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
