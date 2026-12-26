"""Central, reviewed TLS compatibility policy and dynamic adaptive cache.

No browsing records are written to disk. Opaque routing is deliberately not a
content verdict. Only configured host names or reviewed domain suffixes, original
TCP/443 TLS ClientHello and a current public DNS binding can qualify. Failures
never authorize an unknown destination, and unverified external sources can never
modify policy automatically. The Cloudflare "Do Not Inspect" snapshot is reviewed,
ships inside the release and can only add adaptive entries: such a host is still
inspected until this device's own app rejects the certificate.
"""
from collections import Counter, OrderedDict
from dataclasses import dataclass, field, replace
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
# A silent disconnect is weaker evidence than a TLS alert (browsers also drop
# spare connections), so it needs more repeats.
DISCONNECT = "client_disconnected"
FAILURES_REQUIRED = {"unknown_ca": 2, "certificate_rejected": 2, DISCONNECT: 3}
# A browser that opened the same address earlier used to block an app's silent refusals for a
# day (Gemini never connected). This many in a row, with no success between, count anyway.
DISCONNECTS_AFTER_SUCCESS = 5
MAX_HOSTS = 1024
MAX_SERVICES = 64
MAX_POLICY_BYTES = 131072
MAX_CACHE = 512
MAX_OBSERVED = 1024
MAX_ADDRESSES = 32
MAX_RESOLVE_QUEUE = 64
FAIL_WINDOW = 120
# A day, so a pinned app does not have to fail again after every short pause.
CACHE_TTL = 86400
SUCCESS_TTL = 86400
DNS_TTL = 180
# iOS may keep using an address well after its DNS answer.
OBSERVED_TTL = 3600
# Shared hosting: a suffix rule here would cover unrelated sites and images.
# Protocols the filter cannot read at all, opened only by the owner's decision.
# "raw" is chat traffic that is neither TLS nor HTTP; "mail" is IMAP, POP and SMTP.
STREAM_PORTS = {"raw": frozenset((80, 443, 5222)), "mail": frozenset((143, 465, 587, 993, 995))}
SHARED_DOMAINS = frozenset((
    "akadns.net", "akamai.net", "akamaiedge.net", "akamaihd.net", "amazonaws.com",
    "appspot.com", "azureedge.net", "azurefd.net", "cloudflare.com", "cloudfront.net",
    "edgekey.net", "fastly.net", "ggpht.com", "google.com", "googleapis.com",
    "googleusercontent.com", "googlevideo.com", "gstatic.com", "imgix.net",
    "trafficmanager.net", "windows.net", "co.uk", "com.au", "co.il", "co.jp", "com.br",
))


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


def company(host):
    """Coarse on purpose: enough to see whose app is refused, not what was visited."""
    end = ".".join(host.split(".")[-2:])
    if end in ("apple.com", "icloud.com", "icloud-content.com", "mzstatic.com", "cdn-apple.com", "apple-cloudkit.com"):
        return "apple"
    if end in ("google.com", "googleapis.com", "gstatic.com", "googleusercontent.com", "youtube.com"):
        return "google"
    return "other"


def public_ip(value):
    try:
        ip = ipaddress.ip_address(value)
        return ip if ip.is_global and not ip.is_multicast and not ip.is_unspecified else None
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True)
class Stream:
    kind: str
    ports: frozenset
    hosts: frozenset = frozenset()
    networks: tuple = ()


@dataclass(frozen=True)
class Policy:
    revision: int
    rules: dict
    source: str = ""
    service_ids: tuple = ()
    suffixes: dict = field(default_factory=dict)
    # Parent domain -> required ending of the one label before it. Adaptive only.
    label_endings: dict = field(default_factory=dict)
    streams: tuple = ()

    def mode(self, host):
        name = host_name(host)
        if name in self.rules:
            return self.rules[name]
        label, _, parent = name.partition(".")
        ending = self.label_endings.get(parent)
        if ending and label.endswith(ending) and label != ending:
            return "adaptive"
        # The most specific reviewed suffix wins, on whole labels only.
        while name:
            if name in self.suffixes:
                return self.suffixes[name]
            name = name.partition(".")[2]
        return "inspect"

    @property
    def route_hosts(self):
        return frozenset(h for h, m in self.rules.items() if m in {"opaque", "adaptive", "deny"})

    @property
    def stream_hosts(self):
        return frozenset(h for s in self.streams for h in s.hosts)

    @property
    def dns_hosts(self):
        return self.stream_hosts | {h for h, m in self.rules.items() if m in {"opaque", "adaptive"}}

    def names_exactly(self, host):
        """One reviewed app address, not a whole family that may also carry pictures."""
        label, _, parent = host.partition(".")
        ending = self.label_endings.get(parent)
        return host in self.rules or bool(ending and label.endswith(ending) and label != ending)

    def needs_address(self, host):
        return self.mode(host) in ("opaque", "adaptive") or host in self.stream_hosts

    @property
    def patterns(self):
        names = sorted(self.route_hosts)
        return ("^(?:" + "|".join(h.replace(".", "[.]") for h in names) + "):443$",) if names else ()

    @property
    def counts(self):
        counts = {m: sum(v == m for r in (self.rules, self.suffixes) for v in r.values())
                  for m in sorted(MODES)}
        counts["adaptive"] += len(self.label_endings)
        return counts


