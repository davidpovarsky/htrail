"""Versioned terminal replies and an independent bounded cancel control pipe."""
from __future__ import annotations

import base64
import binascii
import os
import threading

from downstream.cancellation import CancellationController, InspectionCancelled, WorkerControlFault
from downstream.worker_protocol import (PROTOCOL_VERSION, MAX_INPUT_BYTES, REJECTION_CATEGORIES,
                                        encode_message, encode_outcome, read_message, valid_identity)


class RejectedInput(Exception):
    def __init__(self, category):
        if category not in REJECTION_CATEGORIES:
            raise ValueError("invalid-rejection-category")
        self.category = category


def serve_worker(runtime, protocol_in, protocol_out, *, maximum_bytes=MAX_INPUT_BYTES,
                 rejection_classifier=lambda error: None):
    generation = os.environ["PURELINE_WORKER_GENERATION"]
    descriptor = int(os.environ["PURELINE_CANCEL_FD"])
    controller = CancellationController(generation)
    reader = threading.Thread(target=controller.read_controls, args=(descriptor,), daemon=True,
                              name="pureline-worker-cancel-control")
    reader.start()
    protocol_out.write(encode_message({"ready": True, "providers": runtime.selected_providers,
        "protocol": PROTOCOL_VERSION, "generation": generation, "cancel_ack": True}))
    protocol_out.flush()
    maximum_bytes = min(MAX_INPUT_BYTES, maximum_bytes)
    while True:
        request = read_message(protocol_in)
        if request is None:
            return
        if (not isinstance(request, dict) or set(request) != {"type", "generation", "id", "body", "mime"}
                or request.get("type") != "inspect"
                or not valid_identity(request.get("generation"), request.get("id"))
                or request.get("generation") != generation
                or not isinstance(request.get("body"), str) or not isinstance(request.get("mime"), str)
                or len(request["mime"]) > 256):
            return  # Corrupt private IPC is fatal, never an input-rejection ACK.
        identity = {"generation": generation, "id": request["id"]}
        fatal = False
        try:
            with controller.inspection(generation, request["id"]):
                if len(request["body"]) > 4 * ((maximum_bytes + 2) // 3):
                    raise RejectedInput("input-size")
                try:
                    content = base64.b64decode(request["body"], validate=True)
                except (binascii.Error, ValueError):
                    raise RejectedInput("input-encoding") from None
                if not 0 < len(content) <= maximum_bytes:
                    raise RejectedInput("input-size")
                outcome = runtime.pipeline.filter_bytes(content, request["mime"], None)
                encoded = encode_outcome(outcome)
            result = {**identity, "type": "result", "ok": True, "outcome": encoded}
        except InspectionCancelled:
            result = {**identity, "type": "cancelled", "ok": False}
        except RejectedInput as error:
            result = {**identity, "type": "rejected", "ok": False, "category": error.category}
        except WorkerControlFault:
            result = {**identity, "type": "failure", "ok": False, "error": "control-protocol"}
            fatal = True
        except Exception as error:
            category = rejection_classifier(error)
            if category in REJECTION_CATEGORIES:
                result = {**identity, "type": "rejected", "ok": False, "category": category}
            else:
                # No exception text, input bytes or URLs leave the worker.
                result = {**identity, "type": "failure", "ok": False, "error": "pipeline-failure"}
                fatal = True
        # Drop raw and encoded input references before acknowledging completion.
        # A terminal ACK means no request code remains on the worker call stack.
        request = None
        content = None
        outcome = None
        encoded = None
        protocol_out.write(encode_message(result))
        protocol_out.flush()
        result = None
        if fatal:
            return
