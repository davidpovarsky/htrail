"""Video and embedded image filtering for web pages: page script injection and classification.

The proxy cannot judge most video from its bytes (players use private stream
formats), but the page sees decoded pictures. So each HTML document gets a small
script that keeps videos blurred until this server allowed their frames. Frames
use the same models and policy as images. Nothing about pages or frames is logged.

Pictures written into the page itself (data:, blob:) also never pass as image files.
image_guard.js keeps them greyed out until PICTURE_PATH allowed them.

Limits, on purpose visible here: native apps never run the script, so their video
is not filtered by this add-on; copy-protected video cannot be read and stays blurred.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import time
import zlib
from collections import OrderedDict
from pathlib import Path
from weakref import WeakValueDictionary

from mitmproxy import ctx, http

from policy import WholeVideo  # in server/pureline-video-apps, next to this file in a release

FRAME_PATH = "/.well-known/pureline/frame"
PICTURE_PATH = "/.well-known/pureline/picture"
PATHS = {FRAME_PATH, PICTURE_PATH}
MAXIMUM_FRAME_BYTES = 400_000
# Images on the page share the same GPU queue; video must not take all of it.
PARALLEL_FRAMES = 2
FRAME_SECONDS = 20.0
# A results page brings dozens at once, and a sleeping GPU may need most of a minute.
PARALLEL_PICTURES = 6
PICTURE_SECONDS = 55.0
# Reloading a page asks about the same pictures again. Only hashes are kept.
KNOWN_PICTURES = 4096
KNOWN_SECONDS = 3600.0
STYLE_TEXT = (
    "video:not([data-pureline-clear]){filter:blur(var(--pureline-blur,64px)) "
    "saturate(.7) brightness(.85)!important;clip-path:inset(0)!important}"
    # The second kind: a hidden picture that a file is just replacing (see handOver).
    'img[data-pureline-waiting],img:is([src^="data:" i],[src^="blob:" i],[srcset*="data:" i],[srcset*="blob:" i])'
    # A flat light grey, not a blur: sixty blurred thumbnails made a page stutter.
    ":not([data-pureline-picture]){filter:contrast(0) opacity(.18)!important}"
    "[data-pureline-background]{background-image:none!important}"
)


def ascii_script(text):
    """ASCII-only, so the page's own character set does not matter."""
    return "".join(c if ord(c) < 128 else f"\\u{ord(c):04x}" for c in text)


# One tag, so sites with a script policy need one hash. The image guard must come second:
# it relies on the shadow root styles of the video guard.
SCRIPT_TEXT = ascii_script("\n".join(
    (Path(__file__).resolve().parent / name).read_text(encoding="utf-8")
    for name in ("video_guard.js", "image_guard.js")))
if "</script" in SCRIPT_TEXT.lower():
    raise RuntimeError("guard script would close its own tag")
INJECTED = (f'<style id="pureline-video-style">{STYLE_TEXT}</style>'
            f"<script>{SCRIPT_TEXT}</script>").encode("ascii")

# How much of a document may arrive before we stop looking for <head>.
SEARCH_LIMIT = 65_536
DOCUMENTS = {"document", "iframe", "frame"}
MEDIA_TYPES = ("video/", "application/vnd.apple.mpegurl", "application/x-mpegurl")