def suffix_name(value):
    if not value or host_name(value) != value or value in SHARED_DOMAINS:
        raise ValueError("reviewed non-shared domain suffix required")
    return value


def parse_streams(rows):
    streams = []
    for row in rows:
        kind = row.get("kind") if isinstance(row, dict) else None
        ports, hosts, nets = (row.get(k, []) for k in ("ports", "hosts", "networks")) if kind in STREAM_PORTS else ((), (), ())
        if (not ports or not set(ports) <= STREAM_PORTS[kind] or not (hosts or nets)
                or not SERVICE_ID_RE.fullmatch(str(row.get("id")))
                or any(not h or host_name(h) != h for h in hosts)):
            raise ValueError("invalid stream")
        nets = tuple(ipaddress.ip_network(n) for n in nets)
        # Only a service's own published ranges, never a large part of the internet.
        if any(not n.is_global or n.prefixlen < (20 if n.version == 4 else 32) for n in nets):
            raise ValueError("stream network too wide")
        streams.append(Stream(kind, frozenset(ports), frozenset(hosts), nets))
    return tuple(streams)


def parse_policy(data):
    if not isinstance(data, dict) or data.get("schema") not in (2, 3, 4, 5) or type(data.get("revision")) is not int or data["revision"] < 1:
        raise ValueError("invalid compatibility policy version")
    source = data.get("source")
    if not isinstance(source, str) or not source.strip() or len(source) > 512:
        raise ValueError("policy source provenance required")
    groups = data.get("services")
    if not isinstance(groups, list) or not 1 <= len(groups) <= MAX_SERVICES:
        raise ValueError("invalid services")
    rules = {}
    suffixes = {}
    label_endings = {}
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
            if "suffix" in row:
                if data["schema"] < 3 or "host" in row or row["suffix"] in suffixes:
                    raise ValueError("unique schema 3 suffix required")
                suffixes[suffix_name(row["suffix"])] = row["mode"]
                continue
            if "label_ending" in row:
                # For one owner's app backends on a domain too shared for a suffix rule.
                ending, parent = row["label_ending"], row.get("parent")
                if (data["schema"] < 4 or "host" in row or row["mode"] != "adaptive"
                        or not isinstance(ending, str) or not re.fullmatch(r"-[a-z0-9]{2,16}", ending)
                        or not parent or host_name(parent) != parent or parent in label_endings):
                    raise ValueError("unique schema 4 adaptive label ending required")
                label_endings[parent] = ending
                continue
            h = row.get("host")
            if not h or host_name(h) != h or h in rules:
                raise ValueError("exact unique hostname required")
            rules[h] = row["mode"]
    if "streams" in data and data["schema"] < 5:
        raise ValueError("schema 5 streams required")
    streams = parse_streams(data.get("streams", []))
    if len(rules) + len(suffixes) + sum(len(s.hosts) for s in streams) > MAX_HOSTS:
        raise ValueError("too many hosts")
    return Policy(data["revision"], rules, source=source.strip(),
                  service_ids=tuple(seen_services), suffixes=suffixes,
                  label_endings=label_endings, streams=streams)


