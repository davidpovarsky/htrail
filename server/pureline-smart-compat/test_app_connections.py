"""Exercise both proxy hooks in load order, without a TUN interface or external DNS."""
import base64
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "deploy/pureline-wireguard-20261128"))
sys.path.insert(0, str(ROOT / "server/pureline-devices"))
import device_addon
import network_policy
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
