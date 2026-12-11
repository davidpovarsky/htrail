"""Bounded, transient routing for embedded HTML raster images.

No decisions are made here. Extracted bytes take the ordinary image filtering
path. Document CSP contains data/blob image sources that cannot be rewritten
without changing an origin's script/style integrity policy. No external JS or
CSS is modified. This does not claim to classify canvas/generated pixels.
"""
from __future__ import annotations

import base64
from collections import Counter, OrderedDict
from dataclasses import dataclass
import hashlib
import html
from html.parser import HTMLParser
import ipaddress
import re
import secrets
import time
from urllib.parse import unquote_to_bytes
import zlib

PREFIX = "/.well-known/pureline/embedded/"
CONTAINMENT_POLICY = "img-src http: https:"
MAXIMUM_IMAGE = 256 * 1024
MAXIMUM_STORE = 16 * 1024 * 1024
MAXIMUM_OWNER = 8 * 1024 * 1024
MAXIMUM_ENTRIES = 512
MAXIMUM_OWNER_ENTRIES = 256
MAXIMUM_DOCUMENTS = 16
MAXIMUM_BUFFER = 512 * 1024
MAXIMUM_DOCUMENT = 8 * 1024 * 1024
TOKEN_TTL = 300.0
CHUNK = 16 * 1024
MIMES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/svg+xml",
         "image/bmp", "image/avif", "image/heic", "image/heif"}
SAFE_ATTRIBUTES = {"src", "srcset", "poster", "href", "xlink:href", "data"}
ATTRIBUTE = re.compile(r'''(?P<lead>\s+)(?P<name>[^\s=/>]+)(?P<equals>\s*=\s*)(?P<value>"[^"]*"|'[^']*'|[^\s>]+)''')
# URI bodies are bounded before decoding. HTML attributes and JS string literals
# have different escapes; only an explicit small set is accepted below.
DATA_URI = re.compile(r'''data:image(?:/|\\/)[a-zA-Z0-9.+-]+(?:;[^\s,<>"'`]{1,100})?,[^\s<>"'`]+''', re.IGNORECASE)
JS_ESCAPE = re.compile(r'''\\(?:/|x([0-9a-fA-F]{2})|u([0-9a-fA-F]{4}))''')


def javascript_literal_ranges(source):
    """Return whole quoted literals only after a conservative lexical pass.

    We deliberately leave templates, ambiguous slash tokens and malformed
    scripts untouched. The document policy still contains their data/blob
    image loads. No patch is published until the entire raw-text block has
    passed this scan, so a later regex cannot invalidate an earlier patch.
    """
    ranges, i, size = [], 0, len(source)
    while i < size:
        char = source[i]
        if source.startswith(("<!--", "-->"), i) or char == "`":
            return None
        if source.startswith("//", i):
            end = source.find("\n", i + 2)
            i = size if end < 0 else end + 1
            continue
        if source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end < 0:
                return None
            i = end + 2
            continue
        if char == "/":
            return None
        if char not in "\"'":
            i += 1
            continue
        quote, start = char, i + 1
        i += 1
        while i < size:
            if source[i] == "\\":
                i += 2
            elif source[i] == quote:
                ranges.append((start, i))
                i += 1
                break
            elif source[i] in "\r\n":
                return None
            else:
                i += 1
        else:
            return None
    return ranges


