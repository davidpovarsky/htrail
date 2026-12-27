"""Central, reviewed TLS compatibility policy and dynamic adaptive cache.

Only repeated unlisted refusals can enter the private review file.
Opaque routing requires a reviewed name and the original TCP/443 TLS ClientHello.
Only Apple's private-root service may substitute its own network for a current
public DNS binding. Failures never authorize an unknown destination.
Unverified external sources can never modify policy automatically.
The Cloudflare "Do Not Inspect" snapshot is reviewed,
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

from opening_store import OpeningStore, policy_id
from refusal_store import Refusals

HOST_RE = re.compile(
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:[.][a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\Z"
)
SERVICE_ID_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\Z")
MODES = frozenset(("opaque", "adaptive", "inspect", "deny"))
SYSTEM_SERVICES = frozenset((
    "apple-app-install", "apple-system-pinning", "apple-private-root", "apple-private-relay",
    "windows-update-private-root", "microsoft-sign-in", "google-app-backends",
))
# Shared sign-in and infrastructure also occur inside otherwise selectable services.
SYSTEM_ENTRIES = frozenset((
    "auth.openai.com", "auth0.openai.com", "setup.auth.openai.com", "*.login.gov.il",
    "login5.spotify.com", "accounts.spotify.com", "identity.bitwarden.com", "ims-na1.adobelogin.com",
    "login.tailscale.com", "graph.facebook.com", "api.x.com", "api.twitter.com", "api.amazon.com",
    "api.ebay.com", "api.dropboxapi.com", "app.asana.com", "*.api-m.paypal.com", "*.accounts.logme.in",
    "*.cdn.auth0.com", "api.stripe.com", "js.stripe.com", "challenges.cloudflare.com",
))
# The -pa rules also serve unrelated Google apps. Only these reviewed backends
# inherit a Gemini block. An explicit open must never grant them passthrough.
GEMINI_BACKENDS = frozenset(
    f"{label}.{parent}" for label in ("robinfrontend-pa", "proactivebackend-pa")
    for parent in ("googleapis.com", "clients6.google.com")
)
# Reporting unlisted names remains independent of adaptive routing.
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
MAX_MAIL_HISTORY = 8192
MAX_MAIL_OVERFLOW = 1024
MAIL_OVERFLOW_BUCKETS = 1024
MAIL_HISTORY_TTL = 86400
MAX_RESOLVE_QUEUE = 64
FAIL_WINDOW = 120
# A day, so a pinned app does not have to fail again after every short pause.
CACHE_TTL = 86400
SINGLE_DROP_TTL = 3600
SUCCESS_TTL = 86400
DNS_TTL = 180
# iOS may keep using an address well after its DNS answer.
OBSERVED_TTL = 3600
# Protocols the filter cannot read at all, opened only by the owner's decision.
# "raw" is chat traffic that is neither TLS nor HTTP; "mail" is IMAP, POP and SMTP.
STREAM_PORTS = {"raw": frozenset((80, 443, 5222)), "mail": frozenset((143, 465, 587, 993, 995))}
# Shared hosting: a suffix rule here would cover unrelated sites and images.
SHARED_DOMAINS = frozenset((
    "akadns.net", "akamai.net", "akamaiedge.net", "akamaihd.net", "amazonaws.com",
    "appspot.com", "azureedge.net", "azurefd.net", "cloudflare.com", "cloudflare-ech.com", "cloudfront.net",
    "edgekey.net", "fastly.net", "ggpht.com", "google.com", "googleapis.com",
    "googleusercontent.com", "googlevideo.com", "gstatic.com", "imgix.net",
    "trafficmanager.net", "windows.net", "co.uk", "com.au", "co.il", "co.jp", "com.br",
))
# Reserve names like ech.provider.com and provider-ech.com, without matching "tech".
PUBLIC_ECH = re.compile(r"(?:^|[.-])ech[0-9]*(?:[.-]|$)")

# ChatGPT file uploads rotate names even between retries.
ADAPTIVE_FAMILIES = frozenset({"oaiusercontent.com"})
APPLE_NETWORK = ipaddress.ip_network("17.0.0.0/8")


def host_name(value):
    if not isinstance(value, str) or not value.isascii() or len(value) > 254:
        return ""
    name = value.removesuffix(".").lower()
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
    if tld.startswith("0x"):
        try:
            socket.inet_aton(name)  # Also reject legacy dotted hexadecimal IPv4 literals.
            return ""
        except OSError:
            pass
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
        # Some Python versions mark site-local and mapped nonpublic addresses as global.
        if ip.version == 6 and ip.is_site_local:
            return None
        target = (ip.ipv4_mapped or ip) if ip.version == 6 else ip
        return ip if target.is_global and not target.is_multicast and not target.is_unspecified else None
    except (ValueError, TypeError):
        return None


def apple_private_destination(server):
    # Apple owns all of 17/8. Even a false SNI can only reach Apple through this fallback.
    try:
        peer = getattr(server, "peername", None)
        if peer is None and getattr(server, "connected", False):
            return False
        endpoints = (server.address,) if peer is None else (server.address, peer)
        for endpoint in endpoints:
            ip = public_ip(endpoint[0])
            if endpoint[1] != 443 or ip is None or ip not in APPLE_NETWORK:
                return False
        return True
    except (AttributeError, IndexError, TypeError):
        return False


@dataclass(frozen=True)
class Stream:
    id: str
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

    services: dict = field(default_factory=dict)
    system_domains: frozenset = frozenset()
    apps: dict = field(default_factory=dict)
    owners: dict = field(default_factory=dict)
    families: dict = field(default_factory=dict)
    additions: dict = field(default_factory=dict)
    catalog: dict = field(default_factory=dict)
    catalog_only: frozenset = frozenset()

    def mode(self, host):
        return self.match(host)[0]

    def match(self, host):
        """Return the mode and the exact reviewed entry that won."""
        name = host_name(host)
        mode, entry = self._match(name)
        if mode in ("adaptive", "opaque") and PUBLIC_ECH.search(name):
            return "inspect", None
        return mode, entry

    def _match(self, name):
        if name in self.rules:
            return self.rules[name], name
        label, _, parent = name.partition(".")
        ending = self.label_endings.get(parent)
        if ending and label.endswith(ending) and label != ending:
            return "adaptive", "*" + ending + "." + parent
        original = name
        domain = company_domain(name)
        # The most specific reviewed suffix wins, on whole labels only.
        while name:
            if name in self.suffixes:
                mode = self.suffixes[name]
                if mode == "adaptive" and domain not in ADAPTIVE_FAMILIES:
                    if original == domain or original.startswith("www.") or media_host(original):
                        return "inspect", None
                if mode == "opaque" and domain in self.families and media_host(original):
                    return "inspect", None
                return mode, "*." + name
            name = name.partition(".")[2]
        if domain in self.families or original in self.additions:
            if extension_problem(original) or original in self.stream_hosts:
                return "inspect", None
            if original in self.additions:
                return "adaptive", "catalog:" + original
            return "adaptive", "family:" + domain
        return "inspect", None

    @property
    def route_hosts(self):
        return frozenset(h for h, m in self.rules.items() if m in {"opaque", "adaptive", "deny"})

    @property
    def stream_hosts(self):
        return frozenset(h for s in self.streams for h in s.hosts)

    @property
    def dns_hosts(self):
        return self.stream_hosts | {h for h, m in self.rules.items() if m in {"opaque", "adaptive"}}

    def learning_scope(self, host, entry):
        for family in ADAPTIVE_FAMILIES:
            if family in SHARED_DOMAINS or self.suffixes.get(family) != "adaptive":
                continue
            suffix = "*." + family
            if entry == suffix or (entry == host and host.endswith("." + family)
                                   and self.owners.get(entry) == self.owners.get(suffix)):
                return suffix
        return host

    def names_exactly(self, host):
        """One reviewed app address, not a whole family that may also carry pictures."""
        label, _, parent = host.partition(".")
        ending = self.label_endings.get(parent)
        return host in self.rules or host in self.additions or bool(ending and label.endswith(ending) and label != ending)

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
    if not value or host_name(value) != value or value in SHARED_DOMAINS or PUBLIC_ECH.search(value):
        raise ValueError("reviewed non-shared domain suffix required")
    return value


def parse_streams(rows):
    streams = []
    for row in rows:
        kind = row.get("kind") if isinstance(row, dict) else None
        ports, hosts, nets = (row.get(k, []) for k in ("ports", "hosts", "networks")) if kind in STREAM_PORTS else ((), (), ())
        if (not ports or not set(ports) <= STREAM_PORTS[kind] or not (hosts or nets)
                or not isinstance(row.get("id"), str) or not SERVICE_ID_RE.fullmatch(row["id"])
                or any(s.id == row["id"] for s in streams)
                or any(not h or host_name(h) != h for h in hosts)):
            raise ValueError("invalid stream")
        nets = tuple(ipaddress.ip_network(n) for n in nets)
        # Only a service's own published ranges, never a large part of the internet.
        if any(not n.is_global or n.prefixlen < (20 if n.version == 4 else 32) for n in nets):
            raise ValueError("stream network too wide")
        streams.append(Stream(row["id"], kind, frozenset(ports), frozenset(hosts), nets))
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
    services = {}
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("invalid service")
        sid = group.get("id")
        if not isinstance(sid, str) or not SERVICE_ID_RE.fullmatch(sid) or sid in services:
            raise ValueError("unique valid service id required")
        services[sid] = []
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
                services[sid].append("*." + row["suffix"])
                suffixes[suffix_name(row["suffix"])] = row["mode"]
                continue
            if "label_ending" in row:
                # For one owner's app backends on a domain too shared for a suffix rule.
                ending, parent = row["label_ending"], row.get("parent")
                if (data["schema"] < 4 or "host" in row or row["mode"] != "adaptive"
                        or not isinstance(ending, str) or not re.fullmatch(r"-[a-z0-9]{2,16}", ending)
                        or not parent or host_name(parent) != parent or parent in label_endings):
                    raise ValueError("unique schema 4 adaptive label ending required")
                services[sid].append("*" + ending + "." + parent)
                label_endings[parent] = ending
                continue
            h = row.get("host")
            if not h or host_name(h) != h or h in rules:
                raise ValueError("exact unique hostname required")
            services[sid].append(h)
            rules[h] = row["mode"]
    if "streams" in data and data["schema"] < 5:
        raise ValueError("schema 5 streams required")
    streams = parse_streams(data.get("streams", []))
    if len(rules) + len(suffixes) + sum(len(s.hosts) for s in streams) > MAX_HOSTS:
        raise ValueError("too many hosts")
    return Policy(data["revision"], rules, source=source.strip(),
                  service_ids=tuple(seen_services), services=services, suffixes=suffixes,
                  label_endings=label_endings, streams=streams)


def merge_catalog(policy, data):
    """Add the reviewed Cloudflare snapshot. It can only ever add adaptive rules."""
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("apps"), list):
        raise ValueError("invalid compatibility catalog")
    suffixes = dict(policy.suffixes)
    system_domains = set(policy.system_domains)
    for app in data["apps"]:
        if not isinstance(app, dict) or type(app.get("id")) is not int or not app.get("domains"):
            raise ValueError("invalid catalog application")
        for domain in app["domains"]:
            suffix_name(domain)
            if app["id"] in (657, 683, 735, 742):  # Apple, Okta, Duo, Stripe
                system_domains.add(domain)
            # The curated file wins, so the catalog cannot loosen or tighten it.
            if policy.match(domain)[1] is None:
                suffixes.setdefault(domain, "adaptive")
    if len(policy.rules) + len(suffixes) > MAX_HOSTS:
        raise ValueError("too many hosts")
    return replace(policy, suffixes=suffixes, system_domains=frozenset(system_domains),
                   catalog={row["id"]: tuple(row["domains"]) for row in data["apps"]},
                   catalog_only=frozenset(suffixes.keys() - policy.suffixes.keys()))


def with_apps(policy, rows):
    """Expand references once. A routing entry has at most one owner."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("app list required")
    entries = set(policy.rules) | {"*." + h for h in policy.suffixes}
    entries.update("*" + ending + "." + parent for parent, ending in policy.label_endings.items())
    reserved = {key for service in SYSTEM_SERVICES for key in policy.services.get(service, ())}
    reserved.update(set(policy.services.get("google-gemini", ())) - {"gemini.google.com"})
    reserved.update(SYSTEM_ENTRIES)
    reserved.update(policy.system_domains)
    reserved.update("*." + domain for domain in policy.system_domains)
    streams = {s.id: ["stream:" + s.id, *("host:" + h for h in s.hosts)] for s in policy.streams}
    sources = {"services": policy.services, "streams": streams,
               "entries": {e: [e] for e in entries},
               "stream_hosts": {h: ["host:" + h] for h in policy.stream_hosts}}
    apps, owners = {}, {}
    for row in rows:
        if not isinstance(row, dict) or row.keys() - sources.keys() - {"id", "name", "group", "ios", "android"}:
            raise ValueError("invalid app")
        app, names = row.get("id"), row.get("name")
        if (not isinstance(app, str) or not SERVICE_ID_RE.fullmatch(app) or app in apps or app in SYSTEM_SERVICES
                or not isinstance(names, dict) or not isinstance(row.get("group"), str)
                or not SERVICE_ID_RE.fullmatch(row["group"])
                or any(not isinstance(names.get(k), str) or not names[k].strip() for k in ("he", "en"))):
            raise ValueError("invalid or duplicate app")
        apps[app] = {k: v for k, v in row.items() if k not in sources}
        if not row.keys() & sources.keys():
            raise ValueError("app references required")
        for kind in row.keys() & (sources.keys() | {"ios", "android"}):
            refs = row[kind]
            if not isinstance(refs, list) or not refs or any(not isinstance(r, str) or not r for r in refs):
                raise ValueError("invalid app references")
            for ref in refs:
                keys = sources[kind].get(ref) if kind in sources else [kind + ":" + ref]
                if not keys:
                    raise ValueError(f"unknown {kind} reference: {ref}")
                for key in keys:
                    if key in reserved:
                        raise ValueError(f"system entry cannot belong to an app: {key}")
                    if key in owners:
                        raise ValueError(f"duplicate app reference: {key}")
                    owners[key] = app
    return replace(policy, apps=apps, owners=owners)


