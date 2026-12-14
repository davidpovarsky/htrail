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
        self.closed = False
    def close(self):
        self.events.append("stream_closed")
        self.closed = True
    def is_closing(self):
        return self.closed
    async def wait_closed(self):
        self.events.append("stream_joined")


class Controls(unittest.IsolatedAsyncioTestCase):
    def test_reviewed_runtime_sources(self):
        self.assertTrue(lifecycle.verify_lifecycle_sources())
        platform_key = (lifecycle.platform.system(), lifecycle.platform.machine())
        with patch.dict(lifecycle.NATIVE_EXTENSION_SHA256_BY_PLATFORM,
                        {platform_key: '0' * 64}):
            self.assertFalse(lifecycle.verify_lifecycle_sources())

    async def test_streams_close_before_listeners_and_handlers_and_server_join_finishes(self):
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
        self.assertEqual(result["native_server_joins_completed"], 1)
        self.assertEqual(result["native_stream_api_waits_completed"], 1)
        self.assertTrue(result["native_stream_api_wait_is_noop"])
        self.assertEqual(result["connections_end"], 0)
        self.assertLess(events.index("stream_closed"), events.index("listener_closed"))
        self.assertLess(events.index("listener_closed"), events.index("handler_cancelled"))
        self.assertTrue(task.done())

    async def owned_failure(self, *, error=OSError, owner=True, same_connection=True, block_join=False,
                            state_result=True, count=1, retain_connection=False):
        events, mode = [], object()
        listener = Listener(events, block=block_join)
        manager = NS(servers=[NS(_servers=[listener], mode=mode)], connections={})
        class Client: pass
        class NativeWriter(Writer):
            def is_closing(self): return state_result
            def close(self):
                self.closed = True
                self.events.append('stream_closed')
                raise error('private-host cookie=private-value')
        tasks = []
        for index in range(count):
            client = Client(); client.proxy_mode = mode if owner else object()
            async def handler(key=index):
                try: await asyncio.Future()
                finally:
                    if not retain_connection: manager.connections.pop(key, None)
            task = asyncio.create_task(handler()); tasks.append(task)
            manager.connections[index] = NS(client=client, transports={client if same_connection else object():
                NS(writer=NativeWriter(events), handler=task)})
        await asyncio.sleep(0)
        with patch.object(lifecycle, 'NATIVE_SERVERS', (Listener,)), \
             patch.object(lifecycle.mitmproxy_rs, 'Stream', NativeWriter):
            result = await lifecycle.close_proxy_transports(manager, timeout=.03 if block_join or retain_connection else .5)
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.sleep(0)
        self.assertNotIn('private', json.dumps(result))
        return result

    async def test_exact_native_channel_close_error_needs_its_actual_server_join(self):
        value = await self.owned_failure()
        self.assertTrue(value['success'])
        self.assertEqual(value['close_exception_count'], 1)
        self.assertEqual(value['known_server_closed_streams'], 1)
        self.assertEqual(value['close_errors'], 0)
        self.assertEqual(value['diagnostic_events'][0]['resolution'], 'matched-owned-server-shutdown')
        self.assertEqual(value['diagnostic_events'][0]['owner_server_joins_completed'], 1)

    async def test_unowned_upstream_and_wrong_mode_cannot_borrow_server_join_proof(self):
        for kwargs in ({'owner': False}, {'same_connection': False}):
            value = await self.owned_failure(**kwargs)
            self.assertFalse(value['success'])
            self.assertEqual(value['close_errors'], 1)
            self.assertEqual(value['known_server_closed_streams'], 0)
            self.assertEqual(value['native_server_joins_completed'], 1)

    async def test_stream_noop_or_closing_state_cannot_replace_a_hung_server_join(self):
        value = await self.owned_failure(block_join=True)
        self.assertFalse(value['success'])
        self.assertEqual(value['close_errors'], 1)
        self.assertEqual(value['native_stream_api_waits_completed'], 1)
        self.assertEqual(value['native_server_joins_completed'], 0)

    async def test_server_join_cannot_hide_a_retained_owned_connection(self):
        value = await self.owned_failure(retain_connection=True)
        self.assertFalse(value['success'])
        self.assertEqual(value['native_server_joins_completed'], 1)
        self.assertEqual(value['connections_end'], 1)
        self.assertEqual(value['known_server_closed_streams'], 0)
        self.assertEqual(value['close_errors'], 1)

    async def test_queued_callback_at_server_join_is_rescanned_and_owned(self):
        events, mode = [], object()
        manager, tasks = NS(servers=[], connections={}), []
        class Client: pass
        class LateWriter(Writer):
            def close(self):
                self.closed = True
                events.append('late-stream-closed')
                raise OSError('private-native-channel-message')
        class JoiningListener(Listener):
            async def wait_closed(self):
                client = Client(); client.proxy_mode = mode
                async def accepted_before_shutdown():
                    task = asyncio.current_task()
                    manager.connections['late'] = NS(client=client, transports={client:
                        NS(writer=LateWriter(events), handler=task)})
                    try: await asyncio.Future()
                    finally: manager.connections.pop('late', None)
                tasks.append(asyncio.create_task(accepted_before_shutdown()))
                await asyncio.sleep(0)
                events.append('native-joined')
        manager.servers = [NS(_servers=[JoiningListener(events)], mode=mode)]
        with patch.object(lifecycle, 'NATIVE_SERVERS', (JoiningListener,)), \
             patch.object(lifecycle.mitmproxy_rs, 'Stream', LateWriter):
            value = await lifecycle.close_proxy_transports(manager, timeout=.5)
        await asyncio.gather(*tasks, return_exceptions=True)
        self.assertTrue(value['success'])
        self.assertEqual(value['native_server_joins_completed'], 1)
        self.assertEqual(value['known_server_closed_streams'], 1)
        self.assertEqual(value['connections_end'], 0)
        self.assertLess(events.index('native-joined'), events.index('late-stream-closed'))
        self.assertEqual(value['diagnostic_events'][0]['stage'], 'after-listeners')
        self.assertNotIn('private', json.dumps(value))

    async def test_unexpected_exception_or_invalid_state_remains_failure(self):
        for kwargs in ({'error': RuntimeError}, {'state_result': 'private-value'}):
            value = await self.owned_failure(**kwargs)
            self.assertFalse(value['success'])
            self.assertEqual(value['known_server_closed_streams'], 0)
            self.assertEqual(value['close_errors'], 1)

    async def test_exception_diagnostics_are_bounded_but_all_failures_remain_counted(self):
        value = await self.owned_failure(owner=False, count=20)
        self.assertFalse(value['success'])
        self.assertEqual(value['close_exception_count'], 20)
        self.assertEqual(value['close_errors'], 20)
        self.assertEqual(len(value['diagnostic_events']), 16)
        self.assertEqual(value['diagnostic_events_dropped'], 4)

    async def test_half_closed_native_stream_still_receives_full_close(self):
        events, manager = [], NS(servers=[], connections={})
        class HalfClosed(Writer):
            def is_closing(self): return True
        async def handler():
            try: await asyncio.Future()
            finally: manager.connections.clear()
        task = asyncio.create_task(handler()); await asyncio.sleep(0)
        writer = HalfClosed(events)
        manager.connections['client'] = NS(transports={'client': NS(writer=writer, handler=task)})
        with patch.object(lifecycle.mitmproxy_rs, 'Stream', HalfClosed):
            value = await lifecycle.close_proxy_transports(manager, timeout=.5)
        self.assertTrue(value['success'])
        self.assertTrue(writer.closed)
        self.assertEqual(events.count('stream_closed'), 1)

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
