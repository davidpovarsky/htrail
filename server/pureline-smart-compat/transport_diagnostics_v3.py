"""Bounded transport diagnostics. Persist enums/counts only, never connection data.

TLS alerts cannot distinguish certificate pinning from other client trust policy.
All error text is consumed in memory and reduced to a fixed category. Per-process
epochs and minute buckets distinguish a test-window delta from lifetime counts.
"""
from __future__ import annotations

import asyncio
from collections import Counter, OrderedDict, deque
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import time
import uuid

ALERTS = {
    40: "handshake_failure", 42: "certificate_rejected", 43: "certificate_unsupported",
    44: "certificate_revoked", 45: "certificate_expired", 46: "certificate_rejected",
    48: "unknown_ca", 49: "access_denied", 50: "decode_error", 51: "decrypt_error",
    70: "protocol_version", 71: "insufficient_security", 80: "internal_error",
    112: "unrecognized_name", 116: "certificate_required", 120: "alpn_mismatch",
}
CATEGORIES = frozenset(ALERTS.values()) | {
    "certificate_verification", "hostname_mismatch", "self_signed", "signature_or_cipher",
    "timeout", "reset", "connection_closed", "network_unreachable", "local_capacity",
    "local_body_limit", "local_deadline", "local_cancel", "quic_protocol", "quic_untrusted_root",
    "client_disconnected", "other",
}


def error_category(value):
    """Never return any substring of an untrusted error message."""
    text = str(value or "").lower()[:8192]
    # Many pinned apps drop the connection without a TLS alert. Checked first
    # because the message embeds a host name that could match a later pattern.
    if "client disconnected during the handshake" in text:
        return "client_disconnected"
    if "quic_cert_root_not_known" in text:
        return "quic_untrusted_root"
    # QUIC CRYPTO_ERROR is 0x100 + TLS alert. mitmproxy 12.2.3 serializes
    # unknown numeric codes as 'unknown error (0x...)'. Decode only this form.
    match = re.search(r"unknown error \(0x([0-9a-f]{1,4})\)", text)
    if match:
        code = int(match.group(1), 16)
        if 0x100 <= code <= 0x1ff:
            return ALERTS.get(code - 0x100, "quic_protocol")
    checks = (
        ("local_capacity", r"pureline.*capacity|pureline.*admission"),
        ("local_body_limit", r"pureline-image-body-limit"),
        ("local_deadline", r"pureline-image-body-timeout|pureline.*deadline"),
        ("local_cancel", r"connection killed|flow killed|cancelled|canceled"),
        ("unknown_ca", r"unknown[ _]ca"),
        ("hostname_mismatch", r"hostname mismatch|ip address mismatch|does not match|not valid for"),
        ("certificate_expired", r"certificate.*expired"),
        ("self_signed", r"self.signed"),
        ("certificate_verification", r"certificate.verify|certificate verification|unable to get.*issuer|unable to verify"),
        ("certificate_rejected", r"bad[ _]certificate|certificate[ _]unknown|certificate rejected"),
        ("certificate_unsupported", r"unsupported[ _]certificate"),
        ("alpn_mismatch", r"no.application.protocol|alpn"),
        ("protocol_version", r"unsupported.protocol|protocol.version|version.negotiation"),
        ("signature_or_cipher", r"signature.algorithm|no.shared.cipher|cipher.mismatch"),
        ("handshake_failure", r"handshake.fail"),
        ("timeout", r"timed? ?out|timeout|deadline|idle timeout"),
        ("reset", r"reset|broken pipe"),
        ("connection_closed", r"eof|closed|close notify"),
        ("network_unreachable", r"unreachable|refused|no route"),
        ("quic_protocol", r"quic|h3_|transport_parameter|flow_control_error|protocol_violation"),
    )
    for category, pattern in checks:
        if re.search(pattern, text):
            return category
    return "other"


def transport_of(conn, data=None):
    if (data is not None and type(data).__name__ == "QuicTlsData") or getattr(conn, "tls_version", None) == "QUICv1":
        return "quic"
    value = getattr(conn, "transport_protocol", None)
    return value if value in {"tcp", "udp"} else "unknown"


