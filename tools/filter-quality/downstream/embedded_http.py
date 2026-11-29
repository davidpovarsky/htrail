"""mitmproxy integration for transient embedded-image routing.

Every uninspected virtual image is returned to the existing image hooks; only
previously completed allow/blur bytes and generated placeholders skip inference.
"""
from __future__ import annotations
import asyncio
import re
from mitmproxy import http
from downstream.embedded_images import EmbeddedStore, DocumentStream, PREFIX, CONTAINMENT_POLICY
from downstream.fair_admission import TERMINAL_KEY
from downstream.pureline_http_addon import apply_replacement
from local_image_filter.image.rewrite import create_failure_placeholder

ENTRY_KEY = "pureline_embedded_entry"
TRANSFORMED_KEY = "pureline_embedded_document"
REPRESENTATION_HEADERS = ("content-length", "etag", "content-md5", "digest", "content-digest",
                          "repr-digest", "last-modified", "accept-ranges", "content-range")


def identity(flow):
    request = flow.request
    owner = str(flow.client_conn.peername[0])
    if not owner or len(owner) > 256:
        raise ValueError("invalid-peer-identity")
    # A trailing DNS dot is still a distinct browser origin. Never collapse it
    # when binding opaque capabilities to the requesting document's authority.
    origin = (request.scheme.lower(), request.host.lower(), int(request.port))
    return owner, origin


