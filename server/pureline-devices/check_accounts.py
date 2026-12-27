"""Local browser trial only. No iTorah, real device registry, WireGuard or proxy."""
import argparse
import hmac
import re
import secrets
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from account_http import SITE, Website
from accounts import Accounts
from provider import encode
from registry import Registry
from service import Devices, JoinServer, handler_for


class StandIn:
    def __init__(self, public):
        match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", public)
        if not match or int(match[1]) > 65535:
            raise ValueError("trial requires a loopback origin http://127.0.0.1:PORT")
        self.issuer = public
        self.key = secrets.token_bytes(32)

    def code(self, verifier):
        return encode(hmac.digest(self.key, verifier.encode(), "sha256"))

    def authorize(self, state, verifier):
        query = urlencode(dict(iss=self.issuer, state=state, code=self.code(verifier)))
        return self.issuer + "/account/callback?" + query

    def exchange(self, code, verifier):
        if not hmac.compare_digest(code, self.code(verifier)):
            raise ValueError
        return "trial", "local-parent"


class TrialTunnel:
    def sync(self, peers):
        pass

    def public_key(self):
        return "trial"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--public", default="http://127.0.0.1:18261")
    parser.add_argument("--site", type=Path, default=SITE)
    args = parser.parse_args()
    try:
        provider = StandIn(args.public)
    except ValueError as error:
        parser.error(str(error))
    with tempfile.TemporaryDirectory() as folder:
        registry = Registry(Path(folder) / "devices.db")
        devices = Devices(registry, TrialTunnel(), "127.0.0.1:1", "trial")
        store = Accounts(Path(folder) / "accounts.db", registry, "open")
        site = Website(store, args.public, provider, args.site)
        port = int(args.public.rsplit(":", 1)[1])
        with JoinServer(("127.0.0.1", port), handler_for(devices, site)) as server:
            print("Temporary trial only. Open", args.public, flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
