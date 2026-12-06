"""Central, reviewed TLS compatibility policy and dynamic adaptive cache.

No browsing records are written to disk. Opaque routing is deliberately not a
content verdict. Only exact, configured host names, original TCP/443 TLS
ClientHello and a current public DNS binding can qualify. Failures never
authorize an unknown destination, and unverified external sources can never
modify policy automatically.
"""
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
import ipaddress
import json
import os
import re
import socket
import stat
import sys
import threading
import time

HOST_RE = re.compile(
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:[.][a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\Z"
)
SERVICE_ID_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\Z")
MODES = frozenset(("opaque", "adaptive", "inspect", "deny"))
REASONS = frozenset(("unknown_ca", "certificate_rejected"))
MAX_HOSTS = 128
MAX_SERVICES = 32
MAX_POLICY_BYTES = 65536
MAX_CACHE = 512
FAIL_WINDOW = 120
CACHE_TTL = 600
DNS_TTL = 180


def host_name(value):
    if not isinstance(value, str) or len(value) > 254:
        return ""
    name = value.rstrip(".").lower()
    if not HOST_RE.fullmatch(name):
        return ""
    try:
        ipaddress.ip_address(name)
        return ""
    except ValueError:
        pass
    tld = name.rsplit(".", 1)[-1]
    if tld.isdigit():
        return ""
    return name


def public_ip(value):
    try:
        ip = ipaddress.ip_address(value)
        return ip if ip.is_global and not ip.is_multicast and not ip.is_unspecified else None
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True)
class Policy:
    revision: int
    rules: dict
    source: str = ""
    service_ids: tuple = ()

    def mode(self, host):
        return self.rules.get(host_name(host), "inspect")

    @property
    def route_hosts(self):
        return frozenset(h for h, m in self.rules.items() if m in {"opaque", "adaptive", "deny"})

    @property
    def dns_hosts(self):
        return frozenset(h for h, m in self.rules.items() if m in {"opaque", "adaptive"})

    @property
    def patterns(self):
        names = sorted(self.route_hosts)
        return ("^(?:" + "|".join(h.replace(".", "[.]") for h in names) + "):443$",) if names else ()

    @property
    def counts(self):
        return {m: sum(v == m for v in self.rules.values()) for m in sorted(MODES)}


def parse_policy(data):
    if not isinstance(data, dict) or data.get("schema") != 2 or type(data.get("revision")) is not int or data["revision"] < 1:
        raise ValueError("invalid compatibility policy version")
    source = data.get("source")
    if not isinstance(source, str) or not source.strip() or len(source) > 512:
        raise ValueError("policy source provenance required")
    groups = data.get("services")
    if not isinstance(groups, list) or not 1 <= len(groups) <= MAX_SERVICES:
        raise ValueError("invalid services")
    rules = {}
    seen_services = []
    seen_service_set = set()
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("invalid service")
        sid = group.get("id")
        if not isinstance(sid, str) or not SERVICE_ID_RE.fullmatch(sid) or sid in seen_service_set:
            raise ValueError("unique valid service id required")
        seen_service_set.add(sid)
        seen_services.append(sid)
        group_rules = group.get("rules")
        if not isinstance(group_rules, list) or not group_rules:
            raise ValueError("non-empty service rules required")
        for row in group_rules:
            if not isinstance(row, dict) or row.get("mode") not in MODES:
                raise ValueError("invalid mode")
            h = row.get("host")
            if not h or host_name(h) != h or h in rules:
                raise ValueError("exact unique hostname required")
            rules[h] = row["mode"]
    if len(rules) > MAX_HOSTS:
        raise ValueError("too many hosts")
    return Policy(data["revision"], rules, source=source.strip(), service_ids=tuple(seen_services))


def read_policy(path, root_owned=False):
    path = Path(path)
    if root_owned:
        parent = path.parent
        if parent.is_symlink() or parent.stat().st_uid != 0 or parent.stat().st_mode & 0o022:
            raise ValueError("untrusted policy directory")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_POLICY_BYTES:
            raise ValueError("invalid policy file")
        if root_owned and (info.st_uid != 0 or info.st_mode & 0o022):
            raise ValueError("untrusted policy owner")
        with os.fdopen(fd, "rb", closefd=False) as f:
            raw = f.read(MAX_POLICY_BYTES + 1)
        if len(raw) > MAX_POLICY_BYTES:
            raise ValueError("oversized policy")
        return parse_policy(json.loads(raw))
    finally:
        os.close(fd)