def read_policy(path, root_owned=False, catalog=None, apps=None):
    policy = parse_policy(read_json(path, root_owned))
    if catalog is not None:
        policy = merge_catalog(policy, read_json(catalog, root_owned))
        rows = read_json(Path(catalog).with_name("company-families.json"), root_owned)
        policy = replace(policy, families=read_families(rows))
    return policy if apps is None else with_apps(policy, read_json(apps, root_owned))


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


APPROVED_PATH = Path("/etc/pureline-approved-addresses.json")
MAX_APPROVED = 128
# Keep the picture, video and web clients protected by the catalog tests out of owner exceptions too.
PROTECTED = frozenset("""
    cdninstagram.com fbcdn.net www.instagram.com www.facebook.com pbs.twimg.com redd.it pinimg.com
    scdn.co assets.grok.com media-amazon.com ebayimg.com ssl-images-amazon.com ytimg.com youtube.com
    sc-cdn.net app.snapchat.com web.whatsapp.com www.whatsapp.com web.telegram.org edge-mqtt.facebook.com
    gateway.facebook.com outlook.office365.com content.dropboxapi.com netflix.com tiktok.com
    mzstatic.com icloud-content.com www.icloud.com store-images.s-microsoft.com displaycatalog.mp.microsoft.com
    www.microsoft.com www.bing.com www.catalog.update.microsoft.com
""".split())


