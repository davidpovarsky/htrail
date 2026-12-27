"""Pureline sign-in, using local fixtures only."""
import io
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import json
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import manage
from accounts import Accounts
from registry import Levels, Refused
from test_devices import Case, FakeTunnel, key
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


def together(call, values):
    barrier = threading.Barrier(2)

    def attempt(value):
        barrier.wait(timeout=5)
        try:
            return call(value)
        except Refused as error:
            return str(error)

    with ThreadPoolExecutor(2) as workers:
        return list(workers.map(attempt, values))


class StoreTest(Case):
    def setUp(self):
        super().setUp()
        self.path = self.db.with_name("accounts.db")
        self.store = Accounts(self.path, self.r)
        self.login = lambda device=False: self.store.signin("test", SUBJECT, device)

    def command(self, *args):
        with redirect_stdout(io.StringIO()) as output:
            manage.main(self.db, "accounts", self.path, *map(str, args))
        return output.getvalue()

    def test_invite_approve_move_disable(self):
        joined = self.r.enroll(self.r.make_code(self.person), key(), "phone", "ios", True)
        self.r.set_device_choice(joined["device"], "signal", "open")
        rows = self.r.read("SELECT * FROM devices")
        self.assertIsNone(self.login())
        self.assertIsNone(self.login())
        waiting = self.command("list")
        self.assertEqual(waiting.count("waiting"), 1)
        self.assertNotIn(SUBJECT, waiting)
        customer = int(self.command("approve", waiting.split()[1]).split()[1])
        known = self.command("list")
        self.assertIn("customer", known)
        self.assertNotIn(SUBJECT, known)
        self.assertNotIn(SUBJECT.encode(), self.db.read_bytes())
        session, _ = self.login()
        second, _ = self.login(True)
        self.assertEqual(self.store.request(session, "family")[0], {"people": []})
        self.command("move", self.person, customer)
        self.assertEqual(self.r.read("SELECT * FROM devices"), rows)
        self.assertEqual(self.r.read("SELECT choice FROM device_app_choices"), [("open",)])
        self.assertEqual(self.store.request(session, "family")[0]["people"][0]["id"], self.person)
        with self.assertRaises(Refused):
            self.command("move", self.person, customer)
        code = self.store.request(session, "codes", self.person)[0]["code"]
        self.command("disable", customer)
        self.assertIn("disabled", self.command("list"))
        self.assertIsNone(self.login())
        self.store.signups = "open"
        self.assertIsNone(self.login())
        for token in session, second:
            with self.assertRaisesRegex(Refused, "signed_out"):
                self.store.request(token, "family")
        with self.assertRaisesRegex(Refused, "bad_code"):
            self.r.enroll(code, key(), "Mac", "macos")
        self.assertEqual(self.r.device_by_token(joined["token"])["level"], "high")
        self.assertEqual(self.r.read("SELECT * FROM devices"), rows)

    def test_pending_waiting_and_secrets(self):
        with self.assertRaises(ValueError):
            Accounts(self.db, self.r)
        with patch("accounts.MAX_WAITING", 2):
            for subject in ("old", "kept", "new"):
                self.store.signin("test", subject, False)
        with self.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT subject FROM waiting ORDER BY id").fetchall(), [("kept",), ("new",)])
        with patch("accounts.MAX_PENDING", 1):
            state, verifier = self.store.start(True)
            with self.assertRaisesRegex(Refused, "slow_down"):
                self.store.start(False)
            self.now += 600
            self.assertIsNone(self.store.consume(state, verifier))
            self.store.start(False)
        self.store.signups = "open"
        session, _ = self.login()
        for value in state, verifier, session:
            self.assertEqual(len(value), 43)
            self.assertNotIn(value.encode(), self.path.read_bytes())

    def test_racing_people_and_enrollments(self):
        self.store.signups = "open"
        token, _ = self.login()
        customer = list(self.store.listing())[0][1]
        for _ in range(11):
            person = self.r.add_person(customer, "test")
        results = together(lambda name: self.store.request(token, "people", name), ["one", "two"])
        self.assertEqual(results.count("too_many_people"), 1)
        with self.assertRaisesRegex(Refused, "too_many_people"):
            self.store.move(self.person, customer)
        with self.assertRaisesRegex(Refused, "too_many_people"):
            self.r.add_person(customer, "test")
        for _ in range(29):
            self.r.enroll(self.r.make_code(person), key(), "phone", "ios")
        codes = [self.store.request(token, "codes", person)[0]["code"], self.r.make_code(person)]
        results = together(lambda code: self.r.enroll(code, key(), "Mac", "macos"), codes)
        self.assertEqual(results.count("too_many_devices"), 1)
        self.assertEqual(len(self.r.peers()), 30)
        with self.assertRaisesRegex(Refused, "too_many_devices"):
            self.store.request(token, "codes", person)
        # The existing NULL household has neither limit.
        for _ in range(13):
            self.r.add_person(1, "test")
        for _ in range(31):
            self.r.enroll(self.r.make_code(self.person), key(), "phone", "ios")
        customer = self.r.add_customer()
        self.assertGreater(customer, 1)
        self.store.signin("test", "other", False)
        with self.assertRaisesRegex(Refused, "too_many_devices"):
            self.store.move(self.person, list(self.store.listing())[-1][1])

    def test_v21_registry_rollback_and_session_only_writes(self):
        ref = "origin/feature/pureline-refused-addresses-20261227:server/pureline-devices/registry.py"
        source = subprocess.check_output(["git", "show", ref], cwd=Path(__file__).parent)
        old = {"__file__": str(Path(__file__).with_name("registry.py"))}
        exec(compile(source, ref, "exec"), old)
        schema = self.r.read("SELECT * FROM sqlite_master")
        self.store.signups = "open"
        token, _ = self.login()
        person = self.store.request(token, "people", "Child")[0]["id"]
        joined = self.r.enroll(self.store.request(token, "codes", person)[0]["code"], key(), "phone", "ios")
        levels = Levels(self.db)
        levels.refresh()
        self.addCleanup(levels.db.close)
        before = levels.version
        self.store.request(token, "session")
        self.login()
        levels.refresh()
        self.assertEqual(levels.version, before)
        self.assertEqual(self.r.read("SELECT * FROM sqlite_master"), schema)
        registry = old["Registry"](self.db)
        self.assertEqual(registry.read("PRAGMA user_version"), [(1,)])
        self.assertEqual(registry.device_by_token(joined["token"])["person"], "Child")
        self.assertEqual(registry.peers(), self.r.peers())
        registry.set_level(person, "blocked")
        self.assertEqual(levels.refresh(), {joined["address"]})
