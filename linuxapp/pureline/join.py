"""Talks to the join service (server/pureline-devices/service.py)."""
import base64
import http.client
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import JOIN_URL, Problem


@dataclass(frozen=True)
class Joined:
    address: str
    token: str
    dns: str
    endpoint: str
    server_public_key: str
    certificate: str
    allowed_ips: tuple


def clean_code(code):
    return "".join(c for c in code.upper() if c.isascii() and c.isalnum())


def clean_name(name):
    return "".join(c for c in name if c.isprintable()).strip()[:60] or "Linux"


def new_keys():
    """(private, public) in WireGuard's form. The private key passes through pipes only, never a command line or a file."""
    def openssl(*arguments, given=None):
        return subprocess.run(["openssl", *arguments], input=given, capture_output=True, check=True).stdout
    private = openssl("genpkey", "-algorithm", "X25519", "-outform", "DER")
    public = openssl("pkey", "-inform", "DER", "-pubout", "-outform", "DER", given=private)
    # Both encodings end with the 32 bytes of the key itself.
    return tuple(base64.b64encode(der[-32:]).decode() for der in (private, public))


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None  # urllib would send the token along to the new address


class JoinService:
    def __init__(self, base=JOIN_URL, loopback=False):
        address = urllib.parse.urlsplit(base or "")
        # Only HTTPS: the answer holds the certificate this computer is asked to trust.
        if not address.hostname or not (address.scheme == "https" or
                                        (loopback and address.scheme == "http" and address.hostname == "127.0.0.1")):
            raise Problem("join.notOpen")
        self.base = base.rstrip("/")
        self.open = urllib.request.build_opener(_NoRedirects).open

    def join(self, code, public_key, name):
        answer = self._send("POST", "enroll", body={"code": clean_code(code), "name": clean_name(name),
                                                    "platform": "linux", "public_key": public_key})
        try:
            values = {key: answer[key] for key in Joined.__dataclass_fields__}
            if not all(isinstance(v, str) for k, v in values.items() if k != "allowed_ips"):
                raise TypeError
            return Joined(**{**values, "allowed_ips": tuple(map(str, values["allowed_ips"]))})
        except (KeyError, TypeError):
            raise Problem("join.rejected") from None

    def read(self, token):
        """(person, level) as they are now."""
        answer = self._send("GET", "device", token=token)
        try:
            return str(answer["person"]), str(answer["level"])
        except (KeyError, TypeError):
            raise Problem("join.rejected") from None

    def leave(self, token):
        self._send("DELETE", "device", token=token)

    def _send(self, method, path, body=None, token=None):
        request = urllib.request.Request(f"{self.base}/v1/{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with self.open(request, timeout=15) as answer:
                return json.loads(answer.read(65536))
        except urllib.error.HTTPError as refused:
            if refused.code == 401:
                raise Problem("join.removed") from None
            if refused.code == 400:
                try:
                    reason = json.loads(refused.read(4096)).get("error")
                except (ValueError, AttributeError, OSError):
                    reason = None
                raise Problem("join.badCode" if reason == "bad_code" else "join.rejected") from None
            raise Problem("join.unreachable") from None
        except (OSError, http.client.HTTPException, ValueError):
            raise Problem("join.unreachable") from None
