"""Request-scoped, byte-bounded reuse of exactly identical ONNX input tensors.

This is below preprocessing and above the pinned ONNX session. It neither
changes pixels nor scores, and never shares a result between image requests.
"""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import sys

import numpy as np

# Conservatively charge the state/container plus each mapping entry. Numpy's
# getsizeof includes owned data; all stored arrays below are owning copies.
_BASE_BYTES = 512
_ENTRY_BYTES = 256


def _owned_size(value):
    size = sys.getsizeof(value)
    if isinstance(value, tuple):
        size += sum(_owned_size(item) for item in value)
    return size


@dataclass
class _Request:
    entries: OrderedDict = field(default_factory=OrderedDict)
    retained_bytes: int = _BASE_BYTES
    peak_bytes: int = _BASE_BYTES
    calls: int = 0
    hits: int = 0
    evictions: int = 0

    def clear(self):
        self.entries.clear()
        self.retained_bytes = _BASE_BYTES


class RequestInferenceMemo:
    def __init__(self, *, maximum_bytes=2 * 1024 * 1024, maximum_entries=16):
        if maximum_bytes < _BASE_BYTES or maximum_entries < 1:
            raise ValueError("invalid-inference-memo-bound")
        self.maximum_bytes = maximum_bytes
        self.maximum_entries = maximum_entries
        self._request = ContextVar("pureline-inference-memo", default=None)

    @contextmanager
    def inspection(self):
        state = _Request()
        token = self._request.set(state)
        try:
            yield state
        finally:
            state.clear()
            self._request.reset(token)

    def wrap(self, role, session):
        return _MemoizedSession(self, role, session)

    @staticmethod
    def _key(role, feeds, output_names):
        inputs = []
        for name, value in sorted(feeds.items()):
            if not isinstance(value, np.ndarray) or value.dtype.hasobject:
                return None
            contiguous = np.ascontiguousarray(value)
            digest = hashlib.sha256(memoryview(contiguous).cast("B")).digest()
            inputs.append((name, tuple(value.shape), value.dtype.str, digest))
        return (role, None if output_names is None else tuple(output_names), tuple(inputs))

    def run(self, role, session, feeds, output_names):
        state = self._request.get()
        if state is None:
            return session.run(feeds, output_names)
        state.calls += 1
        key = self._key(role, feeds, output_names)
        if key is not None and key in state.entries:
            outputs, _ = state.entries.pop(key)
            state.entries[key] = (outputs, _)
            state.hits += 1
            return [value.copy() for value in outputs]
        outputs = session.run(feeds, output_names)
        # Never cache failed calls or arbitrary objects. Clones separate the
        # cache from in-place preprocessing/decoding performed by callers.
        if key is None or not all(isinstance(v, np.ndarray) and not v.dtype.hasobject for v in outputs):
            return outputs
        # Reject oversized output before copying it. Metadata overhead is
        # charged after copying, and can only make admission more conservative.
        if sum(value.nbytes for value in outputs) + _owned_size(key) + _ENTRY_BYTES > self.maximum_bytes - _BASE_BYTES:
            return outputs
        saved = tuple(np.array(value, copy=True, order="C") for value in outputs)
        charge = _owned_size(key) + _owned_size(saved) + _ENTRY_BYTES
        if charge > self.maximum_bytes - _BASE_BYTES:
            return outputs
        while state.entries and (state.retained_bytes + charge > self.maximum_bytes or
                                 len(state.entries) >= self.maximum_entries):
            _, (_, prior_charge) = state.entries.popitem(last=False)
            state.retained_bytes -= prior_charge
            state.evictions += 1
        state.entries[key] = (saved, charge)
        state.retained_bytes += charge
        state.peak_bytes = max(state.peak_bytes, state.retained_bytes)
        return outputs


class _MemoizedSession:
    def __init__(self, memo, role, inner):
        self.memo = memo
        self.role = role
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def run(self, feeds, output_names=None):
        return self.memo.run(self.role, self.inner, feeds, output_names)


class RequestMemoPipeline:
    def __init__(self, inner, memo):
        self.inner = inner
        self.memo = memo

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def filter_bytes(self, content, mime_type, source_url=None):
        with self.memo.inspection() as state:
            outcome = self.inner.filter_bytes(content, mime_type, source_url)
            outcome.response.setdefault("pipeline", {})["inferenceReuse"] = {
                "scope": "current-image-only",
                "exactTensorCalls": state.calls,
                "reusedTensorCalls": state.hits,
                "evictions": state.evictions,
                "peakRetainedBytes": state.peak_bytes,
            }
            return outcome
