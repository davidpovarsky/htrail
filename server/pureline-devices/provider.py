"""Only the direct token response from iTorah can establish an identity."""
import base64
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from contextlib import closing
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlencode

EXCHANGES = threading.BoundedSemaphore(3)
EXCHANGE_SECONDS = 5
TOKEN_COMMAND = [sys.executable, "-I", "-B", str(Path(__file__).resolve())]

HOST = "api.itorah.pp.ua"
PATH = "/oauth/pureline"
ISSUER = f"https://{HOST}{PATH}"
RESOURCE = f"https://{HOST}/pureline/v1"
SCOPE = "pureline:signin"
SECRET = re.compile(r"[A-Za-z0-9_-]{43}")
SUBJECT = re.compile(r"(?:transit|itorah)-owner|(?:itorah-account|(?:transit|itorah)-customer):[A-Za-z0-9_-]{43}")


def encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def decode(text):
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if encode(raw) != text:
        raise ValueError
    return raw


def challenge(verifier):
    return encode(hashlib.sha256(verifier.encode("ascii")).digest())


def post_token(**fields):
    # A socket timeout cannot cancel DNS or a trickling response. Keep the whole
    # exchange in a killable process, with credentials only in the private pipes.
    if not EXCHANGES.acquire(blocking=False):
        raise ValueError
    try:
        deadline = time.monotonic() + EXCHANGE_SECONDS
        with subprocess.Popen(TOKEN_COMMAND, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as child:
            try:
                data, _ = child.communicate(json.dumps(fields).encode(), timeout=deadline - time.monotonic())
            except subprocess.TimeoutExpired:
                child.kill()
                raise TimeoutError from None
            if child.returncode or time.monotonic() > deadline:
                raise ValueError
            return json.loads(data)
    finally:
        EXCHANGES.release()


def request_token(**fields):
    # HTTPSConnection verifies the fixed host and does not follow redirects.
    with closing(HTTPSConnection(HOST, timeout=5)) as conn:
        conn.request("POST", PATH + "/token", urlencode(fields),
                     {"Content-Type": "application/x-www-form-urlencoded"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError
        raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError
        return json.loads(raw)


class ITorah:
    issuer = ISSUER

    def __init__(self, public, client_id, key_file=None):
        if not SECRET.fullmatch(client_id):
            raise ValueError("invalid client id")
        self.params = dict(client_id=client_id, redirect_uri=public + "/account/callback",
                           resource=RESOURCE, scope=SCOPE)
        self.key = None
        if key_file:
            from cryptography.hazmat.primitives.serialization import load_pem_public_key
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            self.key = load_pem_public_key(Path(key_file).read_bytes())
            if not isinstance(self.key, Ed25519PublicKey):
                raise ValueError("expected Ed25519 public key")

    def authorize(self, state, verifier):
        return ISSUER + "/authorize?" + urlencode(dict(self.params, response_type="code", state=state,
                                                       code_challenge_method="S256", code_challenge=challenge(verifier)))

    def exchange(self, code, verifier):
        if not SECRET.fullmatch(code):
            raise ValueError
        data = post_token(**self.params, grant_type="authorization_code", code=code, code_verifier=verifier)
        # The identity-only service never issues a refresh grant, even an empty one.
        if ("refresh_token" in data or data["token_type"] != "Bearer" or data["scope"] != SCOPE
                or type(data["expires_in"]) is not int or not 0 < data["expires_in"] <= 900):
            raise ValueError
        client = self.params["client_id"]
        header, body, signature = data["access_token"].split(".")
        sig = decode(signature)
        if len(sig) != 64 or json.loads(decode(header)) != {"typ": "at+jwt", "alg": "EdDSA"}:
            raise ValueError
        if self.key:
            self.key.verify(sig, f"{header}.{body}".encode("ascii"))
        claims = json.loads(decode(body))
        issued, expires, now = claims["iat"], claims["exp"], time.time()
        if ((claims["iss"], claims["aud"], claims["scope"], claims["client_id"]) != (ISSUER, RESOURCE, SCOPE, client)
                or "parent" in claims or not SUBJECT.fullmatch(claims["sub"])
                or type(issued) is not int or type(expires) is not int or expires - issued != data["expires_in"]
                or issued > now + 30 or expires <= now
                or ("nbf" in claims and (type(claims["nbf"]) is not int or claims["nbf"] > now))):
            raise ValueError
        return "itorah", claims["sub"]


def token_worker():
    json.dump(request_token(**json.load(sys.stdin)), sys.stdout)


if __name__ == "__main__":
    token_worker()