def css_url_ranges(source):
    """Observe url() arguments; never rewrite comments or ordinary strings."""
    ranges, i, size = [], 0, len(source)
    while i < size:
        if source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end < 0:
                return None
            i = end + 2
            continue
        if source[i] in "\"'":
            quote = source[i]
            i += 1
            while i < size and source[i] != quote:
                i += 2 if source[i] == "\\" else 1
            if i >= size:
                return None
            i += 1
            continue
        if (source[i:i + 3].lower() != "url"
                or (i and (source[i - 1].isalnum() or source[i - 1] in "_-\\"))):
            i += 1
            continue
        cursor = i + 3
        while cursor < size and source[cursor].isspace():
            cursor += 1
        if cursor >= size or source[cursor] != "(":
            i += 3
            continue
        cursor += 1
        while cursor < size and source[cursor].isspace():
            cursor += 1
        quote = source[cursor] if cursor < size and source[cursor] in "\"'" else None
        start = cursor + bool(quote)
        cursor = start
        while cursor < size:
            if source[cursor] == "\\":
                cursor += 2
            elif (quote and source[cursor] == quote) or (not quote and source[cursor] == ")"):
                break
            elif source[cursor] in "\r\n" and quote:
                return None
            else:
                cursor += 1
        if cursor >= size:
            return None
        end = cursor
        if quote:
            cursor += 1
            while cursor < size and source[cursor].isspace():
                cursor += 1
            if cursor >= size or source[cursor] != ")":
                return None
        ranges.append((start, end))
        i = cursor + 1
    return ranges


def srcset_url_ranges(source):
    """Follow srcset URL/descriptor boundaries without consuming separators.

    A data URL contains its first comma. Trailing commas terminate a candidate
    under the HTML srcset algorithm; descriptor contents are never rewritten.
    Unsupported descriptor punctuation causes containment-only treatment.
    """
    ranges, i, size = [], 0, len(source)
    while i < size:
        while i < size and (source[i].isspace() or source[i] == ","):
            i += 1
        start = i
        while i < size and not source[i].isspace():
            i += 1
        end = i
        while end > start and source[end - 1] == ",":
            end -= 1
        if end > start:
            ranges.append((start, end))
        if end != i:
            continue
        while i < size and source[i] != ",":
            if source[i] in "()\\\"'":
                return None
            i += 1
    return ranges


@dataclass
class Entry:
    token: str
    owner: str
    origin: tuple[str, str, int]
    body: bytes
    mime: str
    expires: float
    original_key: tuple
    created_by: str | None = None
    shared: bool = False
    filtered: bool = False
    action: str = ""


def origin_url(origin):
    scheme, host, port = origin
    if scheme not in {"http", "https"} or not 1 <= port <= 65535:
        raise ValueError("invalid-origin")
    try:
        address = ipaddress.ip_address(host)
        host = "[" + str(address) + "]" if address.version == 6 else str(address)
    except ValueError:
        host = host.encode("idna").decode("ascii").lower()
        if len(host) > 253 or re.fullmatch(r"[a-z0-9_.-]+", host) is None:
            raise ValueError("invalid-origin")
    return scheme + "://" + host + (":" + str(port) if port != (443 if scheme == "https" else 80) else "")


