"""Pinned process-local mitmproxy seam for image buffers before addon hooks.

mitmproxy 12.2.3 has no public per-flow body limit. Its global body_size_limit
also rejects large uploads/nonimages, while stream callbacks send headers before
an async verdict. This reviewed adapter does not edit installed vendor files or
global options. Source/version drift is a fatal startup error.
"""
from __future__ import annotations
import hashlib
import importlib.metadata
from pathlib import Path
import time
import weakref

from downstream.http_input import DEADLINE_KEY, MAXIMUM_IMAGE_BYTES, image_response
from downstream.fair_admission import BODYLESS_KEY, TERMINAL_KEY
from downstream.service_budget import BODY_COMPLETE_KEY
from downstream.mime_prefix import PrefixProbe, PrefixFailure, PREFIX_SECONDS, PREFIX_SLOTS, SNIFFED_KEY

EXPECTED_VERSION = "12.2.3"
EXPECTED_SOURCES = {
    "proxy/layers/http/__init__.py": "0e7b3474f7febddcf81cb69685f3cd9a3b7af9c849ae47925add565e9ed67d4c",
    "proxy/layer.py": "c45454046edfdf03a62642405857fbf48d309c9cd1112e5d0f605cf6ccc79a13",
    "proxy/events.py": "fda47e3a66245adb1ce5b9bff7f6c50bb57ecdc9280047b09246b9d5daee9933",
    "proxy/commands.py": "aa32ee34a747871dca9c22ae3b2f36e40023e78a9d82c0855573a863d03c039e",
}
_installed = None


def verify_transport_source():
    import mitmproxy
    if importlib.metadata.version("mitmproxy") != EXPECTED_VERSION:
        raise RuntimeError("unverified-mitmproxy-version")
    root = Path(mitmproxy.__file__).resolve().parent
    for name, expected in EXPECTED_SOURCES.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError("unverified-mitmproxy-http-source")
    return dict(EXPECTED_SOURCES)


