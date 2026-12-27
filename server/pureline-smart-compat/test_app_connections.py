"""Exercise both proxy hooks in load order, without a TUN interface or external DNS."""
import asyncio
import base64
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from OpenSSL import SSL
from mitmproxy import certs, connection, options
from mitmproxy.proxy.context import Context
from mitmproxy.proxy.layers.tls import ClientTLSLayer, TlsFailedClientHook

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "deploy/pureline-wireguard-20261128"))
sys.path.insert(0, str(ROOT / "server/pureline-devices"))
import check_app_release
import device_addon
import network_policy
import pureline_health
from registry import Registry


class Connections(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "devices.sqlite3"
        self.db = Registry(path)
        self.person = self.db.add_person(self.db.add_customer(), "Test")
        self.devices = device_addon.PurelineDevices(path)
        self.network = network_policy.PurelineNetworkPolicy()
        self.network.tls_compat.observe("imap.gmail.com", ["8.8.8.8"])
        self.server = SimpleNamespace(connections={})
        master = SimpleNamespace(addons={"proxyserver": self.server})
        self.enterContext(patch.object(device_addon.ctx, "master", master, create=True))

    def join(self, number, app_choices=False):
        key = base64.b64encode(bytes([number]) * 32).decode()
        return self.db.enroll(self.db.make_code(self.person), key, "Phone", "ios", app_choices=app_choices)

    def connect(self, device, port=993):
        client = Mock(id=len(self.server.connections), proxy_mode=device_addon.ProxyMode.parse("tun"),
                      peername=(device["address"], 123), transport_protocol="tcp", error=None)
        top = Mock(spec=device_addon.TransparentProxy)
        top.context = SimpleNamespace(client=client, server=SimpleNamespace(address=("8.8.8.8", port)), layers=[])
        task = Mock()
        handler = SimpleNamespace(client=client, layer=top, transports={client: SimpleNamespace(handler=task)})
        self.server.connections[client.id] = handler
        self.devices.client_connected(client)
        self.network.client_connected(client)
        return handler, task

    def test_default_tls_and_quic_boundaries(self):
        from aioquic.quic.configuration import QuicConfiguration
        from aioquic.quic.connection import QuicConnection
        from mitmproxy.addons.next_layer import NextLayer
        from mitmproxy.proxy.layers.tls import ServerTLSLayer

        opts = options.Options()
        opts.add_option("pureline_http3_mode", str, "tcp", "test")
        opts.add_option("pureline_quic_fast_reject", bool, True, "test")
        self.enterContext(patch.object(network_policy.ctx, "options", opts, create=True))
        device_addon.ctx.master.addons["nextlayer"] = NextLayer()
        device_addon.ctx.master.event_loop = SimpleNamespace(time=lambda: 0)
        listed = ("appstoreconnect.apple.com", "cdn.workos.com", "proactivebackend-pa.googleapis.com")
        shared = ("cloudflare-ech.com", "ech.provider.example")
        for name in listed:
            self.assertTrue(self.network.tls_compat.observe(name, ["8.8.8.8"]))

        def route(name, source="10.0.0.2", target="8.8.8.8", *, ech=False, udp=False):
            client = connection.Client(peername=(source, 1234), sockname=("127.0.0.1", 443),
                                       transport_protocol="udp" if udp else "tcp")
            context = Context(client, opts)
            context.server.address = (target, 443)
            device_addon.TransparentProxy(context)
            if udp:
                quic = QuicConnection(configuration=QuicConfiguration(is_client=True, server_name=name,
                                                                      alpn_protocols=["h3"]))
                quic.connect(context.server.address, now=0)
                data = quic.datagrams_to_send(now=0)[0][0]
            else:
                peer = SSL.Connection(SSL.Context(SSL.TLS_CLIENT_METHOD), None)
                peer.set_connect_state()
                peer.set_alpn_protos([b"h2"])
                if name:
                    peer.set_tlsext_host_name(name.encode())
                with self.assertRaises(SSL.WantReadError):
                    peer.do_handshake()
                data = peer.bio_read(16384)
                if ech:
                    # Model GREASE with an opaque ECH extension on a real ClientHello.
                    raw = bytearray(data)
                    offset = 43 + 1 + raw[43]
                    offset += 2 + int.from_bytes(raw[offset:offset + 2])
                    offset += 1 + raw[offset]
                    outer = bytes.fromhex("0000010001010020") + bytes(32) + b"\x00\x20" + bytes(32)
                    extension = b"\xfe\x0d" + len(outer).to_bytes(2) + outer
                    for pos, size in ((3, 2), (6, 3), (offset, 2)):
                        length = int.from_bytes(raw[pos:pos + size]) + len(extension)
                        raw[pos:pos + size] = length.to_bytes(size)
                    data = bytes(raw) + extension
                    hello = NextLayer._get_client_hello(context, data)
                    self.assertIn((0xfe0d, outer), hello.extensions)
            layer = SimpleNamespace(context=context, layer=None, data_client=lambda: data, data_server=lambda: b"")
            self.network.next_layer(layer)
            return layer.layer

        inspected = route(listed[0])
        self.assertIsInstance(inspected, ServerTLSLayer)
        context = inspected.context
        context.client.alpn = b"h2"
        context.client.timestamp_tls_setup = 1
        h2 = SimpleNamespace(context=context, layer=None, data_client=lambda: b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n",
                             data_server=lambda: b"")
        self.network.next_layer(h2)
        from mitmproxy.proxy.layers.http import HttpLayer
        self.assertIsInstance(h2.layer, HttpLayer)
        for name in shared + listed:
            first = route(name, ech=True)
            self.assertIsInstance(first, ServerTLSLayer)
            first.context.client.sni = name
            refusal = SimpleNamespace(conn=first.context.client, context=first.context)
            self.assertEqual(self.network.tls_compat.failure(refusal, "unknown_ca"), name in listed)
        for name in (None, "unknown.example", "music.apple.com", *shared, *listed):
            with self.subTest(name=name):
                for sni in (name, name.upper() + "." if name else None):
                    for ech in (False, True):
                        expected = network_policy.TCPLayer if name in listed else ServerTLSLayer
                        self.assertIsInstance(route(sni, ech=ech), expected)
                        self.assertIsInstance(route(sni, source="10.0.0.3", ech=ech), ServerTLSLayer)
                        self.assertIsInstance(route(sni, target="1.1.1.1", ech=ech), ServerTLSLayer)
                    self.assertIsInstance(route(sni, udp=True), network_policy.RefuseQuicLayer)

    def test_only_drained_certificate_flight_counts_as_one_silent_refusal(self):
        key, leaf = certs.create_ca("Test", "Local", 2048)
        for version, host in ((SSL.TLS1_2_VERSION, "i.instagram.com"), (SSL.TLS1_3_VERSION, "claude.ai")):
            server = SSL.Context(SSL.TLS_SERVER_METHOD)
            server.use_certificate(leaf)
            server.use_privatekey(key)
            tls = SSL.Connection(server, None)
            tls.set_accept_state()
            client = SSL.Context(SSL.TLS_CLIENT_METHOD)
            client.set_max_proto_version(version)
            peer = SSL.Connection(client, None)
            peer.set_connect_state()
            conn = connection.Client(peername=("10.0.0.2", 5), sockname=("127.0.0.1", 443))
            context = Context(conn, options.Options())
            context.server.address = ("8.8.8.8", 443)
            device_addon.TransparentProxy(context)
            layer = ClientTLSLayer(context)
            layer.tls = tls
            conn.sni = host

            def failure_hook():
                return next(cmd.data for cmd in layer.on_handshake_error("connection closed")
                            if isinstance(cmd, TlsFailedClientHook))

            data = failure_hook()
            compat = self.network.tls_compat
            compat.observe(host, ["8.8.8.8"])
            self.network.tls_failed_client(data)
            self.assertFalse(compat.pending)
            self.assertEqual(compat.decision(context, host), "inspect")
            with self.assertRaises(SSL.WantReadError):
                peer.do_handshake()
            tls.bio_write(peer.bio_read(65535))
            with self.assertRaises(SSL.WantReadError):
                tls.do_handshake()
            self.assertFalse(network_policy.certificate_sent(data))
            flight = list(layer.tls_interact())
            self.assertTrue(flight[0].data)
            data = failure_hook()
            self.assertTrue(network_policy.certificate_sent(data))
            self.network.tls_failed_client(data)
            self.assertEqual(compat.decision(context, host), "adaptive_opaque")

    def test_reused_registry_address_and_row_do_not_inherit_openings(self):
        host = "i.instagram.com"
        first = self.join(1)

        def connect(device):
            handler, task = self.connect(device, 443)
            ctx = handler.layer.context
            ctx.client.sni, ctx.client.tls_established = host, False
            return ctx, task

        with tempfile.TemporaryDirectory() as folder, patch.dict(
                os.environ, PURELINE_OPENINGS_PATH=str(Path(folder) / "openings")):
            def start():
                tls = network_policy.PurelineNetworkPolicy().tls_compat
                tls.approved_path = None
                tls.resolve = lambda h: {"8.8.8.8"}
                tls.start()
                self.addCleanup(tls.stop)
                tls.observe(host, ["8.8.8.8"])
                return tls

            original, task = connect(first)
            self.addCleanup(self.devices.levels.db.close)
            tls = start()
            self.assertTrue(tls.failure(SimpleNamespace(context=original, conn=original.client), "unknown_ca"))
            tls.stop()
            tls = start()
            self.assertEqual(tls.decision(connect(first)[0], host), "adaptive_opaque")
            self.db.remove_device(first["device"])
            # Model a database restore that reuses an AUTOINCREMENT value.
            with self.db.write() as db:
                db.execute("DELETE FROM sqlite_sequence WHERE name='devices'")
            second = self.join(2)
            self.assertEqual(first["address"], second["address"])
            replacement, _ = connect(second)
            task.cancel.assert_called_once()
            self.assertNotEqual(original.client.pureline_enrollment, replacement.client.pureline_enrollment)
            self.assertEqual(tls.decision(replacement, host), "inspect")
            tls.stop()
            tls = start()
            self.assertEqual(tls.decision(replacement, host), "inspect")
            tls.stop()

    def test_release_capability_requires_the_reader_and_a_complete_snapshot(self):
        self.addCleanup(self.devices.levels.db.close)
        addons = device_addon.ctx.master.addons
        addons["purelinenetworkpolicy"] = self.network
        self.assertFalse(pureline_health.compatibility_coverage()["app_choices"])
        addons["purelinedevices"] = self.devices
        coverage = pureline_health.compatibility_coverage()
        self.assertTrue(coverage["app_choices"])
        self.assertTrue(coverage["choices_loaded"])
        flow = SimpleNamespace()
        pureline_health.PurelineHealth._reply(flow, 200, {
            "coverage": coverage, "ready": True, "schema": 1, "timestamp": 1800000000,
            "nonce": "a" * 32, "runtime_manifest": "b" * 64,
        })
        self.assertLessEqual(len(flow.response.content), 512)
        with self.db.write() as db:
            db.execute("DROP TABLE person_app_choices")
        with self.assertLogs(level="ERROR"):
            self.assertFalse(pureline_health.compatibility_coverage()["app_choices"])

    def test_refused_address_does_not_enter_diagnostics_or_health(self):
        self.addCleanup(self.devices.levels.db.close)
        host = "connect.independent.example"
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                os.environ, PURELINE_REFUSED_ADDRESSES_PATH=str(Path(folder) / "refused.json")):
            network = network_policy.PurelineNetworkPolicy()
            addons = device_addon.ctx.master.addons
            addons["purelinenetworkpolicy"] = network
            addons["purelinedevices"] = self.devices
            addons["transportdiagnostics"] = diagnostics = Mock()
            for i in range(5):
                client = SimpleNamespace(id=str(i), transport_protocol="tcp", peername=("10.0.0.2", 5),
                                         sni=host, error="client disconnected during the handshake " + host)
                context = SimpleNamespace(client=client, server=SimpleNamespace(address=("8.8.8.8", 443)))
                network.tls_failed_client(SimpleNamespace(conn=client, context=context))
            tls = network.tls_compat
            self.assertIn(host, tls.recorder.changes)
            self.assertEqual(network.counts, {"refusal_unlisted_other": 5})
            self.assertNotIn(host, str((diagnostics.mock_calls, pureline_health.compatibility_coverage())))

    def test_loopback_choice_probe_is_independent_of_image_health(self):
        self.addCleanup(self.devices.levels.db.close)
        addons = device_addon.ctx.master.addons
        addons["purelinenetworkpolicy"] = self.network
        addons["purelinedevices"] = self.devices
        client = SimpleNamespace(proxy_mode=device_addon.ProxyMode.parse("regular"),
                                 peername=("127.0.0.1", 1234), sockname=("127.0.0.1", 18530))
        connection = Mock()

        def request(method, url):
            parsed = urlsplit(url)
            req = SimpleNamespace(method=method, host=parsed.hostname, path=parsed.path + "?" + parsed.query,
                                  port=80, scheme=parsed.scheme, headers={})
            flow = SimpleNamespace(request=req, client_conn=client)
            asyncio.run(pureline_health.PurelineHealth().requestheaders(flow))
            reply = connection.getresponse.return_value
            reply.status = flow.response.status_code
            reply.read.return_value = flow.response.content

        connection.request.side_effect = request
        manifest = "a" * 64
        with patch.object(check_app_release, "HTTPConnection", return_value=connection), \
                patch.object(Path, "read_text", return_value='{"identity":"' + manifest + '"}'), \
                patch.dict(os.environ, PURELINE_RUNTIME_MANIFEST_ID=manifest), \
                patch.object(pureline_health, "pool_ready", return_value=True) as pool, \
                patch.object(pureline_health, "relay_ready", return_value=False) as relay:
            self.assertTrue(check_app_release.proxy_ready(choices_only=True))
            pool.assert_not_called()
            relay.assert_not_called()
            with self.assertRaises(RuntimeError):
                check_app_release.check("proxy", None)
            relay.assert_called_once()
            relay.return_value = True
            check_app_release.check("proxy", None)
            with patch.dict(os.environ, PURELINE_RUNTIME_MANIFEST_ID="b" * 64):
                self.assertFalse(check_app_release.proxy_ready(choices_only=True))
            with patch.object(self.devices, "refresh", return_value=False):
                self.assertFalse(check_app_release.proxy_ready(choices_only=True))
            client.proxy_mode = device_addon.WIREGUARD
            self.assertFalse(check_app_release.proxy_ready(choices_only=True))

    def test_choice_disconnects_only_affected_clients_and_mail_is_refused_at_accept(self):
        a, b = self.join(1), self.join(2)
        with patch.object(network_policy, "TCPLayer", return_value="mail"):
            first, task = self.connect(a)
            self.addCleanup(self.devices.levels.db.close)
            second, other = self.connect(b)
            self.assertEqual((first.layer, second.layer), ("mail", "mail"))
            self.db.set_device_choice(a["device"], "gmail", "block")
            self.devices.refresh()
            task.cancel.assert_called_once()
            other.cancel.assert_not_called()
            blocked, _ = self.connect(a)
            self.assertEqual(blocked.client.error, "refused by mail policy")
            self.assertEqual(self.connect(b)[0].layer, "mail")
            self.db.set_person_choice(self.person, "gmail", "open")
            self.devices.refresh()
            other.cancel.assert_called_once()
            self.assertEqual(self.connect(a)[0].layer, "mail")

    def test_two_starts_for_one_person_and_return_to_default(self):
        a, b = self.join(1, app_choices=True), self.join(2)
        with patch.object(network_policy, "TCPLayer", return_value="mail"):
            blocked, _ = self.connect(a)
            self.addCleanup(self.devices.levels.db.close)
            self.assertEqual(blocked.client.error, "refused by mail policy")
            self.assertEqual(self.connect(b)[0].layer, "mail")
            self.db.set_device_choice(a["device"], "gmail", "open")
            self.assertEqual(self.connect(a)[0].layer, "mail")
            self.db.set_device_choice(a["device"], "gmail", None)
            self.assertEqual(self.connect(a)[0].client.error, "refused by mail policy")
            self.db.set_person_choice(self.person, "gmail", "open")
            self.assertEqual(self.connect(a)[0].layer, "mail")
            self.db.set_person_choice(self.person, "gmail", None)
            self.assertEqual(self.connect(a)[0].client.error, "refused by mail policy")
            self.assertEqual(self.connect(b)[0].layer, "mail")

    def test_level_wins_over_app(self):
        a = self.join(1)
        self.db.set_person_choice(self.person, "gmail", "block")
        self.db.set_level(self.person, "none")
        with patch.object(device_addon, "TCPLayer", return_value="unfiltered"):
            handler, _ = self.connect(a)
            self.addCleanup(self.devices.levels.db.close)
            self.assertEqual(handler.layer, "unfiltered")
            self.assertIsNone(handler.client.error)
        self.db.set_person_choice(self.person, "gmail", "open")
        self.db.set_level(self.person, "blocked")
        self.assertEqual(self.connect(a)[0].client.error, "refused by device policy")


class StartUp(unittest.TestCase):
    def test_no_connection_is_decided_before_the_first_dns_answers(self):
        """Started in a thread, the first ChatGPT connections after every restart were refused."""
        network, order = network_policy.PurelineNetworkPolicy(), []
        network._validate = lambda: None
        network.tls_compat.start = lambda: (time.sleep(.05), order.append("addresses known"))

        async def main():
            starting = asyncio.create_task(network.running())
            await asyncio.sleep(0)
            order.append("connection")
            await starting
        asyncio.run(main())
        self.assertEqual(order, ["addresses known", "connection"])