def merge_catalog(policy, data):
    """Add the reviewed Cloudflare snapshot. It can only ever add adaptive rules."""
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("apps"), list):
        raise ValueError("invalid compatibility catalog")
    suffixes = dict(policy.suffixes)
    for app in data["apps"]:
        if not isinstance(app, dict) or type(app.get("id")) is not int or not app.get("domains"):
            raise ValueError("invalid catalog application")
        for domain in app["domains"]:
            suffix_name(domain)
            # The curated file wins, so the catalog cannot loosen or tighten it.
            if policy.mode(domain) == "inspect":
                suffixes.setdefault(domain, "adaptive")
    if len(policy.rules) + len(suffixes) > MAX_HOSTS:
        raise ValueError("too many hosts")
    return replace(policy, suffixes=suffixes)


def read_policy(path, root_owned=False, catalog=None):
    policy = parse_policy(read_json(path, root_owned))
    return policy if catalog is None else merge_catalog(policy, read_json(catalog, root_owned))


def read_json(path, root_owned=False):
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
        return json.loads(raw)
    finally:
        os.close(fd)


class TLSCompatibility:
    def __init__(self, config, clock=time.monotonic, resolver=None, root_owned=False, catalog=None):
        self.config_path = Path(config)
        self.catalog_path = Path(catalog) if catalog else None
        self.clock = clock
        self.resolve = resolver or self.system_resolve
        self.policy = read_policy(self.config_path, root_owned=root_owned, catalog=self.catalog_path)
        self.previous_policy = None
        self.lock = threading.RLock()
        self.addresses = {}
        self.pending = OrderedDict()
        self.cache = OrderedDict()
        self.succeeded = OrderedDict()
        # Why refusals did not open an address: fixed reasons and a company, never a host name.
        self.refusals = Counter()
        self.last_refusal = None
        self.observed = OrderedDict()
        self.resolve_queue = OrderedDict()
        self.stop_event = threading.Event()
        self.wakeup = threading.Event()
        self.worker = None
        self.refresh_due = False

    @staticmethod
    def system_resolve(host):
        return {r[4][0] for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}

    @property
    def patterns(self):
        return self.policy.patterns

    def observe(self, host, addresses):
        """Remember a server-side DNS answer for a listed name (memory only)."""
        host = host_name(host)
        ips = [ip for x in addresses if (ip := public_ip(x)) is not None]
        with self.lock:
            if not ips or not self.policy.needs_address(host):
                return False
            now = self.clock()
            expires, known = self.observed.pop(host, (0, ()))
            # CDNs rotate answers: keep the recent ones too, newest first.
            merged = dict.fromkeys(ips + (list(known) if expires > now else []))
            self.observed[host] = (now + OBSERVED_TTL, tuple(merged)[:MAX_ADDRESSES])
            while len(self.observed) > MAX_OBSERVED:
                self.observed.popitem(last=False)
            return True

    def request_resolve(self, host):
        """Resolve a listed name in the background; never blocks the proxy."""
        host = host_name(host)
        with self.lock:
            if (not self.policy.needs_address(host)
                    or len(self.resolve_queue) >= MAX_RESOLVE_QUEUE):
                return
            self.resolve_queue[host] = True
        self.wakeup.set()

    def resolve_requested(self):
        while not self.stop_event.is_set():
            with self.lock:
                if not self.resolve_queue:
                    return
                host, _ = self.resolve_queue.popitem(last=False)
            try:
                self.observe(host, self.resolve(host))
            except (OSError, ValueError, TypeError):
                pass

    def bound_addresses(self, host):
        now = self.clock()
        ips = set()
        for expires, known in (self.addresses.get(host, (0, ())), self.observed.get(host, (0, ()))):
            if expires > now:
                ips.update(known)
        return ips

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
            refreshed = time.monotonic()
            while not self.stop_event.is_set():
                self.wakeup.wait(30)
                self.wakeup.clear()
                self.resolve_requested()
                if not self.stop_event.is_set() and (
                        self.refresh_due or time.monotonic() - refreshed >= 30):
                    self.refresh_due = False
                    self.refresh()
                    refreshed = time.monotonic()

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
            self.succeeded.clear()
            self.observed.clear()
            self.addresses = {h: v for h, v in self.addresses.items() if h in policy.dns_hosts}
        self.refresh_due = True
        self.wakeup.set()
        return True

    def reload_from_file(self, path=None, root_owned=True):
        """Reload a reviewed local policy file. Never accepts unverified external sources."""
        new_policy = read_policy(path or self.config_path, root_owned=root_owned, catalog=self.catalog_path)
        return self.install(new_policy)

    def rollback(self):
        """Restore the immediately preceding verified policy and clear adaptive state."""
        with self.lock:
            if self.previous_policy is None:
                return False
            self.policy, self.previous_policy = self.previous_policy, None
            self.pending.clear()
            self.cache.clear()
            self.succeeded.clear()
            self.observed.clear()
            self.addresses = {h: v for h, v in self.addresses.items() if h in self.policy.dns_hosts}
        self.refresh_due = True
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
        for k, v in list(self.succeeded.items()):
            if v <= now:
                self.succeeded.pop(k, None)

    def target_key(self, context, host):
        """Validate destination and return an ephemeral per-client key."""
        try:
            client, server = context.client, context.server
            if client.transport_protocol != "tcp" or not server.address or server.address[1] != 443:
                return None
            mode = self.policy.mode(host)
            if mode not in ("opaque", "adaptive"):
                return None
            ips = self.bound_addresses(host)
            if not ips:
                return None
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
            # The address is checked above on every connection, not stored in the
            # key: CDNs rotate addresses and each one would need new failures.
            return (host, source)
        except (ValueError, TypeError, AttributeError, IndexError):
            return None

    def stream_allowed(self, context, kind):
        """True only for a reviewed service's own address and port."""
        try:
            address = context.server.address
            if context.client.transport_protocol != "tcp" or not address:
                return False
            ip = public_ip(address[0])
            with self.lock:
                return ip is not None and any(
                    s.kind == kind and address[1] in s.ports
                    and (any(ip in n for n in s.networks)
                         or any(ip in self.bound_addresses(h) for h in s.hosts))
                    for s in self.policy.streams)
        except (AttributeError, IndexError, TypeError):
            return False

    def decision(self, context, host):
        with self.lock:
            mode = self.policy.mode(host)
            if mode == "deny":
                return "deny"
            if mode == "inspect":
                return "inspect"
            key = self.target_key(context, host)
            if key is None:
                self.request_resolve(host)
                # Inspecting an adaptive host is the strict choice; blocking it
                # would only break a listed site after a DNS change.
                return "deny" if mode == "opaque" else "inspect"
            if mode == "opaque":
                return "opaque"
            self.prune()
            if key in self.cache:
                self.cache.move_to_end(key)
                return "adaptive_opaque"
            return "inspect"

    def refused(self, reason):
        self.last_refusal = reason
        self.refusals[reason] += 1
        return False

    def failure(self, data, category):
        self.last_refusal = None
        # Only downstream certificate rejections, never timeouts or upstream errors.
        if category not in FAILURES_REQUIRED:
            return False
        conn, context = data.conn, data.context
        if conn is not context.client or getattr(data, "is_dtls", False) or getattr(conn, "tls_established", False):
            return False
        host = host_name(getattr(conn, "sni", None))
        with self.lock:
            if self.policy.mode(host) != "adaptive":
                return self.refused("refusal_unlisted_" + company(host))
            key = self.target_key(context, host)
            if key is None:
                return self.refused("refusal_address_unknown")
            self.prune()
            if key in self.cache:
                return False
            required = FAILURES_REQUIRED[category]
            if category == DISCONNECT and key in self.succeeded:
                if not self.policy.names_exactly(host):
                    return self.refused("refusal_after_success")
                required = DISCONNECTS_AFTER_SUCCESS
            now = self.clock()
            cid = str(getattr(conn, "id", ""))
            if not cid:
                return False
            expires, ids = self.pending.get(key, (now + FAIL_WINDOW, ()))
            if cid in ids:
                return False
            ids = ids + (cid,)
            if len(ids) >= required:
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
            return self.refused("refusal_waiting_for_more")

    def successful_inspection(self, data):
        conn, context = data.conn, data.context
        host = host_name(getattr(conn, "sni", None))
        with self.lock:
            key = self.target_key(context, host)
            if key is not None:
                self.pending.pop(key, None)
                self.succeeded.pop(key, None)
                self.succeeded[key] = self.clock() + SUCCESS_TTL
                while len(self.succeeded) > MAX_CACHE:
                    self.succeeded.popitem(last=False)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "tls-compatibility.json"
    catalog = target.parent / "cloudflare-do-not-inspect.json"
    pol = read_policy(target, catalog=catalog if catalog.exists() else None)
    print(json.dumps({
        "valid": True,
        "revision": pol.revision,
        "services": list(pol.service_ids),
        "counts": pol.counts,
        "total_hosts": len(pol.rules) + len(pol.suffixes),
    }, sort_keys=True))
