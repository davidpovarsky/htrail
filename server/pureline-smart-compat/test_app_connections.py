"""Exercise both proxy hooks in load order, without a TUN interface or external DNS."""
import asyncio
import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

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

    def connect(self, device):
        client = Mock(id=len(self.server.connections), proxy_mode=device_addon.ProxyMode.parse("tun"),
                      peername=(device["address"], 123), transport_protocol="tcp", error=None)
        top = Mock(spec=device_addon.TransparentProxy)
        top.context = SimpleNamespace(client=client, server=SimpleNamespace(address=("8.8.8.8", 993)), layers=[])
        task = Mock()
        handler = SimpleNamespace(client=client, layer=top, transports={client: SimpleNamespace(handler=task)})
        self.server.connections[client.id] = handler
        self.devices.client_connected(client)
        self.network.client_connected(client)
        return handler, task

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
        host = "appstoreconnect.apple.com"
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
            self.assertEqual(network.counts, {"refusal_unlisted_apple": 5})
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
