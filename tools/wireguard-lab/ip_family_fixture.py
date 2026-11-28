"""Fixed synthetic network fixtures only, loaded in an isolated network namespace."""
from collections import Counter
from ipaddress import IPv4Address, IPv6Address
import json
import os
from pathlib import Path
from mitmproxy import ctx, dns, http
from mitmproxy.net.dns import types
from network_policy import PurelineNetworkPolicy
from wireguard_lifecycle import PurelineWireGuardLifecycle

policy = PurelineNetworkPolicy()


class Fixture:
    def __init__(self):
        self.counts = Counter()
        self.active_tcp = set()
        self.active_udp = set()

    def snapshot(self):
        target = Path(os.environ["PURELINE_IP_AUDIT_COUNTERS"])
        temporary = target.with_suffix(".new")
        temporary.write_text(json.dumps({"fixture": dict(self.counts), "policy": dict(policy.counts),
                                         "active_tcp_clients": len(self.active_tcp),
                                         "active_udp_clients": len(self.active_udp)}))
        temporary.replace(target)

    def running(self):
        self.snapshot()

    def client_connected(self, client):
        (self.active_tcp if client.transport_protocol == "tcp" else self.active_udp).add(client.id)
        self.snapshot()

    def client_disconnected(self, client):
        self.active_tcp.discard(client.id)
        self.active_udp.discard(client.id)
        self.snapshot()

    def requestheaders(self, flow):
        if flow.request.path != "/probe":
            flow.response = http.Response.make(404, b"synthetic fixture only")
            return
        destination = flow.server_conn.address
        family = "ipv6" if destination and ":" in destination[0] else "ipv4"
        self.counts["http_" + family] += 1
        flow.response = http.Response.make(200, b"PURELINE_SYNTHETIC_NETWORK_OK", {"content-type": "text/plain", "cache-control": "no-store"})

    def dns_request(self, flow):
        answers = []
        for question in flow.request.questions:
            name = question.name.rstrip(".").lower()
            if name not in {"dual.pureline.invalid", "v6.pureline.invalid"}:
                continue
            if question.type == types.A and name.startswith("dual."):
                answers.append(dns.ResourceRecord.A(question.name, IPv4Address("192.0.2.1"), ttl=0))
            if question.type == types.AAAA:
                answers.append(dns.ResourceRecord.AAAA(question.name, IPv6Address("2001:db8:189::1"), ttl=0))
        self.counts["dns_queries"] += 1
        flow.response = flow.request.succeed(answers)

    def done(self):
        self.snapshot()


addons = [Fixture()]
if os.environ.get("PURELINE_IP_AUDIT_STRICT") == "1":
    addons.append(policy)

if os.environ.get("PURELINE_IP_AUDIT_SHUTDOWN") == "1":
    addons.append(PurelineWireGuardLifecycle())