def csp_hash(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


# Hashes, not nonces: a cached page revalidated with 304 keeps matching.
SCRIPT_HASH = csp_hash(SCRIPT_TEXT)
STYLE_HASH = csp_hash(STYLE_TEXT)


def allow_guard(policy):
    """Admit exactly our script, style and same-site endpoint in one CSP value."""
    order, rules = [], {}
    for part in policy.split(";"):
        words = part.split()
        if words and words[0].lower() not in rules:  # browsers honour the first
            order.append(words[0].lower())
            rules[words[0].lower()] = words[1:]

    def source(name, *fallbacks):
        for key in (name, *fallbacks, "default-src"):
            if key in rules:
                return list(rules[key])
        return None

    def put(name, values):
        if name not in rules:
            order.append(name)
        rules[name] = values

    def add_hash(name, value):
        values = source(name)
        if values is None:
            return
        lowered = [v.lower() for v in values]
        guarded = any(v.startswith(("'nonce-", "'sha256-", "'sha384-", "'sha512-"))
                      or v == "'strict-dynamic'" for v in lowered)
        # Adding a hash would switch 'unsafe-inline' off and break the site.
        if "'unsafe-inline'" in lowered and not guarded:
            return
        put(name, [v for v in values if v.lower() != "'none'"] + [value])

    # An -elem rule, where present, is the one that governs our tags.
    for name, value in (("script-src", SCRIPT_HASH), ("style-src", STYLE_HASH)):
        add_hash(name, value)
        if name + "-elem" in rules:
            add_hash(name + "-elem", value)
    connect = source("connect-src")
    if connect is not None and not {"'self'", "*"} & {v.lower() for v in connect}:
        put("connect-src", [v for v in connect if v.lower() != "'none'"] + ["'self'"])
    media = source("media-src")
    # The hidden look-ahead copy of a streamed video uses a blob: address.
    if media is not None and "blob:" not in {v.lower() for v in media}:
        put("media-src", [v for v in media if v.lower() != "'none'"] + ["blob:"])
    return "; ".join(" ".join([name, *rules[name]]) for name in order)


HEAD = re.compile(rb"<head(?:\s[^>]*)?>", re.I)
HTML = re.compile(rb"<html(?:\s[^>]*)?>", re.I)
DOCTYPE = re.compile(rb"^\s*(?:<!--.*?-->\s*)*<!doctype[^>]*>", re.I | re.S)


class Injector:
    """Streaming transform: pages keep rendering progressively."""

    def __init__(self, encoding):
        self.gzip = encoding == "gzip"
        self.inflate = zlib.decompressobj(31) if self.gzip else None
        self.deflate = zlib.compressobj(5, zlib.DEFLATED, 31) if self.gzip else None
        self.pending = bytearray()
        self.done = False
        self.closed = False

    def __call__(self, data):
        # An empty call is either the end or just an empty DATA frame, which real
        # sites send mid-page. So the compressed stream itself says when it ends.
        if not self.gzip:
            return self.place(data, not data)
        if self.closed:
            return b""
        try:
            plain = self.inflate.decompress(data) if data else b""
        except zlib.error:
            self.closed = True  # a damaged page must not take the connection down
            return b""
        end = self.inflate.eof
        out = self.place(plain, end)
        self.closed = end
        packed = self.deflate.compress(out) if out else b""
        if not out and not end:
            return b""
        return packed + self.deflate.flush(zlib.Z_FINISH if end else zlib.Z_SYNC_FLUSH)

    def place(self, data, end):
        if self.done:
            return data
        self.pending += data
        match = HEAD.search(self.pending)
        if match is None and not end and len(self.pending) < SEARCH_LIMIT:
            return b""
        if match is None:
            match = HTML.search(self.pending) or DOCTYPE.search(self.pending)
        at = match.end() if match else (3 if self.pending.startswith(b"\xef\xbb\xbf") else 0)
        self.done = True
        result = bytes(self.pending[:at]) + INJECTED + bytes(self.pending[at:])
        self.pending.clear()
        return result


def without_empty(transform):
    """An empty piece is how HTTP/1.1 says that the page is over, so never send one.

    Google's page starts with single-byte packets that are held back; the empty answers
    for them ended the page, and the browser showed it blank.
    """
    return lambda data: [out] if (out := transform(data)) else []


def wants_document(request):
    destination = request.headers.get("sec-fetch-dest", "").lower()
    if destination:
        return destination in DOCUMENTS
    return "text/html" in request.headers.get("accept", "").lower()


class PurelineVideo:
    def __init__(self, classify=None):
        self.classify = classify
        self.slots = asyncio.Semaphore(PARALLEL_FRAMES)
        self.picture_slots = asyncio.Semaphore(PARALLEL_PICTURES)
        self.picture_locks = WeakValueDictionary()
        self.known = OrderedDict()
        self.counts = {}
        self.limit = WholeVideo()

    def count(self, name):
        self.counts[name] = self.counts.get(name, 0) + 1

    def requestheaders(self, flow):
        request = flow.request
        if request.path in PATHS:
            # The image add-on streams uploads; this one ends here and is read.
            request.stream = False
            try:
                size = int(request.headers.get("content-length", ""))
            except ValueError:
                size = 0
            if request.method == "POST" and not 0 < size <= MAXIMUM_FRAME_BYTES:
                flow.response = self.reply(413, {"action": "error"})
            return
        if request.method in ("GET", "POST") and wants_document(request):
            # Only encodings that can be edited while streaming.
            request.headers["accept-encoding"] = "gzip"
            # A 304 could revive a copy stored before the script was added.
            for name in ("if-none-match", "if-modified-since"):
                request.headers.pop(name, None)

    async def request(self, flow):
        if flow.request.path not in PATHS or flow.response is not None:
            return
        if flow.request.method == "OPTIONS":
            flow.response = self.reply(204, None)
            return
        body = flow.request.raw_content or b""
        if (flow.request.method != "POST" or not 0 < len(body) <= MAXIMUM_FRAME_BYTES
                or not body.startswith(b"\xff\xd8\xff")):
            flow.response = self.reply(400, {"action": "error"})
            return
        if flow.request.path == PICTURE_PATH:
            await self.picture(flow, body)
            return
        try:
            async with asyncio.timeout(FRAME_SECONDS):
                async with self.slots:
                    action = await self.verdict(body)
        except Exception:
            self.count("frame_failure")
            flow.response = self.reply(503, {"action": "error"})  # stays blurred
            return
        self.count("frame_" + action)
        answer, rule = {"action": action}, self.limit.current()
        if rule["enabled"]:  # the page counts, since only it knows which video this is
            answer["whole_video"] = {"share": rule["share"], "at_least": rule["at_least"]}
        flow.response = self.reply(200, answer)

    async def picture(self, flow, body):
        digest = hashlib.sha256(body).digest()
        try:
            async with asyncio.timeout(PICTURE_SECONDS):
                # Duplicate uploads wait outside the six GPU places. A cancelled
                # owner releases the lock so the next waiter can retry.
                async with self.picture_locks.setdefault(digest, asyncio.Lock()):
                    action = await self.picture_action(digest, body)
        except Exception:
            self.count("picture_failure")
            flow.response = self.reply(503, {"action": "error"})  # stays blurred
            return
        self.count("picture_" + action)
        flow.response = self.reply(200, {"action": action})

    async def picture_action(self, digest, body):
        if self.classify is None:
            images = ctx.master.addons.get("purelineverifiedfilter")
            if images is None or not images._ready():
                raise RuntimeError("runtime not ready")
            generation = images.pool.cache_generation
        else:
            generation = self.classify
        key = (generation, digest)
        action, until = self.known.get(key, (None, 0))
        if until > time.monotonic():
            return action
        async with self.picture_slots:
            action, complete = await self.verdict(body, remember=True)
        if generation is not None and complete:
            self.known[key] = (action, time.monotonic() + KNOWN_SECONDS)
            if len(self.known) > KNOWN_PICTURES:
                self.known.popitem(last=False)
        return action

    async def verdict(self, body, remember=False):
        if self.classify is not None:
            action = await self.classify(body)
            return (action, True) if remember else action
        images = ctx.master.addons.get("purelineverifiedfilter")
        if images is None or not images._ready():
            raise RuntimeError("runtime not ready")
        value = await images.pool.inspect_frame(body, "image/jpeg", images.admission.waves.current,
                                                 remember=remember)
        action = value["decision"]["action"]
        complete = value["decision"].get("modelEvidenceComplete") is True
        if action == "allow" and not complete:
            raise RuntimeError("incomplete evidence")
        return (action, complete) if remember else action

    @staticmethod
    def reply(status, value):
        # Sandboxed frames have an opaque origin, hence the open CORS header. The
        # endpoint only answers about a picture the caller already holds.
        return http.Response.make(status, b"" if value is None else json.dumps(value).encode(), {
            "content-type": "application/json", "cache-control": "no-store",
            "access-control-allow-origin": "*", "access-control-allow-headers": "content-type",
            "access-control-allow-methods": "POST", "cross-origin-resource-policy": "cross-origin"})

    def responseheaders(self, flow):
        response, request = flow.response, flow.request
        if response is None or request.path in PATHS:
            return
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if mime.startswith(MEDIA_TYPES):
            # Keep the browser from reusing the page's own copy for ours.
            vary = response.headers.get("vary", "")
            if "origin" not in vary.lower() and vary.strip() != "*":
                response.headers["vary"] = f"{vary}, Origin" if vary else "Origin"
        if (mime.startswith(MEDIA_TYPES) and "origin" in request.headers
                and "access-control-allow-origin" not in response.headers
                and "cookie" not in request.headers):
            # Lets the look-ahead copy read pixels. Never for requests that carry
            # cookies: that would let a site read another site's private video.
            response.headers["access-control-allow-origin"] = "*"
        if mime not in ("text/html", "application/xhtml+xml") or not wants_document(request):
            return
        if (mime == "application/xhtml+xml" or request.method == "HEAD" or response.status_code in (204, 304)
                or 300 <= response.status_code < 400 or "attachment" in response.headers.get("content-disposition", "")):
            return
        encoding = response.headers.get("content-encoding", "").strip().lower()
        if encoding not in ("", "identity", "gzip"):
            self.count("page_encoding_unsupported")
            return
        for name in ("content-security-policy",):
            policies = response.headers.get_all(name)
            if policies:
                # One header may hold several comma-separated policies; all apply.
                response.headers.set_all(name, [
                    ", ".join(allow_guard(p) for p in value.split(",")) for value in policies])
        for name in ("content-length", "etag", "last-modified", "content-md5", "digest", "accept-ranges"):
            response.headers.pop(name, None)
        # HTTP/1.1 needs explicit framing once the length is unknown.
        if response.http_version == "HTTP/1.1":
            response.headers["transfer-encoding"] = "chunked"
        response.stream = without_empty(Injector(encoding if encoding == "gzip" else ""))
        self.count("page_guarded")


addons = [PurelineVideo()]
