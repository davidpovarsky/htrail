#!/usr/bin/env python3
"""Private model worker. Its parent owns deadlines, capacity and cancellation."""
from __future__ import annotations
import os
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
from downstream.worker_service import serve_worker


def bounded_rejection(error):
    from downstream.animation_pipeline import AnimationInspectionError
    from downstream.svg_pipeline import SVGInspectionError
    # Exact downstream exception classes and fixed known input-limit codes.
    # Provider/model errors and unknown messages remain fatal. The generic
    # animation-decode-failed wrapper can also contain inner pipeline errors;
    # it is deliberately excluded from reusable input-rejection ACKs.
    animation_codes = {
        "animation-truncated-gif", "animation-has-no-frames", "animation-frame-limit",
        "animation-invalid-gif-block", "animation-invalid-png-control-crc",
        "animation-invalid-apng-declaration", "animation-invalid-apng-control",
        "animation-invalid-apng-frame-data", "animation-invalid-png-end",
        "animation-apng-frame-count-mismatch", "animation-truncated-png",
        "animation-byte-limit", "animation-decoder-frame-count-mismatch",
        "animation-decoded-pixel-limit",
        "animation-invalid-dimensions", "animation-frame-pixel-limit", "animation-deadline",
    }
    if type(error) is AnimationInspectionError and error.args in [(code,) for code in animation_codes]:
        return "animation-bounds"
    if type(error) is SVGInspectionError and error.args == ("SVG exceeds inspection bounds",):
        return "svg-size"
    return None


def main():
    protocol_out = sys.stdout.buffer
    # Library diagnostics must never corrupt the binary protocol or expose data.
    sys.stdout = sys.stderr
    from runtime_contract import prepare_runtime
    prepare_runtime()
    from local_image_filter.config import load_settings
    from downstream.runtime_factory import build_verified_runtime
    from downstream.qualified_prompt_bank import ORIGINAL, require_worker_selection
    settings = load_settings(sys.argv[1])
    expected_bank = ORIGINAL
    if len(sys.argv) != 2:
        if len(sys.argv) != 4 or sys.argv[2] != "--qualified-prompt-bank":
            raise ValueError("invalid-private-worker-startup-arguments")
        expected_bank = sys.argv[3]
    require_worker_selection(settings, expected_bank)
    # Each mutable store has one writer; the package itself remains read-only.
    slot = str(int(os.environ.get("PURELINE_WORKER_SLOT", "0")))
    if settings.section("cache").get("enabled", True):
        cache = settings.path("cache.sqlite_path")
        settings.data["cache"]["sqlite_path"] = str(
            cache.with_name(cache.stem + ".worker-" + slot + cache.suffix)
        )
    if settings.section("diagnostics").get("enabled", False):
        settings.data["diagnostics"]["directory"] = str(
            settings.path("diagnostics.directory") / ("worker-" + slot)
        )
    runtime = build_verified_runtime(settings)
    maximum_bytes = int(settings.section("proxy").get("max_body_bytes", 4_194_304))
    serve_worker(runtime, sys.stdin.buffer, protocol_out, maximum_bytes=maximum_bytes,
                 rejection_classifier=bounded_rejection)


if __name__ == "__main__":
    main()
