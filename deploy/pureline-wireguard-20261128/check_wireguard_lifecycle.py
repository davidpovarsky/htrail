"""Source seam, ordering, deadline and privacy controls for native shutdown."""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import wireguard_lifecycle as lifecycle


class Listener:
    def __init__(self, events, block=False):
        self.events, self.block = events, block
    def close(self):
        self.events.append("listener_closed")
    async def wait_closed(self):
        if self.block:
            await asyncio.Future()
        self.events.append("native_joined")


class Writer:
    def __init__(self, events):
        self.events = events
    def close(self):
        self.events.append("stream_closed")
    async def wait_closed(self):
        self.events.append("stream_joined")


class Controls(unittest.IsolatedAsyncioTestCase):
    def test_reviewed_runtime_sources(self):
        self.assertTrue(lifecycle.verify_lifecycle_sources())

    async def test_listener_closes_before_owned_handlers_and_all_joins_finish(self):
        events = []
        manager = NS(servers=[NS(_servers=[Listener(events)])], connections={})
        async def handler():
            try:
                await asyncio.Future()
            finally:
                events.append("handler_cancelled")
                manager.connections.clear()
        task = asyncio.create_task(handler())
        await asyncio.sleep(0)
        writer = Writer(events)
        manager.connections["private-connection-id"] = NS(transports={"private-host": NS(writer=writer, handler=task)})
        with patch.object(lifecycle, "NATIVE_SERVERS", (Listener,)), patch.object(lifecycle.mitmproxy_rs, "Stream", Writer):
            result = await lifecycle.close_proxy_transports(manager, timeout=0.5)
        self.assertTrue(result["success"])
        self.assertTrue(result["loop_running"])
        self.assertEqual(result["native_waits_completed"], 2)
        self.assertEqual(result["connections_end"], 0)
        self.assertLess(events.index("listener_closed"), events.index("handler_cancelled"))
        self.assertTrue(task.done())

    async def test_hung_native_join_has_bounded_failure_and_is_not_counted_closed(self):
        events = []
        manager = NS(servers=[NS(_servers=[Listener(events, block=True)])], connections={})
        began = asyncio.get_running_loop().time()
        with patch.object(lifecycle, "NATIVE_SERVERS", (Listener,)):
            result = await lifecycle.close_proxy_transports(manager, timeout=0.03)
        self.assertFalse(result["success"])
        self.assertEqual(result["pending_tasks"], 1)
        self.assertEqual(result["native_waits_completed"], 0)
        self.assertLess(asyncio.get_running_loop().time()-began, 0.2)
        await asyncio.sleep(0)

    async def test_idle_shutdown_waits_native_join(self):
        events = []
        manager = NS(servers=[NS(_servers=[Listener(events)])], connections={})
        with patch.object(lifecycle, "NATIVE_SERVERS", (Listener,)):
            result = await lifecycle.close_proxy_transports(manager)
        self.assertTrue(result["success"])
        self.assertEqual(events, ["listener_closed", "native_joined"])

    async def test_done_runs_in_live_loop_and_receipt_never_copies_private_fields(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary)/"lifecycle.json"
            addon = lifecycle.PurelineWireGuardLifecycle(path)
            manager = NS(servers=[], connections={}, secret="credential_cookie_private_url")
            with patch.object(lifecycle.ctx, "master", NS(addons=NS(get=lambda _:manager)), create=True):
                addon.running()
                await addon.done()
                first = path.read_text()
                await addon.done()
            self.assertEqual(path.read_text(), first)
            self.assertNotIn(manager.secret, first)
            result = json.loads(first)
            self.assertEqual(result["phase"], "stopped")
            self.assertTrue(result["loop_running"])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    async def test_newer_process_receipt_cannot_be_overwritten_by_old_shutdown(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary)/"lifecycle.json"
            old = lifecycle.PurelineWireGuardLifecycle(path)
            new = lifecycle.PurelineWireGuardLifecycle(path)
            new.started = old.started + 10
            new.running()
            old._write("stopped", success=True)
            self.assertEqual(json.loads(path.read_text())["epoch_id"], new.epoch)


if __name__ == "__main__":
    unittest.main(verbosity=2)