# A reviewed API endpoint never authorizes expansion to its social network, shop or CDN.
EXCLUDED = PROTECTED | frozenset("""
    meta.com meta.ai facebook.com fb.com instagram.com whatsapp.com whatsapp.net threads.net
    x.com x.ai twitter.com twimg.com tiktokcdn.com snapchat.com snap.com pinterest.com reddit.com
    redditmedia.com redditstatic.com google.net google.co.uk google.co.il googlemail.com gmail.com
    googlephotos.com googleusercontent.com youtube-nocookie.com youtu.be ytimg.com netflix.net nflxvideo.net
    spotify.com spotifycdn.com soundcloud.com amazon.com amazon.co.uk amazon.de amazon.in amazon.co.jp
    amazonvideo.com primevideo.com a2z.com ebay.com ebay.co.uk ebay.de aliexpress.com temu.com shopify.com
    etsy.com walmart.com wolt.com swiggy.com zomato.com ubereats.com booking.com airbnb.com
    flickr.com imgur.com unsplash.com vimeo.com twitch.tv disneyplus.com hulu.com linkedin.com
    discord.com telegram.org signal.org dropbox.com dropboxapi.com outlook.com live.com office365.com
    yahoo.com microsoft.com bing.com grok.com nest.com ring.com sonos.com waze.com
    github.io pages.dev vercel.app netlify.app azure.com workers.dev wordpress.com blogspot.com
    adobedtm.com cookielaw.org ctfassets.net demdex.net digicert.com googletagmanager.com jsdelivr.net unpkg.com
""".split())
APPLE_DOMAINS = {"apple.com", "icloud.com", "apple-cloudkit.com", "cdn-apple.com"}
APPLE_MEDIA = re.compile(r"music|podcast|book|media|video|tv|image|artwork|mzstatic|photo|audio")
MEDIA = re.compile(r"(?:^|[.-])(?:images?|img|photos?|videos?|music|media|artwork|podcasts?|webmail|mail)\d*(?:[.-]|$)")


