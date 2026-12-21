"""Focused transport privacy, protocol coverage, and health endpoint checks."""
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from mitmproxy import connection, ctx, dns, http, options, exceptions
from mitmproxy.net.dns import https_records, types
from mitmproxy.proxy import layer
from mitmproxy.proxy.context import Context
from mitmproxy.proxy.layers import TCPLayer, UDPLayer, RawQuicLayer, DNSLayer, HttpLayer
from mitmproxy.proxy.layers.http import HTTPMode
from mitmproxy.proxy.mode_specs import ProxyMode

ROOT = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


telemetry = load("transport_diagnostics_v3")
policy_module = load("network_policy")
health_module = load("pureline_health")


def client(mode="wireguard", transport="tcp", peer="10.0.0.1", sock="93.184.215.14"):
    return connection.Client(peername=(peer, 51333), sockname=(sock, 443), transport_protocol=transport,
                             proxy_mode=ProxyMode.parse(mode))


def flow(url="http://192.0.2.2/.well-known/pureline/health?nonce="+"a"*32, method="GET", mode="wireguard"):
    value = http.HTTPFlow(client(mode), connection.Server(address=("192.0.2.2", 80)))
    value.request = http.Request.make(method, url)
    return value


@contextmanager
def environment(candidate=None, http3="auto", ipv6="unchanged"):
    old_master, old_options = getattr(ctx, "master", None), getattr(ctx, "options", None)
    old_manifest = os.environ.get("PURELINE_RUNTIME_MANIFEST_ID")
    os.environ["PURELINE_RUNTIME_MANIFEST_ID"] = "b"*64
    ctx.master = NS(addons=NS(get=lambda name: candidate if name == "purelineverifiedfilter" else None), shutdown=lambda:None)
    ctx.options = NS(pureline_http3_mode=http3, pureline_ipv6_dns=ipv6,
                     ssl_insecure=False, ignore_hosts=[], allow_hosts=[], udp_hosts=[], tcp_hosts=[], http3=http3 != "tcp",
                     pureline_quic_fast_reject=True)
    try: yield
    finally:
        ctx.master, ctx.options = old_master, old_options
        if old_manifest is None: os.environ.pop("PURELINE_RUNTIME_MANIFEST_ID", None)
        else: os.environ["PURELINE_RUNTIME_MANIFEST_ID"] = old_manifest


def candidate():
    return NS(pool=NS(closed=False, workers=[NS(ready_info={"ready": True}, poisoned=False,
                                             process=NS(returncode=None))]))