def install_http_body_bounds():
    global _installed
    verify_transport_source()
    if _installed is not None:
        return _installed
    from mitmproxy import http
    from mitmproxy.proxy import commands, events
    from mitmproxy.proxy.layers import http as transport
    from mitmproxy.net.http.http1 import expected_http_body_size
    from mitmproxy.utils import human

    class Bounds:
        maximum_bytes = MAXIMUM_IMAGE_BYTES
        peak_buffer_bytes = 0
        size_aborts = 0
        body_timeouts = 0
        safe_replacements = 0
        cancel_flow = None
        replace_flow = None
        weak_streams = weakref.WeakSet()
        weak_parents = weakref.WeakSet()
        prefix_streams = weakref.WeakSet()
        prefix_peak_active = 0
        prefix_peak_bytes = 0
        prefix_rejections = 0

    bounds = Bounds()
    stream_class = transport.HttpStream
    parent_class = transport.HttpLayer
    original_check = stream_class.check_body_size
    original_consume = stream_class.state_consume_response_body
    original_headers = stream_class.state_wait_for_response_headers
    original_request_headers = stream_class.state_wait_for_request_headers
    original_handle = stream_class.handle_event
    original_event = stream_class._handle_event
    original_parent_event = parent_class._handle_event
    original_child = parent_class.event_to_child
    original_protocol_error = stream_class.handle_protocol_error

    def limit(stream):
        configured = human.parse_size(stream.context.options.body_size_limit)
        return min(bounds.maximum_bytes, configured) if configured is not None else bounds.maximum_bytes

    def abort(stream, reason, *, timeout=False, capacity=False):
        clear_prefix(stream)
        if not stream.flow.live:
            return
        stream.response_body_buf.clear()
        stream._pureline_body_complete = True
        if timeout:
            bounds.body_timeouts += 1
            stream.flow.metadata["pureline_terminal_phase"] = "acquisition"
        elif not capacity:
            bounds.size_aborts += 1
        bounds.safe_replacements += 1
        if bounds.replace_flow is not None:
            bounds.replace_flow(stream.flow, reason)
        else:
            stream.flow.metadata[TERMINAL_KEY] = reason
            stream.flow.response = http.Response.make(
                503, b"Image temporarily unavailable", {"content-type": "text/plain", "cache-control": "no-store"})
        # Stop only this origin transfer. The client receives a complete HTTP
        # image response, so browsers do not retry a reset/broken image stream.
        if stream.context.server.connected:
            yield transport.SendHttp(transport.RequestProtocolError(
                stream.stream_id, reason, transport.ErrorCode.CANCEL), stream.context.server)
        stream.client_state = stream.state_done
        yield from stream.send_response()

    def check_size(stream, request):
        if request or not image_response(stream.flow):
            return (yield from original_check(stream, request))
        size = len(stream.response_body_buf)
        if not size:
            try:
                size = expected_http_body_size(stream.flow.request, stream.flow.response) or 0
            except ValueError:
                size = 0  # installed header validation rejects malformed framing
        if size > limit(stream):
            if not stream.response_body_buf:
                yield transport.HttpResponseHeadersHook(stream.flow)
            yield from abort(stream, "pureline-image-body-limit")
            return True
        # Never let stream_large_bodies expose an uninspected image. Known
        # nonimages and requests retain the original implementation unchanged.
        return False

    def consume(stream, event):
        if image_response(stream.flow):
            now = time.monotonic()
            deadline = stream.flow.metadata.get(DEADLINE_KEY)
            if (isinstance(event, (transport.ResponseData, transport.ResponseEndOfMessage))
                    and deadline is not None and now >= deadline
                    and not stream.flow.metadata.get(TERMINAL_KEY)
                    and not getattr(stream, "_pureline_body_complete", False)):
                # A ready data/end event can beat a delayed wakeup callback.
                # Finishing the body after expiry must not renew its budget.
                stream.flow.metadata["pureline_terminal_phase"] = "acquisition"
                yield from abort(stream, "pureline-image-body-timeout", timeout=True)
                return
            if isinstance(event, transport.ResponseData):
                buffered = len(stream.response_body_buf) + len(event.data)
                if buffered > limit(stream):
                    yield from abort(stream, "pureline-image-body-limit")
                    return
                bounds.peak_buffer_bytes = max(bounds.peak_buffer_bytes, buffered)
            elif isinstance(event, transport.ResponseEndOfMessage):
                stream.flow.metadata[BODY_COMPLETE_KEY] = now
                stream._pureline_body_complete = True
        yield from original_consume(stream, event)

    def original_response_headers(stream, event):
        yield from original_headers(stream, event)
        if stream.flow.metadata.get(TERMINAL_KEY) and stream.flow.live:
            yield from abort(stream, stream.flow.metadata[TERMINAL_KEY], capacity=True)
            return
        if stream.flow.live and image_response(stream.flow):
            yield from schedule_deadline(stream)

    def clear_prefix(stream):
        probe = getattr(stream, '_pureline_prefix', None)
        if probe is not None:
            probe.raw.clear()
        stream._pureline_prefix = None
        stream._pureline_prefix_header = None
        bounds.prefix_streams.discard(stream)

    def prefix_reject(stream, reason):
        bounds.prefix_rejections += 1
        stream.flow.metadata['pureline_terminal_phase'] = 'classification'
        yield from abort(stream, reason, capacity=True)

    def finish_prefix(stream, result, tail=b'', *, final=False):
        header = stream._pureline_prefix_header
        raw = stream._pureline_prefix.take()
        clear_prefix(stream)
        if result.startswith('image/'):
            stream.flow.metadata[SNIFFED_KEY] = result
            header.response.headers['content-type'] = result
        yield from original_response_headers(stream, header)
        if not stream.flow.live or stream.flow.metadata.get(TERMINAL_KEY):
            return
        for part in (raw, tail):
            if part:
                yield from stream.server_state(transport.ResponseData(stream.stream_id, part))
                if not stream.flow.live or stream.flow.metadata.get(TERMINAL_KEY):
                    return
        if final:
            yield from stream.server_state(transport.ResponseEndOfMessage(stream.stream_id))

    def prefix_body(stream, event):
        probe = getattr(stream, '_pureline_prefix', None)
        if probe is None:
            return
        if time.monotonic() >= stream._pureline_prefix_deadline:
            yield from prefix_reject(stream, 'mime-prefix-timeout')
            return
        if isinstance(event, transport.ResponseTrailers):
            stream.flow.response.trailers = event.trailers
            return
        final = isinstance(event, transport.ResponseEndOfMessage)
        if not final and not isinstance(event, transport.ResponseData):
            raise RuntimeError('unexpected-prefix-event')
        data = b'' if final else event.data
        try:
            result, consumed = probe.feed(data, final=final)
        except PrefixFailure as error:
            yield from prefix_reject(stream, error.reason)
            return
        bounds.prefix_peak_bytes = max(bounds.prefix_peak_bytes,
            sum(len(item._pureline_prefix.raw) for item in bounds.prefix_streams
                if getattr(item, '_pureline_prefix', None) is not None))
        if result is not None:
            yield from finish_prefix(stream, result, data[consumed:], final=final)

    def headers(stream, event):
        stream.flow.response = event.response
        bodyless = (stream.flow.request.method.upper() == 'HEAD'
                    or event.response.status_code in {204, 304}
                    or 100 <= event.response.status_code < 200)
        if (bodyless or event.end_stream or image_response(stream.flow)
                or stream.flow.metadata.get(TERMINAL_KEY)):
            yield from original_response_headers(stream, event)
            return
        # Preserve the native framing/smuggling rejection before waiting for
        # body bytes. The unchanged native header path validates again later.
        if (yield from stream.check_invalid(False)):
            return
        if len(bounds.prefix_streams) >= PREFIX_SLOTS:
            yield from prefix_reject(stream, 'mime-prefix-capacity')
            return
        try:
            probe = PrefixProbe(event.response.headers.get('content-encoding', ''))
        except PrefixFailure as error:
            yield from prefix_reject(stream, error.reason)
            return
        stream._pureline_prefix = probe
        stream._pureline_prefix_header = event
        stream._pureline_prefix_deadline = time.monotonic() + PREFIX_SECONDS
        bounds.prefix_streams.add(stream)
        bounds.prefix_peak_active = max(bounds.prefix_peak_active, len(bounds.prefix_streams))
        # Keep headers and the short prefix private until classification. The
        # existing response hook still owns image admission and the full body.
        stream.server_state = lambda next_event: prefix_body(stream, next_event)
        wakeup = commands.RequestWakeup(PREFIX_SECONDS)
        wakeup._pureline_stream = weakref.ref(stream)
        stream._pureline_prefix_wakeup = wakeup
        yield wakeup

    def schedule_deadline(stream):
        deadline = stream.flow.metadata.get(DEADLINE_KEY)
        if deadline is not None and not hasattr(stream, "_pureline_wakeup"):
            bounds.weak_streams.add(stream)
            wakeup = commands.RequestWakeup(max(0.0, deadline - time.monotonic()))
            wakeup._pureline_stream = weakref.ref(stream)
            stream._pureline_wakeup = wakeup
            yield wakeup

    def request_headers(stream, event):
        generator = original_request_headers(stream, event)
        reply = None
        while True:
            try:
                command = generator.send(reply)
            except StopIteration:
                if stream.flow.live:
                    yield from schedule_deadline(stream)
                return
            if isinstance(command, transport.HttpRequestHeadersHook):
                stream.flow.metadata[BODYLESS_KEY] = bool(event.end_stream)
            reply = yield command

    def protocol_error(stream, event):
        if (isinstance(event, transport.ResponseProtocolError)
                and stream.flow.metadata.get(TERMINAL_KEY) == "pureline-origin-timeout"):
            yield from abort(stream, "pureline-origin-timeout", timeout=True)
            return
        yield from original_protocol_error(stream, event)

    def handle(stream, event):
        if (isinstance(event, (transport.RequestProtocolError, transport.ResponseProtocolError))
                and hasattr(stream, "flow") and bounds.cancel_flow is not None):
            clear_prefix(stream)
            # A reset may arrive while an async hook owns this stream. Notify
            # admission immediately rather than waiting for the hook's timeout.
            bounds.cancel_flow(stream.flow.id)
        yield from original_handle(stream, event)

    def stream_event(stream, event):
        if isinstance(event, events.Wakeup) and event.command is getattr(stream, '_pureline_prefix_wakeup', None):
            if stream.flow.live and getattr(stream, '_pureline_prefix', None) is not None:
                yield from prefix_reject(stream, 'mime-prefix-timeout')
            return
        if isinstance(event, events.Wakeup) and event.command is getattr(stream, "_pureline_wakeup", None):
            if (stream.flow.live and stream.flow.metadata.get(DEADLINE_KEY) is not None
                    and not getattr(stream, "_pureline_body_complete", False)):
                reason = "pureline-image-body-timeout" if stream.flow.response is not None else "pureline-origin-timeout"
                yield from abort(stream, reason, timeout=True)
            return
        if isinstance(event, (transport.RequestProtocolError, transport.ResponseProtocolError)):
            if hasattr(stream, "flow") and image_response(stream.flow):
                stream.response_body_buf.clear()
        yield from original_event(stream, event)

    def child_event(parent, child, event):
        for command in original_child(parent, child, event):
            if isinstance(command, commands.RequestWakeup) and hasattr(command, "_pureline_stream"):
                # A normal wakeup registration strongly retains its stream/body
                # after completion. Keep only weak routing in the owning layer.
                if not hasattr(command, "_pureline_owner"):
                    command._pureline_owner = weakref.ref(parent)
                    bounds.weak_parents.add(parent)
                if command._pureline_owner() is parent:
                    parent.command_sources.pop(command, None)
            yield command

    def parent_event(parent, event):
        if isinstance(event, events.Wakeup) and hasattr(event.command, "_pureline_owner"):
            if event.command._pureline_owner() is parent:
                stream = event.command._pureline_stream()
                if stream is not None:
                    # Origin connect/TLS may still be awaiting GetHttpConnection.
                    # Remove only this subscriber from the pending connection,
                    # close it only if nobody else owns it, and complete the
                    # exact suspended command with a sanitized timeout.
                    paused = getattr(stream, "_paused", None)
                    if (paused and isinstance(paused.command, transport.GetHttpConnection)
                            and stream.flow.metadata.get(DEADLINE_KEY) is not None
                            and stream.flow.live):
                        pending = paused.command
                        for connection, waiting in tuple(parent.waiting_for_establishment.items()):
                            if pending in waiting:
                                waiting.remove(pending)
                                if not waiting:
                                    yield commands.CloseConnection(connection)
                        if parent.command_sources.pop(pending, None) is not None:
                            stream.flow.metadata[TERMINAL_KEY] = "pureline-origin-timeout"
                            yield from parent.event_to_child(stream, transport.GetHttpConnectionCompleted(
                                pending, (None, "pureline-origin-timeout")))
                            return
                    yield from parent.event_to_child(stream, event)
                return
        yield from original_parent_event(parent, event)

    stream_class.check_body_size = check_size
    stream_class.state_consume_response_body = consume
    stream_class.state_wait_for_response_headers = headers
    stream_class.state_wait_for_request_headers = request_headers
    stream_class.handle_event = handle
    stream_class.handle_protocol_error = protocol_error
    stream_class._handle_event = stream_event
    parent_class.event_to_child = child_event
    parent_class._handle_event = parent_event
    _installed = bounds
    return bounds