def company_domain(host):
    return ".".join(host.rsplit(".", 2)[-2:])


def media_host(host):
    return bool(MEDIA.search(host) or company_domain(host) in APPLE_DOMAINS and APPLE_MEDIA.search(host))


def exclusion(host):
    if PUBLIC_ECH.search(host):
        return "shared ECH name"
    domain = host
    while domain:
        if domain in SHARED_DOMAINS:
            return "shared domain"
        if domain in EXCLUDED or (domain.count(".") == 1 and domain.partition(".")[0] in
                                  {"amazon", "google", "ebay", "youtube", "tiktok"}):
            return "protected pictures, video, music, shop or web client"
        domain = domain.partition(".")[2]
    if media_host(host):
        return "protected media or webmail"


def extension_problem(host):
    if host.count(".") < 2 or host.startswith("www."):
        return "bare or www address"
    return exclusion(host)


# Exact reviewed service endpoints do not establish ownership of all public content.
NO_FAMILY = frozenset("""
deepseek.com mistral.ai 1password.com bitwarden.com todoist.com trello.com evernote.com
monday.com surveymonkey.com moovitapp.com southwest.com teslamotors.com
uber.com paypal.com squareup.com stripe.com
""".split())


def family_problem(domain):
    if domain in NO_FAMILY:
        return "company-wide permission excluded"
    if not domain or host_name(domain) != domain or domain.count(".") != 1:
        return "exact company domain required"
    label, tld = domain.split(".")
    if len(tld) == 2 and label in {"co", "com", "org", "gov", "net", "ac", "edu", "ne", "or"}:
        return "shared domain"
    return exclusion(domain)


def read_families(rows):
    families, ids = {}, set()
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_APPROVED:
        raise ValueError("invalid company list")
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "company", "domains"}:
            raise ValueError("invalid company fields")
        app = row["id"]
        if (not isinstance(app, str) or not SERVICE_ID_RE.fullmatch(app) or app in ids
                or not isinstance(row["company"], str) or not row["company"].strip()
                or not isinstance(row["domains"], list) or not row["domains"]):
            raise ValueError("invalid company")
        ids.add(app)
        for domain in row["domains"]:
            if family_problem(domain) or domain in families or (app == "apple") != (domain in APPLE_DOMAINS):
                raise ValueError("invalid family domain")
            families[domain] = app
    return families


