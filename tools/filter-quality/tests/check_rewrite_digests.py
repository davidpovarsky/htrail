#!/usr/bin/env python3
"""Focused response-metadata contracts; no sockets, runtime startup or models."""
from __future__ import annotations
import argparse
import asyncio
import base64
import gzip
import hashlib
import importlib.abc
import io
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

DIGEST_FIELDS = ("digest", "content-digest", "repr-digest")
MODEL_MODULES = frozenset({"onnxruntime", "torch", "cv2", "coremltools"})
blocked_imports = []
network_attempts = []

def deny_network(event, args):
    if event in {"socket.connect", "socket.bind"} and getattr(args[0], "family", None) in {2, 10}:
        network_attempts.append(event)
        raise RuntimeError("network-io-forbidden-in-fixture")


class NoModelImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".", 1)[0] in MODEL_MODULES:
            blocked_imports.append(fullname)
            raise ImportError("native-model-module-forbidden")
        return None

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def require(value, reason):
    if not value:
        raise AssertionError(reason)

async def exercise(plan, report):
    sys.meta_path.insert(0, NoModelImports())
    sys.addaudithook(deny_network)
    classifier = Path(plan["classifier_source"]) / "CrossPlatformImageFilter" / "src"
    sys.path[:0] = [str(Path(plan["workspace"]) / "tools" / "filter-quality"), str(classifier)]
    from mitmproxy import http
    from PIL import Image
    from downstream.pureline_http_addon import LocalImageFilterAddon, apply_replacement
    from downstream.pureline_addon_v2 import PurelineRemoteFilter
    from local_image_filter.domain.models import FilterAction
    from local_image_filter.proxy.filters import ResponseEligibility

    def png(color):
        with io.BytesIO() as stream:
            Image.new("RGB", (2, 2), color).save(stream, format="PNG")
            return stream.getvalue()

    original = png((11, 22, 33))
    replacement = png((66, 55, 44))
    calls = []
    proxy_config = {"allowed_content_types": ["image/png", "image/svg+xml"], "max_body_bytes": 4194304}

    class VerdictAddon(LocalImageFilterAddon):
        def __init__(self, outcome):
            super().__init__()
            self.outcome = outcome
            self.runtime = SimpleNamespace(settings=SimpleNamespace(section=lambda _: proxy_config))
            self.eligibility = ResponseEligibility(proxy_config)
            self.semaphore = asyncio.Semaphore(1)

        async def inspect(self, content, mime_type, flow):
            calls.append({"mime": mime_type, "bytes": len(content)})
            return self.outcome

    def response(*, trailers=True, mime="image/png"):
        raw = gzip.compress(original, mtime=0)
        integrity = base64.b64encode(hashlib.sha256(raw).digest()).decode("ascii")
        result = http.Response.make(200, b"", {"content-type": mime})
        result.raw_content = raw
        result.headers["content-encoding"] = "gzip"
        result.headers["content-length"] = str(len(raw))
        result.headers["cache-control"] = "public, max-age=60"
        result.headers["etag"] = '"synthetic-origin"'
        result.headers["content-md5"] = base64.b64encode(hashlib.md5(raw).digest()).decode("ascii")
        for name in DIGEST_FIELDS:
            result.headers[name] = "sha-256=:" + integrity + ":"
        result.headers["x-fixture-header"] = "keep"
        if trailers:
            result.trailers = http.Headers([
                (b"Digest", ("sha-256=" + integrity).encode("ascii")),
                (b"Content-Digest", ("sha-256=:" + integrity + ":").encode("ascii")),
                (b"Repr-Digest", ("sha-256=:" + integrity + ":").encode("ascii")),
                (b"X-Fixture-Trailer", b"keep"),
            ])
            result.headers["trailer"] = "Digest, Content-Digest, Repr-Digest, X-Fixture-Trailer"
        return result

    cases = [
        ("direct", None, replacement, {}, True),
        ("direct-no-trailers", None, replacement, {}, False),
        ("direct-only-digest-trailers", None, replacement, {}, True),
        ("blur", FilterAction.BLUR, replacement, {}, True),
        ("replace", FilterAction.REPLACE, replacement, {}, True),
        ("svg-rasterized-allow", FilterAction.ALLOW, replacement,
         {"pipeline": {"svgPresentation": "rasterized_allow"}}, True),
        ("missing-rewrite", FilterAction.BLUR, None, {}, True),
        ("error-outcome", FilterAction.ERROR, None, {}, True),
        ("unchanged-allow", FilterAction.ALLOW, None, {}, True),
        ("nonimage-ignore", FilterAction.ALLOW, None, {}, True),
        ("head-unchanged", None, None, {}, True),
        ("image-redirect-body", None, None, {}, True),
    ]
    for label, action, rewritten, outcome_response, with_trailers in cases:
        current = response(trailers=with_trailers, mime="text/plain" if label == "nonimage-ignore" else "image/png")
        if label == "direct-only-digest-trailers":
            current.trailers.pop("x-fixture-trailer", None)
            current.headers["trailer"] = "Digest, Content-Digest, Repr-Digest"
        if label == "image-redirect-body":
            current.status_code = 302
            current.headers["location"] = "/synthetic-target.png"
        before_raw = current.raw_content
        before_headers = current.headers.fields
        before_trailers = current.trailers.fields if current.trailers else None
        row = {"id": label, "passed": False, "status": None}
        try:
            if label in {"head-unchanged", "image-redirect-body"}:
                flow = SimpleNamespace(response=current, metadata={}, request=SimpleNamespace(
                    method="HEAD" if label == "head-unchanged" else "GET", headers={"sec-fetch-dest": "image"}))
                await PurelineRemoteFilter().response(flow)
            elif label.startswith("direct"):
                apply_replacement(current, replacement, "image/png", reason="synthetic-fixture")
            else:
                outcome = SimpleNamespace(decision=SimpleNamespace(action=action),
                                          replacement_bytes=rewritten, replacement_mime_type="image/png",
                                          cache_hit=False, response=outcome_response)
                flow = SimpleNamespace(response=current,
                                       request=SimpleNamespace(pretty_host="synthetic.invalid", headers={}))
                await VerdictAddon(outcome).response(flow)
            row["status"] = current.status_code
            row["origin_digest_headers"] = [field for field in DIGEST_FIELDS if field in current.headers]
            row["origin_digest_trailers"] = [field for field in DIGEST_FIELDS if current.trailers and field in current.trailers]
            row["body_changed"] = current.raw_content != before_raw
            if label in {"unchanged-allow", "nonimage-ignore", "head-unchanged"}:
                require(current.raw_content == before_raw, "unchanged-body")
                require(all(current.headers.get(field) == http.Headers(before_headers).get(field)
                            for field in DIGEST_FIELDS + ("content-encoding", "etag", "content-md5", "trailer")),
                        "unchanged-integrity-headers")
                require(current.trailers.fields == before_trailers, "unchanged-trailers")
                if label in {"nonimage-ignore", "head-unchanged"}:
                    require(current.headers.fields == before_headers, "ignored-headers")
            else:
                require(row["body_changed"], "replacement-body-not-changed")
                require(current.status_code == (302 if label == "image-redirect-body" else 200), "replacement-status")
                if label == "image-redirect-body":
                    require(current.raw_content == b"" and current.headers.get("content-length") == "0", "redirect-empty-body")
                    require(current.headers.get("location") == "/synthetic-target.png", "redirect-location")
                    require(current.headers.get("cache-control") == "public, max-age=60", "redirect-cache-policy")
                else:
                    require(current.headers.get("cache-control") == "no-store", "replacement-cache-policy")
                require(not row["origin_digest_headers"], "stale-header-integrity")
                require(not row["origin_digest_trailers"], "stale-trailer-integrity")
                require("content-encoding" not in current.headers, "stale-encoding")
                require("etag" not in current.headers and "content-md5" not in current.headers, "stale-origin-validator")
                require(current.headers.get("x-fixture-header") == "keep", "unrelated-header")
                if label == "direct-only-digest-trailers":
                    require(not current.trailers and "trailer" not in current.headers, "removed-trailer-announcement")
                elif with_trailers:
                    require(current.trailers.get("x-fixture-trailer") == "keep", "unrelated-trailer")
                    require(current.headers.get("trailer") == "X-Fixture-Trailer", "trailer-announcement")
                else:
                    require(current.trailers is None and "trailer" not in current.headers, "absent-trailers")
                if label != "image-redirect-body":
                    with Image.open(io.BytesIO(current.raw_content)) as decoded:
                        decoded.load()
                        require(decoded.format == "PNG", "valid-png-replacement")
                if rewritten is not None:
                    require(current.raw_content == replacement, "exact-replacement-bytes")
            row["passed"] = True
        except Exception as error:
            row["error"] = type(error).__name__ + ":" + str(error)
        report["rows"].append(row)
    report["verdict_fixture_calls"] = len(calls)
    require(len(calls) == 6, "verdict-fixture-call-count")
    report["model_module_import_attempts"] = list(blocked_imports)
    require(not blocked_imports, "unexpected-model-import")
    report["native_modules_loaded"] = sorted(MODEL_MODULES.intersection(sys.modules))
    require(not report["native_modules_loaded"], "unexpected-native-module")
    report["network_connect_or_bind_attempts"] = list(network_attempts)
    require(not network_attempts, "unexpected-network-io")
    report["runtime_initializations"] = 0

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    args = parser.parse_args()
    began = time.monotonic()
    require(digest(args.plan) == args.plan_sha256, "plan-binding")
    plan = json.loads(args.plan.read_text())
    for path, expected in plan["input_files"].items():
        require(digest(path) == expected, "preflight-binding:" + str(Path(path).name))
    output = Path(plan["result_directory"])
    output.mkdir(mode=0o700, exist_ok=False)
    report = {"schema": 1, "started_at": time.time(), "rows": [], "passed": False,
              "source_sha256": digest(Path(plan["workspace"]) / "tools/filter-quality/downstream/pureline_http_addon.py")}
    try:
        asyncio.run(asyncio.wait_for(exercise(plan, report), timeout=105))
        report["bindings_unchanged"] = all(digest(path) == expected for path, expected in plan["input_files"].items())
        report["passed"] = report["bindings_unchanged"] and len(report["rows"]) == 12 and all(row["passed"] for row in report["rows"])
    except Exception as error:
        report["error"] = type(error).__name__ + ":" + str(error)
    report["elapsed_s"] = round(time.monotonic() - began, 4)
    report["finished_at"] = time.time()
    (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report), flush=True)
    return 0 if report["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
