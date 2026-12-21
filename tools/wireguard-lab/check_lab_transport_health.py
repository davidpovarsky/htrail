#!/usr/bin/env python3
"""No-model controls for the isolated no-inference health identity."""
import hashlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mitmproxy import http
from mitmproxy.proxy.mode_specs import ProxyMode
from lab_transport_health import LabTransportHealth

NONCE = "b" * 32
MANIFEST = "a" * 64
ENV = {"PURELINE_LAB_NO_INFERENCE": "1", "PURELINE_RUNTIME_MANIFEST_ID": MANIFEST,
       "PURELINE_ACCEPTANCE_FIXTURES": "/mnt/development/projects/pureline-throughput-lab-20261128/fixtures-private.json"}


def addon():
    value = LabTransportHealth()
    with patch.dict(os.environ, ENV, clear=True), patch.object(Path, "is_file", return_value=True):
        value.load(None)
    return value


def flow(url=None, method="GET", headers=None, mode="wireguard@51820", peer="127.0.0.1"):
    request = http.Request.make(method, url or "http://192.0.2.2/.well-known/pureline/health?nonce=" + NONCE,
                                headers=headers or {})
    return SimpleNamespace(request=request, response=None,
                           client_conn=SimpleNamespace(proxy_mode=ProxyMode.parse(mode),
                                                       peername=(peer, 55000), sockname=("127.0.0.1", 18822)))


class Controls(unittest.TestCase):
    def test_fixed_identity_requires_explicit_lab_opt_in(self):
        for key, value in [("PURELINE_LAB_NO_INFERENCE", "0"), ("PURELINE_RUNTIME_MANIFEST_ID", "bad"),
                           ("PURELINE_ACCEPTANCE_FIXTURES", "/srv/pureline-poc/production.json"),
                           ("PURELINE_ACCEPTANCE_FIXTURES", "/mnt/development/projects/pureline-throughput-lab-20261128/other.json")]:
            environment = dict(ENV, **{key: value})
            with patch.dict(os.environ, environment, clear=True), patch.object(Path, "is_file", return_value=True):
                with self.assertRaises(RuntimeError): LabTransportHealth().load(None)

    def test_missing_owned_fixture_is_rejected(self):
        with patch.dict(os.environ, ENV, clear=True), patch.object(Path, "is_file", return_value=False):
            with self.assertRaises(RuntimeError): LabTransportHealth().load(None)

    def test_real_wireguard_mode_returns_transport_purpose_only(self):
        item = flow(); addon().requestheaders(item)
        self.assertEqual(item.response.status_code, 200)
        body = json.loads(item.response.content)
        self.assertEqual(body["nonce"], NONCE)
        self.assertEqual(body["runtime_manifest"], MANIFEST)
        self.assertEqual(body["purpose"], "transport-only-control")
        self.assertEqual(body["coverage"]["ipv4"], "unfiltered-control")
        self.assertIs(body["ready"], True)
        self.assertLessEqual(len(item.response.content), 512)
        self.assertIn("no-store", item.response.headers["Cache-Control"])

    def test_loopback_regular_is_allowed_but_external_regular_is_rejected(self):
        for peer, expected in [("127.0.0.1", 200), ("::1", 200), ("192.0.2.5", 400)]:
            item = flow(mode="regular@18822", peer=peer); addon().requestheaders(item)
            self.assertEqual(item.response.status_code, expected)

    def test_wrong_method_scheme_port_path_nonce_are_rejected(self):
        bad = [flow(method="POST"), flow(method="HEAD"),
               flow(url="https://192.0.2.2/.well-known/pureline/health?nonce=" + NONCE),
               flow(url="http://192.0.2.2:81/.well-known/pureline/health?nonce=" + NONCE),
               flow(url="http://192.0.2.2/.well-known/pureline/health?nonce=bad"),
               flow(url="http://192.0.2.2/.well-known/pureline/health?nonce=" + NONCE + "&extra=1")]
        for item in bad:
            addon().requestheaders(item)
            self.assertEqual(item.response.status_code, 400)

    def test_bodies_are_denied_at_headers(self):
        for header in [{"Content-Length": "1"}, {"Transfer-Encoding": "chunked"}]:
            item = flow(); item.request.headers.update(header)
            addon().requestheaders(item)
            self.assertEqual(item.response.status_code, 400)

    def test_unrelated_hosts_are_untouched(self):
        item = flow(url="https://example.com/"); addon().requestheaders(item)
        self.assertIsNone(item.response)


if __name__ == "__main__":
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Controls))
    source = Path(__file__).with_name("lab_transport_health.py")
    print(json.dumps({"schema": 1, "passed": result.wasSuccessful(), "count": result.testsRun,
                      "model_calls": 0, "network_requests": 0, "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                      "log": log.getvalue()}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
