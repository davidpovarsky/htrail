"""Prototype only: bounded, one-shot packing for a fixed FP32 batch of four.

No runtime imports or model construction. This does not schedule pipeline work,
change cancellation or qualify an exported model. Its scope object belongs to a
single request and must never be reused for a different request.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import threading

import numpy as np


class BatchContractError(ValueError):
    pass


@dataclass(frozen=True)
class PendingInput:
    scope: object
    key: tuple[int, int]
    tensor: np.ndarray


@dataclass(frozen=True)
class BoundEmbedding:
    key: tuple[int, int]
    input_sha256: str
    embedding: np.ndarray


class FixedBatchFour:
    """At most four real rows, one forward, owning per-row output copies.

    The final real row is copied into unused slots. Padding outputs are always
    discarded; no padding slot can become a classification or a frame count.
    Any invalid output rejects the whole batch before exposing a single row.
    """

    input_shape = (1, 3, 256, 256)
    output_shape = (4, 512)
    maximum_input_bytes = 4 * 3 * 256 * 256 * 4

    def __init__(self, scope: object, pending):
        if scope is None:
            raise BatchContractError("missing-request-scope")
        rows = []
        keys = []
        hashes = []
        for item in pending:
            if len(rows) == 4:
                raise BatchContractError("batch-capacity")
            if not isinstance(item, PendingInput) or item.scope is not scope:
                raise BatchContractError("cross-request-input")
            key = item.key
            if (not isinstance(key, tuple) or len(key) != 2
                    or any(type(value) is not int or value < 0 for value in key)
                    or key in keys):
                raise BatchContractError("invalid-or-duplicate-row-key")
            tensor = item.tensor
            if (not isinstance(tensor, np.ndarray) or tensor.shape != self.input_shape
                    or tensor.dtype != np.dtype("float32")):
                raise BatchContractError("input-shape-or-dtype")
            if not np.isfinite(tensor).all():
                raise BatchContractError("nonfinite-input")
            owned = np.array(tensor, dtype=np.float32, order="C", copy=True)
            rows.append(owned)
            keys.append(key)
            hashes.append(hashlib.sha256(memoryview(owned).cast("B")).hexdigest())
        if not rows:
            raise BatchContractError("empty-batch")
        self.real_count = len(rows)
        self.keys = tuple(keys)
        self.input_sha256 = tuple(hashes)
        self._scope = scope
        self._lock = threading.Lock()
        self._state = "fresh"
        self._tensor = np.concatenate(rows + [rows[-1]] * (4 - len(rows)), axis=0)
        assert self._tensor.nbytes == self.maximum_input_bytes
        self._tensor.setflags(write=False)

    @property
    def retained_input_bytes(self):
        return 0 if self._tensor is None else self._tensor.nbytes

    def discard(self, scope: object):
        """Release an unstarted batch when its request ends or is cancelled."""
        with self._lock:
            if scope is not self._scope:
                raise BatchContractError("cross-request-discard")
            if self._state == "running":
                raise BatchContractError("inflight-use-owned-cancellation")
            self._tensor = None
            self._state = "consumed"

    def dispatch(self, scope: object, forward):
        """Invoke an externally owned serial forward exactly once.

        Cancellation remains the caller's existing owned-token responsibility.
        BaseException is allowed through, with local input references dropped.
        A failed, cancelled or completed batch cannot be retried.
        """
        with self._lock:
            if scope is not self._scope:
                raise BatchContractError("cross-request-dispatch")
            if self._state != "fresh":
                raise BatchContractError("batch-already-consumed")
            self._state = "running"
            tensor = self._tensor
        try:
            output = forward(tensor)
            if (not isinstance(output, np.ndarray) or output.shape != self.output_shape
                    or output.dtype != np.dtype("float32")):
                raise BatchContractError("output-shape-or-dtype")
            if not np.isfinite(output).all():
                raise BatchContractError("nonfinite-output")
            return tuple(
                BoundEmbedding(key, digest, np.array(output[index:index + 1], copy=True, order="C"))
                for index, (key, digest) in enumerate(zip(self.keys, self.input_sha256, strict=True))
            )
        finally:
            with self._lock:
                self._tensor = None
                self._state = "consumed"
