"""Pinned downstream runtime with fair, payload-bounded image admission."""
from __future__ import annotations
import asyncio
import contextvars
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
from downstream.process_pool import (BoundedProcessPool, InspectionFailure, InspectionTimeout,
                                     WORKER_FAILURE_CATEGORIES)
from downstream.worker_protocol import decode_outcome
from downstream.qualified_prompt_bank import selection_name
from downstream.http_input import DEADLINE_KEY, MAXIMUM_IMAGE_BYTES, image_destination, image_response
from downstream.http_body_bounds import install_http_body_bounds
from downstream.service_budget import ServiceBudget, ServicePolicy, BODY_COMPLETE_KEY, finite_number
from downstream.fair_admission import (
    FairAdmission, AdmissionFailure, BODYLESS_KEY, TERMINAL_KEY,
)
from mitmproxy import ctx, http


def critical_resource(request):
    """Scheduling hints only: every response still undergoes MIME inspection."""
    destination = request.headers.get("sec-fetch-dest", "").lower()
    if destination in {"document", "iframe", "frame", "script", "style", "font",
                       "audio", "video", "worker", "sharedworker", "serviceworker"}:
        return True
    accept = request.headers.get("accept", "").lower()
    return any(mime in accept for mime in (
        "text/html", "text/css", "application/javascript", "text/javascript",
        "application/json", "text/event-stream", "application/wasm",
    ))


