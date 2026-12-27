"""Local transport checks with the same selector order as the TCP-only proxy."""
from contextlib import suppress
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mitmproxy import connection, ctx, options
from mitmproxy.addons.next_layer import NextLayer
from mitmproxy.proxy import commands, events, layer
from mitmproxy.proxy.context import Context
from mitmproxy.proxy.layers.modes import TransparentProxy

sys.path.append(str(Path(__file__).resolve().parents[2] / "deploy/pureline-wireguard-20261128"))
import network_policy


class QuicPolicyTests(unittest.TestCase):
    def setUp(self):
        self.options = options.Options(http3=False)
        self.options.add_option("pureline_http3_mode", str, "tcp", "test")
        self.options.add_option("pureline_quic_fast_reject", bool, True, "test")
        self.selector = NextLayer()
        self.master = SimpleNamespace(addons={"nextlayer": self.selector}, event_loop=SimpleNamespace(time=lambda: 0))
        self.enterContext(patch.object(ctx, "master", self.master, create=True))
        self.enterContext(patch.object(ctx, "options", self.options, create=True))
        self.policy = network_policy.PurelineNetworkPolicy()

    def select(self, packet, peer="::1"):
        client = connection.Client(peername=(peer, 1234), sockname=(peer, 443), transport_protocol="udp")
        context = Context(client, self.options)
        context.server.address = (peer, 443)
        TransparentProxy(context)
        choice = layer.NextLayer(context)
        choice.events.append(events.DataReceived(client, packet))
        with suppress(RuntimeError):  # mitmproxy catches addon exceptions and continues.
            self.policy.next_layer(choice)
        # The built-in selector still runs after ScriptLoader.
        self.selector.next_layer(choice)
        return choice.layer

    def test_udp_selection_failure_cannot_leave_raw_forwarding_installed(self):
        def interrupted(choice):
            self.selector.next_layer(choice)
            raise RuntimeError("selection interrupted")

        self.master.addons["nextlayer"] = SimpleNamespace(next_layer=interrupted)
        selected = self.select(b"short")
        self.assertIsInstance(selected, network_policy.DeniedDatagramLayer)
        self.assertEqual([type(c) for c in selected.handle_event(events.Start())], [commands.CloseConnection])

    def test_unavailable_refusal_layer_closes_instead_of_leaving_quic_installed(self):
        with patch.object(network_policy, "RefuseQuicLayer", side_effect=RuntimeError):
            selected = self.select(b"\xc0\x00\x00\x00\x01" + bytes(1195))
        self.assertIsInstance(selected, network_policy.DeniedDatagramLayer)
        self.assertEqual([type(c) for c in selected.handle_event(events.Start())], [commands.CloseConnection])
