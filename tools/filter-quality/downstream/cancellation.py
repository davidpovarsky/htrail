"""Owned per-request cancellation; no model, pixel, or policy changes.

The private control reader may mark only the matching generation/request.
Each ORT call gets fresh RunOptions. The cancellation exception deliberately
passes through Vendor's ordinary Exception handlers; it is never inferred
from provider error text.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import os
import threading

from downstream.worker_protocol import read_message, valid_identity


class InspectionCancelled(BaseException):
    """Raised only after this request's owned token was explicitly cancelled."""


class WorkerControlFault(BaseException):
    """Broken private control protocol; never a reusable cancellation ACK."""


_current = ContextVar("pureline-cancellation-token", default=None)


class CancellationToken:
    def __init__(self, identity):
        self.identity = identity
        self._lock = threading.Lock()
        self._cancelled = False
        self._fault = False
        self._options = None

    def _interrupt(self, *, fault=False):
        with self._lock:
            if fault:
                self._fault = True
            else:
                self._cancelled = True
            if self._options is not None:
                try:
                    self._options.terminate = True
                except Exception:
                    # A kernel/provider that cannot stop still has the parent's
                    # bounded hard-kill fallback. Never reuse an unacknowledged job.
                    pass

    def checkpoint(self):
        with self._lock:
            fault, cancelled = self._fault, self._cancelled
        if fault:
            raise WorkerControlFault()
        if cancelled:
            raise InspectionCancelled()

    @contextmanager
    def running(self, options):
        with self._lock:
            if self._fault:
                raise WorkerControlFault()
            if self._cancelled:
                raise InspectionCancelled()
            if self._options is not None:
                raise WorkerControlFault()  # One serial pipeline call per worker.
            self._options = options
        try:
            yield
        finally:
            with self._lock:
                self._options = None


def checkpoint():
    token = _current.get()
    if token is not None:
        token.checkpoint()


class CancellationController:
    def __init__(self, generation):
        if not valid_identity(generation, 1):
            raise ValueError("invalid-worker-generation")
        self.generation = generation
        self._lock = threading.Lock()
        self._last_started = 0
        self._active = None
        self._pending = None
        self._fault = False

    @contextmanager
    def inspection(self, generation, request_id):
        with self._lock:
            if (self._fault or not valid_identity(generation, request_id)
                    or generation != self.generation or self._active is not None
                    or request_id != self._last_started + 1):
                raise WorkerControlFault()
            token = CancellationToken((generation, request_id))
            self._last_started = request_id
            self._active = token
            if self._pending == request_id:
                token._interrupt()
                self._pending = None
        context = _current.set(token)
        try:
            token.checkpoint()
            yield token
            token.checkpoint()
        finally:
            _current.reset(context)
            with self._lock:
                self._active = None

    def cancel(self, message):
        generation, request_id = message.get("generation"), message.get("id")
        if (set(message) != {"type", "generation", "id"} or message.get("type") != "cancel"
                or not valid_identity(generation, request_id) or generation != self.generation):
            raise ValueError("invalid-cancellation-control")
        with self._lock:
            if self._active is not None and self._active.identity == (generation, request_id):
                self._active._interrupt()
                return
            if request_id <= self._last_started:
                return  # Late/duplicate cancellation cannot target the next job.
            if request_id != self._last_started + 1:
                raise ValueError("out-of-sequence-cancellation")
            self._pending = request_id  # Cancellation can beat body delivery.

    def fail_control(self):
        with self._lock:
            self._fault = True
            if self._active is not None:
                self._active._interrupt(fault=True)

    def read_controls(self, descriptor):
        try:
            with os.fdopen(descriptor, "rb", buffering=0) as stream:
                while True:
                    message = read_message(stream, maximum_bytes=256)
                    if message is None:
                        self.fail_control()
                        return
                    if not isinstance(message, dict):
                        raise ValueError("invalid-control-object")
                    self.cancel(message)
        except Exception:
            self.fail_control()


class CancellableORTSession:
    """Wrap raw ORT under the unchanged Vendor OnnxSession lock/error adapter."""
    def __init__(self, inner, run_options_factory):
        self.inner = inner
        self.run_options_factory = run_options_factory

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def run(self, output_names, feeds, *args, **kwargs):
        token = _current.get()
        if token is None:
            return self.inner.run(output_names, feeds, *args, **kwargs)
        if args or kwargs:
            raise RuntimeError("unexpected-ORT-run-options")
        options = self.run_options_factory()
        with token.running(options):
            try:
                result = self.inner.run(output_names, feeds, run_options=options)
            except Exception:
                token.checkpoint()
                raise
            token.checkpoint()
            return result


def install_ort_cancellation(pipeline):
    # Explicit pinned interfaces, installed before other downstream wrappers.
    # A missing model hook fails startup instead of advertising false coverage.
    sessions = [pipeline.person_detector.detector.session, pipeline.mobileclip.session,
                pipeline.nudenet.detector.session]
    if len({id(session) for session in sessions}) != 3:
        raise RuntimeError("unexpected-ORT-session-sharing")
    for session in sessions:
        if isinstance(session.session, CancellableORTSession):
            raise RuntimeError("duplicate-ORT-cancellation-wrapper")
        session.session = CancellableORTSession(session.session, session._ort.RunOptions)


class CancellationCheckedPipeline:
    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def filter_bytes(self, content, mime_type, source_url=None):
        checkpoint()
        result = self.inner.filter_bytes(content, mime_type, source_url)
        checkpoint()
        return result


class CancellationCheckedDetector:
    """Also checks the OpenCV face stage, whose kernels have no ORT options."""
    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def detect(self, image):
        checkpoint()
        result = self.inner.detect(image)
        checkpoint()
        return result
