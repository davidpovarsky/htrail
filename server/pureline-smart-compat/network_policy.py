"""Explicit transport coverage policy for Pureline's image-filtering tunnel.

Unknown TCP/UDP/QUIC protocols are denied before forwarding; they cannot silently
bypass image inspection. HTTP/3 remains an explicit deployment choice. TCP mode
uses mitmproxy's native QUIC suppression and removes future H3 advertisements.
It does not disable TLS validation or alter images.

TLS compatibility routing is separated cleanly from content inspection:
- `opaque` hosts from the reviewed registry are forwarded unchanged over TCP/443
  when SNI and current public DNS bindings match. Only apple-private-root
  also accepts an Apple destination and peer in 17/8 on a DNS miss.
- `adaptive` hosts start inspected. A downstream certificate alert or qualifying
  handshake disconnect can open one device's route temporarily. Cloudflare's
  reviewed "Do Not Inspect" catalog alone exempts nothing.
- `deny` hosts are explicitly blocked before forwarding.
- Unknown destinations are never authorized by failures.
- `streams` (WhatsApp, Telegram, mail) are forwarded unread, by the owner's
  decision, only to those services' own addresses and ports. Web pages and other
  TLS or HTTP on the same addresses are still inspected.
"""
from collections import Counter
import asyncio
import hashlib
import importlib.metadata
import ipaddress
import os
from pathlib import Path
import struct
from OpenSSL import SSL
from mitmproxy import ctx, exceptions
from mitmproxy.addons.next_layer import NeedsMoreData
from mitmproxy.net.tls import starts_like_tls_record
from mitmproxy.proxy import commands, events, layer
from mitmproxy.proxy.layers import TCPLayer, UDPLayer, RawQuicLayer
from mitmproxy.proxy.layers.modes import TransparentProxy
from mitmproxy.proxy.layers.quic import ClientQuicLayer, ServerQuicLayer
from mitmproxy.net.dns import https_records, types
from pureline_quic_fallback import RefuseQuicLayer, verify_fallback_source
from build_cloudflare_catalog import RUNTIME
from tls_compatibility import APPROVED_PATH, TLSCompatibility, host_name
from transport_diagnostics_v3 import error_category

TUNNEL_DNS = ("10.0.0.53", 53)

EXPECTED_SOURCES = {
    "proxy/layers/tls.py": "76e315d8e64355a757183d3f4dbace43550ce4092d1907547ed9ddf40c6a2c39",
    "addons/next_layer.py": "b1d73d92b4c43c93956131bbf0ef0c05a36b668809dbe5035d76a9421394530d",
    "addons/strip_dns_https_records.py": "a9fdf7989ae579b2c8d114afb3e7f0386c3833eeeccbdd9763c830322d8a2e01",
    "proxy/layers/quic/_stream_layers.py": "98fb9b4efd457413c2d52704a3d94ed8e371a6acc4bc79fe285670f474c0a37c",
    "proxy/layer.py": "c45454046edfdf03a62642405857fbf48d309c9cd1112e5d0f605cf6ccc79a13",
}


def verify_transport_source():
    import mitmproxy
    root = Path(mitmproxy.__file__).resolve().parent
    return importlib.metadata.version("mitmproxy") == "12.2.3" and all(
        hashlib.sha256((root / path).read_bytes()).hexdigest() == expected
        for path, expected in EXPECTED_SOURCES.items())


def certificate_sent(data):
    """True only for a full server flight handed to mitmproxy's client transport."""
    tls = getattr(data, "ssl_conn", None)
    if tls is None:
        return False
    try:
        # 12.2.3 drains this memory BIO into SendData after do_handshake wants input.
        # A configured leaf alone proves nothing, and resumed handshakes omit it.
        if (not isinstance(tls, SSL.Connection) or not getattr(tls, "_from_ssl", None)
                or tls.get_certificate() is None
                or SSL._lib.SSL_session_reused(tls._ssl)
                or SSL._lib.BIO_get_mem_data(tls._from_ssl, SSL._ffi.NULL) != 0):
            return False
        if tls.get_protocol_version_name() == "TLSv1.3":
            return bool(tls.get_finished())
        if tls.get_protocol_version_name() == "TLSv1.2":
            return tls.get_state_string() == b"SSLv3/TLS write server done"
    except Exception:
        pass
    return None  # Unsupported evidence retains the repeat threshold.