class EmbeddedHTTP:
    def __init__(self):
        self.store = EmbeddedStore()
        self.reaper = None

    def start(self):
        if self.reaper is not None:
            raise RuntimeError("embedded-expiry-already-owned")
        self.reaper = asyncio.create_task(self._expire())

    async def _expire(self):
        while True:
            await asyncio.sleep(5)
            self.store.expire()

    async def close(self):
        if self.reaper is not None:
            self.reaper.cancel()
            await asyncio.gather(self.reaper, return_exceptions=True)
            self.reaper = None
        self.store.close()

    def requestheaders(self, flow):
        request = flow.request
        path = request.path.split("?", 1)[0]
        if path.startswith(PREFIX):
            token = path[len(PREFIX):]
            try:
                owner, origin = identity(flow)
                valid = (request.method == "GET" and re.fullmatch(r"[a-f0-9]{48}", token)
                         and request.path == PREFIX + token
                         and request.headers.get("content-length", "0") == "0"
                         and "transfer-encoding" not in request.headers
                         and self.store.resolve(token, owner, origin) is not None)
            except (ValueError, TypeError, AttributeError, IndexError):
                valid = False
            if not valid:
                self.placeholder(flow, "embedded-image-unavailable")
                request.stream = False
                return
            if self.store.resolve(token, owner, origin).filtered:
                # These bytes were completed by this exact running policy.
                # They do not need a new payload permit or model admission.
                self.request(flow)
                request.stream = False
                return
        if (request.headers.get("sec-fetch-dest", "").lower() in {"document", "iframe", "frame"}
                or "text/html" in request.headers.get("accept", "").lower()):
            # A pre-VPN cached document must not be silently revalidated through
            # an empty 304 that carries none of the document protection headers.
            for name in ("if-none-match", "if-modified-since", "range", "if-range"):
                request.headers.pop(name, None)
            request.headers["cache-control"] = "no-cache"
            # gzip remains streamed/recompressed. Avoid unsupported brotli
            # expansion APIs with no maximum-output bound.
            request.headers["accept-encoding"] = "gzip, identity"

    @staticmethod
    def placeholder(flow, reason):
        body, mime = create_failure_placeholder(b"", text="Embedded image unavailable")
        flow.response = http.Response.make(200, body, {"content-type": mime})
        apply_replacement(flow.response, body, mime, reason=reason)
        flow.metadata[TERMINAL_KEY] = reason

    def request(self, flow):
        path = flow.request.path.split("?", 1)[0]
        if not path.startswith(PREFIX):
            return
        # This namespace is always consumed locally. Unknown capabilities must
        # never turn into an origin request or reveal another peer's bytes.
        if flow.response is not None:
            return
        token = path[len(PREFIX):]
        try:
            owner, origin = identity(flow)
            valid = (flow.request.method == "GET" and re.fullmatch(r"[a-f0-9]{48}", token)
                     and flow.request.path == PREFIX + token)
            entry = self.store.resolve(token, owner, origin) if valid else None
        except (ValueError, TypeError, AttributeError, IndexError):
            entry = None
        if entry is None:
            self.placeholder(flow, "embedded-image-unavailable")
            return
        headers = {"content-type": entry.mime, "cache-control": "no-store", "x-content-type-options": "nosniff"}
        flow.response = http.Response.make(200, entry.body, headers)
        flow.metadata[ENTRY_KEY] = (token, owner, origin)
        if entry.filtered:
            flow.response.headers["x-local-image-filter"] = entry.action
            flow.response.headers["x-local-image-filter-cache"] = "hit"
            flow.response.headers["x-local-image-filter-reason"] = "policy"
            flow.metadata[TERMINAL_KEY] = "embedded-verified-cache"

    def responseheaders(self, flow):
        response = flow.response
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if mime not in {"text/html", "application/xhtml+xml"}:
            return False
        # Multiple enforced policies are intersected by browsers. Preserve
        # existing policies, report-only policy and all meta policies verbatim.
        origin_policies = response.headers.get_all("content-security-policy")
        response.headers.add("content-security-policy", CONTAINMENT_POLICY)
        response.headers["x-pureline-embedded-images"] = "contained"
        response.headers["cache-control"] = "no-store"
        if flow.request.method == "HEAD" or response.status_code in {204, 304}:
            return False
        encoding = response.headers.get("content-encoding", "").strip().lower()
        charset_match = re.search(r"charset\s*=\s*[\"']?([^;\"'\s]+)", response.headers.get("content-type", ""), re.I)
        charset = charset_match.group(1).lower() if charset_match else "utf-8"
        if (mime != "text/html" or encoding not in {"", "identity", "gzip", "deflate"}
                or charset not in {"utf-8", "utf8", "us-ascii", "iso-8859-1", "windows-1252"}):
            self.store.counts["containment_only_encoding"] += 1
            response.stream = True
            return True
        try:
            owner, origin = identity(flow)
            stream = DocumentStream(self.store, flow.id, flow.client_conn.id, owner, origin, origin_policies, encoding)
        except (ValueError, TypeError, AttributeError, IndexError):
            self.store.counts["containment_only_capacity"] += 1
            response.stream = True
            return True
        for header in REPRESENTATION_HEADERS:
            response.headers.pop(header, None)
        response.headers["cache-control"] = "no-store"
        response.headers["x-pureline-embedded-images"] = "routed-and-contained"
        flow.metadata[TRANSFORMED_KEY] = True
        if response.raw_content is not None:
            # mitmproxy 12.2.3 emulates responseheaders for a response created
            # in request(), then calls send_response() directly. That path
            # never invokes a stream callback. Transform the already present
            # wire representation through the SAME bounded parser before any
            # response bytes can be sent. Network response heads have None.
            raw = response.raw_content
            response.raw_content = (b"".join(stream(raw)) if raw else b"") + b"".join(stream(b""))
            response.stream = False
            response.headers.pop("transfer-encoding", None)
            response.headers["content-length"] = str(len(response.raw_content))
            self.store.counts["documents_materialized"] += 1
        else:
            response.stream = stream
        return True

    def complete_image(self, flow):
        marker = flow.metadata.get(ENTRY_KEY)
        response = flow.response
        if marker is not None and response is not None and not flow.metadata.get(TERMINAL_KEY):
            token, owner, origin = marker
            action = response.headers.get("x-local-image-filter", "")
            if action in {"allow", "blur"}:
                self.store.complete(token, owner, origin, response.content or b"",
                                    response.headers.get("content-type", "").split(";", 1)[0], action)

    def finish_response(self, flow):
        self.store.close_document(flow.id)
        if flow.metadata.get(TRANSFORMED_KEY) and flow.response is not None and flow.response.trailers:
            for header in REPRESENTATION_HEADERS:
                flow.response.trailers.pop(header, None)

    def error(self, flow):
        self.store.close_document(flow.id)

    def client_disconnected(self, client):
        self.store.close_client(client.id)