def protocol_of(conn):
    value = getattr(conn, "alpn", None)
    return {b"h3": "h3", b"h2": "h2", b"http/1.1": "http1", b"http/1.0": "http1"}.get(value, "unknown")


def family_of(conn):
    address = getattr(conn, "peername", None) or getattr(conn, "address", None)
    if address:
        try:
            return "ipv%d" % ipaddress.ip_address(address[0]).version
        except (ValueError, TypeError):
            pass
    return "unknown"


def latency_bucket(seconds):
    if not isinstance(seconds, (int, float)) or seconds < 0:
        return "unknown"
    ms = seconds * 1000
    for boundary in (10, 50, 100, 250, 500, 1000, 3000, 10000):
        if ms <= boundary:
            return "le_%dms" % boundary
    return "gt_10000ms"


class TransportDiagnostics:
    def __init__(self, target=None, clock=time.time, monotonic=time.monotonic):
        self.target = Path(target or os.environ.get("PURELINE_TRANSPORT_DIAGNOSTICS_PATH",
                           "/srv/pureline-poc/diagnostics/transport-path-diagnostics-v3.json"))
        self.clock, self.monotonic = clock, monotonic
        self.pid, self.epoch_id = os.getpid(), uuid.uuid4().hex
        self.started = self.clock()
        self.lifecycle = "starting"
        self.counts = Counter()
        self.minute_buckets = OrderedDict()
        self.recent = deque(maxlen=64)
        self.connections = OrderedDict()  # In-memory opaque IDs only; never persisted.
        self.last_written = 0.0
        self.flush_task = None

    def running(self):
        self.lifecycle = "running"
        self._flush()
        try:
            self.flush_task = asyncio.get_running_loop().create_task(self._periodic_flush())
        except RuntimeError:
            pass

    async def _periodic_flush(self):
        while True:
            await asyncio.sleep(3)
            self._flush()

    def mark(self, event, *, side="none", transport="unknown", stage="none", category="none",
             protocol="unknown", family="unknown", duration="none"):
        # Only call with constants or outputs of the enum reducers above.
        key = "|".join((event, side, transport, stage, category, protocol, family, duration))
        self.counts[key] += 1
        minute = int(self.clock() // 60) * 60
        self.minute_buckets.setdefault(minute, Counter())[key] += 1
        while self.minute_buckets and (next(iter(self.minute_buckets)) < minute - 59 * 60 or len(self.minute_buckets) > 60):
            self.minute_buckets.popitem(last=False)
        if "failed" in event or "error" in event:
            self.recent.append({"utc": self._iso(self.clock()), "event": event, "side": side,
                                "transport": transport, "stage": stage, "category": category,
                                "protocol": protocol})
        if self.monotonic() - self.last_written >= 3:
            self._flush()

    @staticmethod
    def _iso(timestamp):
        return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds")

    def _tls(self, data, side, failed):
        conn = data.conn
        start, end = getattr(conn, "timestamp_start", None), getattr(conn, "timestamp_tls_setup", None)
        if failed and isinstance(start, (float, int)):
            end = self.clock()
        elapsed = end - start if isinstance(start, (float, int)) and isinstance(end, (float, int)) else None
        self.mark("tls_failed" if failed else "tls_established", side=side,
                  transport=transport_of(conn, data), stage="handshake",
                  category=error_category(getattr(conn, "error", None)) if failed else "none",
                  protocol=protocol_of(conn), family=family_of(conn), duration=latency_bucket(elapsed))

    def tls_established_client(self, data): self._tls(data, "client", False)
    def tls_established_server(self, data): self._tls(data, "upstream", False)
    def tls_failed_client(self, data): self._tls(data, "client", True)
    def tls_failed_server(self, data): self._tls(data, "upstream", True)

    def quic_start_client(self, data):
        self.mark("quic_started", side="client", transport="quic", stage="handshake")

    def quic_start_server(self, data):
        self.mark("quic_started", side="upstream", transport="quic", stage="handshake")

    def dns_request(self, flow):
        self.mark("dns_query", protocol="dns", transport=transport_of(flow.client_conn))

    def dns_response(self, flow):
        code = getattr(getattr(flow, "response", None), "response_code", None)
        self.mark("dns_response", protocol="dns", category="ok" if code == 0 else "nonzero",
                  transport=transport_of(flow.client_conn))

    def dns_error(self, flow):
        self.mark("dns_error", protocol="dns", category=error_category(getattr(flow, "error", None)))

    def request(self, flow):
        conn = flow.client_conn
        self.mark("http_request", transport=transport_of(conn), protocol=self._http_protocol(flow),
                  stage="request", family=family_of(conn))

    @staticmethod
    def _http_protocol(flow):
        version = getattr(getattr(flow, "request", None), "http_version", "")
        return {"HTTP/1.0": "http1", "HTTP/1.1": "http1", "HTTP/2.0": "h2", "HTTP/3": "h3", "HTTP/3.0": "h3"}.get(version, "unknown")

    def response(self, flow):
        status = getattr(getattr(flow, "response", None), "status_code", 0)
        family = "%dxx" % (status // 100) if 100 <= status < 600 else "other"
        self.mark("http_response", transport=transport_of(flow.client_conn), protocol=self._http_protocol(flow),
                  stage="response_body", category=family, family=family_of(flow.client_conn))
        conn_id = getattr(getattr(flow, "server_conn", None), "id", None)
        # Lazy mode allocates a server ID even for a local reply that never contacted a peer.
        if conn_id is not None and flow.server_conn.peername is not None:
            reused = conn_id in self.connections
            self.connections[conn_id] = self.monotonic()
            self.connections.move_to_end(conn_id)
            while len(self.connections) > 2048:
                self.connections.popitem(last=False)
            self.mark("upstream_reuse", side="upstream", category="reused" if reused else "first_response",
                      transport=transport_of(flow.server_conn), protocol=protocol_of(flow.server_conn),
                      family=family_of(flow.server_conn))

    def error(self, flow):
        response = getattr(flow, "response", None)
        stage = "response_body" if response is not None else "request"
        self.mark("http_error", transport=transport_of(flow.client_conn), protocol=self._http_protocol(flow),
                  stage=stage, category=error_category(getattr(getattr(flow, "error", None), "msg", None)))

    def server_connect_error(self, data):
        self.mark("connect_error", side="upstream", stage="connect", transport=transport_of(data.server),
                  category=error_category(getattr(data.server, "error", None)), family=family_of(data.server))

    def _flush(self):
        temp = self.target.with_name(self.target.name + "." + self.epoch_id + ".tmp")
        try:
            self.target.parent.mkdir(parents=True, exist_ok=True)
            if self.target.exists():
                try:
                    current = json.loads(self.target.read_text())
                    if (isinstance(current, dict) and current.get("epoch_id") != self.epoch_id
                            and current.get("started_unix", 0) > self.started):
                        return
                except (ValueError, OSError, TypeError):
                    pass
            payload = {"schema": 3, "pid": self.pid, "epoch_id": self.epoch_id, "lifecycle": self.lifecycle,
                       "started_unix": self.started, "started_utc": self._iso(self.started),
                       "updated_utc": self._iso(self.clock()), "counter_scope": "process_lifetime",
                       "key_fields": ["event", "side", "transport", "stage", "category", "protocol", "family", "duration"],
                       "counts": dict(sorted(self.counts.items())),
                       "minute_buckets": [{"start_unix": key, "counts": dict(sorted(value.items()))}
                                          for key, value in self.minute_buckets.items()],
                       "recent_errors": list(self.recent),
                       "trust_note": "client certificate rejection alone does not prove missing CA or pinning"}
            descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, "w") as output:
                json.dump(payload, output, sort_keys=True)
                output.write("\n")
            os.replace(temp, self.target)
            self.last_written = self.monotonic()
        except OSError:
            pass
        finally:
            try: temp.unlink(missing_ok=True)
            except OSError: pass

    def done(self):
        if self.flush_task is not None:
            self.flush_task.cancel()
        self.lifecycle = "stopped"
        self._flush()


addons = [TransportDiagnostics()]