class DeniedDatagramLayer(layer.Layer):
    def _handle_event(self, event):
        if isinstance(event, (events.Start, events.DataReceived)):
            yield commands.CloseConnection(self.context.client)
            if self.context.server.connected:
                yield commands.CloseConnection(self.context.server)


class DeniedStreamLayer(DeniedDatagramLayer):
    """Reject raw TCP or denied TLS before forwarding consumes any bytes."""


class PurelineNetworkPolicy:
    def __init__(self, policy_path=None):
        self.counts = Counter()
        self.tls_compat = TLSCompatibility(
            Path(policy_path) if policy_path else Path(__file__).resolve().parent / "tls-compatibility.json",
            approved_path=None if policy_path else APPROVED_PATH,
            runtime_path=None if policy_path else RUNTIME,
            apps=None if policy_path else Path(__file__).resolve().parent / "unfiltered-apps.json",
            catalog=None if policy_path else Path(__file__).resolve().parent / "cloudflare-do-not-inspect.json",
        )

    def load(self, loader):
        if not verify_transport_source() or not verify_fallback_source():
            raise SystemExit(78)
        loader.add_option("pureline_http3_mode", str, os.environ.get("PURELINE_HTTP3_MODE", "auto"),
                          "auto inspects supported HTTP/3; tcp suppresses QUIC and clears H3 advertisements.",
                          choices=["auto", "tcp"])
        loader.add_option("pureline_ipv6_dns", str, "unchanged",
                          "blocked removes IPv6 DNS answers only when client containment is separately enforced.",
                          choices=["unchanged", "blocked"])
        loader.add_option("pureline_quic_fast_reject", bool, True,
                          "In TCP mode, reject valid QUIC-v1 Initial packets immediately with CONNECTION_REFUSED.")

    def configure(self, updated):
        if "pureline_http3_mode" in updated:
            ctx.options.update(http3=ctx.options.pureline_http3_mode == "auto")
        if updated & {"ssl_insecure", "ignore_hosts", "allow_hosts", "udp_hosts", "tcp_hosts", "show_ignored_hosts", "http3", "pureline_http3_mode"}:
            self._validate()

    async def running(self):
        try:
            self._validate()
            # Holds the loop on purpose, once, at start-up: in a thread, the first connections
            # came before the first DNS answers and every unopened host was refused.
            self.tls_compat.start()
        except exceptions.OptionsError:
            ctx.master.shutdown()
            raise

    async def done(self):
        await asyncio.to_thread(self.tls_compat.stop)

    def _validate(self):
        if ctx.options.ssl_insecure:
            raise exceptions.OptionsError("Pureline requires upstream certificate verification")
        if ctx.options.ignore_hosts or ctx.options.allow_hosts or ctx.options.udp_hosts or ctx.options.tcp_hosts or ctx.options.show_ignored_hosts:
            raise exceptions.OptionsError("Direct host bypass options are forbidden; use the reviewed TLS compatibility registry")
        if ctx.options.pureline_http3_mode == "tcp" and ctx.options.http3:
            raise exceptions.OptionsError("Pureline TCP mode requires http3=false")
        if ctx.options.pureline_http3_mode == "auto" and not ctx.options.http3:
            raise exceptions.OptionsError("Pureline automatic mode requires http3=true")

    def _mark_policy(self, category, transport="tcp", stage="connect", side="none"):
        self.counts[category] += 1
        telemetry = ctx.master.addons.get("transportdiagnostics")
        if telemetry is not None:
            telemetry.mark("policy_decision", side=side, transport=transport, stage=stage, category=category)

    def client_connected(self, client):
        # Mail servers speak first, but transparent mode waits for client data, so
        # both sides would hang. The layer must be chosen before the first byte.
        server = ctx.master.addons.get("proxyserver")
        handler = server.connections.get(client.id) if server is not None else None
        top = getattr(handler, "layer", None)
        if not isinstance(top, TransparentProxy) or getattr(client, "error", None):
            return
        decision = self.tls_compat.stream_decision(top.context, "mail")
        if decision == "deny":
            client.error = "refused by mail policy"
        elif decision == "pass":
            top.context.layers.clear()
            handler.layer = TCPLayer(top.context, ignore=True)
            self._mark_policy("approved_mail_passthrough")

    def next_layer(self, nextlayer):
        try:
            self._select_layer(nextlayer)
        except Exception:
            if nextlayer.context.client.transport_protocol != "udp":
                raise
            # mitmproxy continues after addon errors, even with a partially selected raw layer.
            nextlayer.layer = DeniedDatagramLayer(nextlayer.context)
            # A telemetry exception would expose the original selector error in its traceback.
            try:
                self._mark_policy("datagram_selection_failed_denied", transport="udp")
            except Exception:
                pass

    def _select_layer(self, nextlayer):
        # ScriptLoader precedes the built-in NextLayer in 12.2.3. Evaluate the
        # reviewed TLS compatibility policy for initial TCP/443 TLS ClientHello
        # traffic before delegating to NextLayer for standard protocol selection.
        selector = ctx.master.addons.get("nextlayer")
        if nextlayer.layer is None:
            if selector is None:
                nextlayer.layer = DeniedDatagramLayer(nextlayer.context)
                self.counts["selector_unavailable_denied"] += 1
                return
            context = nextlayer.context
            data_client = nextlayer.data_client()
            if (context.client.transport_protocol == "tcp"
                    and not context.client.tls_established
                    and context.server.address
                    and context.server.address[1] == 443
                    and starts_like_tls_record(data_client)):
                try:
                    hello = selector._get_client_hello(context, data_client)
                except NeedsMoreData:
                    return
                host = host_name(hello.sni if hello is not None else None)
                if host:
                    # GREASE looks like real ECH. Apply the same policy to the visible name in both cases.
                    verdict = self.tls_compat.decision(context, host)
                    if verdict == "opaque":
                        nextlayer.layer = TCPLayer(context, ignore=True)
                        self._mark_policy("approved_tls_passthrough")
                        return
                    if verdict == "adaptive_opaque":
                        nextlayer.layer = TCPLayer(context, ignore=True)
                        self._mark_policy("adaptive_tls_passthrough")
                        return
                    if verdict == "deny":
                        nextlayer.layer = DeniedStreamLayer(context)
                        self._mark_policy("tls_policy_denied")
                        return
            selector.next_layer(nextlayer)
        if (ctx.options.pureline_http3_mode == "tcp" and ctx.options.pureline_quic_fast_reject
                and isinstance(nextlayer.layer, (ClientQuicLayer, ServerQuicLayer))):
            nextlayer.layer = RefuseQuicLayer(nextlayer.context)
            self.counts["quic_tcp_fallback_selected"] += 1
            return
        # A selected layer has not consumed any bytes until all hooks return.
        if isinstance(nextlayer.layer, TCPLayer):
            if self.tls_compat.stream_allowed(nextlayer.context, "raw"):
                nextlayer.layer = TCPLayer(nextlayer.context, ignore=True)
                self._mark_policy("approved_stream_passthrough")
                return
            nextlayer.layer = DeniedStreamLayer(nextlayer.context)
            self._mark_policy("unsupported_stream_denied")
            return
        if isinstance(nextlayer.layer, (UDPLayer, RawQuicLayer)):
            nextlayer.layer = DeniedDatagramLayer(nextlayer.context)
            self._mark_policy("unsupported_datagram_denied", transport="udp")

    def tls_failed_client(self, data):
        category = error_category(getattr(data.conn, "error", None))
        sent = certificate_sent(data) if category == "client_disconnected" else None
        if self.tls_compat.failure(data, category, certificate_sent=sent):
            self._mark_policy("adaptive_tls_promoted", stage="handshake", side="client")
        elif self.tls_compat.last_refusal:
            self._mark_policy(self.tls_compat.last_refusal, stage="handshake", side="client")

    def tls_established_client(self, data):
        self.tls_compat.successful_inspection(data)

    def responseheaders(self, flow):
        if ctx.options.pureline_http3_mode == "tcp" and flow.response is not None:
            if "alt-svc" in flow.response.headers:
                self.counts["alt_svc_cleared"] += 1
            # 'clear' invalidates previously cached alternatives as defined by
            # RFC7838. Omitting the header alone does not clear old cache state.
            flow.response.headers["Alt-Svc"] = "clear"

    def _observe_dns(self, flow):
        """Bind listed names to addresses the server itself just resolved."""
        question = getattr(flow.request, "question", None)
        if question is None or question.type not in (types.A, types.AAAA):
            return
        # Only the tunnel's own resolver is trusted. An answer from a resolver
        # chosen on the device could bind an approved name to any address.
        if getattr(flow.server_conn, "address", None) == TUNNEL_DNS:
            addresses = []
            for record in flow.response.answers:
                if record.type in (types.A, types.AAAA):
                    try:
                        addresses.append(str(ipaddress.ip_address(record.data)))
                    except ValueError:
                        pass
            self.tls_compat.observe(question.name, addresses)
        else:
            self.tls_compat.request_resolve(question.name)

    def dns_response(self, flow):
        response = flow.response
        if response is None:
            return
        self._observe_dns(flow)
        changed = False
        https_seen = False
        for field in ("answers", "additionals"):
            records = getattr(response, field, [])
            kept = []
            for record in records:
                if record.type == types.AAAA and ctx.options.pureline_ipv6_dns == "blocked":
                    self.counts["ipv6_dns_answer_removed"] += 1
                    changed = True
                    continue
                if record.type == types.HTTPS and ctx.options.pureline_http3_mode == "tcp":
                    https_seen = True
                    # Native mitmproxy strips h3 ALPN when http3=false. Check
                    # the remaining SVCB parameters as well: an H3-only record
                    # with no-default-alpn is unusable, so remove that record.
                    try:
                        svc = https_records.unpack(record.data)
                        alpns = record.https_alpn
                        remaining = tuple(a for a in (alpns or ()) if a != b"h3" and not a.startswith(b"h3-"))
                        mandatory = svc.params.get(0, b"")
                        if len(mandatory) % 2:
                            raise ValueError("invalid mandatory list")
                        missing_required = any(int.from_bytes(mandatory[i:i+2], "big") not in svc.params
                                               for i in range(0, len(mandatory), 2))
                        if missing_required or (b"\x00\x01" in [mandatory[i:i+2] for i in range(0, len(mandatory), 2)] and not remaining):
                            self.counts["unusable_https_record_removed"] += 1
                            changed = True
                            continue
                        if 2 in svc.params and not remaining:  # no-default-alpn
                            self.counts["unusable_https_record_removed"] += 1
                            changed = True
                            continue
                        if alpns is not None and remaining != alpns:
                            record.https_alpn = remaining or None
                            self.counts["h3_dns_advertisement_removed"] += 1
                            changed = True
                    except (ValueError, IndexError, KeyError, struct.error):
                        # A malformed HTTPS record is not a valid advertisement.
                        self.counts["invalid_https_record_removed"] += 1
                        changed = True
                        continue
                kept.append(record)
            setattr(response, field, kept)
        if changed or https_seen:
            # mitmproxy 12.2.3 stores the three DNS Z/AD/CD bits in `reserved`.
            # Native ECH/H3 processing can have changed an HTTPS record before
            # this hook. Never assert DNSSEC authentication on modified data.
            response.reserved &= ~0b010


addons = [PurelineNetworkPolicy()]
