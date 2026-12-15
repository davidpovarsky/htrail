"""Readiness for the explicitly isolated, unfiltered WireGuard control only.

This is not a deployment addon and never reports filter-worker readiness.
It accepts only a fixed nonce request inside the lab's authenticated tunnel or
its loopback-only explicit proxy. It neither reads nor writes browsing data.
"""
import ipaddress
import json
import os
from pathlib import Path
import re
import time

from mitmproxy import http
from mitmproxy.proxy.mode_specs import RegularMode, WireGuardMode

HOST = "192.0.2.2"
PATTERN = re.compile(r"/\.well-known/pureline/health\?nonce=([0-9a-f]{32})\Z")
LABS = {Path("/mnt/development/projects/pureline-acceptance-lab-20261128"),
        Path("/mnt/development/projects/pureline-throughput-lab-20261128")}


def allowed_mode(client):
    if isinstance(getattr(client, "proxy_mode", None), WireGuardMode):
        return True
    if isinstance(getattr(client, "proxy_mode", None), RegularMode):
        try:
            return all(ipaddress.ip_address(getattr(client, name)[0]).is_loopback
                       for name in ("peername", "sockname"))
        except (ValueError, TypeError, AttributeError, IndexError):
            pass
    return False


class LabTransportHealth:
    def load(self, _loader):
        fixtures = Path(os.environ.get("PURELINE_ACCEPTANCE_FIXTURES", "/missing"))
        manifest = os.environ.get("PURELINE_RUNTIME_MANIFEST_ID", "")
        if (os.environ.get("PURELINE_LAB_NO_INFERENCE") != "1"
                or fixtures.parent not in LABS or fixtures.name != "fixtures-private.json"
                or not fixtures.is_file() or re.fullmatch(r"[0-9a-f]{64}", manifest) is None):
            raise RuntimeError("isolated_no_inference_control_identity_required")
        self.manifest = manifest

    def requestheaders(self, flow):
        request = flow.request
        if request.host != HOST:
            return
        match = PATTERN.fullmatch(request.path) if len(request.path) <= 100 else None
        valid = (allowed_mode(flow.client_conn) and request.port == 80 and request.scheme == "http"
                 and request.method == "GET" and match is not None
                 and request.headers.get("content-length", "0") == "0"
                 and "transfer-encoding" not in request.headers)
        if valid:
            body = {"schema": 1, "nonce": match.group(1), "runtime_manifest": self.manifest,
                    "ready": True, "timestamp": int(time.time()), "purpose": "transport-only-control",
                    "coverage": {"ipv4": "unfiltered-control", "ipv6": "unsupported"}}
        else:
            body = {"schema": 1, "ready": False, "error": "invalid_health_request",
                    "purpose": "transport-only-control"}
        payload = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("ascii")
        assert len(payload) <= 512
        flow.response = http.Response.make(200 if valid else 400, payload, {
            "Content-Type": "application/json", "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache", "X-Content-Type-Options": "nosniff"})


addons = [LabTransportHealth()]