class PurelineVerifiedFilter(PurelineRemoteFilter):
    def __init__(self):
        super().__init__()
        self.pool = None
        self._prompt_bank_selection = None
        self.active_inspections = {}
        self.inspection_releases = {}
        self.release_requested = set()
        self.reserved_images = {}
        self.request_waiters = {}
        self.bounds = None
        self.header_capacity = 10
        self.header_timeout = 18.0
        self.service_policy = ServicePolicy()
        self.queue_timeout = self.service_policy.dispatch_seconds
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
        if self._prompt_bank_selection is not None:
            raise RuntimeError("prompt-bank-change-requires-new-parent-pool")
        if settings.section("proxy").get("fail_action") != "replace":
            raise RuntimeError("The bounded candidate requires fail-closed replacement")
        maximum = int(settings.section("proxy").get("max_body_bytes", MAXIMUM_IMAGE_BYTES))
        if not 0 < maximum <= MAXIMUM_IMAGE_BYTES:
            raise RuntimeError("Image body limit must not exceed the verified 4 MiB ceiling")
        if self.bounds is not None:
            self.bounds.maximum_bytes = maximum
        self._prompt_bank_selection = selection_name(settings)
        return SimpleNamespace(settings=settings, selected_providers={"execution": ["isolated-process"]})

    async def running(self):
        super().running()
        self.eligibility.allowed_content_types.add("image/svg+xml")
        proxy = self.runtime.settings.section("proxy")
        workers = min(int(self.runtime.settings.section("runtime").get("process_workers", 2)),
                      int(proxy.get("max_parallel_images", 2)),
                      int(self.runtime.settings.section("runtime").get("max_concurrent_inference", 1)))
        queued = int(proxy.get("max_queued_images", 8))
        self.header_capacity = workers + queued
        self.header_timeout = float(proxy.get("request_timeout_seconds", 18))
        if not 0 < self.header_timeout <= 18:
            raise RuntimeError("Image acquisition and execution must remain bounded by 18 seconds")
        self.service_policy = ServicePolicy.reviewed(proxy)
        self.queue_timeout = self.service_policy.dispatch_seconds
        self.admission = FairAdmission(self.header_capacity, maximum_waiters=int(proxy.get(
            "max_waiting_image_requests", 256)))
        candidate_pool = BoundedProcessPool(
            self.worker_command(), workers=workers, queued=queued,
            timeout=self.header_timeout,
        )
        try:
            await candidate_pool.warm_up()
        except BaseException:
            ctx.master.shutdown()
            raise
        # Do not publish workers that are still loading models.
        self.pool = candidate_pool

    def worker_command(self):
        return [sys.executable, str(PACKAGE / "downstream/pipeline_worker.py"),
                str(self.runtime.settings.source_path or ""),
                "--qualified-prompt-bank", self._prompt_bank_selection]

    def _ready(self):
        return self.bounds is not None and self.pool is not None and not self.pool.closed

    def effective_service_limits(self):
        return {"schema": 1, "dispatch_seconds": self.service_policy.dispatch_seconds,
                "finish_seconds": self.service_policy.finish_seconds,
                "acquisition_seconds": self.header_timeout,
                "execution_seconds": self.pool.timeout if self.pool is not None else self.header_timeout,
                "aggregate_queue_seconds": self.pool.maximum_queue_seconds if self.pool is not None else None}

    def _budget(self, flow):
        budget = ServiceBudget.load(flow.metadata)
        if budget is None:
            budget = self.service_policy.start()
            budget.store(flow.metadata)
        return budget

    def _reserve(self, flow):
        if flow.id in self.reserved_images:
            return  # Re-entering a hook cannot renew acquisition or service.
        now = time.monotonic()
        deadline = self._budget(flow).acquisition_deadline(now, self.header_timeout)
        self.reserved_images[flow.id] = (flow.client_conn.id, deadline)
        flow.metadata[DEADLINE_KEY] = deadline
        flow.metadata["pureline_acquisition_started"] = now
        self.header_peak_active = max(self.header_peak_active, len(self.reserved_images))

    def _release(self, flow_id):
        signal = self.inspection_releases.get(flow_id)
        if flow_id in self.active_inspections or (signal is not None and not signal.done()):
            # A timeout response or disconnected client does not free the
            # existing payload permit while its owned pool charge is draining.
            self.release_requested.add(flow_id)
            return
        self.release_requested.discard(flow_id)
        self.inspection_releases.pop(flow_id, None)
        self.reserved_images.pop(flow_id, None)
        self.admission.release(flow_id)

    def _track_inspection_release(self, flow_id, signal):
        self.inspection_releases[flow_id] = signal
        signal.add_done_callback(
            lambda done, key=flow_id: self._inspection_released(key, done),
            context=contextvars.Context())

    def _inspection_released(self, flow_id, signal):
        if self.inspection_releases.get(flow_id) is not signal:
            return
        self.inspection_releases.pop(flow_id, None)
        if flow_id in self.release_requested:
            self._release(flow_id)

    @staticmethod
    def _replace(flow, reason):
        flow.metadata[TERMINAL_KEY] = reason
        if flow.response is None:
            flow.response = http.Response.make(200, b"", {"content-type": "image/png"})
        body, content_type = create_failure_placeholder(b"", text="Image temporarily unavailable")
        apply_replacement(flow.response, body, content_type, reason=reason)
        flow.response.stream = False

    async def requestheaders(self, flow):
        arrived = time.monotonic()
        super().requestheaders(flow)
        if flow.metadata.get(TERMINAL_KEY):
            return
        try:
            if ServiceBudget.load(flow.metadata) is None:
                # Scheduling hints may bypass admission, never the overall clock.
                # A later unexpected image response keeps its actual arrival.
                self.service_policy.start(arrived).store(flow.metadata)
        except (ValueError, KeyError):
            self._replace(flow, "invalid-image-service-budget")
            flow.request.stream = False
            self._release(flow.id)
            return
        # The pinned HTTP seam supplies end_stream, not an untrusted header.
        # Awaiting responseheaders instead would accumulate origin ResponseData
        # in mitmproxy's paused-layer queue, outside the image body bound.
        if (flow.request.method.upper() != "GET"
                or not flow.metadata.get(BODYLESS_KEY)
                or critical_resource(flow.request)):
            return
        if not self._ready():
            self._replace(flow, "runtime-not-ready")
            flow.request.stream = False
            self._count("image_runtime_not_ready")
            return
        self.request_waiters[flow.id] = flow.client_conn.id
        admission_started = time.monotonic()
        try:
            budget = self._budget(flow)
            wait_ms = await self.admission.acquire(
                flow.id, flow.client_conn.id, timeout=self.queue_timeout, deadline=budget.dispatch_by)
            flow.metadata["pureline_admission_wait_ms"] = wait_ms
            self._reserve(flow)
        except AdmissionFailure as error:
            flow.metadata["pureline_admission_wait_ms"] = round(
                max(0.0, time.monotonic() - admission_started) * 1000, 3)
            self._replace(flow, error.reason)
            flow.request.stream = False
            self._count(error.reason.replace("-", "_"))
            flow.metadata["pureline_terminal_phase"] = "admission"
        except (ValueError, KeyError):
            self._replace(flow, "invalid-image-service-budget")
            flow.request.stream = False
            self._release(flow.id)
        except asyncio.CancelledError:
            flow.metadata["pureline_admission_wait_ms"] = round(
                max(0.0, time.monotonic() - admission_started) * 1000, 3)
            # Complete the hook so mitmproxy can drain its protocol-error event;
            # cancelling the hook itself leaves its layer permanently paused.
            self._replace(flow, "image-admission-cancelled")
            flow.request.stream = False
        finally:
            # A timeout/cancel has real queue cost too. Keep the successful
            # scheduler measurement, but never report a timed-out wait as zero.
            flow.metadata.setdefault("pureline_admission_wait_ms", round(
                max(0.0, time.monotonic() - admission_started) * 1000, 3))
            self.request_waiters.pop(flow.id, None)

    def responseheaders(self, flow):
        super().responseheaders(flow)
        if (flow.response is not None and flow.response.status_code == 304
                and flow.request.method == "GET" and image_destination(flow.request)):
            # Origin validators cannot attest to this runtime's inspection.
            # Terminate before a 304 can reuse a client's uninspected cache.
            self._replace(flow, "image-origin-not-modified")
            self._count("image_origin_not_modified")
            return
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
            if not self.admission.try_acquire(flow.id, flow.client_conn.id):
                self._count("image_unanticipated_capacity_placeholders")
                self._replace(flow, "image-admission-full")
                return
            try:
                self._reserve(flow)
            except (ValueError, KeyError):
                self._replace(flow, "invalid-image-service-budget")
                self._release(flow.id)

    @staticmethod
    def _inspection_timing(flow, timing):
        for field, key in (("pool_wait_ms", "pureline_pool_wait_ms"),
                           ("worker_ms", "pureline_worker_ms")):
            value = timing.get(field)
            if finite_number(value) and value >= 0:
                flow.metadata[key] = value
        if timing.get("cache_state") in {"miss", "worker-hit", "parent-hit", "coalesced"}:
            flow.metadata["pureline_cache_state"] = timing["cache_state"]
        if timing.get("timeout_phase") in {"dispatch", "service", "pool-queue", "execution"}:
            flow.metadata["pureline_terminal_phase"] = timing["timeout_phase"]

    async def inspect(self, content, mime_type, flow):
        flow_id = flow.id
        self.active_inspections[flow_id] = (flow.client_conn.id, asyncio.current_task())
        try:
            started = time.monotonic()
            budget = ServiceBudget.load(flow.metadata)
            if budget is None:
                raise InspectionFailure("image-service-budget-missing")
            acquired_by = flow.metadata.get(DEADLINE_KEY)
            completed_at = flow.metadata.get(BODY_COMPLETE_KEY, started)
            if (not finite_number(acquired_by) or not finite_number(completed_at)
                    or completed_at > started or completed_at >= acquired_by):
                flow.metadata["pureline_terminal_phase"] = "acquisition"
                raise InspectionTimeout("acquisition")
            value = await self.pool.inspect(content, mime_type, budget=budget,
                on_release=lambda signal: self._track_inspection_release(flow_id, signal),
                on_timing=lambda timing: self._inspection_timing(flow, timing))
            return decode_outcome(value)
        except InspectionFailure as error:
            if error.reason == "worker-failure":
                category = error.diagnostic_category
                flow.metadata["pureline_worker_failure_category"] = (
                    category if type(category) is str and category in WORKER_FAILURE_CATEGORIES else "unknown")
            raise
        finally:
            flow.metadata["pureline_inspection_ms"] = round((time.monotonic() - started) * 1000, 3)
            self.active_inspections.pop(flow_id, None)
            if flow_id in self.release_requested:
                self._release(flow_id)

    async def response(self, flow):
        try:
            if image_response(flow) and not flow.metadata.get(TERMINAL_KEY):
                # The native HTTP end event sets this before entering an async
                # response hook. Locally generated virtual images use this
                # response-entry boundary; neither path renews acquisition.
                flow.metadata.setdefault(BODY_COMPLETE_KEY, time.monotonic())
            if "pureline_headers_received" in flow.metadata:
                flow.metadata["pureline_body_ms"] = round(max(0.0,
                    flow.metadata.get(BODY_COMPLETE_KEY, time.monotonic())
                    - flow.metadata["pureline_headers_received"]) * 1000, 3)
            if flow.metadata.get(TERMINAL_KEY):
                return
            if self.pool is None:
                if image_response(flow):
                    self._replace(flow, "runtime-not-ready")
                return
            await super().response(flow)
            if image_response(flow) and not flow.metadata.get(TERMINAL_KEY):
                budget = ServiceBudget.load(flow.metadata)
                if budget is not None and time.monotonic() >= budget.finish_by:
                    self._replace(flow, "image-service-timeout")
                    flow.metadata["pureline_terminal_phase"] = "service"
        except asyncio.CancelledError:
            self._replace(flow, "image-admission-cancelled")
        finally:
            self.embedded.finish_response(flow)
            if flow.response is not None and (image_response(flow) or flow.metadata.get(TERMINAL_KEY)):
                queue_ms = flow.metadata.get("pureline_admission_wait_ms", 0) + flow.metadata.get("pureline_pool_wait_ms", 0)
                flow.response.headers["x-pureline-queue-ms"] = str(round(queue_ms, 3))
                for key, header in [("pureline_inspection_ms", "x-pureline-inspection-ms"),
                                    ("pureline_body_ms", "x-pureline-body-ms"),
                                    ("pureline_origin_headers_ms", "x-pureline-origin-headers-ms"),
                                    ("pureline_worker_ms", "x-pureline-worker-ms"),
                                    ("pureline_terminal_phase", "x-pureline-terminal-phase"),
                                    ("pureline_cache_state", "x-pureline-cache")]:
                    if key in flow.metadata:
                        flow.response.headers[header] = str(flow.metadata[key])
            self._release(flow.id)

    def _cancel_flow(self, flow_id):
        self.embedded.store.close_document(flow_id)
        pending = self.active_inspections.get(flow_id)
        if pending is not None or flow_id in self.inspection_releases:
            self._release(flow_id)
        else:
            # Payload-free waiters can be removed immediately. Active or
            # deferred pool ownership follows its separate release signal.
            self.admission.cancel(flow_id)
            self.reserved_images.pop(flow_id, None)
        if pending and pending[1] is not asyncio.current_task():
            pending[1].cancel()

    def error(self, flow):
        super().error(flow)
        self._cancel_flow(flow.id)

    def client_disconnected(self, client):
        self.embedded.client_disconnected(client)
        flow_ids = {key for key, owner in self.request_waiters.items() if owner == client.id}
        flow_ids.update(key for key, (owner, _) in self.reserved_images.items() if owner == client.id)
        flow_ids.update(key for key, (owner, _) in self.active_inspections.items() if owner == client.id)
        for flow_id in flow_ids:
            self._cancel_flow(flow_id)

    async def done(self):
        self.admission.close()
        await super().done()
        if self.pool is not None:
            try:
                # The pinned mitmproxy awaits DoneHook on its live event loop.
                # Reap owned readers/workers and release retained drain leases
                # before normal shutdown returns.
                await self.pool.close()
                # Flush already-settled signals without depending on one more
                # event-loop turn after the awaited normal shutdown hook.
                for flow_id, signal in tuple(self.inspection_releases.items()):
                    if signal.done():
                        self._inspection_released(flow_id, signal)
            except BaseException as error:
                # Preserve cancellation/failure for shutdown evidence. This
                # synchronous path is emergency cleanup, never success proof.
                try:
                    self.pool.close_now()
                except BaseException as cleanup_error:
                    error.add_note("Pureline emergency worker cleanup also failed: "
                                   + type(cleanup_error).__name__)
                raise


addons = [PurelineVerifiedFilter()]
