"""Proxy CRL renewal and fixed readiness endpoint on the authenticated tunnel.

This is a liveness/readiness observation, not proof of universal filtering.
No user data is read. No request to the reserved endpoint is sent upstream.
"""
import asyncio
from datetime import datetime, UTC
import logging
import urllib.request
from pathlib import Path
import ipaddress
import json
import os
import re
import time
from cryptography import x509
from mitmproxy import certs, ctx, http
from mitmproxy.proxy.mode_specs import WireGuardMode, RegularMode

HOST = "192.0.2.2"
PATH = "/.well-known/pureline/health"
PATTERN = re.compile(re.escape(PATH) + r"\?nonce=([0-9a-f]{32})(&choices=1)?\Z")


def allowed_mode(client):
    mode = getattr(client, "proxy_mode", None)
    if isinstance(mode, WireGuardMode):
        return True
    if isinstance(mode, RegularMode):
        try:
            return all(ipaddress.ip_address(getattr(client, name)[0]).is_loopback for name in ("peername", "sockname"))
        except (ValueError, TypeError, AttributeError, IndexError):
            return False
    return False


def pool_ready(candidate):
    pool = getattr(candidate, "pool", None)
    if pool is None or getattr(pool, "closed", True):
        return False
    workers = getattr(pool, "workers", ())
    return bool(workers) and all(
        getattr(worker, "ready_info", None) and not getattr(worker, "poisoned", True)
        and getattr(worker, "process", None) is not None and worker.process.returncode is None
        for worker in workers)


def relay_ready():
    try:
        token = Path("/srv/pureline-poc/modal-client/relay.token").read_text().strip()
        port = int(os.environ.get("PURELINE_RELAY_PORT", "18220"))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/health", headers={"X-Pureline-Token": token})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=.75) as r:
            body = r.read(1025)
            return r.status == 200 and len(body) <= 1024 and json.loads(body) == {"ready": True, "backend": "modal-t4-v6-opt"}
    except Exception:
        return False


def choice_coverage(tls_compat):
    devices = ctx.master.addons.get("purelinedevices")
    choices = bool(tls_compat and tls_compat.policy.apps and devices and devices.refresh())
    return {"app_choices": choices, "choices_loaded": choices and devices.levels.has_choices}


def compatibility_coverage(*, choices_only=False):
    policy_addon = ctx.master.addons.get("purelinenetworkpolicy")
    tls_compat = getattr(policy_addon, "tls_compat", None)
    if choices_only:
        return choice_coverage(tls_compat)
    if tls_compat is None:
        return {
            "ipv4": "filtered",
            "ipv6": "unsupported",
            "tls_passthrough_hosts": 0,
            "tls_adaptive_hosts": 0,
            "tls_adaptive_active": 0,
            "tls_policy_revision": 0,
            "opaque_content_inspection": False,
        }
    snap = tls_compat.snapshot()
    return {
        **choice_coverage(tls_compat),
        "ipv4": "filtered",
        "ipv6": "unsupported",
        "tls_passthrough_hosts": snap["opaque"],
        "tls_adaptive_hosts": snap["adaptive"],
        "tls_adaptive_active": snap["adaptive_cache_entries"],
        "tls_policy_revision": snap["revision"],
        "opaque_content_inspection": False,
    }


class CRLRenewal:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.retry_at = 0
        self.signing = None

    async def requestheaders(self, flow):
        # TlsConfig.request reads default_crl after all requestheaders hooks.
        if flow.request.path.endswith(".crl"):
            tls = ctx.master.addons.get("tlsconfig")
            if tls and flow.request.path.endswith(tls.crl_path()):
                await self.refresh(tls.certstore, datetime.now(UTC))

    async def refresh(self, store, now):
        async with self.lock:
            if time.monotonic() < self.retry_at:
                return
            try:
                old = x509.load_der_x509_crl(store.default_crl)
                if old.next_update_utc - now > (old.next_update_utc - old.last_update_utc) / 2:
                    return
                # A stuck signing must not hold the request: after two seconds the old list is served. The thread itself
                # cannot be stopped, so later tries wait for the same one instead of filling the shared pool.
                if self.signing is None or self.signing.done():
                    self.signing = asyncio.create_task(self.renew(store, old))
                    # A failure nobody waits for any more must not print its details in the log.
                    self.signing.add_done_callback(lambda task: task.cancelled() or task.exception())
                await asyncio.wait({self.signing}, timeout=2)
                if not self.signing.done():
                    raise TimeoutError
                self.signing.result()
            except Exception:
                self.retry_at = time.monotonic() + 300
                logging.error("CRL renewal failed, keeping previous list")

    async def renew(self, store, old):
        """Puts the new list in place itself, so a slow signing is used when it ends and not days later, expired."""
        ca = store.default_ca.to_cryptography()
        der = await asyncio.to_thread(certs.dummy_crl, store.default_privatekey, ca)
        new = x509.load_der_x509_crl(der)
        if (new.last_update_utc <= old.last_update_utc or new.issuer != old.issuer
                or not new.is_signature_valid(ca.public_key())):
            raise ValueError
        store.default_crl = der


class PurelineHealth:
    async def requestheaders(self, flow):
        request = flow.request
        if request.host != HOST:
            return
        # Stop invalid requests at headers without buffering any request body.
        match = PATTERN.fullmatch(request.path) if len(request.path) <= 100 else None
        choices_only = bool(match and match.group(2))
        valid = (allowed_mode(flow.client_conn) and request.port == 80 and request.scheme == "http"
                 and (not choices_only or isinstance(flow.client_conn.proxy_mode, RegularMode))
                 and request.method == "GET" and match is not None
                 and request.headers.get("content-length", "0") == "0"
                 and "transfer-encoding" not in request.headers)
        if not valid:
            self._reply(flow, 400, {"schema": 1, "ready": False, "error": "invalid_health_request"})
            return
        manifest = os.environ.get("PURELINE_RUNTIME_MANIFEST_ID", "")
        identity_valid = re.fullmatch(r"[0-9a-f]{64}", manifest) is not None
        # The loopback join service must be able to save a block during image relay recovery.
        if choices_only:
            coverage = compatibility_coverage(choices_only=True)
            ready = identity_valid and coverage["choices_loaded"]
        else:
            candidate = ctx.master.addons.get("purelineverifiedfilter")
            ready = identity_valid and pool_ready(candidate) and await asyncio.to_thread(relay_ready)
            coverage = compatibility_coverage()
        # Coverage is a server capability, not a claim about a client's routes.
        # Client-side IPv6 containment is separately reported by the app.
        body = {
            "schema": 1,
            "nonce": match.group(1),
            "ready": bool(ready),
            "runtime_manifest": manifest if identity_valid else None,
            "timestamp": int(time.time()),
            "coverage": coverage,
        }
        self._reply(flow, 200 if ready else 503, body)

    @staticmethod
    def _reply(flow, status, body):
        payload = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("ascii")
        assert len(payload) <= 512
        flow.response = http.Response.make(status, payload, {
            "Content-Type": "application/json", "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache", "X-Content-Type-Options": "nosniff"})


addons = [PurelineHealth(), CRLRenewal()]
