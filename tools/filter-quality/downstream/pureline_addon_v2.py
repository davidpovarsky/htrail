"""Pureline trial add-on: conservative image inspection, streaming and aggregate diagnostics.

No raw image bytes, URLs, headers, hostname, cookies or credentials are logged.
Preserves the existing content policy. Extracted embedded images use the same policy.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from time import monotonic

from mitmproxy import http
from downstream.pureline_http_addon import LocalImageFilterAddon, apply_replacement
from downstream.embedded_http import EmbeddedHTTP
from downstream.fair_admission import TERMINAL_KEY
from downstream.process_pool import WORKER_FAILURE_CATEGORIES
from local_image_filter.image.rewrite import create_failure_placeholder
from downstream.http_input import AMBIGUOUS, image_destination, image_response, bounded_content, BoundedContentError

STREAMING_TYPES = frozenset({
    "text/event-stream", "application/x-ndjson", "application/stream+json",
    "application/x-protobuf",
})


# Fixed diagnostic vocabulary only. Never include an origin header, URL,
# exception message, image bytes or arbitrary reason text in a counter key.
IMAGE_INSPECTION_TIMEOUT_PHASES = frozenset({"acquisition", "dispatch", "service", "pool-queue", "execution"})
IMAGE_PIPELINE_FAILURE_REASONS = frozenset({
    "model-failure", "missing-rewrite", "policy-error",
    "inspection-timeout", "inspection-queue-full", "worker-failure",
    "image-encoded-too-large", "image-decoded-too-large", "image-decode-error",
    "image-encoding-member-limit", "unsupported-content-encoding",
})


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
    if len(body) >= 16 and body[4:8] == b"ftyp":
        brands = {body[8:12], body[12:16]}
        if brands & {b"avif", b"avis"}:
            return "image/avif"
        if brands & {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}:
            return "image/heic"
    return None


class PurelineRemoteFilter(LocalImageFilterAddon):
    def __init__(self) -> None:
        super().__init__()
        self._counts: Counter[str] = Counter()
        self._last_write = monotonic()
        self._health_file: Path | None = None
        self.embedded = EmbeddedHTTP()

    def running(self) -> None:
        super().running()
        self.embedded.start()
        assert self.runtime is not None
        self._health_file = (
            self.runtime.settings.path("diagnostics.directory") / "transport-summary.json"
            if self.runtime.settings.section("diagnostics").get("enabled", False) else None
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

    def _count_image_pipeline_failure(self, reason: object, *, metadata=None) -> None:
        bucket = reason if type(reason) is str and reason in IMAGE_PIPELINE_FAILURE_REASONS else "unknown"
        metadata = metadata if type(metadata) is dict else {}
        # Add bounded detail before the existing aggregate may flush. Every
        # terminal response reaches this same path once; cleanup does not count.
        if bucket == "inspection-timeout":
            value = metadata.get("pureline_terminal_phase")
            phase = value if type(value) is str and value in IMAGE_INSPECTION_TIMEOUT_PHASES else "unknown"
            self._counts["image_pipeline_failure_timeout_phase_" + phase.replace("-", "_")] += 1
        elif bucket == "worker-failure":
            value = metadata.get("pureline_worker_failure_category")
            category = value if type(value) is str and value in WORKER_FAILURE_CATEGORIES else "unknown"
            self._counts["image_pipeline_failure_worker_category_" + category.replace("-", "_")] += 1
        self._counts["image_pipeline_failure_reason_" + bucket.replace("-", "_")] += 1
        self._count("image_pipeline_failure")

    @staticmethod
    def _mime_type(response: http.Response) -> str:
        return response.headers.get("content-type", "").split(";", 1)[0].lower().strip()

    def requestheaders(self, flow: http.HTTPFlow) -> None:
        # This server does not inspect or rewrite upload bodies. Use the public
        # streaming seam instead of retaining complete uploads in the parent.
        flow.request.stream = True
        if flow.request.method == "GET" and image_destination(flow.request):
            # A client validator may refer to bytes never inspected here, and a
            # range is not a complete image. Inspect a full representation before
            # allowing it; preserve the client's other cache-control directives.
            for header in ("if-none-match", "if-modified-since", "range", "if-range"):
                flow.request.headers.pop(header, None)
        if 'accept-encoding' in flow.request.headers:
            from downstream.mime_prefix import supported_accept_encoding
            flow.request.headers['accept-encoding'] = supported_accept_encoding(flow.request.headers['accept-encoding'])
        self.embedded.requestheaders(flow)

    def request(self, flow: http.HTTPFlow) -> None:
        self.embedded.request(flow)

    def responseheaders(self, flow: http.HTTPFlow) -> None:
        response = flow.response
        if response is None:
            return
        # Synthetic/edited responses bypass the network prefix state. Apply the
        # same bounded representation check before any transparent path.
        if (response.raw_content is not None and not image_response(flow)
                and not flow.metadata.get(TERMINAL_KEY)
                and flow.request.method.upper() != 'HEAD'
                and response.status_code not in {204, 304}
                and not 100 <= response.status_code < 200):
            from downstream.mime_prefix import buffered_prefix, PrefixFailure, SNIFFED_KEY
            try:
                detected = buffered_prefix(response)
                if detected.startswith('image/'):
                    response.headers['content-type'] = detected
                    flow.metadata[SNIFFED_KEY] = detected
            except PrefixFailure as error:
                body, content_type = create_failure_placeholder(b'', text='Content classification unavailable')
                apply_replacement(response, body, content_type, reason=error.reason)
                flow.metadata[TERMINAL_KEY] = error.reason
                response.stream = False
                self._count('mime_prefix_rejected')
                return
        if not flow.metadata.get(TERMINAL_KEY):
            # Origin-supplied labels are not proof of this runtime's inspection.
            for name in list(response.headers):
                if name.lower().startswith("x-local-image-filter"):
                    response.headers.pop(name, None)
        mime = self._mime_type(response)
        if image_response(flow):
            response.stream = False
            return  # image responses must be buffered so the AI can analyze
        if self.embedded.responseheaders(flow):
            return
        # HTML has a separate bounded embedded-image routing stream. Other
        # non-image resources retain their original bytes and streaming path.
        response.stream = True
        self._count("streamed_nonimage")

    async def response(self, flow: http.HTTPFlow) -> None:
        response = flow.response
        if response is None:
            return
        mime = self._mime_type(response)
        if not image_response(flow):
            return
        if 300 <= response.status_code < 400 and (mime.startswith("image/") or image_destination(flow.request)):
            # Preserve the redirect and Location, but there is no reason to
            # transfer an uninspected image body on the intermediate response.
            response.raw_content = b""
            for name in ("content-encoding", "transfer-encoding", "content-range", "etag", "content-md5", "digest"):
                response.headers.pop(name, None)
            response.headers["content-length"] = "0"
            self._count("image_redirect_body_removed")
            return
        try:
            content = bounded_content(response, int(self.runtime.settings.section("proxy").get(
                "max_body_bytes", 4_194_304)))
        except BoundedContentError as error:
            body, content_type = create_failure_placeholder(b"", text="Image decoding unavailable")
            apply_replacement(response, body, content_type, reason=error.reason)
            self._count_image_pipeline_failure(error.reason)
            return
        if mime in AMBIGUOUS or image_destination(flow.request):
            if recognized := sniff_image_mime(content):
                response.headers["content-type"] = recognized
                mime = recognized
                self._count("image_mime_corrected")
            elif image_destination(flow.request) and not mime.startswith("image/"):
                # Unknown bytes requested as an image cannot inherit the
                # non-image eligibility exemption merely from an origin label.
                body, content_type = create_failure_placeholder(b"", text="Image format unavailable")
                apply_replacement(response, body, content_type, reason="image-destination-format-unavailable")
                self._count("image_destination_format_unavailable")
                return
        if response.status_code >= 500:
            self._count("origin_http_5xx")
        elif response.status_code >= 400:
            self._count("origin_http_4xx")
        if response.status_code >= 400 and mime.startswith("image/"):
            # The inherited eligibility helper ignores non-2xx responses.
            # A renderer may still recognize their image bytes; keep the
            # origin error explicit without forwarding an unchecked raster.
            body, content_type = create_failure_placeholder(b"", text="Image origin unavailable")
            apply_replacement(response, body, content_type, reason="image-origin-http-error")
            return
        await super().response(flow, inspected_content=content)
        action = response.headers.get("x-local-image-filter", "")
        if action in {"allow", "blur", "replace"}:
            self._count(f"image_{action}")
        if response.headers.get("x-local-image-filter-reason") in {
            "model-failure", "missing-rewrite", "policy-error",
            "inspection-timeout", "inspection-queue-full", "worker-failure",
        }:
            self._count_image_pipeline_failure(response.headers.get("x-local-image-filter-reason"), metadata=flow.metadata)

        self.embedded.complete_image(flow)

    async def done(self):
        await self.embedded.close()

    def error(self, flow: http.HTTPFlow) -> None:
        self.embedded.error(flow)
        # Only aggregate counts. Never log hostnames, request paths or TLS errors
        # verbatim: they might contain sensitive user information.
        self._count("transport_errors")


addons = [PurelineRemoteFilter()]
