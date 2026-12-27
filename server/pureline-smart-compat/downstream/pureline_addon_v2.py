"""Pureline trial add-on: conservative image inspection, streaming and aggregate diagnostics.

No raw image bytes, URLs, headers, hostname, cookies or credentials are logged.
Preserves the existing content policy. All allowed images are forwarded unchanged.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from time import monotonic

from mitmproxy import http
from downstream.pureline_http_addon import LocalImageFilterAddon, apply_replacement
from local_image_filter.image.rewrite import create_failure_placeholder
from downstream.http_input import image_destination, image_response, bounded_content, BoundedContentError

STREAMING_TYPES = frozenset({
    "text/event-stream",
    "application/x-ndjson",
    "application/stream+json",
    "application/x-protobuf",
})

MIME_ALIASES = {
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "image/x-png": "image/png",
    "image/apng": "image/png",
    "image/vnd.microsoft.icon": "image/x-icon",
    "image/ico": "image/x-icon",
    "image/icon": "image/x-icon",
    "image/x-ms-bmp": "image/bmp",
}


def strip_unsupported_accept(accept_value: str) -> str:
    """Remove image/jxl negotiation tokens so CDNs serve decodable AVIF/WebP/JPEG."""
    if "image/jxl" not in accept_value.lower():
        return accept_value
    kept = [
        part.strip()
        for part in accept_value.split(",")
        if part.strip() and not part.strip().lower().startswith("image/jxl")
    ]
    return ", ".join(kept) if kept else "*/*"


_DTD_TOKEN = re.compile(rb"<!--|<\?|['\"\[\]>]")


def _doctype_end(body: bytes, pos: int) -> int:
    # Skip the declaration without expanding entities or reading an external subset.
    subset = False
    while token := _DTD_TOKEN.search(body, pos):
        part, pos = token.group(), token.end()
        if part == b">":
            if not subset:
                return pos
        elif part in (b"[", b"]"):
            subset = part == b"["
        else:
            closing = {b"<!--": b"-->", b"<?": b"?>"}.get(part, part)
            end = body.find(closing, pos)
            if end < 0:
                break
            pos = end + len(closing)
    return -1


def _svg_root(body: bytes) -> bool:
    # Only examine the prolog. Parsing an untrusted XML tree belongs in the isolated renderer.
    if body.startswith((b"\xff\xfe", b"\xfe\xff", b"\0\0\xfe\xff", b"<\0", b"\0<", b"\0\0\0<")):
        body = body.replace(b"\0", b"").removeprefix(b"\xff\xfe").removeprefix(b"\xfe\xff")
    pos = 3 if body.startswith(b"\xef\xbb\xbf") else 0
    while True:
        pos = _XML_SPACE.match(body, pos).end()
        if body.startswith(b"<!--", pos):
            end = body.find(b"-->", pos + 4)
            if end < 0:
                return False
            pos = end + 3
        elif body.startswith(b"<?", pos):
            end = body.find(b"?>", pos + 2)
            if end < 0:
                return False
            pos = end + 2
        elif body[pos:pos + 9].upper() == b"<!DOCTYPE":
            end = _doctype_end(body, pos + 9)
            if end < 0:
                return bool(_SVG_START.match(body, pos))
            pos = end
        else:
            return bool(_SVG_START.match(body, pos))


_XML_SPACE = re.compile(rb"[ \t\r\n]*")
_SVG_START = re.compile(rb"<(?:!DOCTYPE\s+)?(?:[\w.-]+:)?svg(?=[\s/>])", re.I)
_IMAGE_BRAND = re.compile(rb"avif|avis|heic|heix|hevc|hevx|mif1|msf1")


def sniff_image_mime(body: bytes) -> str | None:
    """Recognize safe image signatures; do not trust a filename or URL."""
    if body.startswith(bytes.fromhex("ffd8ff")):
        return "image/jpeg"
    if body.startswith(bytes.fromhex("89504e470d0a1a0a")):
        return "image/png"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    if body.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if body.startswith(b"\x00\x00\x01\x00") and len(body) >= 6:
        return "image/x-icon"
    if body.startswith(b"BM") and len(body) >= 26:
        return "image/bmp"
    if body.startswith((b"II*\0", b"MM\0*")):
        return "image/tiff"
    if body.startswith((b"\xff\x0a", b"\0\0\0\x0cJXL \r\n\x87\n")):
        return "image/jxl"
    if len(body) >= 16 and body[4:8] == b"ftyp":
        # Skip the minor version and stop at the box boundary, even with a large-size header.
        end = int.from_bytes(body[:4], "big") or len(body)
        start = 8
        if end == 1:
            end = int.from_bytes(body[8:16], "big")
            start = 16
        detected = None
        for brand in _IMAGE_BRAND.finditer(body, start, min(end, len(body))):
            if brand.start() % 4 or brand.start() == start + 4:
                continue
            if brand.group() in {b"avif", b"avis"}:
                return "image/avif"
            detected = "image/heic"
        return detected
    if _svg_root(body):
        return "image/svg+xml"
    return None


class PurelineRemoteFilter(LocalImageFilterAddon):
    def __init__(self) -> None:
        super().__init__()
        self._counts: Counter[str] = Counter()
        self._last_write = monotonic()
        self._health_file: Path | None = None

    def running(self) -> None:
        super().running()
        assert self.runtime is not None
        self._health_file = (
            self.runtime.settings.path("diagnostics.directory") / "transport-summary.json"
            if self.runtime.settings.section("diagnostics").get("enabled", False)
            else None
        )

    def _count(self, event: str) -> None:
        self._counts[event] += 1
        now = monotonic()
        if self._health_file and (
            now - self._last_write > 10 or sum(self._counts.values()) % 50 == 0
        ):
            tmp = self._health_file.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(dict(sorted(self._counts.items())), indent=2) + "\n")
                tmp.replace(self._health_file)
            except OSError:
                # Observability must never interrupt an image response.
                self._health_file = None
            self._last_write = now

    @staticmethod
    def _mime_type(response: http.Response) -> str:
        return response.headers.get("content-type", "").split(";", 1)[0].lower().strip()

    def requestheaders(self, flow: http.HTTPFlow) -> None:
        # Prevent origins from negotiating undecodable JPEG-XL when standard rasters exist.
        accept = flow.request.headers.get("accept")
        if accept and "image/jxl" in accept.lower():
            flow.request.headers["accept"] = strip_unsupported_accept(accept)
        # This server does not inspect or rewrite upload bodies. Use the public
        # streaming seam instead of retaining complete uploads in the parent.
        flow.request.stream = True

    def responseheaders(self, flow: http.HTTPFlow) -> None:
        response = flow.response
        if response is None:
            return
        if image_response(flow):
            response.stream = False
            return  # image responses must be buffered so the AI can analyze
        # No downstream inspection mutates non-image bodies. Let HTML, CSS,
        # JavaScript and streams render while independent images are inspected.
        response.stream = True
        self._count("streamed_nonimage")

    async def response(self, flow: http.HTTPFlow) -> None:
        response = flow.response
        if response is None:
            return
        mime = self._mime_type(response)
        if not image_response(flow):
            return
        try:
            content = bounded_content(
                response,
                int(self.runtime.settings.section("proxy").get("max_body_bytes", 4_194_304)),
            )
        except BoundedContentError as error:
            body, content_type = create_failure_placeholder(b"", text="Image decoding unavailable")
            apply_replacement(response, body, content_type, reason=error.reason)
            self._count("image_pipeline_failure")
            return
        status = response.status_code
        if mime in MIME_ALIASES:
            response.headers["content-type"] = MIME_ALIASES[mime]
            self._count("image_mime_corrected")
        elif mime == "image/jxl" or not mime.startswith("image/"):
            if recognized := sniff_image_mime(content):
                response.headers["content-type"] = recognized
                if recognized == "image/svg+xml":
                    flow.metadata["pureline_was_svg"] = True
                self._count("image_mime_corrected")
            elif content and image_destination(flow.request):
                # A partial image may have neither a signature nor a trustworthy type.
                body, content_type = create_failure_placeholder(b"", text="Image decoding unavailable")
                apply_replacement(response, body, content_type, reason="image-destination-format-unavailable")
                self._count("image_pipeline_failure")
                return
        if response.status_code >= 500:
            self._count("origin_http_5xx")
        elif response.status_code >= 400:
            self._count("origin_http_4xx")
        # True redirects were excluded above. Preserve the partial-content eligibility check.
        judged_status = (status not in (200, 206) and bool(content)
                         and self._mime_type(response).startswith("image/"))
        if judged_status:
            response.status_code = 200
        await super().response(flow, inspected_content=content)
        if judged_status and response.headers.get("x-local-image-filter") != "replace":
            response.status_code = status
        action = response.headers.get("x-local-image-filter", "")
        if action in {"allow", "blur", "replace"}:
            self._count(f"image_{action}")
        if response.headers.get("x-local-image-filter-reason") in {
            "model-failure",
            "missing-rewrite",
            "policy-error",
            "inspection-timeout",
            "inspection-queue-full",
            "worker-failure",
        }:
            self._count("image_pipeline_failure")

    def error(self, flow: http.HTTPFlow) -> None:
        # Only aggregate counts. Never log hostnames, request paths or TLS errors
        # verbatim: they might contain sensitive user information.
        self._count("transport_errors")


addons = [PurelineRemoteFilter()]