class EmbeddedStore:
    """Single event-loop owner; raw data expires and is never written to disk."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.entries = OrderedDict()
        self.identities = {}
        self.owner_bytes = Counter()
        self.owner_entries = Counter()
        self.bytes = 0
        self.counts = Counter()
        self.documents = {}

    def _remove(self, token):
        entry = self.entries.pop(token, None)
        if entry is None:
            return
        self.bytes -= len(entry.body)
        self.owner_bytes[entry.owner] -= len(entry.body)
        self.owner_entries[entry.owner] -= 1
        if not self.owner_bytes[entry.owner]:
            del self.owner_bytes[entry.owner]
        if not self.owner_entries[entry.owner]:
            del self.owner_entries[entry.owner]
        if self.identities.get(entry.original_key) == token:
            self.identities.pop(entry.original_key, None)

    def expire(self):
        now = self.clock()
        for token, entry in tuple(self.entries.items()):
            if entry.expires <= now:
                self._remove(token)
                self.counts["expired"] += 1

    def register(self, raw_uri, owner, origin, *, javascript=False, document_id=None):
        fallback = origin_url(origin) + PREFIX + "unavailable"
        if len(raw_uri) > MAXIMUM_BUFFER:
            self.counts["oversize"] += 1
            return fallback
        try:
            uri = raw_uri if javascript else html.unescape(raw_uri)
            if javascript:
                def escape(match):
                    if match.group(0) == "\\/":
                        return "/"
                    value = int(match.group(1) or match.group(2), 16)
                    if chr(value) not in "/+=":
                        raise ValueError("unsupported-data-escape")
                    return chr(value)
                uri = JS_ESCAPE.sub(escape, uri)
                if "\\" in uri:
                    raise ValueError("unsupported-data-escape")
            head, payload = uri.split(",", 1)
            parts = head.lower().split(";")
            mime = parts[0][5:]
            if mime not in MIMES or not payload:
                raise ValueError("unsupported-data-image")
            parameters = parts[1:]
            if any(p != "base64" and not re.fullmatch(r"charset=[a-z0-9_-]{1,30}", p) for p in parameters):
                raise ValueError("unsupported-data-parameter")
            if parameters.count("base64") > 1:
                raise ValueError("duplicate-data-encoding")
            payload_bytes = unquote_to_bytes(payload.encode("latin1"))
            body = base64.b64decode(payload_bytes, validate=True) if "base64" in parameters else payload_bytes
            if not 0 < len(body) <= MAXIMUM_IMAGE:
                raise ValueError("data-image-size")
        except (ValueError, UnicodeError):
            self.counts["unsupported"] += 1
            return fallback
        self.expire()
        identity = (owner, origin, mime, hashlib.sha256(body).digest())
        previous = self.identities.get(identity)
        if previous in self.entries:
            if self.entries[previous].created_by != document_id:
                self.entries[previous].shared = True
            self.counts["deduplicated"] += 1
            return origin_url(origin) + PREFIX + previous
        if (self.bytes + len(body) > MAXIMUM_STORE or len(self.entries) >= MAXIMUM_ENTRIES
                or self.owner_bytes[owner] + len(body) > MAXIMUM_OWNER
                or self.owner_entries[owner] >= MAXIMUM_OWNER_ENTRIES):
            self.counts["capacity_placeholder"] += 1
            return fallback
        token = secrets.token_hex(24)
        entry = Entry(token, owner, origin, body, mime, self.clock() + TOKEN_TTL, identity, document_id)
        self.entries[token] = entry
        self.identities[identity] = token
        self.bytes += len(body)
        self.owner_bytes[owner] += len(body)
        self.owner_entries[owner] += 1
        self.counts["registered"] += 1
        return origin_url(origin) + PREFIX + token

    def resolve(self, token, owner, origin):
        self.expire()
        entry = self.entries.get(token)
        if entry is None or entry.owner != owner or entry.origin != origin:
            self.counts["unavailable"] += 1
            return None
        return entry

    def complete(self, token, owner, origin, body, mime, action):
        entry = self.resolve(token, owner, origin)
        if entry is None or entry.filtered or action not in {"allow", "blur"}:
            return
        if not 0 < len(body) <= MAXIMUM_IMAGE:
            self._remove(token)
            return
        growth = len(body) - len(entry.body)
        if self.bytes + growth > MAXIMUM_STORE or self.owner_bytes[owner] + growth > MAXIMUM_OWNER:
            self._remove(token)
            return
        self.bytes += growth
        self.owner_bytes[owner] += growth
        entry.body, entry.mime, entry.action, entry.filtered = body, mime, action, True
        self.counts["completed"] += 1

    def close_document(self, key):
        item = self.documents.pop(key, None)
        if item:
            item.abort(discard_unpublished=True)

    def discard_unpublished(self, key):
        for token, entry in tuple(self.entries.items()):
            if entry.created_by == key and not entry.filtered and not entry.shared:
                self._remove(token)

    def close_client(self, client_id):
        for key, item in tuple(self.documents.items()):
            if item.client_id == client_id:
                self.close_document(key)

    def close(self):
        for key in tuple(self.documents):
            self.close_document(key)
        for token in tuple(self.entries):
            self._remove(token)


def permits_inline_rewrite(policies, kind, nonce):
    """Changing bytes cannot invalidate an origin's hash-authorized script."""
    for policy in policies:
        if len(policy) > 16 * 1024:
            return False
        directives = {}
        for directive in policy.split(";"):
            fields = directive.split()
            if fields:
                directives.setdefault(fields[0].lower(), fields[1:])
        values = directives.get(kind + "-src-elem", directives.get(kind + "-src", directives.get("default-src")))
        if values is None:
            continue
        if nonce and "'nonce-" + nonce + "'" in values:
            continue
        if ("'unsafe-inline'" in values
                and not any(v.startswith(("'sha256-", "'sha384-", "'sha512-", "'nonce-")) for v in values)):
            continue
        return False
    return True


