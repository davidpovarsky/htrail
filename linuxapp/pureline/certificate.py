"""The filter opens secure pages with its own certificate. The system asks the person before trusting it."""
import os
import ssl
import subprocess
from pathlib import Path

from . import Cancelled, Problem

HELPER = "/usr/libexec/pureline-certificate"
# What programs on this computer really trust for websites, not what we once asked for.
TRUSTED = Path("/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem")


class Certificates:
    def __init__(self, bundle=TRUSTED, command=("pkexec", HELPER)):
        self.bundle, self.command, self.seen = bundle, list(command), (None, frozenset())

    def trusted(self, pem):
        try:
            changed = os.stat(self.bundle).st_mtime_ns
            if changed != self.seen[0]:
                self.seen = changed, frozenset(_certificates(self.bundle.read_text("utf-8")))
            return ssl.PEM_cert_to_DER_cert(pem) in self.seen[1]
        except (OSError, ValueError):
            return False

    def trust(self, pem):
        self._run("add", pem)
        if not self.trusted(pem):
            raise Problem("certificate.failed")

    def remove(self, pem):
        if self.trusted(pem):  # otherwise there is nothing to ask a password for
            self._run("remove")

    def _run(self, action, given=""):
        try:
            code = subprocess.run([*self.command, action], input=given, text=True, capture_output=True).returncode
        except OSError:
            raise Problem("certificate.failed") from None
        if code == 126:  # pkexec: the person closed the dialog
            raise Cancelled
        if code:
            raise Problem("certificate.failed")


def _certificates(text):
    end = "-----END CERTIFICATE-----"
    for part in text.split(end)[:-1]:
        yield ssl.PEM_cert_to_DER_cert(part[part.index("-----BEGIN CERTIFICATE-----"):] + end)
