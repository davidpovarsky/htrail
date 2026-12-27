"""Local browser trial only. No iTorah, real device registry, WireGuard or proxy."""
import argparse
import base64
import hmac
import re
import secrets
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

from account_http import SITE, Website
from accounts import Accounts, create_account
from provider import encode
import registry
from registry import Registry
from service import Devices, JoinServer, handler_for


class StandIn:
    name = "trial"

    def __init__(self, public, identity=None):
        self.identity = identity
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
        if self.identity:
            role = self.identity.read_text().strip()
            if role not in ("owner", "stranger"):
                raise ValueError
            return self.name, role
        return self.name, "local-parent"

    def gone(self, subjects):
        return []


class TrialTunnel:
    def __init__(self, broken):
        self.broken = broken
        self.peers = []

    def sync(self, peers):
        if self.broken and self.broken.exists():
            seconds = self.broken.read_text()
            if not seconds:
                raise RuntimeError
            if seconds == "hold":
                print("joining", flush=True)
                if input() != "finish":
                    raise RuntimeError
            else:
                time.sleep(int(seconds))
        self.peers = peers

    def handshakes(self):
        # In the browser trial every successful join stands in for a connected device.
        return {public: 1 for public, _ in self.peers}

    def public_key(self):
        return base64.b64encode(b"T" * 32).decode()


class TrialDevices(Devices):
    def answered(self, device, code):
        super().answered(device, code)
        # The browser can receive the enrollment response before the registry is updated.
        print("answered", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--public", default="http://127.0.0.1:18261")
    parser.add_argument("--site", type=Path, default=SITE)
    parser.add_argument("--code-seconds", type=int, default=registry.CODE_SECONDS)
    parser.add_argument("--identity", type=Path, help="read owner or stranger from this file at each sign-in")
    parser.add_argument("--clock", type=Path, help="read the trial registry's Unix time from this file")
    parser.add_argument("--broken", type=Path, help="while this file exists, joining fails, or takes the number of seconds written in it")
    args = parser.parse_args()
    registry.CODE_SECONDS = args.code_seconds
    try:
        provider = StandIn(args.public, args.identity)
    except ValueError as error:
        parser.error(str(error))
    with tempfile.TemporaryDirectory() as folder:
        store_file = Registry(Path(folder) / "devices.db")
        if args.clock:
            store_file.clock = lambda: int(args.clock.read_text())
        devices = TrialDevices(store_file, TrialTunnel(args.broken), "127.0.0.1:1", "trial")
        store = Accounts(Path(folder) / "accounts.db", store_file, "invited" if args.identity else "open")
        if args.identity:
            with store.transaction(attach=True) as (db, now):
                _, customer = create_account(db, provider.name, "owner", now)
            store.owner(customer)
        site = Website(store, args.public, provider, args.site)
        port = int(args.public.rsplit(":", 1)[1])
        with JoinServer(("127.0.0.1", port), handler_for(devices, site)) as server:
            print("Temporary trial only. Open", args.public, flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