class DocumentParser(HTMLParser):
    def __init__(self, store, owner, origin, policies, document_id=None):
        super().__init__(convert_charrefs=False)
        self.store, self.owner, self.origin = store, owner, origin
        self.document_id = document_id
        self.policies = list(policies)
        self.absolute = 0
        self.emitted = 0
        self.pending = bytearray()
        self.patches = []
        self.raw_kind = None
        self.raw_rewrite = False
        self.rewritten = 0

    def updatepos(self, i, j):
        self.absolute += j - i
        return super().updatepos(i, j)

    def record_uri(self, text, absolute, *, javascript=False):
        # Only a complete attribute / string literal / CSS URL value may be
        # replaced. A URI-looking substring in escaped HTML is not a URL value.
        value = text.strip()
        if DATA_URI.fullmatch(value) is None:
            return
        offset = len(text) - len(text.lstrip())
        self.rewritten += 1
        replacement = self.store.register(value, self.owner, self.origin,
                                          javascript=javascript, document_id=self.document_id)
        self.patches.append((absolute + offset, absolute + offset + len(value), replacement.encode("ascii")))

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text()
        for match in ATTRIBUTE.finditer(raw):
            if match.group("name").lower() not in SAFE_ATTRIBUTES:
                continue
            value = match.group("value")
            quote = value[0] if value[0] in "\"'" else ""
            inner = value[1:-1] if quote else value
            absolute = self.absolute + match.start("value") + bool(quote)
            ranges = srcset_url_ranges(inner) if match.group("name").lower() == "srcset" else [(0, len(inner))]
            for start, end in ranges or []:
                self.record_uri(inner[start:end], absolute + start)
        values = dict(attrs)
        if tag == "meta" and values.get("http-equiv", "").lower() == "content-security-policy":
            self.policies.append(values.get("content", ""))
        if tag in {"script", "style"}:
            self.raw_kind = tag
            self.raw_rewrite = permits_inline_rewrite(self.policies, tag, values.get("nonce"))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in {"script", "style"}:
            self.raw_kind, self.raw_rewrite = None, False

    def handle_endtag(self, tag):
        if tag == self.raw_kind:
            self.raw_kind, self.raw_rewrite = None, False

    def handle_data(self, data):
        if self.raw_kind and self.raw_rewrite:
            ranges = javascript_literal_ranges(data) if self.raw_kind == "script" else css_url_ranges(data)
            for start, end in ranges or []:
                self.record_uri(data[start:end], self.absolute + start, javascript=self.raw_kind == "script")

    def feed_bytes(self, data):
        self.pending.extend(data)
        self.feed(data.decode("latin1"))

    def take(self):
        # Preserve every original byte outside explicit URI replacement ranges.
        # HTMLParser is an observer of source positions, never an HTML serializer.
        end = self.absolute - self.emitted
        if not 0 <= end <= len(self.pending):
            raise ValueError("document-parser-position")
        output, offset = [], 0
        for start, stop, replacement in self.patches:
            left, right = start - self.emitted, stop - self.emitted
            if not offset <= left < right <= end:
                raise ValueError("document-replacement-range")
            output.extend([self.pending[offset:left], replacement])
            offset = right
        output.append(self.pending[offset:end])
        del self.pending[:end]
        self.emitted += end
        self.patches.clear()
        return b"".join(output)


