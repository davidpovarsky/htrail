"""Pinned downstream runtime with fair, payload-bounded image admission."""
from __future__ import annotations
import asyncio
import base64
import hashlib
import sys
import time
from pathlib import Path
from types import SimpleNamespace

PACKAGE = Path(__file__).resolve().parents[1]
if str(PACKAGE) not in sys.path:
    sys.path.insert(0, str(PACKAGE))
from runtime_contract import prepare_runtime
prepare_runtime()
from downstream.pureline_addon_v2 import PurelineRemoteFilter
from downstream.pureline_http_addon import apply_replacement
from local_image_filter.image.rewrite import create_failure_placeholder
from downstream.process_pool import BoundedProcessPool
from downstream.worker_protocol import decode_outcome
from downstream.http_input import AMBIGUOUS, DEADLINE_KEY, MAXIMUM_IMAGE_BYTES, image_response
from downstream.http_body_bounds import install_http_body_bounds
from downstream.fair_admission import (
    FairAdmission, AdmissionFailure, BODYLESS_KEY, TERMINAL_KEY,
)
from mitmproxy import ctx, http


IMAGE_ENDINGS = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".ico", ".bmp")


def own_revocation_list(request):
    """mitmproxy answers this path itself, on any site, so nothing from the web passes through here unjudged."""
    tls = ctx.master.addons.get("tlsconfig") if request.path.endswith(".crl") else None
    return bool(tls) and request.path.endswith(tls.crl_path())


def critical_resource(request):
    """Scheduling hints only: every response still undergoes MIME inspection."""
    destination = request.headers.get("sec-fetch-dest", "").lower()
    if destination in {"document", "iframe", "frame", "script", "style", "font",
                       "audio", "video", "worker", "sharedworker", "serviceworker"}:
        return True
    # Scripts fetch icon files as text and print whatever comes back. Unqueued, a busy moment
    # answered them with a PNG, which nationalgeographic.com then showed as pages of garbage.
    if request.path.partition("?")[0].lower().endswith(IMAGE_ENDINGS):
        return False
    accept = request.headers.get("accept", "").lower()
    return any(mime in accept for mime in (
        "text/html", "text/css", "application/javascript", "text/javascript",
        "application/json", "text/event-stream", "application/wasm",
    ))


def as_svg_for_scripts(flow):
    """A script that fetched an SVG as text gets SVG back, holding only what may be shown.

    It puts the answer into the page as text, so the bytes of a PNG appear as garbage.
    """
    response = flow.response
    if (response is None or not response.headers.get("x-local-image-filter")
            or flow.request.headers.get("sec-fetch-dest", "").lower() != "empty"
            or not (flow.metadata.get("pureline_was_svg")
                    or flow.request.path.partition("?")[0].lower().endswith(".svg"))):
        return
    mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mime not in {"image/png", "image/jpeg", "image/webp"}:
        return
    inner = b""
    if response.headers["x-local-image-filter"] != "replace":
        inner = (b'<image width="100%" height="100%" href="data:' + mime.encode() + b";base64,"
                 + base64.b64encode(response.content) + b'"/>')
    response.content = b'<svg xmlns="http://www.w3.org/2000/svg">' + inner + b"</svg>"
    response.headers["content-type"] = "image/svg+xml"


def finish_picture(flow):
    as_svg_for_scripts(flow)
    # The rewrite adapter sets a length even for chunked messages. Keep the framing and trailers.
    if "transfer-encoding" in flow.response.headers:
        flow.response.headers.pop("content-length", None)


# Fonts and scripts are often sent without a real type, so they must be read before we know they
# are no picture. These extra places are for that alone; a real picture still waits for the engine.
UNTYPED_PLACES = 24