class TLSCompatibility:
    def __init__(self, config, clock=time.monotonic, resolver=None, root_owned=False):
        self.config_path = Path(config)
        self.clock = clock
        self.resolve = resolver or self.system_resolve
        self.policy = read_policy(self.config_path, root_owned=root_owned)
        self.previous_policy = None
        self.lock = threading.RLock()
        self.addresses = {}
        self.pending = OrderedDict()
        self.cache = OrderedDict()
        self.stop_event = threading.Event()
        self.wakeup = threading.Event()
        self.worker = None

    @staticmethod
    def system_resolve(host):
        return {r[4][0] for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}

    @property
    def patterns(self):
        return self.policy.patterns

    def refresh(self):
        policy = self.policy
        fresh = {}
        for host in policy.dns_hosts:
            if self.stop_event.is_set():
                return
            try:
                ips = frozenset(ip for x in self.resolve(host) if (ip := public_ip(x)) is not None)
                if ips:
                    fresh[host] = (self.clock() + DNS_TTL, ips)
            except (OSError, ValueError, TypeError):
                pass
        with self.lock:
            if policy is not self.policy:
                return
            now = self.clock()
            # Keep a bounded previous public DNS answer through brief resolver outages.
            prior = {h: v for h, v in self.addresses.items() if h in policy.dns_hosts and v[0] > now}
            prior.update(fresh)
            self.addresses = prior

    def start(self):
        self.refresh()

        def loop():
            while not self.stop_event.is_set():
                self.wakeup.wait(30)
                self.wakeup.clear()
                if not self.stop_event.is_set():
                    self.refresh()

        self.worker = threading.Thread(target=loop, daemon=True, name="pureline-compatibility-dns")
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        self.wakeup.set()

    def install(self, policy):
        if not isinstance(policy, Policy):
            raise TypeError("Policy instance required")
        with self.lock:
            if policy.revision <= self.policy.revision:
                return False
            self.previous_policy = self.policy
            self.policy = policy
            self.pending.clear()
            self.cache.clear()
            self.addresses = {h: v for h, v in self.addresses.items() if h in policy.dns_hosts}
        self.wakeup.set()
        return True

    def reload_from_file(self, path=None, root_owned=True):
        """Reload a reviewed local policy file. Never accepts unverified external sources."""
        new_policy = read_policy(path or self.config_path, root_owned=root_owned)
        return self.install(new_policy)

    def rollback(self):
        """Restore the immediately preceding verified policy and clear adaptive state."""
        with self.lock:
            if self.previous_policy is None:
                return False
            self.policy, self.previous_policy = self.previous_policy, None
            self.pending.clear()
            self.cache.clear()
            self.addresses = {h: v for h, v in self.addresses.items() if h in self.policy.dns_hosts}
        self.wakeup.set()
        return True

    def snapshot(self):
        with self.lock:
            self.prune()
            now = self.clock()
            resolved = sum(1 for h, v in self.addresses.items() if h in self.policy.dns_hosts and v[0] > now and v[1])
            return {
                "revision": self.policy.revision,
                **self.policy.counts,
                "adaptive_cache_entries": len(self.cache),
                "adaptive_pending_entries": len(self.pending),
                "dns_resolved_hosts": resolved,
            }

    def prune(self):
        now = self.clock()
        for k, v in list(self.pending.items()):
            if v[0] <= now:
                self.pending.pop(k, None)
        for k, v in list(self.cache.items()):
            if v <= now:
                self.cache.pop(k, None)

    def target_key(self, context, host):
        """Validate destination and return an ephemeral per-client key."""
        try:
            client, server = context.client, context.server
            if client.transport_protocol != "tcp" or not server.address or server.address[1] != 443:
                return None
            mode = self.policy.mode(host)
            if mode not in ("opaque", "adaptive"):
                return None
            now = self.clock()
            entry = self.addresses.get(host)
            if not entry or entry[0] <= now or not entry[1]:
                return None
            ips = entry[1]
            dst = server.address[0].lower().rstrip(".")
            if dst != host and public_ip(dst) not in ips:
                return None
            peer = getattr(server, "peername", None)
            if peer and public_ip(peer[0]) not in ips:
                return None
            client_peer = getattr(client, "peername", None)
            if not client_peer:
                return None
            # Scope adaptive decisions to the current device source and destination.
            source = str(ipaddress.ip_address(client_peer[0]))
            return (host, dst, source)
        except (ValueError, TypeError, AttributeError, IndexError):
            return None

    def decision(self, context, host):
        with self.lock:
            mode = self.policy.mode(host)
            if mode == "deny":
                return "deny"
            if mode == "inspect":
                return "inspect"
            key = self.target_key(context, host)
            if key is None:
                return "deny"
            if mode == "opaque":
                return "opaque"
            self.prune()
            if key in self.cache:
                self.cache.move_to_end(key)
                return "adaptive_opaque"
            return "inspect"

    def failure(self, data, category):
        # Only actual downstream certificate alerts, never timeouts or upstream errors.
        if category not in REASONS:
            return False
        conn, context = data.conn, data.context
        if conn is not context.client or getattr(data, "is_dtls", False) or getattr(conn, "tls_established", False):
            return False
        host = host_name(getattr(conn, "sni", None))
        with self.lock:
            if self.policy.mode(host) != "adaptive":
                return False
            key = self.target_key(context, host)
            if key is None:
                return False
            self.prune()
            if key in self.cache:
                return False
            now = self.clock()
            cid = str(getattr(conn, "id", ""))
            if not cid:
                return False
            expires, ids = self.pending.get(key, (now + FAIL_WINDOW, ()))
            if cid in ids:
                return False
            ids = ids + (cid,)
            if len(ids) >= 2:
                self.pending.pop(key, None)
                self.cache[key] = now + CACHE_TTL
                self.cache.move_to_end(key)
                while len(self.cache) > MAX_CACHE:
                    self.cache.popitem(last=False)
                return True
            self.pending[key] = (expires, ids)
            self.pending.move_to_end(key)
            while len(self.pending) > MAX_CACHE:
                self.pending.popitem(last=False)
            return False

    def successful_inspection(self, data):
        conn, context = data.conn, data.context
        host = host_name(getattr(conn, "sni", None))
        with self.lock:
            key = self.target_key(context, host)
            if key is not None:
                self.pending.pop(key, None)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "tls-compatibility.json"
    pol = read_policy(target)
    print(json.dumps({
        "valid": True,
        "revision": pol.revision,
        "services": list(pol.service_ids),
        "counts": pol.counts,
        "total_hosts": len(pol.rules),
    }, sort_keys=True))
