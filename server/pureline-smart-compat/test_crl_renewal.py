"""Only generated CAs and loopback. Run with the proxy's Python environment."""
import asyncio
from datetime import datetime, timedelta, UTC
from http.client import HTTPConnection
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography import x509
from mitmproxy import certs
import pureline_health


class Renewal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key, cls.ca = certs.create_ca("test", "temporary", 2048)

    def setUp(self):
        self.store = SimpleNamespace(default_privatekey=self.key, default_ca=certs.Cert(self.ca),
                                     default_crl=certs.dummy_crl(self.key, self.ca))
        self.old = self.store.default_crl
        self.start = datetime.now(UTC)
        self.renewal = pureline_health.CRLRenewal()

    def request(self, days):
        now = self.start + timedelta(days=days)
        # mitmproxy 12.2.3 uses naive datetime.now() for its DER timestamps.
        with patch.object(certs, "datetime", wraps=certs.datetime) as clock:
            clock.datetime.now.return_value = now.replace(tzinfo=None)
            asyncio.run(self.renewal.refresh(self.store, now))

    def test_fresh(self):
        self.request(1)
        self.assertIs(self.store.default_crl, self.old)

    def test_due(self):
        self.request(4)
        check_renewal(self, self.old, self.store.default_crl, self.ca)

    def test_failed_signature_keeps_list_and_retries_later(self):
        with patch.object(certs, "dummy_crl", side_effect=ValueError("private detail")) as sign:
            with self.assertLogs(level="WARNING") as logs:
                self.request(4)
                self.request(4)
            sign.assert_called_once()
            self.assertEqual(len(logs.output), 1)
            self.assertNotIn("private detail", logs.output[0])
        self.assertIs(self.store.default_crl, self.old)
        with patch.object(pureline_health, "time") as clock:
            clock.monotonic.return_value = time.monotonic() + 3600
            self.request(4)
        check_renewal(self, self.old, self.store.default_crl, self.ca)


    def test_stuck_signing_does_not_hold_the_request(self):
        release, now, real = threading.Event(), self.start + timedelta(days=4), certs.dummy_crl

        def stuck(*args):
            release.wait(30)
            return real(*args)

        async def ask():
            started = time.monotonic()
            await self.renewal.refresh(self.store, now)
            self.assertLess(time.monotonic() - started, 3.5)
            # A request that goes away, and a retry, both leave the one stuck thread alone.
            self.renewal.retry_at = 0
            gone = asyncio.create_task(self.renewal.refresh(self.store, now))
            await asyncio.sleep(.1)
            gone.cancel()
            await asyncio.gather(gone, return_exceptions=True)
            await self.renewal.refresh(self.store, now)
            self.assertIs(self.store.default_crl, self.old)
            sign.assert_called_once()
            release.set()
            # The late list is in place without another request, so it cannot wait here until it expires.
            await asyncio.wait({self.renewal.signing}, timeout=10)
            sign.assert_called_once()
            check_renewal(self, self.old, self.store.default_crl, self.ca)
            # And the next renewal signs again.
            clock.datetime.now.return_value = (now + timedelta(days=4)).replace(tzinfo=None)
            late, self.renewal.retry_at = self.store.default_crl, 0
            await self.renewal.refresh(self.store, now + timedelta(days=4))
            self.assertEqual(sign.call_count, 2)
            check_renewal(self, late, self.store.default_crl, self.ca)

        with (patch.object(certs, "datetime", wraps=certs.datetime) as clock,
              patch.object(certs, "dummy_crl", side_effect=stuck) as sign, self.assertLogs(level="ERROR")):
            clock.datetime.now.return_value = now.replace(tzinfo=None)
            try:
                asyncio.run(ask())
            finally:
                release.set()

    def test_no_tlsconfig_leaves_the_request_alone(self):
        master = SimpleNamespace(addons=SimpleNamespace(get=lambda name: None))
        with patch.object(pureline_health, "ctx", SimpleNamespace(master=master)):
            asyncio.run(self.renewal.requestheaders(SimpleNamespace(request=SimpleNamespace(path="/a.crl"))))


def check_renewal(test, before, after, ca):
    old = x509.load_der_x509_crl(before)
    new = x509.load_der_x509_crl(after)
    test.assertGreater(new.last_update_utc, old.last_update_utc)
    test.assertGreater(new.next_update_utc, old.next_update_utc)
    test.assertEqual(new.issuer, old.issuer)
    test.assertEqual(new.issuer, ca.subject)
    test.assertTrue(new.is_signature_valid(ca.public_key()))


FIXTURE = """
import asyncio
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from mitmproxy import certs, ctx

async def stop_when_done():
    while not Path("stop").exists():
        await asyncio.sleep(.1)
    ctx.master.shutdown()

def running():
    global shutdown
    shutdown = asyncio.create_task(stop_when_done())
    tls = ctx.master.addons.get("tlsconfig")
    store = tls.certstore
    if not isinstance(getattr(store, "default_crl", None), bytes):
        Path("ready").write_text("Missing mitmproxy CertStore.default_crl bytes")
        return
    port = ctx.master.addons.get("proxyserver").listen_addrs()[0][1]
    Path("ready").write_text(f"{port} {tls.crl_path()}")

def requestheaders(flow):
    # Age the active store after startup configuration, just before the addon under test.
    if Path("old.der").exists():
        return
    store = ctx.master.addons.get("tlsconfig").certstore
    with patch.object(certs, "CERT_VALIDITY_OFFSET", timedelta(days=-6)):
        store.default_crl = certs.dummy_crl(store.default_privatekey, store.default_ca.to_cryptography())
    Path("old.der").write_bytes(store.default_crl)
"""


class LiveProxy(unittest.TestCase):
    def test_first_request_renews_before_tlsconfig_responds(self):
        exe = Path(sys.executable).with_name("mitmdump.exe" if sys.platform == "win32" else "mitmdump")
        addon = Path(pureline_health.__file__).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "age.py").write_text(FIXTURE)
            args = [exe, "--listen-host", "127.0.0.1", "--listen-port", "0", "--set", f"confdir={root}",
                    "--set", "connection_strategy=lazy", "-q", "-s", "age.py", "-s", addon]
            with subprocess.Popen(args, cwd=root) as proxy:
                try:
                    deadline = time.monotonic() + 600
                    ready = root / "ready"
                    while not ready.exists() or not ready.stat().st_size:
                        self.assertIsNone(proxy.poll(), "mitmdump exited during startup")
                        self.assertLess(time.monotonic(), deadline, "mitmdump startup timed out")
                        time.sleep(.1)
                    address = ready.read_text()
                    self.assertTrue(address.split()[0].isdigit(), address)
                    port, path = address.split()
                    ca = x509.load_pem_x509_certificate((root / "mitmproxy-ca-cert.pem").read_bytes())
                    self.assertEqual(path, f"/mitmproxy-{ca.serial_number}.crl")
                    bodies = []
                    for _ in range(2):
                        conn = HTTPConnection("127.0.0.1", int(port), timeout=60)
                        try:
                            conn.request("GET", "http://127.0.0.1:1/prefix" + path)
                            response = conn.getresponse()
                            self.assertEqual(response.status, 200)
                            self.assertEqual(response.getheader("Content-Type"), "application/pkix-crl")
                            bodies.append(response.read())
                        finally:
                            conn.close()
                    self.assertIsNone(proxy.poll())
                    check_renewal(self, (root / "old.der").read_bytes(), bodies[0], ca)
                    self.assertEqual(bodies[0], bodies[1])
                finally:
                    (root / "stop").touch()
                    try:
                        proxy.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proxy.terminate()
