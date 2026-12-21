#!/usr/bin/env python3
"""No-model safety controls for candidate batch input/output association."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from fixed_batch_contract import BatchContractError, FixedBatchFour, PendingInput


def run():
    rows = []
    total_forwards = 0

    def record(label, predicate):
        try:
            predicate()
            rows.append({"label": label, "passed": True})
        except Exception as error:
            rows.append({"label": label, "passed": False, "error_type": type(error).__name__})

    def require(condition):
        assert condition

    def rejected(call):
        try:
            call()
        except BatchContractError:
            return
        raise AssertionError("invalid contract accepted")

    def item(scope, index, tensor=None):
        if tensor is None:
            tensor = np.full((1, 3, 256, 256), index / 4, dtype=np.float32)
        return PendingInput(scope, (index, 0), tensor)

    def fake_forward(tensor):
        nonlocal total_forwards
        total_forwards += 1
        return np.repeat(tensor[:, 0, 0, :1], 512, axis=1).copy()

    for count in range(1, 5):
        def valid(count=count):
            scope = object()
            inputs = [item(scope, index) for index in range(count)]
            batch = FixedBatchFour(scope, inputs)
            require(batch.retained_input_bytes == 3_145_728)

            def observed(tensor):
                for index, original in enumerate(inputs):
                    require(tensor[index:index + 1].tobytes() == original.tensor.tobytes())
                for index in range(count, 4):
                    require(tensor[index:index + 1].tobytes() == inputs[-1].tensor.tobytes())
                return fake_forward(tensor)

            outputs = batch.dispatch(scope, observed)
            require(len(outputs) == count and batch.retained_input_bytes == 0)
            for index, output in enumerate(outputs):
                require(output.key == inputs[index].key)
                require(output.input_sha256 == hashlib.sha256(inputs[index].tensor.tobytes()).hexdigest())
                require(output.embedding.shape == (1, 512))
                require(np.all(output.embedding == index / 4))
                require(output.embedding.flags.owndata)
            rejected(lambda: batch.dispatch(scope, fake_forward))
        record(f"real-rows-{count}-byte-preservation-padding-identity-release", valid)

    def permutation():
        scope = object()
        outputs = FixedBatchFour(scope, [item(scope, i) for i in [2, 0, 3, 1]]).dispatch(scope, fake_forward)
        require([value.key for value in outputs] == [(2, 0), (0, 0), (3, 0), (1, 0)])
        require([float(value.embedding[0, 0]) for value in outputs] == [0.5, 0.0, 0.75, 0.25])
        outputs[0].embedding.fill(99)
        require(float(outputs[1].embedding[0, 0]) == 0.0)
    record("permuted-keys-and-independent-output-storage", permutation)

    def input_mutation():
        scope = object()
        source = item(scope, 1)
        batch = FixedBatchFour(scope, [source])
        source.tensor.fill(99)
        result = batch.dispatch(scope, fake_forward)
        require(np.all(result[0].embedding == 0.25))
    record("caller-input-mutation-cannot-change-owned-batch", input_mutation)

    scope = object()
    invalid_inputs = {
        "empty": [],
        "capacity": [item(scope, i) for i in range(5)],
        "cross-request": [item(object(), 0)],
        "duplicate-key": [item(scope, 0), item(scope, 0)],
        "invalid-key": [PendingInput(scope, (True, 0), item(scope, 0).tensor)],
        "wrong-shape": [item(scope, 0, np.zeros((1, 3, 1, 1), dtype=np.float32))],
        "wrong-dtype": [item(scope, 0, np.zeros((1, 3, 256, 256), dtype=np.float64))],
        "nan": [item(scope, 0, np.full((1, 3, 256, 256), np.nan, dtype=np.float32))],
        "infinity": [item(scope, 0, np.full((1, 3, 256, 256), np.inf, dtype=np.float32))],
    }
    for label, values in invalid_inputs.items():
        record("reject-input-" + label, lambda values=values: rejected(lambda: FixedBatchFour(scope, values)))

    def capacity_iterator():
        consumed = []
        def generate():
            for index in range(100):
                consumed.append(index)
                yield item(scope, index)
        rejected(lambda: FixedBatchFour(scope, generate()))
        require(consumed == list(range(5)))
    record("capacity-check-stops-reading-input-iterator", capacity_iterator)

    def wrong_scope():
        batch = FixedBatchFour(scope, [item(scope, 0)])
        rejected(lambda: batch.dispatch(object(), fake_forward))
        require(batch.retained_input_bytes == 3_145_728)
        require(len(batch.dispatch(scope, fake_forward)) == 1)
    record("dispatch-cannot-cross-request-boundary", wrong_scope)

    def discard_pending():
        batch = FixedBatchFour(scope, [item(scope, 0)])
        rejected(lambda: batch.discard(object()))
        require(batch.retained_input_bytes == 3_145_728)
        batch.discard(scope)
        batch.discard(scope)
        require(batch.retained_input_bytes == 0)
        rejected(lambda: batch.dispatch(scope, fake_forward))
    record("cancelled-before-dispatch-releases-buffer-without-forward", discard_pending)

    def discard_inflight():
        batch = FixedBatchFour(scope, [item(scope, 0)])
        def forward(tensor):
            rejected(lambda: batch.discard(scope))
            return fake_forward(tensor)
        require(len(batch.dispatch(scope, forward)) == 1)
        require(batch.retained_input_bytes == 0)
    record("inflight-cancellation-remains-owned-token-responsibility", discard_inflight)

    for label, output in {
        "wrong-shape": np.zeros((3, 512), dtype=np.float32),
        "wrong-dtype": np.zeros((4, 512), dtype=np.float64),
        "nonfinite-padding": np.concatenate([np.zeros((3, 512), dtype=np.float32), np.full((1, 512), np.nan, dtype=np.float32)]),
    }.items():
        def invalid_output(output=output):
            batch = FixedBatchFour(scope, [item(scope, 0)])
            calls = []
            def forward(_):
                nonlocal total_forwards
                total_forwards += 1
                calls.append(True)
                return output
            rejected(lambda: batch.dispatch(scope, forward))
            rejected(lambda: batch.dispatch(scope, forward))
            require(len(calls) == 1 and batch.retained_input_bytes == 0)
        record("reject-output-" + label + "-without-retry-or-partial-results", invalid_output)

    class Cancelled(BaseException):
        pass

    for error_type in [RuntimeError, Cancelled]:
        def failure(error_type=error_type):
            batch = FixedBatchFour(scope, [item(scope, 0)])
            calls = []
            def forward(_):
                nonlocal total_forwards
                total_forwards += 1
                calls.append(True)
                raise error_type()
            try:
                batch.dispatch(scope, forward)
            except error_type:
                pass
            else:
                raise AssertionError("exception swallowed")
            require(batch.retained_input_bytes == 0)
            rejected(lambda: batch.dispatch(scope, forward))
            require(len(calls) == 1)
        record("forward-" + error_type.__name__ + "-propagates-clears-and-cannot-retry", failure)

    return {"schema": 1, "passed": all(row["passed"] for row in rows), "count": len(rows),
            "rows": rows, "model_sessions": 0, "model_forwards": 0, "network_requests": 0,
            "fake_array_forwards": total_forwards,
            "scope": "Candidate array packing and association only; not numerical model parity, cancellation integration or performance acceptance."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run()
    report["helper_sha256"] = hashlib.sha256(Path(__file__).with_name("fixed_batch_contract.py").read_bytes()).hexdigest()
    report["checker_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps({key: report[key] for key in ["passed", "count", "model_sessions", "model_forwards"]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