class DocumentStream:
    """Bounded decompression/parser; gzip stays gzip after transformation."""
    def __init__(self, store, key, client_id, owner, origin, policies, encoding):
        if encoding not in {"", "identity", "gzip", "deflate"}:
            raise ValueError("unsupported-document-encoding")
        if len(store.documents) >= MAXIMUM_DOCUMENTS:
            raise ValueError("document-capacity")
        self.store, self.key, self.client_id = store, key, client_id
        self.parser = DocumentParser(store, owner, origin, policies, key)
        self.decoder = zlib.decompressobj(31 if encoding == "gzip" else 15) if encoding in {"gzip", "deflate"} else None
        self.encoder = zlib.compressobj(wbits=31 if encoding == "gzip" else 15) if self.decoder else None
        self.total = 0
        self.closed = False
        self.failed = False
        self.containment_only = False
        store.documents[key] = self

    def abort(self, *, discard_unpublished=False):
        if discard_unpublished:
            self.store.discard_unpublished(self.key)
        self.closed = True
        self.parser.rawdata = ""
        self.parser.pending.clear()
        self.parser.patches.clear()
        self.decoder = self.encoder = None

    def _encode(self, data):
        return self.encoder.compress(data) + self.encoder.flush(zlib.Z_SYNC_FLUSH) if self.encoder else data

    def _parse(self, data):
        self.total += len(data)
        if self.total > MAXIMUM_DOCUMENT:
            raise ValueError("document-size-limit")
        if self.containment_only:
            return data
        if len(self.parser.rawdata) + len(data) > MAXIMUM_BUFFER:
            # A large valid script or tag must not truncate the rest of a page.
            # Stop parsing and retain the enforced document image policy. Keep
            # the decompression budget and preserve already published URLs.
            output = bytes(self.parser.pending) + data
            self.parser.rawdata = ""
            self.parser.pending.clear()
            self.parser.patches.clear()
            self.containment_only = True
            self.store.counts["document_containment_buffer_budget"] += 1
            return output
        self.parser.feed_bytes(data)
        return self.parser.take()

    def __call__(self, data):
        if self.closed:
            return
        try:
            if not self.failed:
                if data:
                    for start in range(0, len(data), CHUNK):
                        block = data[start:start + CHUNK]
                        if self.decoder:
                            while block:
                                decoded = self.decoder.decompress(block, CHUNK)
                                block = self.decoder.unconsumed_tail
                                if self.decoder.unused_data:
                                    raise ValueError("unexpected-compressed-member")
                                if decoded:
                                    yield self._encode(self._parse(decoded))
                        else:
                            yield self._encode(self._parse(block))
                else:
                    if self.decoder and not self.decoder.eof:
                        raise ValueError("incomplete-compressed-document")
                    if not self.containment_only:
                        self.parser.close()
                        yield self._encode(self.parser.take())
        except (ValueError, UnicodeError, zlib.error):
            self.failed = True
            self.store.discard_unpublished(self.key)
            self.parser.rawdata = ""
            self.parser.pending.clear()
            self.parser.patches.clear()
            self.store.counts["document_failed_closed"] += 1
            yield self._encode(b'</script></style><p>Embedded content is temporarily unavailable.</p>')
        finally:
            if not data:
                if self.encoder:
                    yield self.encoder.flush(zlib.Z_FINISH)
                self.store.counts["documents_completed"] += 1
                self.store.counts["rewritten_uris"] += self.parser.rewritten
                self.store.documents.pop(self.key, None)
                self.abort()