def approval_problem(policy, host):
    if not host or host_name(host) != host or len(host) > 253:
        return "exact DNS name required"
    if (policy.match(host)[1] is not None or host in policy.stream_hosts
            or company_domain(host) in policy.families or host in policy.suffixes):
        return "existing policy rule"
    if host.count(".") == 1:
        return family_problem(host)
    return extension_problem(host)


def with_approvals(policy, entries):
    if not entries:
        return policy
    rules, families = dict(policy.rules), dict(policy.families)
    for name, token in entries.items():
        if token.startswith("family-"):
            families[name] = None
        elif name not in policy.additions:
            rules[name] = "adaptive"
    return replace(policy, rules=rules, families=families)


def read_approved(path, policy):
    try:
        entries = read_json(path, root_owned=True)
    except FileNotFoundError:
        return {}
    if not isinstance(entries, list) or len(entries) > MAX_APPROVED:
        raise ValueError("invalid approval list")
    approved = {}
    for entry in entries:
        if not isinstance(entry, list) or len(entry) != 2:
            raise ValueError("invalid approval")
        host, token = entry
        if (not host or host_name(host) != host or len(host) > 253
                or (policy is not None and approval_problem(policy, host)) or host in approved or not isinstance(token, str)
                or not re.fullmatch("(?:family-)?[0-9a-f]{32}", token)
                or token.startswith("family-") and host.count(".") != 1):
            raise ValueError("invalid approval")
        approved[host] = token
    return approved