class PurelineVerifiedFilter(PurelineRemoteFilter):
    def __init__(self):
        super().__init__()
        self.pool = None
        self.active_inspections = {}
        self.reserved_images = {}
        self.request_waiters = {}
        self.untyped = set()
        self.bounds = None
        self.header_capacity = 10
        self.header_timeout = 18.0
        self.inspection_timeout = 18.0
        self.queue_timeout = 54.0
        self.header_peak_active = 0
        self.admission = FairAdmission(self.header_capacity)

    def load(self, loader):
        super().load(loader)
        try:
            self.bounds = install_http_body_bounds()
            self.bounds.cancel_flow = self._cancel_flow
            self.bounds.replace_flow = self._replace
        except Exception:
            ctx.log.error("Pureline refused unverified HTTP transport source")
            raise SystemExit(78)

    def create_runtime(self, settings):
        if settings.section("proxy").get("fail_action") != "replace":
            raise RuntimeError("The bounded candidate requires fail-closed replacement")
        maximum = int(settings.section("proxy").get("max_body_bytes", MAXIMUM_IMAGE_BYTES))
        if not 0 < maximum <= MAXIMUM_IMAGE_BYTES:
            raise RuntimeError("Image body limit must not exceed the verified 4 MiB ceiling")
        if self.bounds is not None:
            self.bounds.maximum_bytes = maximum
        return SimpleNamespace(settings=settings, selected_providers={"execution": ["isolated-process"]})

    async def running(self):
        super().running()
        self.eligibility.allowed_content_types.update({
            "image/svg+xml",
            "image/x-icon",
            "image/vnd.microsoft.icon",
            "image/ico",
            "image/bmp",
            "image/x-ms-bmp",
            "image/jpg",
            "image/pjpeg",
            "image/apng",
        })
        proxy = self.runtime.settings.section("proxy")
        workers = min(int(self.runtime.settings.section("runtime").get("process_workers", 2)),
                      int(proxy.get("max_parallel_images", 2)),
                      int(self.runtime.settings.section("runtime").get("max_concurrent_inference", 1)))
        queued = int(proxy.get("max_queued_images", 8))
        self.header_capacity = workers + queued
        self.header_timeout = float(proxy.get("request_timeout_seconds", 18))
        # Separate from the origin limit above: a sleeping GPU may need most of a
        # minute, but a stuck website must not hold an image slot for that long.
        self.inspection_timeout = float(proxy.get(
            "image_inspection_timeout_seconds", self.header_timeout))
        self.queue_timeout = min(60.0, max(0.1, float(proxy.get(
            "image_queue_wait_seconds", self.header_timeout * 3))))
        self.admission = self.create_admission(int(proxy.get(
            "max_waiting_image_requests", 256)))
        candidate_pool = self.create_pool(workers, queued)
        try:
            await candidate_pool.warm_up()
        except BaseException:
            ctx.master.shutdown()
            raise
        # Do not publish workers that are still loading models.
        self.pool = candidate_pool

    def create_admission(self, maximum_waiters):
        return FairAdmission(self.header_capacity, maximum_waiters=maximum_waiters)

    def create_pool(self, workers, queued):
        return BoundedProcessPool(
            self.worker_command(), workers=workers, queued=queued,
            timeout=self.inspection_timeout,
            result_cache_bytes=32 * 1024 * 1024,
            result_cache_entries=512, result_cache_seconds=600.0,
        )

    def worker_command(self):
        return [sys.executable, str(PACKAGE / "downstream/pipeline_worker.py"),
                str(self.runtime.settings.source_path or "")]

    def _ready(self):
        return self.bounds is not None and self.pool is not None and not self.pool.closed

    def _reserve(self, flow):
        now = time.monotonic()
        deadline = now + self.header_timeout
        self.reserved_images[flow.id] = (flow.client_conn.id, deadline)
        flow.metadata[DEADLINE_KEY] = deadline
        flow.metadata["pureline_acquisition_started"] = now
        self.header_peak_active = max(self.header_peak_active, len(self.reserved_images))

    def _release(self, flow_id):
        self.reserved_images.pop(flow_id, None)
        self.untyped.discard(flow_id)
        self.admission.release(flow_id)

    @staticmethod
    def _replace(flow, reason):
        flow.metadata[TERMINAL_KEY] = reason
        if flow.response is None:
            flow.response = http.Response.make(200, b"", {"content-type": "image/png"})
        body, content_type = create_failure_placeholder(b"", text="Image temporarily unavailable")
        apply_replacement(flow.response, body, content_type, reason=reason)
        flow.response.stream = False
        finish_picture(flow)

    async def requestheaders(self, flow):
        super().requestheaders(flow)
        # The pinned HTTP seam supplies end_stream, not an untrusted header.
        # Awaiting responseheaders instead would accumulate origin ResponseData
        # in mitmproxy's paused-layer queue, outside the image body bound.
        if (flow.request.method.upper() != "GET"
                or not flow.metadata.get(BODYLESS_KEY)
                # App video is judged by its own service. Here it would hold an image
                # place and turn into a placeholder when judging takes long.
                or flow.metadata.get("pureline_media")
                # In a busy moment Windows got a picture instead of the list, and refused the page.
                or own_revocation_list(flow.request)
                or critical_resource(flow.request)):
            return
        if not self._ready():
            self._replace(flow, "runtime-not-ready")
            flow.request.stream = False
            self._count("image_runtime_not_ready")
            return
        self.request_waiters[flow.id] = flow.client_conn.id
        try:
            wait_ms = await self.admission.acquire(
                flow.id, flow.client_conn.id, timeout=self.queue_timeout)
            flow.metadata["pureline_admission_wait_ms"] = wait_ms
            self._reserve(flow)
        except AdmissionFailure as error:
            self._replace(flow, error.reason)
            flow.request.stream = False
            self._count(error.reason.replace("-", "_"))
        except asyncio.CancelledError:
            # Complete the hook so mitmproxy can drain its protocol-error event;
            # cancelling the hook itself leaves its layer permanently paused.
            self._replace(flow, "image-admission-cancelled")
            flow.request.stream = False
        finally:
            self.request_waiters.pop(flow.id, None)

    def responseheaders(self, flow):
        super().responseheaders(flow)
        mime = flow.response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        flow.metadata["pureline_was_svg"] = mime == "image/svg+xml"
        if not image_response(flow):
            self._release(flow.id)
            flow.metadata.pop(DEADLINE_KEY, None)
            return
        if flow.metadata.get(TERMINAL_KEY):
            return
        now = time.monotonic()
        flow.metadata["pureline_headers_received"] = now
        started = flow.metadata.get("pureline_acquisition_started", now)
        flow.metadata["pureline_origin_headers_ms"] = round((now - started) * 1000, 3)
        if not self._ready():
            self._count("image_runtime_not_ready")
            self._replace(flow, "runtime-not-ready")
            return
        if flow.id not in self.reserved_images:
            # An image returned to an upload or a misleading critical-resource
            # request cannot wait here safely. Admit only if a payload slot is
            # available; otherwise the HTTP seam returns a valid replacement
            # and cancels just its upstream stream, never the client transport.
            if self.admission.try_acquire(flow.id, flow.client_conn.id):
                pass
            elif mime in AMBIGUOUS and len(self.untyped) < UNTYPED_PLACES:
                self.untyped.add(flow.id)
            else:
                self._count("image_unanticipated_capacity_placeholders")
                self._replace(flow, "image-admission-full")
                return
            self._reserve(flow)

    async def inspect(self, content, mime_type, flow):
        self.active_inspections[flow.id] = (flow.client_conn.id, asyncio.current_task())
        try:
            started = time.monotonic()
            # Counted from the start of the download so the client always gets an
            # answer inside its own request timeout.
            acquired = flow.metadata.get("pureline_acquisition_started")
            remaining = None if acquired is None else (
                acquired + self.inspection_timeout - time.monotonic())
            value = await self.pool.inspect(content, mime_type, timeout=remaining)
            timings = value.get("pureline_timings", {})
            flow.metadata["pureline_pool_wait_ms"] = timings.get("pool_wait_ms", 0)
            flow.metadata["pureline_worker_ms"] = timings.get("worker_ms", 0)
            flow.metadata["pureline_cache_state"] = timings.get("cache_state", "miss")
            outcome = decode_outcome(value)
            if value["decision"]["action"] == "allow":
                # Cached replies also need proof. The decoder coerces non-empty strings to True.
                if value["decision"]["modelEvidenceComplete"] is not True:
                    raise ValueError("incomplete allow")
                pipeline = outcome.response.get("pipeline", {})
                png = outcome.replacement_bytes
                rasterized = pipeline.get("svgPresentation") == "rasterized_allow"
                if rasterized or png is not None or pipeline.get("curatedUIAsset"):
                    if (not rasterized or mime_type != "image/svg+xml" or not png
                            or outcome.replacement_mime_type != "image/png"
                            or not png.startswith(b"\x89PNG\r\n\x1a\n")
                            or hashlib.sha256(png).hexdigest() != pipeline.get("svgInspectedRasterSHA256")):
                        raise ValueError("invalid inspected SVG raster")
            return outcome
        finally:
            flow.metadata["pureline_inspection_ms"] = round((time.monotonic() - started) * 1000, 3)
            self.active_inspections.pop(flow.id, None)

    async def response(self, flow):
        try:
            if "pureline_headers_received" in flow.metadata:
                flow.metadata["pureline_body_ms"] = round((time.monotonic()
                    - flow.metadata["pureline_headers_received"]) * 1000, 3)
            if flow.metadata.get(TERMINAL_KEY):
                return
            if self.pool is None:
                if image_response(flow):
                    self._replace(flow, "runtime-not-ready")
                return
            await super().response(flow)
        except asyncio.CancelledError:
            self._replace(flow, "image-admission-cancelled")
        finally:
            if flow.response is not None and (image_response(flow) or flow.metadata.get(TERMINAL_KEY)):
                queue_ms = flow.metadata.get("pureline_admission_wait_ms", 0) + flow.metadata.get("pureline_pool_wait_ms", 0)
                flow.response.headers["x-pureline-queue-ms"] = str(round(queue_ms, 3))
                for key, header in [("pureline_inspection_ms", "x-pureline-inspection-ms"),
                                    ("pureline_body_ms", "x-pureline-body-ms"),
                                    ("pureline_origin_headers_ms", "x-pureline-origin-headers-ms"),
                                    ("pureline_worker_ms", "x-pureline-worker-ms"),
                                    ("pureline_cache_state", "x-pureline-cache")]:
                    if key in flow.metadata:
                        flow.response.headers[header] = str(flow.metadata[key])
                finish_picture(flow)
            self._release(flow.id)

    def _cancel_flow(self, flow_id):
        self.admission.cancel(flow_id)
        self.untyped.discard(flow_id)
        self.reserved_images.pop(flow_id, None)
        pending = self.active_inspections.get(flow_id)
        if pending and pending[1] is not asyncio.current_task():
            pending[1].cancel()

    def error(self, flow):
        super().error(flow)
        self._cancel_flow(flow.id)

    def client_disconnected(self, client):
        self.admission.cancel_owner(client.id)
        for flow_id, (connection_id, _) in tuple(self.reserved_images.items()):
            if connection_id == client.id:
                self.reserved_images.pop(flow_id, None)
        for connection_id, task in tuple(self.active_inspections.values()):
            if connection_id == client.id:
                task.cancel()

    def done(self):
        self.admission.close()
        if self.pool is not None:
            self.pool.close_now()


addons = [PurelineVerifiedFilter()]