class TelemetryTests(unittest.TestCase):
    def test_numeric_quic_tls_alerts_are_not_other(self):
        self.assertEqual(telemetry.error_category("unknown error (0x12a)"), "certificate_rejected")
        self.assertEqual(telemetry.error_category("unknown error (0x130)"), "unknown_ca")
        self.assertEqual(telemetry.error_category("unknown error (0x178)"), "alpn_mismatch")

    def test_explicit_browser_quic_root_policy_is_not_generic_ca_failure(self):
        self.assertEqual(telemetry.error_category("Failed to verify certificate chain: net::ERR_QUIC_CERT_ROOT_NOT_KNOWN"), "quic_untrusted_root")
        self.assertEqual(telemetry.error_category("certificate verify failed"), "certificate_verification")

    def test_failed_handshake_has_connection_duration_bucket(self):
        with tempfile.TemporaryDirectory() as directory:
            diagnostic=telemetry.TransportDiagnostics(Path(directory)/'metrics.json',clock=lambda:100.4)
            conn=NS(timestamp_start=100.0,timestamp_tls_setup=None,error='certificate verify failed',transport_protocol='udp',
                    tls_version='QUICv1',alpn=None,peername=('10.0.0.1',443))
            diagnostic.tls_failed_client(NS(conn=conn))
            self.assertTrue(any(key.endswith('|le_500ms') for key in diagnostic.counts))

    def test_local_failures_separate_from_tls(self):
        for message, expected in [("pureline-image-body-limit", "local_body_limit"),
            ("pureline-image-body-timeout", "local_deadline"), ("pureline admission capacity", "local_capacity"),
            ("Connection killed.", "local_cancel")]:
            self.assertEqual(telemetry.error_category(message), expected)

    def test_no_private_error_network_or_identity_fields_persist(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "telemetry.json"
            observer = telemetry.TransportDiagnostics(destination)
            conn = client(peer="198.51.100.23")
            conn.sni = "private-host.invalid"
            conn.error = "TLS unknown ca https://private-host.invalid/path?token=PRIVATE_SECRET Cookie=COOKIE_SECRET"
            conn.alpn = b"attacker-private-alpn"
            observer.tls_failed_client(NS(conn=conn))
            observer.done()
            text = destination.read_text()
            for forbidden in ["private-host", "PRIVATE_SECRET", "COOKIE_SECRET", "198.51.100.23", "attacker-private-alpn"]:
                self.assertNotIn(forbidden, text)
            self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
            self.assertIn("unknown_ca", text)

    def test_rolling_window_and_recent_errors_bounded(self):
        with tempfile.TemporaryDirectory() as temporary:
            now = [100000.0]
            observer = telemetry.TransportDiagnostics(Path(temporary)/"t.json", clock=lambda:now[0])
            for i in range(130):
                now[0] += 60
                observer.mark("tls_failed", side="client", transport="tcp", stage="handshake", category="unknown_ca")
            observer.done()
            self.assertEqual(len(observer.minute_buckets), 60)
            self.assertEqual(len(observer.recent), 64)
            self.assertEqual(sum(observer.counts.values()), 130)

    def test_epoch_prevents_stale_writer_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/"t.json"
            old=telemetry.TransportDiagnostics(path, clock=lambda:1000)
            new=telemetry.TransportDiagnostics(path, clock=lambda:2000)
            new.running();old.done()
            self.assertEqual(json.loads(path.read_text())["epoch_id"],new.epoch_id)


class HealthTests(unittest.TestCase):
    def test_ready_requires_live_warmed_workers_and_manifest(self):
        model = candidate()
        with environment(model):
            item=flow();health_module.PurelineHealth().requestheaders(item)
            body=json.loads(item.response.content)
            self.assertEqual(item.response.status_code,200)
            self.assertTrue(body["ready"])
            self.assertEqual(body["nonce"],"a"*32)
            self.assertEqual(body["coverage"],{"ipv4":"filtered","ipv6":"unsupported"})
            self.assertLessEqual(len(item.response.content),512)
            self.assertIn("no-store",item.response.headers["cache-control"])
            self.assertIsNone(item.server_conn.timestamp_tcp_setup)

    def test_missing_manifest_runtime_not_ready(self):
        with environment(candidate()):
            os.environ.pop("PURELINE_RUNTIME_MANIFEST_ID")
            item=flow();health_module.PurelineHealth().requestheaders(item)
            self.assertEqual(item.response.status_code,503)
            self.assertIsNone(json.loads(item.response.content)["runtime_manifest"])

    def test_missing_closed_dead_poisoned_or_unwarmed_pool_not_ready(self):
        models=[None,candidate(),candidate(),candidate(),candidate()]
        models[1].pool.closed=True
        models[2].pool.workers[0].process.returncode=1
        models[3].pool.workers[0].poisoned=True
        models[4].pool.workers[0].ready_info=None
        for model in models:
            with environment(model):
                item=flow();health_module.PurelineHealth().requestheaders(item)
                self.assertEqual(item.response.status_code,503)
                self.assertFalse(json.loads(item.response.content)["ready"])

    def test_reject_invalid_nonce_method_path_port_and_query(self):
        urls=["http://192.0.2.2"+health_module.PATH,
              "http://192.0.2.2"+health_module.PATH+"?nonce="+"A"*32,
              "http://192.0.2.2"+health_module.PATH+"?nonce="+"a"*31,
              "http://192.0.2.2"+health_module.PATH+"?nonce="+"a"*32+"&secret=x",
              "http://192.0.2.2:81"+health_module.PATH+"?nonce="+"a"*32,
              "http://192.0.2.2/other", "http://192.0.2.2/"+"x"*200]
        with environment(candidate()):
            for url in urls:
                item=flow(url);health_module.PurelineHealth().requestheaders(item)
                self.assertEqual(item.response.status_code,400)
            item=flow(method="POST");health_module.PurelineHealth().requestheaders(item)
            self.assertEqual(item.response.status_code,400)

    def test_only_wireguard_or_loopback_regular_mode(self):
        with environment(candidate()):
            item=flow(mode="transparent");health_module.PurelineHealth().requestheaders(item)
            self.assertEqual(item.response.status_code,400)
            item=flow(mode="regular");item.client_conn=client("regular",peer="127.0.0.1",sock="127.0.0.1")
            health_module.PurelineHealth().requestheaders(item)
            self.assertEqual(item.response.status_code,200)

    def test_unrelated_request_unchanged_and_body_request_rejected(self):
        with environment(candidate()):
            item=flow("https://example.com/");health_module.PurelineHealth().requestheaders(item)
            self.assertIsNone(item.response)
            item=flow();item.request.headers["content-length"]="1000000"
            health_module.PurelineHealth().requestheaders(item)
            self.assertEqual(item.response.status_code,400)


class ProtocolPolicyTests(unittest.TestCase):
    def test_native_selector_precedes_policy_with_scriptloader_order(self):
        with environment():
            context=Context(client(transport="udp"),options.Options())
            selection=layer.NextLayer(context)
            calls=[]
            def choose(value):
                calls.append(True)
                value.layer=UDPLayer(context)
            ctx.master.addons.get=lambda name:NS(next_layer=choose) if name=="nextlayer" else None
            policy_module.PurelineNetworkPolicy().next_layer(selection)
            self.assertEqual(len(calls),1)
            self.assertIsInstance(selection.layer,policy_module.DeniedDatagramLayer)

    def test_installed_transport_sources_match_reviewed_seam(self):
        self.assertTrue(policy_module.verify_transport_source())

    def test_raw_udp_and_non_http_quic_denied_before_forwarding(self):
        with environment():
            policy=policy_module.PurelineNetworkPolicy()
            for kind in [UDPLayer,RawQuicLayer]:
                context=Context(client(transport="udp"),options.Options())
                selection=layer.NextLayer(context)
                selection.layer=kind(context)
                policy.next_layer(selection)
                self.assertIsInstance(selection.layer,policy_module.DeniedDatagramLayer)
            self.assertEqual(policy.counts["unsupported_datagram_denied"],2)

    def test_unknown_tcp_denied_before_any_stream_forwarding(self):
        with environment():
            policy=policy_module.PurelineNetworkPolicy()
            context=Context(client(transport="tcp"),options.Options())
            selection=layer.NextLayer(context)
            selection.layer=TCPLayer(context)
            policy.next_layer(selection)
            self.assertIsInstance(selection.layer,policy_module.DeniedStreamLayer)
            self.assertEqual(policy.counts["unsupported_stream_denied"],1)
            for event in [policy_module.events.Start(),policy_module.events.DataReceived(context.client,b"private-payload")]:
                commands=list(selection.layer.handle_event(event))
                self.assertTrue(commands)
                self.assertTrue(all(isinstance(x,policy_module.commands.CloseConnection) for x in commands))

    def test_tcp_hosts_bypass_refused_at_start_and_runtime(self):
        with environment():
            policy=policy_module.PurelineNetworkPolicy()
            ctx.options.tcp_hosts=[".*"]
            with self.assertRaises(exceptions.OptionsError):policy.running()
            with self.assertRaises(exceptions.OptionsError):policy.configure({"tcp_hosts"})

    def test_http_and_dns_layers_preserved(self):
        with environment():
            policy=policy_module.PurelineNetworkPolicy()
            context=Context(client(transport="udp"),options.Options())
            for selected in [DNSLayer(context),HttpLayer(context,HTTPMode.transparent)]:
                selection=layer.NextLayer(context);selection.layer=selected
                policy.next_layer(selection)
                self.assertIs(selection.layer,selected)

    def test_fast_refusal_only_for_selected_quic_in_tcp_mode(self):
        for mode,enabled in [('auto',True),('tcp',False),('tcp',True)]:
            with environment(http3=mode):
                ctx.options.pureline_quic_fast_reject=enabled
                ctx.master.event_loop=NS(time=lambda:0)
                for kind in [policy_module.ClientQuicLayer,policy_module.ServerQuicLayer]:
                    context=Context(client(transport='udp'),options.Options())
                    selected=kind(context)
                    if kind is policy_module.ServerQuicLayer:selected.child_layer=policy_module.ClientQuicLayer(context)
                    selection=layer.NextLayer(context);selection.layer=selected
                    policy_module.PurelineNetworkPolicy().next_layer(selection)
                    if mode=='tcp' and enabled:self.assertIsInstance(selection.layer,policy_module.RefuseQuicLayer)
                    else:self.assertIs(selection.layer,selected)

    def test_tcp_mode_clears_cached_alternatives_auto_preserves(self):
        for mode,expected in [("tcp","clear"),("auto",'h3=":443"')]:
            with environment(http3=mode):
                item=flow("https://example.com/");item.response=http.Response.make(200,b"body",{"Alt-Svc":'h3=":443"'})
                policy_module.PurelineNetworkPolicy().responseheaders(item)
                self.assertEqual(item.response.headers["alt-svc"],expected)
                self.assertEqual(item.response.content,b"body")

    def test_dns_h3_removed_h2_kept_and_ad_cleared(self):
        record=dns.ResourceRecord.HTTPS("test.invalid",https_records.HTTPSRecord(1,"",{1:b"\x02h3\x02h2"}))
        response=NS(answers=[record],additionals=[],reserved=0b011)
        with environment(http3="tcp"):
            policy_module.PurelineNetworkPolicy().dns_response(NS(response=response))
        self.assertEqual(record.https_alpn,(b"h2",))
        self.assertEqual(response.reserved,0b001)

    def test_dns_h3_only_no_default_or_missing_mandatory_removed(self):
        records=[dns.ResourceRecord.HTTPS("test.invalid",https_records.HTTPSRecord(1,"",params))
                 for params in [{2:b""},{0:b"\x00\x01"},{1:b"\x02h3",2:b""}]]
        response=NS(answers=records,additionals=[],reserved=0)
        with environment(http3="tcp"):
            policy_module.PurelineNetworkPolicy().dns_response(NS(response=response))
        self.assertEqual(response.answers,[])

    def test_startup_refuses_certificate_or_datagram_bypass(self):
        with environment():
            policy=policy_module.PurelineNetworkPolicy();policy.running()
            ctx.options.ssl_insecure=True
            with self.assertRaises(exceptions.OptionsError):policy.running()
            ctx.options.ssl_insecure=False;ctx.options.ignore_hosts=[".*"]
            with self.assertRaises(exceptions.OptionsError):policy.running()

    def test_protocol_mode_cannot_silently_disagree_with_native_http3(self):
        with environment():
            policy=policy_module.PurelineNetworkPolicy()
            ctx.options.http3=False
            with self.assertRaises(exceptions.OptionsError):policy.running()
            ctx.options.update=lambda **values: [setattr(ctx.options,k,v) for k,v in values.items()]
            policy.configure({"pureline_http3_mode"})
            self.assertTrue(ctx.options.http3)
            ctx.options.pureline_http3_mode="tcp"
            policy.configure({"pureline_http3_mode"})
            self.assertFalse(ctx.options.http3)


if __name__=="__main__":
    unittest.main(verbosity=2)