class TLSCompatibility:
    def __init__(self, config, clock=time.monotonic, resolver=None, root_owned=False, catalog=None, apps=None,
                 approved_path=None, runtime_path=None):
        self.config_path = Path(config)
        self.catalog_path = Path(catalog) if catalog else None
        self.apps_path = apps
        self.clock = clock
        self.resolve = resolver or self.system_resolve
        self.policy = read_policy(self.config_path, root_owned=root_owned, catalog=self.catalog_path, apps=self.apps_path)
        self.base_policy = self.policy
        self.previous_policy = None
        self.approved_path = approved_path
        self.runtime_path = runtime_path
        self.catalog_policy = self.base_policy
        self.approved = {}
        path = os.environ.get("PURELINE_REFUSED_ADDRESSES_PATH")
        self.recorder = Refusals(path, host_name, FAILURES_REQUIRED, DISCONNECT, FAIL_WINDOW, SUCCESS_TTL) if path else None
        self.lock = threading.RLock()
        self.addresses = {}
        self.pending = OrderedDict()
        self.cache = OrderedDict()
        self.short = OrderedDict()
        path = os.environ.get("PURELINE_OPENINGS_PATH")
        self.store = OpeningStore(path, MAX_CACHE, CACHE_TTL) if path else None
        self.policy_id = policy_id(self.base_policy)
        self.writer = None
        self.report_writer = None
        self.succeeded = OrderedDict()
        self.evicted_success = {}
        # Why refusals did not open an address: fixed reasons and a company, never a host name.
        self.refusals = Counter()
        self.last_refusal = None
        self.observed = OrderedDict()
        self.mail_history = {}
        self.mail_overflow = {}
        self.mail_buckets = {}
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

    def remember_mail(self, answers, now):
        """Keep negative evidence only. History must never authorize a connection."""
        hosts = {h for s in self.policy.streams if s.kind == "mail" for h in s.hosts}
        if not hosts.intersection(answers):
            return
        # Check old bindings before adding the incoming ones. A gap after 24 hours
        # ends an association, but continuously shared addresses stay protected.
        live = {ip for source in (self.addresses, self.observed) for host in hosts
                if (binding := source.get(host)) and binding[0] > now for ip in binding[1]}
        self.expire_mail(self.mail_history, live, now)
        self.expire_mail(self.mail_overflow, live, now)
        if self.mail_buckets:
            untracked = live.difference(self.mail_history, self.mail_overflow)
            self.expire_mail(self.mail_buckets, {hash(ip) % MAIL_OVERFLOW_BUCKETS for ip in untracked}, now)
        while self.mail_overflow and len(self.mail_history) < MAX_MAIL_HISTORY:
            ip, names = self.mail_overflow.popitem()
            self.mail_history[ip] = names
        for host in hosts.intersection(answers):
            for ip in answers[host]:
                names = self.mail_history.get(ip) or self.mail_overflow.get(ip)
                if names is None:
                    # Beyond both exact limits, keep bounded negative evidence. Colliding
                    # untracked IPs can deny each other until a gap, never grant access.
                    bucket = hash(ip) % MAIL_OVERFLOW_BUCKETS
                    if len(self.mail_history) < MAX_MAIL_HISTORY:
                        self.mail_history[ip] = names = self.mail_buckets.get(bucket, {}).copy()
                    elif len(self.mail_overflow) < MAX_MAIL_OVERFLOW:
                        self.mail_overflow[ip] = names = self.mail_buckets.get(bucket, {}).copy()
                    else:
                        names = self.mail_buckets.setdefault(bucket, {})
                names[host] = now + MAIL_HISTORY_TTL

    @staticmethod
    def expire_mail(history, live, now):
        for key, names in list(history.items()):
            if key not in live:
                for name in list(names):
                    if names[name] <= now:
                        del names[name]
                if not names:
                    del history[key]

    def observe(self, host, addresses):
        """Remember a server-side DNS answer for a listed name (memory only)."""
        host = host_name(host)
        ips = [ip for x in addresses if (ip := public_ip(x)) is not None]
        with self.lock:
            if not ips or not self.policy.needs_address(host):
                return False
            now = self.clock()
            self.remember_mail({host: ips}, now)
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
            self.remember_mail({h: ips for h, (_, ips) in fresh.items()}, now)
            # Keep a bounded previous public DNS answer through brief resolver outages.
            prior = {h: v for h, v in self.addresses.items() if h in policy.dns_hosts and v[0] > now}
            prior.update(fresh)
            self.addresses = prior

    def reload_approvals(self):
        base = self.base_policy
        active = base
        if self.runtime_path and base.catalog:
            from build_cloudflare_catalog import runtime_policy
            active = runtime_policy(base, self.runtime_path)
        try:
            approved = read_approved(self.approved_path, base) if self.approved_path else {}
        except Exception:
            approved = {}
        with self.lock:
            if base is not self.base_policy:
                return
            if active != self.catalog_policy:
                self.catalog_policy = active
                self.policy = active
                self.reset_learning()
            elif approved == self.approved:
                return
            # An approval token changes even if withdraw and reapprove occur between polls.
            removed = {h for h, token in self.approved.items() if approved.get(h) != token}
            for entries in (self.cache, self.short, self.pending, self.succeeded):
                for key in list(entries):
                    if key[0] in removed or company_domain(key[0]) in removed:
                        del entries[key]
            if removed and self.store:
                self.store.dirty.set()
            for host in removed:
                self.addresses.pop(host, None)
                self.observed.pop(host, None)
                self.resolve_queue.pop(host, None)
            self.approved = approved
            self.policy = with_approvals(active, approved)
            self.refresh_due = True
            self.wakeup.set()

    def approval_loop(self):
        while not self.stop_event.is_set():
            self.reload_approvals()
            self.stop_event.wait(1)

    def file_loop(self):
        while True:
            ending = self.stop_event.is_set()
            try:
                self.recorder.flush(self.lock, self.clock())
            except Exception:
                pass  # Diagnostics must not interrupt routing or print a host.
            if ending:
                return
            self.stop_event.wait(1)

    def opening_loop(self):
        while True:
            # Coalesce bursts without delaying the final flush on orderly shutdown.
            if self.store.dirty.wait(60):
                self.stop_event.wait(0.25)
            ending = self.stop_event.is_set()
            with self.lock:
                self.prune()
                if self.store.dirty.is_set():
                    self.store.dirty.clear()
                    snapshot = (self.clock(), self.policy_id, self.approved, list(self.store.restored.items()),
                                [(k, expiry, k in self.short) for k, expiry in self.cache.items()])
                else:
                    snapshot = None
            if snapshot:
                try:
                    self.store.save(snapshot)
                except Exception:
                    if not ending:
                        self.stop_event.wait(5)
                        self.store.dirty.set()
            if ending:
                return

    def start(self):
        if self.runtime_path:
            self.reload_approvals()
        if self.store:
            self.store.load(self.clock(), self.policy_id)
            self.writer = threading.Thread(target=self.opening_loop, daemon=True, name="pureline-openings")
            self.writer.start()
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
        # A slow diagnostics disk or owner edit must not delay a withdrawal.
        if self.approved_path or self.runtime_path:
            threading.Thread(target=self.approval_loop, daemon=True, name="pureline-approvals").start()
        if self.recorder:
            self.report_writer = threading.Thread(target=self.file_loop, daemon=True, name="pureline-refusals")
            self.report_writer.start()

    def stop(self):
        self.stop_event.set()
        self.wakeup.set()
        if self.writer:
            self.store.dirty.set()
            self.writer.join(timeout=3)
        if self.report_writer:
            self.report_writer.join(timeout=3)

    def reset_learning(self):
        self.approved = {}
        self.pending.clear()
        self.cache.clear()
        self.short.clear()
        self.policy_id = policy_id(self.policy)
        if self.store:
            self.store.restored.clear()
            self.store.dirty.set()
        self.succeeded.clear()
        self.evicted_success.clear()
        self.observed.clear()
        self.addresses = {h: v for h, v in self.addresses.items() if h in self.policy.dns_hosts}

    def install(self, policy):
        if not isinstance(policy, Policy):
            raise TypeError("Policy instance required")
        with self.lock:
            if policy.revision <= self.policy.revision:
                return False
            self.previous_policy = self.base_policy
            self.catalog_policy = self.policy = self.base_policy = policy
            self.reset_learning()
        self.refresh_due = True
        self.wakeup.set()
        return True

    def reload_from_file(self, path=None, root_owned=True):
        """Reload a reviewed local policy file. Never accepts unverified external sources."""
        new_policy = read_policy(path or self.config_path, root_owned=root_owned, catalog=self.catalog_path, apps=self.apps_path)
        return self.install(new_policy)

    def rollback(self):
        """Restore the immediately preceding verified policy and clear adaptive state."""
        with self.lock:
            if self.previous_policy is None:
                return False
            self.catalog_policy = self.policy = self.base_policy = self.previous_policy
            self.previous_policy = None
            self.reset_learning()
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
                **self.base_policy.counts,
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
                if self.store:
                    self.store.dirty.set()
        for k, expiry in list(self.short.items()):
            if expiry + CACHE_TTL - SINGLE_DROP_TTL <= now:
                del self.short[k]
        for k, v in list(self.succeeded.items()):
            if v <= now:
                self.succeeded.pop(k, None)

    @staticmethod
    def device_key(context, scope):
        try:
            if context.client.transport_protocol != "tcp" or context.server.address[1] != 443:
                return None
            source = str(ipaddress.ip_address(context.client.peername[0]))
            enrollment = getattr(context.client, "pureline_enrollment", None)
            if enrollment is None:
                if hasattr(context.client, "pureline_tun_mode"):
                    return None
                return scope, source
            return scope, (source, enrollment)
        except (ValueError, TypeError, AttributeError, IndexError):
            return None

    def target_key(self, context, host):
        """Validate the destination before constructing the device lookup key."""
        try:
            server = context.server
            mode, entry = self.policy.match(host)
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
            # Only the learning key is shared. Bindings always belong to the original host.
            scope = self.policy.learning_scope(host, entry) if mode == "adaptive" else host
            return self.device_key(context, scope)
        except (ValueError, TypeError, AttributeError, IndexError):
            return None

    def choice(self, context, entry):
        app = self.policy.owners.get(entry)
        if app is None:
            return None  # System and shared entries never inherit the app default.
        choices = getattr(context.client, "pureline_app_choices", {})
        default = "block" if getattr(context.client, "pureline_block_undecided", False) else None
        return choices.get(app, default)

    def tls_choice(self, context, host, entry):
        if entry and entry.startswith(("family:", "catalog:")):
            app = (self.policy.families[company_domain(host)] if entry.startswith("family:")
                   else self.policy.additions[host])
            if app in ("apple", "stripe", "okta", "duo"):
                return None
            # An app choice can veto an extension. Only a refusal can open it.
            choices = getattr(context.client, "pureline_app_choices", {})
            default = "block" if getattr(context.client, "pureline_block_undecided", False) else None
            return "block" if choices.get(app, default) == "block" else None
        if host in self.approved and getattr(context.client, "pureline_block_undecided", False):
            return "block"
        if host in GEMINI_BACKENDS and self.choice(context, "gemini.google.com") == "block":
            return "block"
        return self.choice(context, entry)

    def stream_decision(self, context, kind):
        """A raw stream has no hostname. On a shared address a block must win."""
        try:
            address = context.server.address
            if context.client.transport_protocol != "tcp" or not address:
                return None
            ip = public_ip(address[0])
            if ip is None:
                return None
            result = None
            with self.lock:
                for stream in self.policy.streams:
                    if stream.kind != kind or address[1] not in stream.ports:
                        continue
                    if kind == "mail":
                        names = self.mail_history.get(ip) or self.mail_overflow.get(ip)
                        if names is None:
                            names = self.mail_buckets.get(hash(ip) % MAIL_OVERFLOW_BUCKETS, {})
                        for host in stream.hosts.intersection(names):
                            if self.choice(context, "host:" + host) == "block":
                                return "deny"
                    if any(ip in n for n in stream.networks):
                        if self.choice(context, "stream:" + stream.id) == "block":
                            return "deny"
                        result = "pass"
                    for host in stream.hosts:
                        if ip in self.bound_addresses(host):
                            if self.choice(context, "host:" + host) == "block":
                                return "deny"
                            result = "pass"
            return result
        except (AttributeError, IndexError, TypeError):
            return None

    def stream_allowed(self, context, kind):
        return self.stream_decision(context, kind) == "pass"

    def decision(self, context, host):
        with self.lock:
            mode, entry = self.policy.match(host)
            if mode == "deny":
                return "deny"
            if mode == "inspect":
                return "inspect"
            choice = self.tls_choice(context, host, entry)
            if choice == "block":
                return "deny" if mode == "opaque" else "inspect"
            key = self.target_key(context, host)
            if key is None:
                self.request_resolve(host)
                if (mode == "opaque" and entry in self.policy.services.get("apple-private-root", ())
                        and self.device_key(context, host) is not None and apple_private_destination(context.server)):
                    return "opaque"
                # Inspecting an adaptive host is the strict choice; blocking it
                # would only break a listed site after a DNS change.
                return "deny" if mode == "opaque" else "inspect"
            if mode == "opaque":
                return "opaque"
            if choice == "open":
                return "adaptive_opaque"
            self.prune()
            if self.learned(key):
                self.cache.move_to_end(key)
                return "adaptive_opaque"
            return "inspect"

    def refused(self, reason):
        self.last_refusal = reason
        self.refusals[reason] += 1
        return False

    def unlisted_event(self, context, host, category):
        client = context.client
        if (not self.recorder or not host or host in self.policy.stream_hosts
                or getattr(client, "pureline_block_undecided", False)
                or self.tls_choice(context, host, None) == "block"):
            return
        key = self.device_key(context, host)
        if key is not None:
            self.recorder.event(key, str(getattr(client, "id", "") or ""), category, self.clock())

    def learned(self, key):
        if key not in self.cache and self.store:
            saved = self.store.take(key, self.policy_id, self.approved)
            if saved:
                expiry, short = saved
                if short and expiry + CACHE_TTL - SINGLE_DROP_TTL > self.clock():
                    self.mark_short(key, expiry)
                if expiry > self.clock():
                    self.cache[key] = expiry
                else:
                    self.store.dirty.set()
        return key in self.cache

    def mark_short(self, key, expiry):
        # Keep the first opening's history in RAM for a day, never a list of failed attempts.
        self.short[key] = expiry
        self.short.move_to_end(key)
        while len(self.short) > MAX_CACHE:
            self.short.popitem(last=False)

    def promote(self, key, short=False):
        self.pending.pop(key, None)
        expiry = self.clock() + (SINGLE_DROP_TTL if short else CACHE_TTL)
        if short:
            self.mark_short(key, expiry)
        else:
            self.short.pop(key, None)
        self.cache[key] = expiry
        self.cache.move_to_end(key)
        if self.store:
            while self.store.restored and len(self.store.restored) + len(self.cache) > MAX_CACHE:
                self.store.restored.popitem(last=False)
            self.store.dirty.set()
        while len(self.cache) > MAX_CACHE:
            self.cache.popitem(last=False)
        return True

    def failure(self, data, category, *, certificate_sent=None):
        self.last_refusal = None
        # Only downstream certificate rejections, never timeouts or upstream errors.
        if category not in FAILURES_REQUIRED:
            return False
        conn, context = data.conn, data.context
        if conn is not context.client or getattr(data, "is_dtls", False) or getattr(conn, "tls_established", False):
            return False
        host = host_name(getattr(conn, "sni", None))
        with self.lock:
            mode, entry = self.policy.match(host)
            if entry is None:
                self.unlisted_event(context, host, category)
            if mode != "adaptive":
                return self.refused("refusal_unlisted_" + company(host))
            if self.tls_choice(context, host, entry) is not None:
                return self.refused("refusal_app_choice")
            key = self.target_key(context, host)
            if key is None:
                return self.refused("refusal_address_unknown")
            self.prune()
            opened = self.learned(key)
            if category != DISCONNECT:
                return self.promote(key) if not opened or key in self.short else False
            if opened or certificate_sent is False:
                return False
            required = FAILURES_REQUIRED[DISCONNECT]
            if key in self.succeeded or self.evicted_success.get(hash(key) % MAX_CACHE, 0) > self.clock():
                if not key[0].startswith("*.") and not self.policy.names_exactly(host):
                    return self.refused("refusal_after_success")
                required = DISCONNECTS_AFTER_SUCCESS
            elif certificate_sent is True:
                prior = self.short.get(key)
                return self.promote(key, short=prior is None or prior > self.clock())

            # Unknown TLS evidence retains the existing repeat threshold.
            cid = str(getattr(conn, "id", "") or "")
            if not cid:
                return False
            expires, ids = self.pending.get(key, (self.clock() + FAIL_WINDOW, set()))
            ids.add(cid)
            if len(ids) >= required:
                return self.promote(key)
            self.pending[key] = (expires, ids)
            self.pending.move_to_end(key)
            while len(self.pending) > MAX_CACHE:
                self.pending.popitem(last=False)
            return self.refused("refusal_waiting_for_more")

    def successful_inspection(self, data):
        conn, context = data.conn, data.context
        host = host_name(getattr(conn, "sni", None))
        with self.lock:
            mode, entry = self.policy.match(host)
            if conn is not context.client or getattr(data, "is_dtls", False):
                return
            if self.recorder and host:
                self.recorder.event((host, None), None, None, self.clock())
            if entry is None or mode != "adaptive":
                return
            # A success before DNS arrives can only make learning stricter.
            key = self.device_key(context, self.policy.learning_scope(host, entry))
            if key is not None:
                self.pending.pop(key, None)
                self.succeeded.pop(key, None)
                self.succeeded[key] = self.clock() + SUCCESS_TTL
                while len(self.succeeded) > MAX_CACHE:
                    # Overflow may require extra evidence, never forget a browser success early.
                    old, expiry = self.succeeded.popitem(last=False)
                    self.evicted_success[hash(old) % MAX_CACHE] = expiry


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "tls-compatibility.json"
    catalog = target.parent / "cloudflare-do-not-inspect.json"
    apps = target.parent / "unfiltered-apps.json"
    pol = read_policy(target, catalog=catalog if catalog.exists() else None, apps=apps if len(sys.argv) == 1 else None)
    print(json.dumps({
        "valid": True,
        "apps": len(pol.apps),
        "revision": pol.revision,
        "services": list(pol.service_ids),
        "counts": pol.counts,
        "total_hosts": len(pol.rules) + len(pol.suffixes),
    }, sort_keys=True))
