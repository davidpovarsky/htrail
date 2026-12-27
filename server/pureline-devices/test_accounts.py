"""Pureline sign-in, using local fixtures only."""
import json
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import provider
from provider import ITorah, encode

PUBLIC = "https://join.example"
CLIENT = "c" * 43
SUBJECT = "itorah-account:" + "a" * 43


def secret():
    return secrets.token_urlsafe(32)


def params(url):
    return dict(parse_qsl(urlsplit(url).query))


class ProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = ITorah(PUBLIC, CLIENT)
        self.code, self.verifier = secret(), secret()
        now = int(time.time())
        self.claims = dict(iss=provider.ISSUER, aud=provider.RESOURCE, scope="pureline:signin",
                           client_id=CLIENT, sub=SUBJECT, iat=now, exp=now + 900)
        self.connection = self.enterContext(patch("provider.HTTPSConnection"))
        self.conn = self.connection.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200

    def token(self, sign=lambda _: bytes(64), **changes):
        header = encode(b'{"typ":"at+jwt","alg":"EdDSA"}')
        body = encode(json.dumps(self.claims | changes).encode())
        data = f"{header}.{body}"
        self.refresh = secret()
        self.response.read.return_value = json.dumps(dict(token_type="Bearer", refresh_token=self.refresh,
                                                          access_token=data + "." + encode(sign(data.encode())))).encode()

    def exchange(self):
        return self.provider.exchange(self.code, self.verifier)

    def test_direct_exchange_only_and_revoke(self):
        self.token()
        state = secret()
        url = self.provider.authorize(state, self.verifier)
        self.assertTrue(url.startswith("https://api.itorah.pp.ua/oauth/pureline/authorize?"))
        common = dict(client_id=CLIENT, redirect_uri=PUBLIC + "/account/callback",
                      resource="https://api.itorah.pp.ua/pureline/v1", scope="pureline:signin")
        self.assertEqual(params(url), dict(common, state=state, response_type="code", code_challenge_method="S256",
                                           code_challenge=provider.challenge(self.verifier)))
        self.assertEqual(self.exchange(), ("itorah", SUBJECT))
        self.assertEqual(self.connection.call_count, 2)
        for call in self.connection.call_args_list:
            self.assertEqual(call.args, ("api.itorah.pp.ua",))
            self.assertEqual(call.kwargs, {"timeout": 5})
        token, revoke = self.conn.request.call_args_list
        self.assertEqual(token.args[:2], ("POST", "/oauth/pureline/token"))
        self.assertEqual(dict(parse_qsl(token.args[2])), dict(common, grant_type="authorization_code",
                                                               code=self.code, code_verifier=self.verifier))
        self.assertEqual(revoke.args[:2], ("POST", "/oauth/pureline/revoke"))
        self.assertEqual(dict(parse_qsl(revoke.args[2])), dict(client_id=CLIENT, token=self.refresh))
        self.response.read.assert_called_once_with(8193)

    def test_bad_claims_still_revoke(self):
        now = int(time.time())
        for changes in (dict(iss="elsewhere"), dict(aud="wrong"), dict(scope="other"), dict(client_id=secret()),
                        dict(parent=None), dict(parent="grant"), dict(sub="wrong"), dict(iat=True),
                        dict(exp=now), dict(iat=now + 40), dict(exp=now + 1000), dict(nbf=now + 60)):
            self.token(**changes)
            with self.assertRaises(ValueError):
                self.exchange()
            self.assertIn(self.refresh, self.conn.request.call_args.args[2])

    def test_redirect_overflow_and_failed_revoke(self):
        self.token()
        self.response.status = 302
        with self.assertRaises(ValueError):
            self.exchange()
        self.assertEqual(self.conn.request.call_count, 1)
        self.response.status = 200
        self.response.read.return_value = self.response.read.return_value.ljust(8193)
        with self.assertRaises(ValueError):
            self.exchange()
        self.token()
        self.conn.getresponse.side_effect = [self.response, TimeoutError()]
        with self.assertRaises(TimeoutError):
            self.exchange()

    def test_pinned_key(self):
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        except ImportError:
            self.skipTest("optional cryptography unavailable")
        private = Ed25519PrivateKey.generate()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "public.pem"
            path.write_bytes(private.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
            self.provider = ITorah(PUBLIC, CLIENT, path)
        self.token(private.sign)
        self.assertEqual(self.exchange(), ("itorah", SUBJECT))
        self.token()
        with self.assertRaises(InvalidSignature):
            self.exchange()
