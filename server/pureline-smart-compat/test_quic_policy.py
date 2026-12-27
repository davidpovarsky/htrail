"""Local transport checks with the same selector order as the TCP-only proxy."""
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from mitmproxy import connection, ctx, options
from mitmproxy.addons.next_layer import NextLayer
from mitmproxy.proxy import commands, events, layer
from mitmproxy.proxy.context import Context
from mitmproxy.proxy.layers.modes import TransparentProxy

sys.path.append(str(Path(__file__).resolve().parents[2] / "deploy/pureline-wireguard-20261128"))
import network_policy
from transport_diagnostics_v3 import TransportDiagnostics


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

    def test_broken_diagnostics_cannot_expose_a_udp_selector_error(self):
        self.master.addons["nextlayer"] = Mock()
        self.master.addons["nextlayer"].next_layer.side_effect = ValueError("sensitive.invalid")
        self.master.addons["transportdiagnostics"] = diagnostics = Mock()
        diagnostics.mark.side_effect = OSError("diagnostics unavailable")
        selected = self.select(b"short")
        self.assertIsInstance(selected, network_policy.DeniedDatagramLayer)
        self.assertEqual(self.policy.counts["datagram_selection_failed_denied"], 1)
        self.assertEqual([type(c) for c in selected.handle_event(events.Start())], [commands.CloseConnection])

    def test_unavailable_refusal_layer_closes_instead_of_leaving_quic_installed(self):
        with patch.object(network_policy, "RefuseQuicLayer", side_effect=RuntimeError):
            selected = self.select(b"\xc0\x00\x00\x00\x01" + bytes(1195))
        self.assertIsInstance(selected, network_policy.DeniedDatagramLayer)
        self.assertEqual([type(c) for c in selected.handle_event(events.Start())], [commands.CloseConnection])

    def dispatch(self, packet, peer="::1"):
        selected = self.select(packet, peer)
        client = selected.context.client
        output = list(selected.handle_event(events.Start()))
        output.extend(selected.handle_event(events.DataReceived(client, packet)))
        self.assertTrue(all(c.connection is client for c in output))
        self.assertEqual(list(selected.handle_event(events.DataReceived(client, packet))), [])
        return [type(c) for c in output]

    def test_refusal_builder_failure_only_closes_and_does_not_log_the_exception(self):
        from check_quic_fallback import client_packet
        _, packet = client_packet()
        with TemporaryDirectory() as folder:
            target = Path(folder) / "counts.json"
            self.master.addons["transportdiagnostics"] = diagnostics = TransportDiagnostics(target)
            with patch("pureline_quic_fallback.refuse_initial", side_effect=RuntimeError("sensitive.invalid")):
                self.assertEqual(self.dispatch(packet), [commands.CloseConnection])
            diagnostics.done()
            counts = target.read_text()
            self.assertIn("quic_refusal_failed_denied", counts)
            self.assertNotIn("sensitive.invalid", counts)
            self.assertNotIn("::1", counts)

    def test_broken_diagnostics_do_not_swallow_refusal_or_close(self):
        from check_quic_fallback import client_packet
        _, packet = client_packet()
        self.master.addons["transportdiagnostics"] = Mock()
        self.master.addons["transportdiagnostics"].mark.side_effect = RuntimeError
        self.assertEqual(self.dispatch(packet), [commands.SendData, commands.CloseConnection])

    def test_invalid_previous_counts_recover_and_distinguish_client_families(self):
        from check_quic_fallback import client_packet
        _, packet = client_packet()
        with TemporaryDirectory() as folder:
            target = Path(folder) / "counts.json"
            target.write_text("[]")
            self.master.addons["transportdiagnostics"] = diagnostics = TransportDiagnostics(target)
            for peer in ("127.0.0.1", "::1"):
                self.assertEqual(self.dispatch(packet, peer), [commands.SendData, commands.CloseConnection])
            diagnostics.done()
            counts = target.read_text()
            for family in ("ipv4", "ipv6"):
                self.assertIn("quic_connection_refused|unknown|" + family, counts)
            for private in ("127.0.0.1", "::1", "example.com"):
                self.assertNotIn(private, counts)

    def test_local_h2_responses_do_not_invent_upstream_reuse(self):
        client = connection.Client(peername=("::1", 1234), sockname=("::1", 443))
        upstream = connection.Server(address=("127.0.0.1", 443))
        flow = SimpleNamespace(client_conn=client, server_conn=upstream,
                               request=SimpleNamespace(http_version="HTTP/2.0"),
                               response=SimpleNamespace(status_code=200))
        with TemporaryDirectory() as folder:
            diagnostics = TransportDiagnostics(Path(folder) / "counts.json")
            for _ in range(2):
                diagnostics.response(flow)
            self.assertFalse(any(k.startswith("upstream_reuse|") for k in diagnostics.counts))
            upstream.peername = upstream.address
            upstream.timestamp_tcp_setup = 1
            upstream.alpn = b"h2"
            for _ in range(2):
                diagnostics.response(flow)
            for category in ("first_response", "reused"):
                self.assertEqual(diagnostics.counts[f"upstream_reuse|upstream|tcp|none|{category}|h2|ipv4|none"], 1)

    def test_h2_counts_keep_client_family_without_addresses_or_content(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "counts.json"
            diagnostics = TransportDiagnostics(target)
            for peer in ("::1", "127.0.0.1"):
                client = connection.Client(peername=(peer, 1234), sockname=(peer, 443))
                flow = SimpleNamespace(client_conn=client, request=SimpleNamespace(http_version="HTTP/2.0"),
                                       response=SimpleNamespace(status_code=200, content=b"sensitive"))
                diagnostics.request(flow)
                diagnostics.response(flow)
            diagnostics.done()
            text = target.read_text()
            for family in ("ipv4", "ipv6"):
                self.assertEqual(diagnostics.counts[f"http_request|none|tcp|request|none|h2|{family}|none"], 1)
                self.assertEqual(diagnostics.counts[f"http_response|none|tcp|response_body|2xx|h2|{family}|none"], 1)
            for private in ("127.0.0.1", "::1", "sensitive"):
                self.assertNotIn(private, text)
