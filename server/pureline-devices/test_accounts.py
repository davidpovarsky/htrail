"""Pureline sign-in, using local fixtures only."""
import fcntl
import io
import json
import os
import re
import secrets
import sqlite3
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from http.client import HTTPConnection, HTTPException, parse_headers
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, patch
from urllib.parse import parse_qsl, urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import account_http
import manage
import provider
from account_http import APP, LOGIN, SESSION, Website, configured
from accounts import Accounts, create_account
from check_accounts import StandIn, TrialTunnel
from provider import Busy, ITorah, encode
from registry import Levels, Refused, Registry, app_catalog, digest
from service import Devices, JoinServer, follow_provider, handler_for, ready_device
from test_devices import SERVER_KEY, Case, FakeTunnel, key

V21 = "38ae8e5fdaea268995edf8fba28d5f227a95cc26"
PUBLIC = "https://join.example"
CLIENT = "c" * 43
SUBJECT = "itorah-account:" + "a" * 43


def secret():
    return secrets.token_urlsafe(32)


SIGNER = Ed25519PrivateKey.generate()
KEYS = tempfile.TemporaryDirectory()
KEY = Path(KEYS.name) / "public.pem"
KEY.write_bytes(SIGNER.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))


def signed(claims, sign=SIGNER.sign, kind="at+jwt"):
    data = encode(json.dumps(dict(typ=kind, alg="EdDSA")).encode()) + "." + encode(json.dumps(claims).encode())
    return data + "." + encode(sign(data.encode()))


def params(url):
    return dict(parse_qsl(urlsplit(url).query))


def local_token_server(port, setup=""):
    command = f"""
import sys, socket, time
sys.path.insert(0, {str(Path(provider.__file__).parent)!r})
import provider
from http.client import HTTPConnection
def connect(host, timeout):
    assert host == provider.HOST
    return HTTPConnection("127.0.0.1", {port}, timeout=timeout)
provider.HTTPSConnection = connect
{setup}
provider.token_worker()
"""
    return patch("provider.TOKEN_COMMAND", [sys.executable, "-B", "-c", command])


class ProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = ITorah(PUBLIC, CLIENT, KEY)
        self.code, self.verifier = secret(), secret()
        now = int(time.time())
        self.claims = dict(iss=provider.ISSUER, aud=provider.RESOURCE, scope="pureline:signin",
                           client_id=CLIENT, sub=SUBJECT, iat=now, exp=now + 900)
        self.enterContext(patch("provider.post", provider.request))
        self.connection = self.enterContext(patch("provider.HTTPSConnection"))
        self.conn = self.connection.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200

    def token(self, sign=SIGNER.sign, kind="at+jwt", **changes):
        token = signed(self.claims | changes, sign, kind)
        self.response.read.return_value = json.dumps(dict(token_type="Bearer", scope=provider.SCOPE,
                                                          expires_in=900, access_token=token)).encode()

    def exchange(self):
        return self.provider.exchange(self.code, self.verifier)

    def test_direct_exchange_only(self):
        self.token()
        state = secret()
        url = self.provider.authorize(state, self.verifier)
        self.assertTrue(url.startswith("https://api.itorah.pp.ua/oauth/pureline/authorize?"))
        common = dict(client_id=CLIENT, redirect_uri=PUBLIC + "/account/callback",
                      resource="https://api.itorah.pp.ua/pureline/v1", scope="pureline:signin")
        self.assertEqual(params(url), dict(common, state=state, response_type="code", code_challenge_method="S256",
                                           code_challenge=provider.challenge(self.verifier)))
        self.assertEqual(self.exchange(), ("itorah", SUBJECT))
        self.connection.assert_called_once_with("api.itorah.pp.ua", timeout=5)
        token, = self.conn.request.call_args_list
        self.assertEqual(token.args[:2], ("POST", "/oauth/pureline/token"))
        self.assertEqual(dict(parse_qsl(token.args[2])), dict(common, grant_type="authorization_code",
                                                               code=self.code, code_verifier=self.verifier))
        self.response.read.assert_called_once_with(8193)

    def test_identity_only_response(self):
        self.token()
        answer = json.loads(self.response.read.return_value)
        for change in (dict(refresh_token=secret()), dict(refresh_token=None), dict(token_type="other"),
                       dict(scope="elsewhere"), dict(expires_in=True), dict(expires_in=901), dict(expires_in=899)):
            self.response.read.return_value = json.dumps(answer | change).encode()
            with self.assertRaises(ValueError):
                self.exchange()
        self.assertTrue(all(call.args[1] == "/oauth/pureline/token" for call in self.conn.request.call_args_list))

    def test_subject_forms(self):
        for subject in ("transit-owner", "itorah-owner", SUBJECT, "transit-customer:" + secret(),
                        "itorah-customer:" + secret()):
            self.token(sub=subject)
            self.assertEqual(self.exchange(), ("itorah", subject))

    def test_bad_claims(self):
        now = int(time.time())
        for changes in (dict(iss="elsewhere"), dict(aud="wrong"), dict(scope="other"), dict(client_id=secret()),
                        dict(parent=None), dict(parent="grant"), dict(sub="wrong"), dict(iat=True),
                        dict(iat=now - 900, exp=now), dict(iat=now + 40, exp=now + 940),
                        dict(exp=now + 1000), dict(nbf=now + 60)):
            self.token(**changes)
            with self.assertRaises(ValueError):
                self.exchange()

    def test_redirect_overflow_and_timeout(self):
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
        self.conn.getresponse.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.exchange()

    def test_wrong_key_or_kind(self):
        self.token(Ed25519PrivateKey.generate().sign)
        with self.assertRaises(InvalidSignature):
            self.exchange()
        self.token(kind="pureline-accounts+jwt")
        with self.assertRaises(ValueError):
            self.exchange()

    def test_gone_accounts(self):
        other, now = "itorah-account:" + secret(), int(time.time())

        def ask(sign=SIGNER.sign, kind="pureline-accounts+jwt", **changes):
            def read(_):
                sent = json.loads(self.conn.request.call_args.args[2])
                claims = dict(iss=provider.ISSUER, aud=provider.RESOURCE, scope="pureline:accounts",
                              client_id=CLIENT, nonce=sent["nonce"], iat=now, exp=now + 60, gone=[other]) | changes
                return json.dumps(dict(answer=signed(claims, sign, kind))).encode()
            self.response.read.side_effect = read
            return self.provider.gone([SUBJECT, other])

        self.assertEqual(ask(), [other])
        self.assertEqual(ask(gone=[]), [])
        self.assertEqual(ask(gone=[SUBJECT, other]), [SUBJECT, other])
        first, second = (call.args for call in self.conn.request.call_args_list[:2])
        self.assertEqual(first[:2], ("POST", "/oauth/pureline/accounts"))
        self.assertEqual(first[3], {"Content-Type": "application/json"})
        sent = json.loads(first[2])
        self.assertEqual(sent, dict(client_id=CLIENT, nonce=sent["nonce"], subjects=[SUBJECT, other]))
        self.assertRegex(sent["nonce"], r"^[A-Za-z0-9_-]{43}$")
        self.assertNotEqual(sent["nonce"], json.loads(second[2])["nonce"])
        for changes in (dict(iss="other"), dict(aud="other"), dict(scope=provider.SCOPE), dict(client_id=secret()),
                        dict(nonce=secret()), dict(gone=["itorah-account:" + secret()]), dict(gone=other), dict(gone=None),
                        dict(gone=[other, other]), dict(gone=[other, SUBJECT]), dict(iat=now - 60, exp=now), dict(exp=now + 61),
                        dict(iat=now + 35, exp=now + 95), dict(iat=True, exp=61), dict(exp=now + 60.0), dict(more=1),
                        dict(kind="at+jwt")):
            with self.assertRaises((ValueError, TypeError), msg=changes):
                ask(**changes)
        with self.assertRaises(InvalidSignature):
            ask(sign=Ed25519PrivateKey.generate().sign)
        for status in (302, 400, 404, 503):
            self.response.status = status
            with self.assertRaises(ValueError):
                ask()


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
        with patch.object(manage, "Registry", lambda path: Registry(path, self.r.clock)), redirect_stdout(io.StringIO()) as output:
            manage.main(self.db, "accounts", self.path, *map(str, args))
        return output.getvalue()

    def test_invite_approve_move_disable(self):
        joined = self.r.enroll(self.r.make_code(self.person), key(), "phone", "ios", True)
        self.r.set_device_choice(joined["device"], "signal", "open")
        rows = self.r.read("SELECT * FROM devices")
        number = self.login()
        self.assertIsInstance(number, int)
        self.assertEqual(self.login(), number)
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
        self.assertEqual(self.store.request(session, "family")[0]["people"], [])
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

    def test_deleted_account_closes_the_family_until_reopened(self):
        self.store.signups = "open"
        session, limited = self.login()[0], self.login(True)[0]
        other, _ = self.store.signin("test", "other", False)
        elsewhere, _ = self.store.signin("elsewhere", SUBJECT, False)
        person = self.store.request(session, "people", "Child")[0]["id"]
        their = self.store.request(other, "people", "Child")[0]["id"]
        joined = self.r.enroll(self.store.request(session, "codes", person)[0]["code"], key(), "phone", "ios")
        self.r.set_level(person, "blocked")
        open_code = self.store.request(session, "codes", person)[0]["code"]
        their_code = self.store.request(other, "codes", their)[0]["code"]
        customer, = self.r.read("SELECT customer FROM people WHERE id=?", person)[0]
        kept = [self.r.read(f"SELECT * FROM {table}") for table in ("customers", "people", "devices")]
        self.store.signups = "invited"
        self.store.signin("test", "asked", False)
        for expected in ["asked", SUBJECT, "other"], ["other"]:  # another round changes nothing more
            asked, = self.round(lambda subjects: [name for name in subjects if name != "other"])
            self.assertEqual(asked, expected)
            for token in session, limited:
                with self.assertRaisesRegex(Refused, "signed_out"):
                    self.store.request(token, "family")
            with self.assertRaisesRegex(Refused, "bad_code"):
                self.r.enroll(open_code, key(), "Mac", "macos")
            self.assertEqual([self.r.read(f"SELECT * FROM {table}") for table in ("customers", "people", "devices")], kept)
            self.assertEqual(self.r.device_by_token(joined["token"])["level"], "blocked")
        self.assertIn(f"closed\t{customer}\t-\t-", self.command("list"))
        for token in other, elsewhere:
            self.store.request(token, "family")
        self.r.enroll(their_code, key(), "Mac", "macos")
        # The same person's new account is a stranger until the owner says otherwise.
        self.assertIsInstance(self.store.signin("test", "new account", False), int)
        self.assertIsInstance(self.login(), int)
        waiting = {row[3]: row[1] for row in self.store.listing() if row[0] == "waiting"}[digest("new account").hex()[:12]]
        for wrong in ((customer + 1, waiting), (customer, 999)):
            with self.assertRaisesRegex(Refused, "not_found"):
                self.command("reopen", *wrong)
        self.command("reopen", customer, waiting)
        token, _ = self.store.signin("test", "new account", False)
        found = self.store.request(token, "family")[0]["people"]
        self.assertEqual([(p["id"], p["level"], [d["id"] for d in p["devices"]]) for p in found], [(person, "blocked", [joined["device"]])])
        self.assertIsInstance(self.login(), int)
        with self.assertRaisesRegex(Refused, "signed_out"):  # an old session doesn't come back with the family
            self.store.request(session, "family")
        with self.assertRaisesRegex(Refused, "not_found"):  # an open family can't be handed over
            self.command("reopen", customer, [row[1] for row in self.store.listing() if row[0] == "waiting"][0])
        # A family that was disabled by hand can be handed over too, and its earlier account loses it.
        self.command("disable", customer)
        self.command("reopen", customer, [row[1] for row in self.store.listing() if row[0] == "waiting"][0])
        self.assertIsInstance(self.store.signin("test", "new account", False), int)
        self.assertEqual(self.store.request(self.login()[0], "family")[0]["people"][0]["id"], person)

    def round(self, answer):
        """One round with an answer(subjects) in iTorah's place. Returns what was asked."""
        asked = []

        def gone(subjects):
            asked.append(subjects)
            return answer(subjects)
        web = Website(self.store, PUBLIC, SimpleNamespace(name="test", gone=gone))
        try:
            web.follow_provider()
        except TimeoutError:
            asked.append("failed")
        return asked

    def test_deleted_account_beyond_the_provider_limit(self):
        names = [f"account {n:04}" for n in range(1, 3002)]
        with self.store.transaction(attach=True) as (db, now):
            for name in names:
                create_account(db, "test", name, now)
        token, _ = self.store.signin("test", names[-1], False)
        self.now = 1017.25  # three seconds before a minute boundary
        starts = []

        def gone(subjects):
            starts[:] = [t for t in starts if t > self.now - 60]
            if len(starts) >= 60:
                raise RuntimeError("429 slow_down")
            starts.append(self.now)
            self.now += .2
            self.assertLessEqual(len(subjects), 50)
            return [name for name in subjects if name == names[-1]]

        def run(expected):
            batches = self.round(gone)
            self.assertEqual(len(batches), 28)
            actual = [name for batch in batches for name in batch]
            self.assertEqual(len(actual), len(expected))
            for subject, wanted in zip(actual, expected):
                self.assertEqual(subject, wanted)
            return actual

        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            first = run(names[:1400])
            self.store.request(token, "family")
            # Room is left even if the last question is repeated and another round starts immediately.
            gone(names[1350:1400])
            self.store = Accounts(self.path, self.r, "open")
            second = run(names[1400:2800])
            self.assertEqual(len(starts), 57)
            self.store.request(token, "family")
            self.now += 60
            third = run(names[2800:] + names[:1150])
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(set(first + second + third), set(names))
        with self.assertRaisesRegex(Refused, "signed_out"):
            self.store.request(token, "family")
        self.assertNotIn(names[-1].encode(), self.path.read_bytes())

    def test_restarts_stay_below_the_provider_limit(self):
        names = [f"account {n:04}" for n in range(5017)]
        with self.store.transaction(attach=True) as (db, now):
            for name in names:
                create_account(db, "test", name, now)
        start, starts, asked, most = self.now, [], [], 0

        def gone(subjects):
            nonlocal most
            starts[:] = [t for t in starts if t > self.now - 60]
            starts.append(self.now)
            most = max(most, len(starts))
            asked.extend(subjects)
            self.now += .05
            return []

        # Stopped twice right after a round, then twice more within seconds, then left alone.
        for stop in 62, 64, 66, 130, 140, 1000:
            self.store = Accounts(self.path, self.r, "open")  # everything a new process knows

            def wait(seconds):
                stopped = self.now + seconds > start + stop
                self.now = start + stop if stopped else self.now + seconds
                return stopped or len(asked) >= len(names)
            follow_provider(Website(self.store, PUBLIC, SimpleNamespace(name="test", gone=gone)), wait)
        self.assertEqual(most, 28)
        self.assertEqual(asked[:len(names)], names)  # nobody was passed over

    def test_only_an_answer_of_try_later_counts_as_turned_away(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), type("Answer", (BaseHTTPRequestHandler,), dict(
            do_POST=lambda self: (self.rfile.read(int(self.headers["Content-Length"])), self.send_error(int(self.path[-3:]))),
            log_message=lambda *_: None)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with local_token_server(server.server_port):
            for status, kind in (429, Busy), (400, ValueError), (404, ValueError), (503, ValueError):
                with self.assertRaises(ValueError) as caught:
                    provider.post(str(status), "text/plain", "")
                self.assertIs(type(caught.exception), kind)
            # Without a free worker the question isn't sent at all.
            with patch("provider.EXCHANGES", threading.BoundedSemaphore(1)):
                with provider.EXCHANGES, self.assertRaises(Busy):
                    provider.post("400", "text/plain", "")

    def test_a_batch_turned_away_for_now_comes_first_next_time(self):
        self.store.signups = "open"
        names = [f"account {n:03}" for n in range(120)]
        for name in names:
            self.store.signin("test", name, False)
        parts = names[:50], names[50:100], names[100:]

        def busy(subjects):
            if names[60] in subjects:
                raise Busy
            return [name for name in subjects if name == names[49]]
        with self.assertRaises(Busy):
            self.round(busy)
        # The first batch ended at a deleted account. Putting the marker back must not write that account down again.
        self.assertNotIn(names[49].encode(), self.path.read_bytes())
        self.store = Accounts(self.path, self.r, "open")
        self.assertEqual(self.round(lambda _: []), [parts[1], parts[2], parts[0][:49]])
        # Also when the very first question is turned away, and after the round has gone past the end.
        def busy_first(subjects):
            if names[0] in subjects:
                raise Busy
            return []
        for _ in range(2):
            with self.assertRaises(Busy):
                self.round(busy_first)
        self.assertEqual(self.round(lambda _: [])[0][0], names[0])

    def test_deleting_the_last_subject_in_a_round_preserves_progress(self):
        self.store.signups = "open"
        for name in ("first", "last-subject", "next"):
            self.store.signin("test", name, False)
        self.store.signups = "invited"
        self.store.signin("test", "invited", False)
        with patch.object(account_http, "QUESTIONS_PER_ROUND", 1), patch.object(account_http, "ASK_AT_ONCE", 3):
            self.assertEqual(self.round(lambda _: ["last-subject"]), [["first", "invited", "last-subject"]])
            self.assertNotIn(b"last-subject", self.path.read_bytes())
            self.store = Accounts(self.path, self.r)
            self.assertEqual(self.round(lambda _: []), [["next"]])

    def test_a_batch_that_fails_keeps_nobody_else_waiting(self):
        self.store.signups = "open"
        names = [f"account {n:03}" for n in range(101)]
        tokens = {name: self.store.signin("test", name, False)[0] for name in names}
        self.store.signin("elsewhere", "stranger", False)
        parts = names[:50], names[50:100], names[100:]

        def is_open(name):
            try:
                return bool(self.store.request(tokens[name], "family"))
            except Refused:
                return False
        self.assertEqual(self.round(lambda _: []), list(parts))
        # The middle always fails. The last account, deleted, is reached in the next round, also by a new process.
        def answer(subjects):
            if names[60] in subjects:
                raise TimeoutError
            return [name for name in subjects if name == names[100]]
        self.assertEqual(self.round(answer), [parts[0], parts[1], "failed"])
        self.assertTrue(is_open(names[100]))
        self.store = Accounts(self.path, self.r, "open")
        self.assertEqual(self.round(answer), [parts[2], parts[0], parts[1], "failed"])
        self.assertEqual([name for name in names if not is_open(name)], [names[100]])
        self.assertNotIn(names[100].encode(), self.path.read_bytes())  # nothing of a deleted account is kept
        # Everybody is asked about once, wherever the round starts.
        asked = self.round(lambda _: [])
        self.assertEqual(sorted(sum(asked, [])), names[:100])

    def test_a_change_since_the_question_closes_nothing(self):
        self.store.signups = "open"
        old, _ = self.login()
        self.store.signups = "invited"
        self.store.signin("test", "asks", False)
        waiting, = [row[1] for row in self.store.listing() if row[0] == "waiting"]
        signed_in = []

        def answer(subjects):  # while iTorah answers, one signs in and the other is approved
            signed_in.append(self.login()[0])
            self.store.approve(waiting)
            return subjects
        self.round(answer)
        for token in old, *signed_in:
            self.store.request(token, "family")
        self.assertEqual([row[0] for row in self.store.listing()], ["customer"] * 2)
        self.round(lambda subjects: subjects)  # nothing happened meanwhile, so the same answer counts
        self.assertEqual([row[0] for row in self.store.listing()], ["closed"] * 2)

    def test_marks_of_finished_joining_are_forgotten(self):
        old = self.r.enroll(self.r.make_code(self.person), key(), "phone", "ios")["device"]
        self.r.record_joined(old, "x")
        self.now += 86400
        new = self.r.enroll(self.r.make_code(self.person), key(), "phone", "ios")["device"]
        self.r.record_joined(new, "y")
        web = Website(self.store, PUBLIC, SimpleNamespace(name="itorah", gone=None))
        web.follow_provider()
        self.assertEqual(len(self.r.read("SELECT * FROM joined")), 2)
        self.now += 1
        before = self.r.read("SELECT * FROM devices")
        web.follow_provider()
        self.assertEqual(self.r.read("SELECT device FROM joined"), [(new,)])
        self.assertEqual(self.r.read("SELECT * FROM devices"), before)

    def test_pending_waiting_and_secrets(self):
        with self.assertRaises(ValueError):
            Accounts(self.db, self.r)
        with patch("accounts.MAX_WAITING", 2):
            first = self.store.signin("test", "old", False)
            self.store.signin("test", "kept", False)
            self.assertIsNone(self.store.signin("test", "new", False))
            self.assertEqual(self.store.signin("test", "old", True), first)
        with self.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT subject FROM waiting ORDER BY id").fetchall(), [("old",), ("kept",)])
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

    def test_waiting_numbers_and_deadline(self):
        self.store.signups = "open"
        token, _ = self.login()
        self.command("owner", next(self.store.listing())[1])
        self.store.signups = "invited"

        def waiting():
            return self.store.request(token, "family")[0]["requests"]

        with patch("accounts.secrets.randbelow", side_effect=[3821, 3821, 0]) as random:
            self.assertEqual(self.store.signin("test", "first", False), 4821)
            self.now += 10
            self.assertEqual(self.store.signin("test", "second", False), 1000)
            self.assertEqual(random.call_count, 3)
        expected = [dict(id=1, number=4821, asked=1000), dict(id=2, number=1000, asked=1010)]
        self.assertEqual(waiting(), expected)
        self.store = Accounts(self.path, self.r)
        self.now = 1000 + 30 * 86400 - 1
        self.assertEqual(self.store.signin("test", "first", True), 4821)
        token, _ = self.login()
        self.assertEqual(waiting(), expected)
        self.now += 1
        self.assertEqual(waiting(), expected[1:])
        self.assertNotIn("waiting\t1\t", self.command("list"))
        with self.assertRaisesRegex(Refused, "not_found"):
            self.command("approve", 1)
        self.round(lambda _: [])
        with self.store.transaction(read=True) as (db, _):
            self.assertEqual(db.execute("SELECT id FROM waiting").fetchall(), [(2,)])
        self.store.signin("test", "first", False)
        self.assertEqual(waiting()[1]["asked"], self.now)
        self.assertGreater(waiting()[1]["id"], 2)
        customer = next(row[1] for row in self.store.listing() if row[0] == "customer")
        self.command("disable", customer)
        self.now += 10
        with self.assertRaisesRegex(Refused, "not_found"):
            self.command("reopen", customer, 2)

    def test_owner_selection_disable_close_and_reopen(self):
        self.store.signups = "open"
        one, _ = self.login()
        two, _ = self.store.signin("test", "second", False)
        first, second = [row[1] for row in self.store.listing()]
        self.store.signups = "invited"

        def marked(token):
            return "requests" in self.store.request(token, "family")[0]

        self.command("owner", first)
        self.assertTrue(marked(one))
        self.assertFalse(marked(two))
        self.command("owner", second)
        self.assertFalse(marked(one))
        self.assertTrue(marked(two))
        for unknown in (999, self.r.read("SELECT id FROM customers WHERE account IS NULL")[0][0]):
            with self.assertRaisesRegex(Refused, "not_found"):
                self.command("owner", unknown)
            self.assertTrue(marked(two))
        self.command("owner", "none")
        self.assertFalse(marked(two))
        for customer, subject in ((second, "second"), (first, SUBJECT)):
            self.command("owner", customer)
            if customer == first:
                self.round(lambda batch: [subject] if subject in batch else [])
            else:
                self.command("disable", customer)
            with self.assertRaisesRegex(Refused, "not_found"):
                self.command("owner", customer)
            replacement = f"replacement-{customer}"
            self.store.signin("test", replacement, False)
            self.command("reopen", customer, next(self.store.listing())[1])
            self.assertFalse(marked(self.store.signin("test", replacement, False)[0]))

    def old_accounts(self, folder, revision="e56239b2d2a11d4d1baacaa617c918294060252a"):
        ref = revision + ":server/pureline-devices/"
        for module in ("accounts.py", "registry.py", "provider.py", "manage.py", "account_http.py",
                       "service.py", "tunnel.py", "check_app_release.py", "test_devices.py"):
            (folder / module).write_bytes(subprocess.check_output(
                ["git", "show", ref + module], cwd=Path(__file__).parent))

        def old(code, data=None):
            setup = """from accounts import Accounts
from registry import Registry
import manage
store = Accounts("old.db", Registry("devices.sqlite3", clock=lambda: 1000))
"""
            return subprocess.check_output([sys.executable, "-B", "-c", setup + code], cwd=folder, input=data, text=True).strip()
        return old

    def test_app_upgrade_and_previous_release(self):
        folder = self.db.parent / "v23"
        folder.mkdir()
        old = self.old_accounts(folder, "104912ad608921583455c5e847ff9513ebdea996")
        cookie = old("""
store.signups = "open"
token = store.signin("test", "parent", False)[0]
store.request(token, "people", "Child")
print(token)
""")
        path = folder / "old.db"
        inode = path.stat().st_ino
        registry = Registry(folder / "devices.sqlite3", clock=lambda: self.now)
        store = Accounts(path, registry)
        verifier = secret()
        device, proof, lifetime, started = store.consume(*store.start(False, provider.challenge(verifier), 2592000))
        handoff, _ = store.signin("test", "parent", device, proof=proof, lifetime=lifetime, started=started)
        name = store.ticket(handoff, "GET")["handoff"]
        body = dict(ticket=store.ticket(handoff, "POST", name, lambda: None)["ticket"], verifier=verifier)
        token = store.exchange(body, lambda: None)["token"]
        self.assertEqual(store.request(token, "family", bearer=True), store.request(cookie, "family"))
        old("""
import threading, json
from http.client import HTTPConnection
from account_http import Website, SESSION
from service import JoinServer, handler_for
site = Website(store, "https://example.invalid", None)
with JoinServer(("127.0.0.1", 0), handler_for(None, site)) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for expected in (200, 401):
        conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        conn.request("GET", "/v1/account", headers={"Cookie":SESSION + "=" + input()})
        reply = conn.getresponse()
        assert reply.status == expected
        if expected == 200:
            assert json.load(reply)["people"][0]["name"] == "Child"
        conn.close()
    server.shutdown()
store.request(store.signin("test", "parent", False)[0], "sessions")
""", cookie + "\n" + token)
        store = Accounts(path, registry)
        self.assertEqual(path.stat().st_ino, inode)
        with self.assertRaisesRegex(Refused, "signed_out"):
            store.request(token, "family", bearer=True)

    def test_real_accounts_upgrade_rollback_and_return(self):
        old = self.old_accounts(self.db.parent)
        path = self.db.with_name("old.db")
        token = old("""
store.signups = "open"
print(store.signin("test", "original", False)[0])
store.signups = "invited"
store.signin("test", "pending", False)
store.signin("test", "removed", False)
store.approve(2)
""")
        inode = path.stat().st_ino
        store = Accounts(path, self.r)
        original = next(row[1] for row in store.listing() if row[0] == "customer")
        store.owner(original)
        request, = store.request(token, "family")[0]["requests"]
        self.assertEqual(request, dict(id=1, number=ANY, asked=1000))
        self.assertIn(request["number"], range(1000, 10000))
        store.signin("test", "added", False)
        self.assertEqual(store.request(token, "family")[0]["requests"][1]["id"], 3)
        store.request(token, "answer", (3, True))
        old_token = old("""
assert store.request(store.signin("test", "added", False)[0], "family")[0] == {"people": []}
store.approve(1)
store.signin("test", "rollback", False)
print(store.signin("test", "pending", False)[0])
""")
        self.now += 5
        store = Accounts(path, self.r)
        self.assertEqual(path.stat().st_ino, inode)
        self.assertEqual(store.request(old_token, "family")[0], {"people": [], "fresh": 595})
        after, = store.request(token, "family")[0]["requests"]
        self.assertEqual(after, dict(id=4, number=ANY, asked=1005))
        self.assertIn(after["number"], range(1000, 10000))
        old(f'manage.main("devices.sqlite3", "accounts", "old.db", "disable", "{original}")')
        store.signin("test", "replacement", False)
        store.reopen(original, 5)
        self.assertEqual(store.request(store.signin("test", "replacement", False)[0], "family")[0], {"people": [], "fresh": 600})

    def test_joined_devices_through_accounts_rollback(self):
        folder = self.db.parent / "e56239b"
        folder.mkdir()
        old = self.old_accounts(folder)
        setup = """
import json
from types import SimpleNamespace
from service import Devices
from account_http import Website
from test_devices import FakeTunnel, key
devices = Devices(store.registry, FakeTunnel(), "trial", "trial")
def join(name):
    token = store.signin("test", name, False)[0]
    person = store.request(token, "people", name)[0]["id"]
    code = store.request(token, "codes", person)[0]
    public = key()
    joined = devices.enroll(dict(code=code["code"], public_key=public, name="phone", platform="ios"))
    devices.answered(joined["device"], code["code"])
    assert store.request(token, "family")[0]["people"][-1]["devices"][0]["ref"] == code["ref"]
    return token, person, public, joined
"""
        rows = json.loads(old(setup + """
store.signups = "open"
print(json.dumps([join("first"), join("second")]))
"""))
        registry = Registry(folder / "devices.sqlite3", clock=lambda: self.now)
        store = Accounts(folder / "old.db", registry)
        devices = Devices(registry, FakeTunnel(), "trial", "trial")
        for token, person, public, joined in rows:
            self.assertIn((public, joined["address"]), registry.peers())
            info = registry.device_by_token(joined["token"])
            self.assertEqual((info["device"], info["address"], info["leave"]), (joined["device"], joined["address"], "free"))
            self.assertEqual(store.request(token, "family")[0]["people"][0]["leave"], "free")
        self.assertTrue(devices.leave(rows[1][3]["device"]))
        token, person, _, joined = rows[0]
        store.request(token, "leave", (person, "approval"))
        self.assertFalse(devices.leave(joined["device"]))
        old(setup + """
token, person, public, joined = join("first")
assert len(store.request(token, "family")[0]["people"]) == 2
store.request(token, "remove", joined["device"])
devices.sync()
assert len(devices.tunnel.peers) == 1 and not store.registry.device_by_token(joined["token"])
store.registry.clock = lambda: 1000 + 86401
Website(store, "trial", SimpleNamespace(name="test", gone=lambda subjects: [])).follow_provider()
assert not store.registry.read("SELECT * FROM joined")
""")
        store = Accounts(folder / "old.db", Registry(registry.path, clock=lambda: self.now))
        self.assertEqual([p["leave"] for p in store.request(token, "family")[0]["people"]], ["approval", "approval"])
        self.assertEqual(store.registry.device_by_token(joined["token"])["leave"], "approval")
        self.assertEqual(store.request(rows[1][0], "family")[0]["people"][0]["leave"], "free")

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
        self.store.signin("test", "other", False)
        with self.assertRaisesRegex(Refused, "too_many_devices"):
            self.store.move(self.person, list(self.store.listing())[-1][1])

    def test_v21_without_options_has_no_limits_even_after_shutdown(self):
        self.store.signups = "open"
        self.login()
        customer = list(self.store.listing())[0][1]
        off = Registry(self.db, clock=lambda: self.now)
        for _ in range(13):
            person = off.add_person(customer, "child")
        for _ in range(30):
            off.enroll(off.make_code(person), key(), "phone", "ios")
        code = off.make_code(person)
        with self.assertRaisesRegex(Refused, "too_many_devices"):
            self.r.enroll(code, key(), "phone", "ios")
        off.enroll(code, key(), "phone", "ios")
        self.assertEqual(len(off.peers()), 31)

    def test_v21_registry_rollback_and_session_only_writes(self):
        ref = V21 + ":server/pureline-devices/registry.py"
        source = subprocess.check_output(["git", "show", ref], cwd=Path(__file__).parent)
        old = {"__file__": str(Path(__file__).with_name("registry.py"))}
        exec(compile(source, ref, "exec"), old)
        schema = self.r.read("SELECT * FROM sqlite_master")
        self.store.signups = "open"
        token, _ = self.login()
        person = self.store.request(token, "people", "Child")[0]["id"]
        joined = self.r.enroll(self.store.request(token, "codes", person)[0]["code"], key(), "phone", "ios")
        levels = old["Levels"](self.db)
        levels.refresh()
        self.addCleanup(levels.db.close)
        identity = levels.enrollments.copy()
        other = self.store.request(token, "codes", person)[0]
        extra = self.r.enroll(other["code"], key(), "tablet", "ios")
        levels.refresh()
        self.assertEqual(levels.get(extra["address"]), "high")
        self.store.request(token, "remove", extra["device"])
        self.assertEqual(levels.refresh(), {extra["address"]})
        self.assertEqual(levels.enrollments, identity)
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
        # V21 removes a device together with the mark it doesn't know, and an added table changes nothing for it.
        self.r.record_joined(joined["device"], other["code"])
        registry.remove_device(joined["device"])
        self.assertEqual(self.r.read("SELECT * FROM joined"), [])
        registry.enroll(registry.make_code(person), key(), "phone", "ios")

    def test_registry_file_is_untouched_until_accounts_are_on(self):
        fresh = Registry(Path(self.db).with_name("fresh.db"))
        tables = lambda: {row[0] for row in fresh.read("SELECT name FROM sqlite_master WHERE type='table'")}
        before = tables()
        self.assertNotIn("joined", before)
        for _ in range(2):  # a restart finds the table already there
            Accounts(Path(self.db).with_name("fresh-accounts.db"), fresh)
        self.assertEqual(tables() - before, {"joined"})
        self.assertEqual(fresh.read("PRAGMA user_version"), [(1,)])


class BrowserTest(Case):
    def setUp(self):
        super().setUp()
        self.devices = Devices(self.r, FakeTunnel(), "trial", "trial")
        self.server = JoinServer(("127.0.0.1", 0), handler_for(self.devices))
        self.public = f"http://127.0.0.1:{self.server.server_port}"
        self.provider = StandIn(self.public)
        self.store = Accounts(self.db.with_name("accounts.db"), self.r, "open")
        self.site = self.db.parent / "site"
        self.site.mkdir()
        self.web = Website(self.store, self.public, self.provider, self.site)
        self.server.RequestHandlerClass = handler_for(self.devices, self.web)
        threading.Thread(target=self.server.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(self.idle)  # the mark of a joined device is written after the answer
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def idle(self):
        for thread, _ in list(self.server.workers.values()):
            thread.join(10)

    def call(self, method, path, cookie="", body=None, raw=False, **extra):
        headers = {"Content-Type": "application/json"}
        if cookie is not None:
            headers.update(Cookie=cookie, Origin=self.public)
        headers.update(extra)
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(method, path, body if body is None or isinstance(body, bytes) else json.dumps(body), headers)
            reply = conn.getresponse()
            data = reply.read()
            if not raw and reply.headers.get_content_type() == "application/json":
                data = json.loads(data)
            return reply.status, data, reply.headers
        finally:
            conn.close()

    def start(self, device=False):
        status, _, headers = self.call("GET", "/account/signin" + ("?for=device" if device else ""))
        self.assertEqual(status, 303)
        cookie = headers["Set-Cookie"]
        self.assertTrue(cookie.startswith(LOGIN + "="))
        self.assertIn("Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=600", cookie)
        return headers["Location"].removeprefix(self.public), cookie.split(";")[0]

    def login(self, device=False, delay=0):
        status, _, headers = self.call("GET", *self.start(device))
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/connect" if device else "/")
        clear, session = headers.get_all("Set-Cookie")
        self.assertIn("Max-Age=0", clear)
        self.assertTrue(session.startswith(SESSION + "="))
        self.assertIn("Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=" + str((600 if device else 2592000) - delay), session)
        self.assertNotIn("Domain", session)
        return session.split(";")[0]

    def api(self, cookie, method="GET", suffix="", body=None, **extra):
        return self.call(method, "/v1/account" + suffix, cookie, body, **extra)

    def add(self, cookie):
        status, person, _ = self.api(cookie, "POST", "/people", {"name": " Child "})
        self.assertEqual(status, 200)
        self.assertEqual(person, dict(id=person["id"], name="Child", level="high"))
        return person["id"]

    def enroll(self, cookie, person):
        status, data, _ = self.api(cookie, "POST", "/codes", {"person": person})
        self.assertEqual(status, 200)
        self.assertEqual(data["expires"], self.now + 900)
        body = dict(code=data["code"], name="phone", public_key=key(), platform="ios")
        status, joined, _ = self.call("POST", "/v1/enroll", body=body)
        self.assertEqual(status, 200)
        self.assertEqual(self.call("POST", "/v1/enroll", body=body)[1], {"error": "bad_code"})
        return joined

    def socket(self, data):
        client = self.enterContext(socket.create_connection(self.server.server_address, timeout=5))
        client.sendall(data)
        return client

    def handoff(self, kind="app", error=None, previous="", ttl=600):
        verifier = secret()
        proof = provider.challenge(verifier)
        status, _, headers = self.call("GET", f"/account/signin?for={kind}&challenge={proof}", previous)
        self.assertEqual(status, 303)
        self.assertTrue(proof not in headers["Location"] and proof.encode() not in self.store.path.read_bytes())
        path = headers["Location"].removeprefix(self.public)
        if error == "cancelled":
            path = path.split("&code=")[0] + "&error=access_denied"
        status, _, headers = self.call("GET", path, headers["Set-Cookie"].split(";")[0] + "; " + previous)
        self.assertEqual(status, 303)
        self.assertTrue(headers["Location"] == ("/app?error=" + error if error else "/app"))
        if error:
            return headers
        clear, session = headers.get_all("Set-Cookie")
        self.assertIn("Max-Age=0", clear)
        self.assertTrue(session.startswith(APP + "=") and session.endswith(f"HttpOnly; SameSite=Lax; Max-Age={ttl}"))
        return session.split(";")[0], verifier

    def confirmation(self, cookie):
        return {"handoff": self.api(cookie, "GET", "/ticket")[1]["handoff"]}

    def ticket(self, kind="app"):
        cookie, verifier = self.handoff(kind)
        status, data, headers = self.api(cookie, "POST", "/ticket", self.confirmation(cookie))
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertTrue(data.keys() == {"ticket"} and provider.SECRET.fullmatch(data["ticket"]))
        return data["ticket"], verifier

    def exchange(self, ticket, verifier, device=None, **headers):
        body = dict(ticket=ticket, verifier=verifier)
        if device is not None:
            body["device"] = device
        return self.api(None, "POST", "/token", body, **headers)[:2]

    def app_login(self, kind="app", device=None):
        status, data = self.exchange(*self.ticket(kind), device=device)
        self.assertEqual(status, 200)
        self.assertTrue(data.keys() == {"token", "expires_in"} and provider.SECRET.fullmatch(data["token"]))
        self.assertEqual(data["expires_in"], 600 if kind == "app-once" else 2592000)
        return data["token"]

    def app(self, token, method="GET", path="", body=None, **headers):
        return self.api(None, method, path, body, Authorization="Bearer " + token, **headers)[:2]

    def test_app_pending_browser_binding_and_expiry(self):
        state, browser = self.store.start(False, secret(), 600)
        self.assertIsNone(self.store.consume(state, secret()))
        self.now += 599
        self.assertIsNotNone(self.store.consume(state, browser))
        self.assertIsNone(self.store.consume(state, browser))
        pending = self.store.start(False, secret(), 600)
        self.now += 600
        self.assertIsNone(self.store.consume(*pending))

    def test_confirmation_names_the_handoff_shown(self):
        first, _ = self.handoff("app-once")
        shown = self.api(first, "GET", "/ticket")[1]
        self.assertIn("handoff", shown)
        name = shown["handoff"]
        self.assertTrue(provider.SECRET.fullmatch(name))
        self.assertEqual(self.api(APP + "=" + name, "GET", "/ticket")[0], 401)
        self.assertEqual(self.exchange(name, secret())[0], 400)
        second, verifier = self.handoff("app", previous=first)
        current = self.api(second, "GET", "/ticket")[1]
        self.assertNotEqual(name, current["handoff"])
        for method in ("POST", "DELETE"):
            for old in (name, "", "אחר"):
                status, data, headers = self.api(second, method, "/ticket", {"handoff": old})
                self.assertEqual((status, data), (409, {"error": "changed"}))
                self.assertNotIn("Set-Cookie", headers)
            self.assertEqual(self.api(second, "GET", "/ticket")[1], current)
        with self.store.transaction(read=True) as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM app_sessions").fetchone(), (1,))
        ticket = self.api(second, "POST", "/ticket", {"handoff": current["handoff"]})[1]["ticket"]
        self.assertEqual(self.exchange(ticket, verifier)[0], 200)

    def test_confirmation_exact_json(self):
        cookie, _ = self.handoff()
        for method in ("DELETE", "POST"):
            for body in (None, {}, {"handoff": 5}, {"handoff": None}, {"handoff": "a", "extra": 1},
                         b'{"handoff":"a","handoff":"a"}'):
                self.assertEqual(self.api(cookie, method, "/ticket", body)[:2], (400, {"error": "bad_request"}))
                self.assertEqual(self.api(cookie, "GET", "/ticket")[0], 200)

    def test_missing_handoffs_do_not_exhaust_approval(self):
        with patch("account_http.time.monotonic", return_value=600):
            cookie, _ = self.handoff()
            body = self.confirmation(cookie)
            for i in range(120):
                self.assertEqual(self.api("", "POST", "/ticket", body, **{"X-Real-IP": f"192.0.2.{i}"})[0], 401)
            self.assertEqual(self.web.counts["ticket"], 0)
            self.assertEqual(self.api(cookie, "POST", "/ticket", body)[0], 200)
            self.assertEqual(self.web.counts["ticket"], 1)

    def test_join_codes_require_freshness_for_each_relaxed_rule(self):
        parent = self.login()
        token = self.app_login()
        unfiltered, free, supervised = [self.add(parent) for _ in range(3)]
        self.r.set_level(unfiltered, "none")
        self.r.set_leave(free, "free")
        self.now += 600
        for call in (lambda p: self.api(parent, "POST", "/codes", {"person": p})[:2],
                     lambda p: self.app(token, "POST", "/codes", {"person": p})):
            for person in (unfiltered, free):
                self.assertEqual(call(person)[0], 200)
        self.now += 1
        before = self.r.read("SELECT count(*) FROM codes")
        for person in (unfiltered, free):
            expected = (403, {"error": "sign_in_again"})
            self.assertEqual(self.api(parent, "POST", "/codes", {"person": person})[:2], expected)
            self.assertEqual(self.app(token, "POST", "/codes", {"person": person}), expected)
        self.assertEqual(self.r.read("SELECT count(*) FROM codes"), before)
        self.assertEqual(self.api(parent, "POST", "/codes", {"person": supervised})[0], 200)
        self.assertEqual(self.app(token, "POST", "/codes", {"person": supervised})[0], 200)

    @patch("service.proxy_ready", return_value=True)
    def test_choice_freshness_uses_person_not_device(self, ready):
        parent, token = self.login(), self.app_login()
        person = self.add(parent)
        device = self.enroll(parent, person)
        self.r.set_device_choice(device["device"], "signal", "open")
        path = f"/people/{person}/apps/signal"
        self.now += 600
        self.assertEqual(self.app(token, "PUT", path, {"choice": "open"})[0], 200)
        self.assertEqual(self.api(parent, "PUT", path, {"choice": None})[0], 200)
        self.now += 1
        for put in (lambda c: self.api(parent, "PUT", path, {"choice": c})[:2],
                    lambda c: self.app(token, "PUT", path, {"choice": c})):
            self.r.set_person_choice(person, "signal", None)
            self.assertEqual(put(None)[0], 200)
            self.assertEqual(put("open"), (403, {"error": "sign_in_again"}))
            self.r.set_person_choice(person, "signal", "open")
            self.assertEqual(put("open")[0], 200)
            self.assertEqual(put(None), (403, {"error": "sign_in_again"}))
            self.assertEqual(put("block")[0], 200)
            for value in (None, "open"):
                self.assertEqual(put(value), (403, {"error": "sign_in_again"}))
            self.assertEqual(self.r.read("SELECT choice FROM person_app_choices"), [("block",)])

    def test_cookie_clocks_start_before_provider_exchange(self):
        def slow(*args):
            self.now += 12
            return "trial", "local-parent"

        with patch.object(self.provider, "exchange", slow):
            parent = self.login(delay=12)
            self.assertEqual(self.api(parent)[1]["fresh"], 588)
            person = self.add(parent)
            self.r.set_leave(person, "free")
            device = self.login(True, delay=12)
            second = self.login(True, delay=12)
        self.now += 575
        self.assertEqual(self.api(device, "POST", "/codes", {"person": person})[0], 200)
        self.now += 13
        self.assertEqual(self.api(second, "POST", "/codes", {"person": person})[0], 401)
        self.assertEqual(self.api(parent, "POST", "/codes", {"person": person})[0], 403)
        self.now = 1000 + 2592000
        self.assertEqual(self.api(parent)[0], 401)

    def test_clock_before_callback_is_never_fresh(self):
        cookie, device, token = self.login(), self.login(True), self.app_login()
        person = self.add(cookie)
        self.r.set_level(person, "none")
        self.now -= 1
        self.assertEqual(self.api(cookie)[1]["fresh"], 0)
        self.assertEqual(self.app(token)[1]["fresh"], 0)
        for session in cookie, device:
            self.assertEqual(self.api(session, "POST", "/codes", {"person": person})[:2],
                             (403, {"error": "sign_in_again"}))
        self.assertEqual(self.app(token, "POST", "/codes", {"person": person})[0], 403)

    def test_five_healthy_family_probes(self):
        cookie = self.login()
        path = f"/people/{self.add(cookie)}/apps"
        start = threading.Barrier(5)

        def ask():
            start.wait(5)
            return self.api(cookie, "GET", path)[0]

        def healthy(**kwargs):
            time.sleep(.04)
            return True

        with patch("service.proxy_ready", side_effect=healthy), ThreadPoolExecutor(5) as pool:
            calls = [pool.submit(ask) for _ in range(5)]
            self.assertEqual([call.result() for call in calls], [200] * 5)

    def test_separate_handoff_cookie_and_consent(self):
        website = self.login()
        first, _ = self.handoff(previous=website)
        both = website + "; " + first
        self.assertEqual(self.api(both)[0], 200)
        self.assertEqual(self.api(both, "GET", "/ticket")[:2], (200, {"for": "app", "expires_in": 30 * 86400, "handoff": ANY}))
        second, _ = self.handoff("app-once", previous=both)
        self.assertEqual(self.api(both, "GET", "/ticket")[:2], (401, {"error": "signed_out"}))
        both = website + "; " + second
        self.now += 45
        self.assertEqual(self.api(both, "GET", "/ticket")[1], {"for": "app-once", "expires_in": 555, "handoff": ANY})
        self.assertEqual(self.api(both, "DELETE", "/ticket", Origin=PUBLIC)[0], 403)
        self.assertEqual(self.api(both, "DELETE", "/ticket", **{"Content-Type": "text/plain"})[0], 400)
        body = self.confirmation(both)
        status, data, headers = self.api(both, "DELETE", "/ticket", body)
        self.assertEqual((status, data), (200, {"signed_out": True}))
        self.assertTrue(headers["Set-Cookie"].startswith(APP + "=;") and "Max-Age=0" in headers["Set-Cookie"])
        self.assertEqual(self.api(both, "POST", "/ticket", body)[0], 401)
        third, verifier = self.handoff(previous=website)
        status, data, headers = self.api(website + "; " + third, "POST", "/ticket", self.confirmation(third))
        self.assertEqual(status, 200)
        self.assertTrue(headers["Set-Cookie"].startswith(APP + "=;"))
        self.assertEqual(self.exchange(data["ticket"], verifier)[0], 200)
        self.assertEqual(self.api(website)[1]["fresh"], 555)

    def test_callback_time_bounds_every_step(self):
        cookie = self.login()
        joined = self.enroll(cookie, self.add(cookie))
        for kind, lifetime in (("app", 2592000), ("app-once", 600)):
            def slow(*args):
                self.now += 5
                return "trial", "local-parent"
            with patch.object(self.provider, "exchange", slow):
                handoff, verifier = self.handoff(kind, ttl=595)
            self.assertEqual(self.api(handoff, "GET", "/ticket")[1]["expires_in"], lifetime - 5)
            self.now += 575
            ticket = self.api(handoff, "POST", "/ticket", self.confirmation(handoff))[1]["ticket"]
            self.now += 19
            device = joined["token"] if kind == "app-once" else None
            status, data = self.exchange(ticket, verifier, device)
            self.assertEqual(status, 200)
            self.assertEqual(data["expires_in"], lifetime - 599)
            self.assertEqual(self.app(data["token"])[1]["fresh"], 1)
            self.now += lifetime - 599
            self.assertEqual(self.app(data["token"])[0], 401)
        handoff, verifier = self.handoff("app-once")
        self.now += 599
        ticket = self.api(handoff, "POST", "/ticket", self.confirmation(handoff))[1]["ticket"]
        self.now += 1
        self.assertEqual(self.exchange(ticket, verifier, joined["token"]), (400, {"error": "bad_ticket"}))

    def test_once_requires_own_device_and_spends_ticket(self):
        parent = self.login()
        own = self.enroll(parent, self.add(parent))
        with patch.object(self.provider, "exchange", return_value=("trial", "other")):
            other = self.login()
            theirs = self.enroll(other, self.add(other))
        self.r.remove_device(own["device"])
        for kind, device, expected in (("app", theirs["token"], (400, "bad_ticket")),
                                       ("app-once", None, (400, "bad_ticket")),
                                       ("app-once", theirs["token"], (403, "not_yours")),
                                       ("app-once", own["token"], (403, "not_yours")),
                                       ("app-once", "bad", (403, "not_yours"))):
            ticket, verifier = self.ticket(kind)
            self.assertEqual(self.exchange(ticket, verifier, device), (expected[0], {"error": expected[1]}))
            self.assertEqual(self.exchange(ticket, verifier, device), (400, {"error": "bad_ticket"}))
        with self.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM app_sessions").fetchone(), (0,))

    def test_once_allow_list_and_tunnel(self):
        cookie = self.owner()
        person = self.add(cookie)
        mine, other = self.enroll(cookie, person), self.enroll(cookie, person)
        self.add(cookie)
        self.r.make_code(person)
        token = self.app_login("app-once", mine["token"])
        path = f"/people/{person}"
        with self.assertRaisesRegex(Refused, "not_allowed"):
            self.store.request(token, "future_action", bearer=True)
        for method, route, body in (("POST", "/people", {"name": "Someone"}), ("POST", "/codes", {"person": person}),
                                    ("PUT", path, {"leave": "free"}), ("PUT", path, {"level": "none"}),
                                    ("GET", path + "/apps", None), ("PUT", path + "/apps/signal", {"choice": "open"}),
                                    ("POST", "/requests/1", {"approve": True}), ("DELETE", "/sessions", None),
                                    ("DELETE", "/devices/" + str(other["device"]), None),
                                    ("GET", "/ticket", None), ("POST", "/ticket", {}), ("DELETE", "/ticket", None),
                                    ("POST", "/token", {})):
            self.assertEqual(self.app(token, method, route, body), (403, {"error": "not_allowed"}), route)
        data = self.app(token)[1]
        self.assertEqual(set(data), {"people", "fresh"})
        child, = data["people"]
        self.assertEqual((child["id"], child["codes"]), (person, []))
        self.assertEqual([d["id"] for d in child["devices"]], [mine["device"]])
        self.assertEqual(len(self.devices.tunnel.peers), 2)
        self.assertEqual(self.app(token, "DELETE", "/devices/" + str(mine["device"]))[0], 200)
        self.assertEqual([addr for _, addr in self.devices.tunnel.peers], [other["address"]])
        self.assertEqual(self.app(token, "DELETE", "/session")[0], 200)
        self.assertEqual(self.app(token)[0], 401)

    def test_moved_device_and_changed_owner_during_choice(self):
        parent = self.login()
        person = self.add(parent)
        joined = self.enroll(parent, person)
        token = self.app_login("app-once", joined["token"])
        manager = self.app_login()
        with patch.object(self.provider, "exchange", return_value=("trial", "elsewhere")):
            other = self.login()
        customer = list(self.store.listing())[-1][1]

        def move(**kwargs):
            with self.r.write() as db:
                db.execute("UPDATE people SET customer=? WHERE id=?", (customer, person))
            return True

        with patch("service.proxy_ready", side_effect=move):
            self.assertEqual(self.app(manager, "PUT", f"/people/{person}/apps/signal", {"choice": "open"}),
                             (404, {"error": "not_found"}))
        self.assertEqual(self.r.read("SELECT * FROM person_app_choices"), [])
        self.assertEqual(self.app(token), (404, {"error": "not_found"}))
        self.assertEqual(self.app(token, "DELETE", "/devices/" + str(joined["device"]))[0], 404)
        self.assertEqual(self.api(other)[1]["people"][0]["devices"][0]["id"], joined["device"])

    def test_sensitive_changes_at_six_hundred_seconds(self):
        for bearer in (False, True):
            cookie = self.login()
            if bearer:
                token = self.app_login()
                call = lambda *args: self.app(token, *args)
            else:
                call = lambda *args: self.api(cookie, *args)[:2]
            person = self.add(cookie)
            path = f"/people/{person}"
            removed = "/devices/" + str(self.enroll(cookie, person)["device"])
            kept = "/devices/" + str(self.enroll(cookie, person)["device"])
            self.now += 600
            self.assertEqual(call()[1]["fresh"], 0)
            for field in ({"level": "none"}, {"leave": "free"}):
                self.assertEqual(call("PUT", path, field)[0], 200)
            self.assertEqual(call("DELETE", removed)[0], 200)
            self.now += 1
            for field in ({"level": "none"}, {"leave": "free"}, {"level": "blocked"}, {"level": "high"}, {"leave": "approval"}):
                self.assertEqual(call("PUT", path, field)[0], 200)
            for field in ({"level": "none"}, {"leave": "free"}):
                self.assertEqual(call("PUT", path, field), (403, {"error": "sign_in_again"}))
                for missing in (self.person, 999):
                    self.assertEqual(call("PUT", f"/people/{missing}", field), (404, {"error": "not_found"}))
            self.assertEqual(call("DELETE", kept), (403, {"error": "sign_in_again"}))
            self.assertEqual(call("DELETE", removed), (404, {"error": "not_found"}))
            child = next(p for p in call()[1]["people"] if p["id"] == person)
            self.assertEqual((child["level"], child["leave"], len(child["devices"])), ("high", "approval", 1))

    def test_duplicate_authorization(self):
        token = self.app_login()
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)) as conn:
            conn.putrequest("GET", "/v1/account")
            for _ in range(2):
                conn.putheader("Authorization", "Bearer " + token)
            conn.endheaders()
            self.assertEqual(conn.getresponse().status, 400)

    def test_hanging_family_probes_leave_devices_free(self):
        parent = self.login()
        person = self.add(parent)
        phone = self.enroll(parent, person)
        path = f"/people/{person}/apps"
        held, release = threading.Barrier(3), threading.Event()

        def hang(**kwargs):
            held.wait(5)
            return release.wait(10)

        with patch("service.proxy_ready", side_effect=hang), ThreadPoolExecutor(2) as pool:
            waiting = [pool.submit(self.api, parent, "GET", path) for _ in range(2)]
            try:
                held.wait(5)
                self.assertEqual(self.api(parent, "PUT", path + "/signal", {"choice": "open"})[:2],
                                 (503, {"error": "unavailable"}))
                self.assertEqual(self.call("GET", "/v1/device", Authorization="Bearer " + phone["token"])[0], 200)
                self.enroll(parent, person)
            finally:
                release.set()
            self.assertEqual([job.result()[0] for job in waiting], [200, 200])

    def test_family_reserve_cannot_take_device_slots(self):
        cookie = self.login()
        joined = self.enroll(cookie, self.add(cookie))
        body = dict(code=self.r.make_code(self.person), public_key=key(), name="other", platform="ios")
        release = threading.Event()

        def hold(*args):
            release.wait(10)

        with patch.object(Website, "serve", hold):
            try:
                for _ in range(12):
                    self.socket(b"GET /v1/account HTTP/1.0\r\n\r\n")
                self.until(lambda: len(self.server.workers) == 12)
                self.assertTrue(self.closed(self.socket(b"GET /v1/account HTTP/1.0\r\n\r\n")))
                self.assertEqual(self.call("GET", "/v1/device", Authorization="Bearer " + joined["token"])[0], 200)
                self.assertEqual(self.call("POST", "/v1/enroll", body=body)[0], 200)
            finally:
                release.set()

    def test_app_signin_errors_and_private_handoff(self):
        for query in ("for=app", "for=app-once", "challenge=" + secret(), "for=app&challenge=!", "for=app&challenge=",
                      "for=app&challenge=" + secret() + "=", "for=app&challenge=" + secret() + "&extra=1",
                      "for=device&challenge=" + secret(), "for=app&challenge=" + secret() + "&challenge=" + secret()):
            self.assertEqual(self.call("GET", "/account/signin?" + query)[:2], (400, {"error": "bad_request"}))
        self.handoff(error="cancelled")
        with patch.object(self.provider, "exchange", side_effect=ValueError("private")):
            self.handoff(error="failed")
        self.store.signups = "invited"
        headers = self.handoff(error="not_invited")
        self.assertRegex(headers.get_all("Set-Cookie")[1], r"^__Host-pureline-request=[0-9]{4};")
        self.store.approve(1)
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            cookie, verifier = self.handoff()
            self.assertEqual(self.api(cookie)[0], 401)
            self.assertEqual(self.api(cookie, "POST", "/people", {"name": "new"})[0], 401)
            self.assertEqual(self.api(cookie, "POST", "/ticket", {}, Origin=PUBLIC)[0], 403)
            self.assertEqual(self.api(cookie, "POST", "/ticket", {"extra": 1})[0], 400)
            self.assertEqual(self.app(cookie.split("=")[1])[0], 401)
            self.now += 599
            body = self.confirmation(cookie)
            responses = together(lambda c: self.api(c, "POST", "/ticket", body), [cookie] * 2)
            self.assertEqual(sorted(r[0] for r in responses), [200, 401])
            ticket = next(r[1]["ticket"] for r in responses if r[0] == 200)
            self.assertEqual(self.app(ticket)[0], 401)
            self.assertEqual(self.api(SESSION + "=" + ticket)[0], 401)
            self.now += 59
            results = together(lambda t: self.exchange(t, verifier), [ticket] * 2)
            self.assertEqual(sorted(r[0] for r in results), [200, 400])
            token = next(r[1]["token"] for r in results if r[0] == 200)
            for value in (cookie.split("=")[1], verifier, provider.challenge(verifier), ticket, token):
                for path in (self.store.path, self.db):
                    self.assertFalse(value.encode() in path.read_bytes())
        self.assertFalse(out.getvalue() or err.getvalue())
        cookie, _ = self.handoff()
        self.now += 600
        self.assertEqual(self.api(cookie, "POST", "/ticket", {"handoff": secret()})[0], 401)

    def test_ticket_rejection_spending_and_expiry(self):
        bad = 400, {"error": "bad_ticket"}
        ticket, verifier = self.ticket()
        self.assertEqual(self.exchange(secret(), verifier), bad)
        for headers in ({"Cookie": ""}, {"Authorization": "Bearer " + secret()}, {"Content-Type": "text/plain"}, {"Origin": PUBLIC}):
            self.assertEqual(self.exchange(ticket, verifier, **headers), bad)
        self.assertEqual(self.exchange(ticket, verifier, Origin=self.public)[0], 200)
        self.assertEqual(self.exchange(ticket, verifier), bad)
        for wrong in (secret(), None):
            ticket, verifier = self.ticket()
            self.assertEqual(self.exchange(ticket, wrong), bad)
            self.assertEqual(self.exchange(ticket, verifier), bad)
        ticket, verifier = self.ticket()
        self.now += 60
        self.assertEqual(self.exchange(ticket, verifier), bad)

    def test_app_rate_limits(self):
        with patch("account_http.time.monotonic", return_value=600):
            ticket, verifier = self.ticket()
            for _ in range(12):
                self.assertEqual(self.exchange(secret(), verifier)[0], 400)
            self.assertEqual(self.exchange(secret(), verifier), (429, {"error": "slow_down"}))
            for i in range(200):
                self.assertEqual(self.exchange(secret(), verifier, **{"X-Real-IP": f"192.0.2.{i}"})[0], 400)
            self.assertEqual(self.exchange(ticket, verifier)[0], 200)
            for i in range(300):
                handler = SimpleNamespace(headers={"X-Real-IP": str(i)})
                self.web.limit(handler, "junk", 12, None)
            self.assertLessEqual(len(self.web.junk), 256)

    def test_live_ticket_limits_and_failure(self):
        with patch("account_http.time.monotonic", return_value=600) as clock:
            ticket, verifier = self.ticket()
            for error in (sqlite3.OperationalError("private"), ValueError("private")):
                with patch.object(self.store, "exchange", side_effect=error):
                    self.assertEqual(self.exchange(ticket, verifier), (503, {"error": "unavailable"}))
            self.web.counts["token"] = 120
            self.assertEqual(self.exchange(ticket, verifier), (429, {"error": "slow_down"}))
            clock.return_value += 60
            self.assertEqual(self.exchange(ticket, verifier)[0], 200)
            cookie, _ = self.handoff()
            body = self.confirmation(cookie)
            for _ in range(12):
                self.assertEqual(self.api("", "POST", "/ticket", body)[0], 401)
            self.assertEqual(self.api("", "POST", "/ticket", body)[:2], (429, {"error": "slow_down"}))
            self.assertEqual(self.api(cookie, "POST", "/ticket", body)[0], 200)
            cookie, _ = self.handoff()
            body = self.confirmation(cookie)
            self.web.counts["ticket"] = 120
            self.assertEqual(self.api(cookie, "POST", "/ticket", body)[:2], (429, {"error": "slow_down"}))
            clock.return_value += 60
            self.assertEqual(self.api(cookie, "POST", "/ticket", body)[0], 200)

    def test_app_sessions_never_slide_or_approve(self):
        owner = self.owner()
        self.store.signin("trial", "waiting", False)
        device = self.login(True)
        for cookie in owner, device:
            self.assertEqual(self.api(cookie, "POST", "/ticket", {"handoff": secret()})[0], 401)
            self.assertEqual(self.app(cookie.split("=")[1])[0], 401)
        self.assertTrue(self.api(owner)[1]["requests"])
        token = self.app_login()
        self.assertEqual(self.app(token), (200, {"people": [], "fresh": 600}))
        self.assertEqual(self.api(SESSION + "=" + token)[0], 401)
        for headers in ({"Cookie": owner}, {"Origin": self.public}, {"Cookie": ""}, {"Origin": ""}):
            self.assertEqual(self.app(token, **headers), (400, {"error": "bad_request"}))
        self.assertEqual(self.app(token, "DELETE", "/sessions", **{"Content-Type": "text/plain"})[0], 400)
        self.assertEqual(self.app(token, "POST", "/requests/1", {"approve": True}), (404, {"error": "not_found"}))
        self.assertEqual(self.app(token, "POST", "/ticket", {})[0], 400)
        self.now += 2592000 - 1
        self.assertEqual(self.app(token)[0], 200)
        self.now += 1
        self.assertEqual(self.app(token), (401, {"error": "signed_out"}))

    def test_app_revocation_including_outstanding_tickets(self):
        cookie, token, other = self.login(), self.app_login(), self.app_login()
        self.assertEqual(self.app(token, "DELETE", "/session")[0], 200)
        self.assertEqual(self.app(token)[0], 401)
        self.assertEqual(self.api(cookie)[0], 200)
        self.assertEqual(self.app(other, "DELETE", "/sessions")[0], 200)
        self.assertEqual(self.api(cookie)[0], 401)
        self.assertEqual(self.app(other)[0], 401)
        for action in ("sessions", "close", "disable"):
            token = self.app_login()
            ticket = self.ticket()
            if action == "sessions":
                self.assertEqual(self.api(self.login(), "DELETE", "/sessions")[0], 200)
            elif action == "close":
                self.store.close("trial", self.store.batch("trial", "", "z", 10))
            else:
                self.store.disable(next(row[1] for row in self.store.listing() if row[0] == "customer"))
            self.assertEqual(self.app(token)[0], 401)
            self.assertEqual(self.exchange(*ticket), (400, {"error": "bad_ticket"}))

    @patch("service.proxy_ready", return_value=True)
    def test_app_family_and_proxy_settings(self, ready):
        token, cookie = self.app_login(), self.login()
        person = self.app(token, "POST", "/people", {"name": "Child"})[1]["id"]
        path = f"/people/{person}"
        code = self.app(token, "POST", "/codes", {"person": person})[1]["code"]
        joined = self.r.enroll(code, key(), "phone", "ios")
        address = joined["address"]
        family = self.app(token)[1]["people"][0]
        device = self.call("GET", "/v1/device", None, Authorization="Bearer " + joined["token"])[1]
        self.assertEqual(device["device"], family["devices"][0]["id"])
        self.assertEqual(self.app(joined["token"])[0], 401)
        self.assertEqual(self.call("GET", "/v1/device", None, Authorization="Bearer " + token)[0], 401)
        self.assertEqual(self.app(token, "PUT", path, {"leave": "free"}), (200, {}))
        self.assertEqual(self.api(cookie)[1]["people"][0]["leave"], "free")
        levels = Levels(self.db)
        levels.refresh()
        self.addCleanup(levels.db.close)
        for level in ("none", "blocked"):
            self.assertEqual(self.app(token, "PUT", path, {"level": level}), (200, {}))
            self.assertEqual(levels.refresh(), {address})
            self.assertEqual(levels.get(address), level)
        self.assertEqual(self.api(cookie, "PUT", path, {"level": "high"})[:2], (200, {}))
        levels.refresh()
        self.assertEqual(levels.get(address), "high")
        self.r.set_device_choice(joined["device"], "telegram", "open")
        apps = path + "/apps"
        setting = apps + "/telegram"

        def own():
            rows = self.app(token, "GET", apps)[1]["apps"]
            self.assertEqual(rows, self.api(cookie, "GET", apps)[1]["apps"])
            self.assertEqual({row["id"] for row in rows}, set(app_catalog()))
            for row in rows:
                self.assertEqual(set(row), {"id", "name", "group", "ios", "android", "choice"})
            return next(row["choice"] for row in rows if row["id"] == "telegram")

        self.assertIsNone(own())
        for choice in ("block", "open", None):
            self.assertEqual(self.app(token, "PUT", setting, {"choice": choice}), (200, {"choice": choice}))
            self.assertEqual(own(), choice)
            levels.refresh()
            self.assertEqual(levels.choices[address], {"telegram": choice or "open"})
        manage.main(self.db, "app", str(person), "telegram", "block")
        self.assertEqual(own(), "block")
        self.assertEqual(self.api(cookie, "PUT", setting, {"choice": None})[0], 200)
        self.assertIsNone(own())
        self.assertEqual(self.app(token, "PUT", apps + "/missing", {"choice": None}), (404, {"error": "unknown_app"}))
        self.assertEqual(self.app(token, "PUT", setting, {"choice": False}), (400, {"error": "bad_choice"}))
        ready.assert_called_with(choices_only=True)
        ready.return_value = False
        self.assertEqual(self.app(token, "GET", apps)[0], 503)
        self.assertEqual(self.app(token, "PUT", setting, {"choice": "block"})[0], 503)
        self.assertEqual(self.r.read("SELECT * FROM person_app_choices"), [])
        self.assertEqual(self.app(token, "DELETE", "/devices/" + str(device["device"])), (200, {"removed": True}))

    def test_family_and_device_boundaries_for_app_settings(self):
        parent, device = self.login(), self.login(True)
        person = self.add(parent)
        joined = self.enroll(parent, person)
        with patch.object(self.provider, "exchange", return_value=("trial", "other")):
            token, other = self.app_login(), self.login()
        self.assertEqual(self.app(token), (200, {"people": [], "fresh": 600}))
        self.assertEqual(self.app(token, "POST", "/codes", {"person": person})[0], 404)
        self.assertEqual(self.app(token, "DELETE", "/devices/" + str(joined["device"]))[0], 404)
        for key in (person, 999):
            path = f"/people/{key}"
            for method, suffix, body in (("PUT", path, {"level": "none"}), ("PUT", path, {"leave": "free"}),
                                         ("GET", path + "/apps", None), ("PUT", path + "/apps/telegram", {"choice": "open"})):
                missing = (404, {"error": "not_found"})
                self.assertEqual(self.app(token, method, suffix, body), missing)
                self.assertEqual(self.api(other, method, suffix, body)[:2], missing)
                self.assertEqual(self.api(device, method, suffix, body)[:2], (403, {"error": "not_allowed"}))
        self.assertEqual(self.api(parent)[1]["people"][0]["level"], "high")

    def test_app_json_and_exact_paths(self):
        token = self.app_login()
        path = "/people/" + str(self.add(self.login()))
        for body in ({"level": "low"}, {"level": None}, {"level": "none", "leave": "free"},
                     b'{"level":"high","level":"none"}'):
            self.assertEqual(self.app(token, "PUT", path, body)[0], 400)
        self.assertEqual(self.app(token, "PUT", path + "/apps/telegram", b'{"choice":"open","choice":null}')[0], 400)
        self.assertEqual(self.app(token, "POST", "/people", b'{"name":"A","name":"B"}')[0], 400)
        ticket, verifier = self.ticket()
        for field in ("ticket", "verifier"):
            raw = ('{"' + field + '":"x","ticket":"' + ticket + '","verifier":"' + verifier + '"}').encode()
            self.assertEqual(self.api(None, "POST", "/token", raw)[:2], (400, {"error": "bad_ticket"}))
        self.assertEqual(self.exchange(ticket, verifier)[0], 200)
        for method, suffix in (("PUT", "/ticket"), ("GET", "/token"), ("POST", path + "/apps"),
                               ("GET", path + "/apps/telegram"), ("PUT", path + "/apps"), ("GET", path + "/apps?x"),
                               ("PUT", path + "/apps/telegram/"), ("GET", "/people/01/apps")):
            self.assertEqual(self.app(token, method, suffix)[0], 404)

    def test_reserved_workers_and_ceiling(self):
        joined = self.r.enroll(self.r.make_code(self.person), key(), "phone", "ios")
        auth = {"Authorization": "Bearer " + joined["token"]}
        body = dict(code=self.r.make_code(self.person), public_key=key(), name="tablet", platform="ios")
        path, cookie = self.start()
        slow, held, release = threading.Event(), threading.Event(), threading.Event()
        original = self.provider.exchange

        def callback(*args):
            slow.set()
            release.wait(10)
            return original(*args)

        def device(*args):
            held.set()
            release.wait(10)

        pool = self.enterContext(ThreadPoolExecutor(2))
        self.addCleanup(release.set)
        self.enterContext(patch.object(self.provider, "exchange", callback))
        self.enterContext(patch("service.proxy_ready", return_value=True))
        self.enterContext(patch("service.WORKERS", 4))
        self.enterContext(patch("service.FAMILY_RESERVE", 0))
        self.enterContext(patch("service.DEVICE_RESERVE", 1))
        waiting = pool.submit(self.call, "GET", path, cookie)
        self.assertTrue(slow.wait(5))
        partial = (f"POST /v1/account/people HTTP/1.1\r\nOrigin: {self.public}\r\n"
                   "Content-Type: application/json\r\nContent-Length: 100\r\n\r\n{").encode()
        self.socket(partial)
        self.socket(b"GE")
        # A fragmented device line, incomplete body and further visitors share no reserved slot.
        for data in (b"G", b"GET /v1/device HTTP/1.1\r\n", b"POST /v1/enroll HTTP/1.1\r\nContent-Length: 4\r\n\r\n{",
                     partial, b"GET /account/signin HTTP/1.0\r\n\r\n"):
            self.socket(data)
        self.assertEqual(self.call("GET", "/v1/apps", **auth)[0], 200)
        self.assertEqual(self.call("POST", "/v1/enroll", body=body)[0], 200)
        self.assertFalse(waiting.done())
        with patch.object(self.r, "device_by_token", side_effect=device):
            request = pool.submit(self.call, "GET", "/v1/device", **auth)
            self.assertTrue(held.wait(5))
            self.assertEqual(sum(t.is_alive() for t, _ in self.server.workers.values()), 4)
            with patch.object(self.server, "process_request_thread", wraps=self.server.process_request_thread) as run:
                extras = [self.socket(b"GET /v1/device HTTP/1.0\r\n\r\n") for _ in range(5)]
                extras[-1].settimeout(.3)
                with self.assertRaises(TimeoutError):
                    extras[-1].recv(1)
                run.assert_not_called()
            release.set()
            self.assertEqual(request.result()[0], 401)
        for extra in extras:
            extra.settimeout(5)
            self.assertIn(b"401", extra.recv(100))
        self.assertEqual(waiting.result()[2]["Location"], "/")

    def until(self, ready):
        end = time.monotonic() + 8
        while not ready():
            self.assertLess(time.monotonic(), end)
            time.sleep(.01)

    def closed(self, client):
        client.settimeout(5)
        try:
            return client.recv(1) == b""
        except ConnectionResetError:
            return True

    def test_shipped_places_and_full_queue(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def page(site, handler, devices):
            release.wait(15)
            handler.answer(200, {})

        def device(*args):
            release.wait(15)

        visitor, phone = b"GET / HTTP/1.0\r\n\r\n", b"GET /v1/device HTTP/1.0\r\nAuthorization: Bearer " + b"x" * 43 + b"\r\n\r\n"
        busy = lambda: sum(t.is_alive() for t, _ in list(self.server.workers.values()))
        with patch.object(Website, "serve", page), patch.object(self.r, "device_by_token", side_effect=device):
            for _ in range(10):
                self.socket(visitor)
            self.until(lambda: busy() == 10)
            self.assertTrue(self.closed(self.socket(visitor)))
            for _ in range(2):
                self.socket(b"GET /v1/account HTTP/1.0\r\n\r\n")
            self.until(lambda: busy() == 12)
            self.assertTrue(self.closed(self.socket(b"GET /v1/account HTTP/1.0\r\n\r\n")))
            self.assertTrue(self.closed(self.socket(visitor)))
            for _ in range(4):
                self.socket(phone)
            self.until(lambda: busy() == 16)
            unfinished = [self.socket(b"GE") for _ in range(32)]
            self.until(lambda: len(self.server.pending) == 32)
            waiting = [self.socket(phone) for _ in range(32)]
            for client in unfinished:
                self.assertTrue(self.closed(client))  # an unfinished request makes room for a device
            for extra in (visitor, phone, b"GE"):
                self.assertTrue(self.closed(self.socket(extra)))
            self.assertEqual((busy(), len(self.server.pending)), (16, 32))
            release.set()
            for client in waiting:
                client.settimeout(10)
                self.assertIn(b" 401 ", client.recv(100))

    def test_total_receive_deadline(self):
        with patch("service.RECEIVE_SECONDS", 1):
            for first in (b"G", b"GET / HTTP/1.0\r\nX: ",
                          b"POST /v1/enroll HTTP/1.0\r\nContent-Length: 100\r\n\r\n{"):
                start = time.monotonic()
                client = self.socket(first)
                client.settimeout(.1)
                while time.monotonic() - start < 3:
                    try:
                        client.sendall(b" ")
                        client.recv(1)
                        break
                    except TimeoutError:
                        continue
                    except (BrokenPipeError, ConnectionResetError):
                        break
                elapsed = time.monotonic() - start
                self.assertGreaterEqual(elapsed, .9)
                self.assertLess(elapsed, 2.5)
        self.assertEqual(self.call("GET", "/v1/device")[0], 401)

    def test_provider_deadline_and_exchange_slots(self):
        listener = self.enterContext(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(8)
        self.enterContext(local_token_server(listener.getsockname()[1]))
        self.enterContext(patch("provider.EXCHANGES", threading.BoundedSemaphore(1)))
        pool = self.enterContext(ThreadPoolExecutor(1))
        start = time.monotonic()
        future = pool.submit(provider.post, "token", "text/plain", "trial")
        with listener.accept()[0] as upstream:
            upstream.settimeout(1)
            with upstream.makefile("rb") as stream:
                self.assertTrue(stream.readline().startswith(b"POST "))
                size = int(parse_headers(stream)["Content-Length"])
                self.assertEqual(len(stream.read(size)), size)
            upstream.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 500\r\n\r\n{")
            with self.assertRaises(ValueError):
                provider.post("token", "text/plain", "busy")
            while not future.done() and time.monotonic() - start < 8:
                try:
                    upstream.sendall(b" ")
                except OSError:
                    break
                time.sleep(.2)
            with self.assertRaises(TimeoutError):
                future.result(timeout=2)
            elapsed = time.monotonic() - start
            self.assertGreaterEqual(elapsed, 4.9)
            self.assertLess(elapsed, 7.5)
            self.assertTrue(self.closed(upstream))
        # The slot must be reusable even if resolution or connect never returns.
        for hook in ("socket.getaddrinfo", "socket.create_connection"):
            with local_token_server(1, f"{hook} = lambda *a, **kw: time.sleep(30)"), patch("provider.EXCHANGE_SECONDS", 2):
                start = time.monotonic()
                with self.assertRaises(TimeoutError):
                    provider.post("token", "text/plain", "trial")
                self.assertLess(time.monotonic() - start, 4)

    def test_only_outstanding_code_refs_for_each_person(self):
        parent = self.login()
        first, second = self.add(parent), self.add(parent)
        def issue(person):
            status, result, _ = self.api(parent, "POST", "/codes", {"person": person})
            self.assertEqual(status, 200)
            self.assertRegex(result["ref"], r"^[0-9a-f]{20}$")
            self.assertNotIn(result["ref"], digest(result["code"]).hex())
            return result

        def refs(cookie):
            return [[c["ref"] for c in p["codes"]] for p in self.api(cookie)[1]["people"]]

        a, b, c = issue(first), issue(first), issue(second)
        self.assertNotEqual(a["ref"], b["ref"])
        self.assertEqual(refs(parent), [[a["ref"], b["ref"]], [c["ref"]]])
        self.assertEqual(refs(self.login(True)), [[], []])
        self.r.enroll(a["code"], key(), "phone", "ios")
        self.assertEqual(refs(parent), [[b["ref"]], [c["ref"]]])
        self.now += 100
        self.assertEqual((a["left"], self.api(parent)[1]["people"][0]["codes"]), (900, [dict(ref=b["ref"], left=800)]))
        self.now = b["expires"]
        self.assertEqual(refs(parent), [[], []])

    def test_device_names_the_code_that_finished_joining(self):
        parent = self.login()
        person = self.add(parent)
        issue = lambda: self.api(parent, "POST", "/codes", {"person": person})[1]
        join = lambda code: self.call("POST", "/v1/enroll", body=dict(code=code, public_key=key(), name="phone", platform="ios"))
        devices = lambda: [d["ref"] for d in self.api(parent)[1]["people"][0]["devices"]]

        first, second, third = issue(), issue(), issue()
        seen = []
        with patch.object(self.devices.tunnel, "sync", side_effect=lambda peers: seen.append(devices())):
            self.assertEqual(join(first["code"].lower())[0], 200)
        self.assertEqual(seen, [[None]])  # not a success before the tunnel took it
        self.idle()  # the mark follows the answer
        self.assertEqual(devices(), [first["ref"]])
        self.devices.tunnel.broken = True
        self.assertEqual(join(second["code"])[0], 503)
        self.devices.tunnel.broken = False
        self.assertEqual(devices(), [first["ref"]])
        # The device is what matters: a mark that can't be written doesn't undo its joining.
        with patch.object(self.r, "record_joined", side_effect=sqlite3.OperationalError):
            self.assertEqual(join(third["code"])[0], 200)
            self.assertEqual(devices(), [first["ref"], None])
            self.idle()
        self.assertEqual(devices(), [first["ref"], None])
        # Joined by hand, or before accounts existed.
        self.r.enroll(self.r.make_code(person), key(), "old", "ios")
        self.assertEqual(devices(), [first["ref"], None, None])
        self.assertEqual(self.api(self.login(True))[1]["people"][0]["devices"], [])
        self.r.remove_device(1)
        self.assertEqual(self.r.read("SELECT * FROM joined"), [])

    def test_nothing_can_fail_silently_after_the_code_is_spent(self):
        parent = self.login()
        person = self.add(parent)
        issue = lambda: self.api(parent, "POST", "/codes", {"person": person})[1]
        # Without the server's own key only joining fails, and neither the code nor the device's key is spent.
        body = dict(code=issue()["code"], public_key=key(), name="phone", platform="ios")
        with patch.object(self.devices.tunnel, "public_key") as asked:
            for wrong in ("", "server", "A" * 43 + "=", RuntimeError()):
                asked.side_effect = [wrong]
                self.assertEqual(self.call("POST", "/v1/enroll", body=body)[:2], (503, {"error": "unavailable"}))
                self.assertEqual(self.api(parent)[0], 200)
                self.assertEqual(self.call("GET", "/v1/device")[0], 401)
        self.assertEqual(self.r.read("SELECT * FROM devices"), [])
        status, answer, _ = self.call("POST", "/v1/enroll", body=body)
        self.assertEqual((status, answer["server_public_key"]), (200, SERVER_KEY))
        # Once read, it isn't needed again.
        body |= dict(code=issue()["code"], public_key=key())
        with patch.object(self.devices.tunnel, "public_key", side_effect=RuntimeError):
            self.assertEqual(self.call("POST", "/v1/enroll", body=body)[0], 200)
        # An answer that can't be delivered leaves no device, no mark and no taken key.
        before = self.r.read("SELECT * FROM devices")
        body |= dict(code=issue()["code"], public_key=key())
        answers = []

        def cut(handler, status, *rest):
            answers.append(status)
            raise BrokenPipeError
        with patch.object(self.server.RequestHandlerClass, "answer", cut), redirect_stdout(io.StringIO()):
            with self.assertRaises((HTTPException, OSError)):
                self.call("POST", "/v1/enroll", body=body)
        self.assertEqual(answers, [200])
        self.assertEqual(self.r.read("SELECT * FROM devices"), before)
        self.assertEqual(self.devices.tunnel.peers, self.r.peers())
        self.assertEqual(self.call("POST", "/v1/enroll", body=body | dict(code=issue()["code"]))[0], 200)

    def test_body_size_boundary(self):
        cookie = self.login()
        for path, payload in (("/v1/account/people", {"name": "Child"}), ("/v1/enroll", {})):
            for size in (4095, 4096, 4097):
                if path == "/v1/enroll":
                    payload = dict(code=self.r.make_code(self.person), name="phone", public_key=key(), platform="ios")
                data = json.dumps(payload).encode().ljust(size)
                with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)) as conn:
                    conn.request("POST", path, data, {"Origin": self.public, "Cookie": cookie,
                                                     "Content-Type": "application/json"})
                    reply = conn.getresponse()
                    self.assertEqual(reply.status, 200 if size <= 4096 else 400, (path, size))
                    if size > 4096:
                        self.assertEqual(json.load(reply), {"error": "bad_request"})

    def test_full_browser_path(self):
        cookie = self.login()
        self.assertEqual(self.api(cookie, "POST", "/people", {"name": " "})[:2], (400, {"error": "bad_name"}))
        person = self.add(cookie)
        joined = self.enroll(cookie, person)
        auth = dict(Authorization="Bearer " + joined["token"])
        self.assertEqual(self.call("GET", "/v1/device", **auth)[1]["person"], "Child")
        device = dict(id=joined["device"], name="phone", platform="ios", joined=int(self.now), ref=ANY)
        self.assertEqual(self.api(cookie)[1]["people"], [
            dict(id=person, name="Child", level="high", leave="approval", devices=[device], codes=[])])
        self.devices.tunnel.connected.add(self.r.peers()[0][0])
        self.assertEqual(self.call("DELETE", "/v1/device", **auth)[:2], (403, {"error": "needs_approval"}))
        self.assertEqual(self.api(cookie, "DELETE", "/devices/" + str(device["id"]))[1], {"removed": True})
        self.assertEqual(self.devices.tunnel.peers, [])
        self.assertEqual(self.call("GET", "/v1/device", **auth)[0], 401)
        status, body, headers = self.api(cookie, "DELETE", "/session")
        self.assertEqual((status, body), (200, {"signed_out": True}))
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(self.api(cookie)[:2], (401, {"error": "signed_out"}))

    def test_change_leave_for_one_person(self):
        self.devices.tunnel = TrialTunnel(None)
        cookie = self.login()
        person = self.add(cookie)
        self.add(cookie)
        joined = self.enroll(cookie, person)
        auth = dict(Authorization="Bearer " + joined["token"])
        self.idle()
        self.assertEqual(len(self.r.read("SELECT * FROM joined")), 1)
        self.assertEqual(self.call("DELETE", "/v1/device", **auth)[:2], (403, {"error": "needs_approval"}))
        for leave in ("free", "approval", "approval", "free", "free"):
            self.assertEqual(self.api(cookie, "PUT", f"/people/{person}", {"leave": leave})[:2], (200, {}))
            self.assertEqual([p["leave"] for p in self.api(cookie)[1]["people"]], [leave, "approval"])
            self.assertEqual(self.call("GET", "/v1/device", **auth)[1]["leave"], leave)
            if leave == "approval":
                self.assertEqual(self.call("DELETE", "/v1/device", **auth)[:2], (403, {"error": "needs_approval"}))
        self.assertEqual(self.call("DELETE", "/v1/device", **auth)[:2], (200, {"removed": True}))
        self.assertEqual(self.r.read("SELECT * FROM joined"), [])
        self.assertEqual(self.devices.tunnel.peers, [])

    def test_leave_requires_exact_person_and_rule(self):
        cookie = self.login()
        path = f"/people/{self.add(cookie)}"
        for body in ({}, [], None, "free", {"free": True}, {"leave": "free", "id": 1},
                     *({"leave": v} for v in (True, 1, None, [], {}, "Free", "free ", "yes", ""))):
            self.assertEqual(self.api(cookie, "PUT", path, body)[:2], (400, {"error": "bad_request"}))
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)) as conn:
            conn.request("PUT", "/v1/account" + path, b'{"leave":"approval","leave":"free"}',
                         {"Origin": self.public, "Cookie": cookie, "Content-Type": "application/json"})
            reply = conn.getresponse()
            self.assertEqual((reply.status, json.load(reply)), (400, {"error": "bad_request"}))
        for bad in ("/people", "/people/0", "/people/01", "/people/-1", "/people/999", "/people/9223372036854775808",
                    path + "/", path + "?x", path + "/2", "/devices/1"):
            self.assertEqual(self.api(cookie, "PUT", bad, {"leave": "free"})[:2], (404, {"error": "not_found"}))
        for method in ("GET", "POST", "DELETE"):
            self.assertEqual(self.api(cookie, method, path, {"leave": "free"})[:2], (404, {"error": "not_found"}))
        self.assertEqual(self.api(cookie)[1]["people"][0]["leave"], "approval")

    def test_device_session_permissions_and_one_code_under_race(self):
        ordinary = self.login()
        person = self.add(ordinary)
        device = self.enroll(ordinary, person)["device"]
        limited = self.login(True)
        self.assertEqual(self.api(limited)[1]["people"], [dict(id=person, name="Child", level="high", devices=[], codes=[])])
        self.assertEqual(self.api(limited, "PUT", f"/people/{person}", {"leave": "free"})[:2], (403, {"error": "not_allowed"}))
        for path in (f"/devices/{device}", "/sessions"):
            self.assertEqual(self.api(limited, "DELETE", path)[:2], (403, {"error": "not_allowed"}))
        self.assertEqual(self.api(ordinary)[1]["people"][0]["devices"][0]["id"], device)
        new = self.add(limited)
        self.assertEqual([p["leave"] for p in self.api(ordinary)[1]["people"]], ["approval", "approval"])
        self.assertEqual(self.api(limited, "POST", "/codes", {"person": self.person})[0], 404)
        results = together(lambda p: self.api(limited, "POST", "/codes", {"person": p}), [new, person])
        self.assertEqual(sorted(result[0] for result in results), [200, 401])
        self.assertIn("Max-Age=0", next(h["Set-Cookie"] for status, _, h in results if status == 200))
        self.assertEqual(self.r.read("SELECT count(*) FROM codes"), [(1,)])
        self.assertEqual(self.api(limited, "POST", "/codes", {"person": person})[0], 401)
        self.assertEqual(self.api(limited)[0], 401)
        self.assertEqual(self.api(ordinary)[0], 200)
        self.assertEqual(self.api(self.login(True), "DELETE", "/session")[0], 200)

    def test_no_cross_family_access_or_cookie_as_bearer(self):
        first, limited = self.login(), self.login(True)
        person = self.add(first)
        joined = self.enroll(first, person)
        with patch.object(self.provider, "exchange", return_value=("trial", "second")):
            second = self.login()
            other = self.login(True)
        self.assertEqual(self.api(second)[1]["people"], [])
        for cookie in second, other:
            self.assertEqual(self.api(cookie, "POST", "/codes", {"person": person})[:2], (404, {"error": "not_found"}))
        self.assertEqual(self.api(second, "DELETE", "/devices/" + str(joined["device"]))[:2],
                         (404, {"error": "not_found"}))
        self.assertEqual(self.api(second, "PUT", f"/people/{person}", {"leave": "free"})[:2], (404, {"error": "not_found"}))
        self.assertEqual(self.api(first)[1]["people"][0]["leave"], "approval")
        self.assertEqual(self.api(second, "POST", "/people", {"name": "X", "customer": 2})[0], 400)
        self.add(second)
        self.assertEqual(len(self.api(first)[1]["people"]), 1)
        auth = {"Authorization": "Bearer " + first.split("=")[1]}
        for method, path, body in (("GET", "", None), ("POST", "/codes", {"person": person}),
                                    ("PUT", f"/people/{person}", {"leave": "free"}),
                                    ("POST", "/people", {"name": "X"}), ("DELETE", "/devices/1", None),
                                    ("DELETE", "/session", None), ("DELETE", "/sessions", None)):
            self.assertEqual(self.api(None, method, path, body, **auth)[0], 401)
        self.assertEqual(self.api("", "POST", "/session", {})[0], 404)
        self.assertEqual(self.call("GET", "/v1/device", **auth)[0], 401)
        self.assertEqual(self.api(second, "DELETE", "/session")[0], 200)
        self.assertEqual(self.api(other)[0], 200)
        self.assertEqual(self.api(first, "DELETE", "/sessions")[0], 200)
        for old in first, limited:
            self.assertEqual(self.api(old)[0], 401)
        self.assertEqual(self.api(other)[0], 200)
        self.assertIsNotNone(self.r.device_by_token(joined["token"]))

    def owner(self):
        cookie = self.login()
        self.store.owner(next(self.store.listing())[1])
        self.store.signups = "invited"
        return cookie

    def answer(self, cookie, key, approve=True, **headers):
        return self.api(cookie, "POST", f"/requests/{key}", {"approve": approve}, **headers)[:2]

    def test_last_waiting_place(self):
        owner = self.owner()
        with self.store.transaction() as (db, now):
            db.executemany("INSERT INTO waiting(provider,subject,number,asked) VALUES('trial',?,?,?)",
                           [(str(i), 1000 + i, now) for i in range(255)])
        self.now += 1
        results = together(lambda subject: self.store.signin("trial", subject, False), ["one", "two"])
        self.assertEqual(results.count(None), 1)
        with patch.object(self.provider, "exchange", return_value=("trial", "late")):
            self.assertEqual(self.call("GET", *self.start())[2]["Location"], "/?error=not_invited")
        self.assertEqual(self.store.signin("trial", "0", True), 1000)
        requests = self.api(owner)[1]["requests"]
        self.assertEqual(len(requests), 256)
        self.assertEqual(len({row["number"] for row in requests}), 256)
        self.assertEqual(requests[0], dict(id=1, number=1000, asked=1000))
        self.now = 1000 + 30 * 86400
        self.assertIn(self.store.signin("trial", "late", False), range(1000, 10000))
        self.assertEqual([row[1] for row in self.store.listing() if row[0] == "waiting"], [256, 257])

    def test_owner_requests_and_late_buttons(self):
        owner = self.owner()
        self.add(owner)
        self.assertEqual(self.api(owner)[1]["requests"], [])
        with patch("accounts.secrets.randbelow", return_value=3821):
            self.assertEqual(self.store.signin("trial", "new", False), 4821)
            self.assertEqual(self.api(owner)[1]["requests"], [dict(id=1, number=4821, asked=1000)])
            self.assertEqual(self.answer(owner, 4821), (404, {"error": "not_found"}))
            self.assertEqual(self.answer(owner, 1, False), (200, {"approved": False}))
            self.assertEqual(self.api(owner)[1]["requests"], [])
            self.assertEqual(self.store.signin("trial", "new", True), 4821)
        self.assertEqual(self.answer(owner, 1), (404, {"error": "not_found"}))
        self.assertEqual(self.api(owner)[1]["requests"], [dict(id=2, number=4821, asked=1000)])
        self.assertEqual(self.answer(owner, 2), (200, {"approved": True}))
        self.assertEqual(self.answer(owner, 2, False), (404, {"error": "not_found"}))
        with patch.object(self.provider, "exchange", return_value=("trial", "new")):
            new = self.login()
        self.assertEqual(self.api(new)[:2], (200, {"people": [], "fresh": 600}))
        self.assertEqual(len(self.api(owner)[1]["people"]), 1)
        self.assertEqual(self.api(owner)[1]["requests"], [])
        self.assertEqual([row[0] for row in self.store.listing()], ["customer", "customer"])

    def test_only_ordinary_owner_and_exact_json(self):
        with patch.object(self.provider, "exchange", return_value=("trial", "other")):
            other = self.login()
        device = self.login(True)
        before = [self.api(cookie, raw=True)[:2] for cookie in (other, device)]
        owner = self.login()
        self.store.owner(list(self.store.listing())[1][1])
        self.store.signups = "invited"
        self.store.signin("trial", "waiting", False)
        self.assertEqual([self.api(cookie, raw=True)[:2] for cookie in (other, device)], before)
        unknown = self.api(owner, "POST", "/unknown", {}, raw=True)[:2]
        self.assertEqual(unknown, (404, b'{"error": "not_found"}'))
        for cookie in ("", SESSION + "=" + secret(), owner + "; " + owner, device, other):
            for body, origin in (({"approve": True}, self.public), ({}, PUBLIC)):
                self.assertEqual(self.api(cookie, "POST", "/requests/1", body, raw=True, Origin=origin)[:2], unknown)
        for path in ("/owner", "/requests/0", "/requests/01", "/requests/-1", "/requests/1/",
                     "/requests/9223372036854775808", "/requests/1?approve=true"):
            self.assertEqual(self.api(owner, "POST", path, {"approve": True}, raw=True)[:2], unknown)
        for method in ("GET", "DELETE"):
            self.assertEqual(self.api(owner, method, "/requests/1", raw=True)[:2], unknown)
        for origin in ("", "null", PUBLIC, self.public + "/"):
            self.assertEqual(self.answer(owner, 1, Origin=origin), (403, {"error": "bad_origin"}))
        self.assertEqual(self.answer(owner, 1, **{"Content-Type": "text/plain"}), (400, {"error": "bad_request"}))
        for body in ({}, {"approve": True, "id": 1}, {"owner": True}, [], None,
                     *({"approve": v} for v in (0, 1, None, "true", [], {}))):
            self.assertEqual(self.api(owner, "POST", "/requests/1", body)[:2], (400, {"error": "bad_request"}))
        self.assertEqual(self.answer(owner, 1), (200, {"approved": True}))

    def test_freshness_is_per_session_and_requests_expire(self):
        first = self.owner()
        self.store.signin("trial", "one", False)
        self.store.signin("trial", "two", False)
        self.now += 600
        self.assertEqual(self.answer(first, 1, False), (200, {"approved": False}))
        second = self.login()
        self.now += 1
        self.assertEqual(len(self.api(first)[1]["requests"]), 1)
        for decision in (True, False):
            self.assertEqual(self.answer(first, 2, decision), (403, {"error": "sign_in_again"}))
        self.assertEqual(self.answer(second, 2), (200, {"approved": True}))
        self.store.signin("trial", "three", False)
        self.now += 30 * 86400
        self.assertEqual(self.answer(second, 3), (404, {"error": "not_found"}))
        fresh = self.login()
        self.assertEqual(self.api(fresh)[1]["requests"], [])
        self.assertEqual(self.answer(fresh, 3), (404, {"error": "not_found"}))
        self.assertEqual(len(list(self.store.listing())), 2)

    def test_failed_family_insert_keeps_request(self):
        owner = self.owner()
        self.store.signin("trial", "new", False)
        before = self.api(owner)[1]
        with self.store.transaction(attach=True) as (db, _):
            db.execute("CREATE TRIGGER registry.fail BEFORE INSERT ON customers BEGIN SELECT RAISE(ABORT,'full'); END")
        self.assertEqual(self.answer(owner, 1), (503, {"error": "unavailable"}))
        self.assertEqual(self.api(owner)[1], before)
        self.assertEqual([row[0] for row in self.store.listing()], ["waiting", "customer"])
        with self.store.transaction(attach=True) as (db, _):
            db.execute("DROP TRIGGER registry.fail")
        self.assertEqual(self.answer(owner, 1), (200, {"approved": True}))

    def test_two_sessions_race_to_approve(self):
        cookies = self.owner(), self.login()
        self.store.signin("trial", "new", False)
        replies = together(lambda cookie: self.answer(cookie, 1), cookies)
        self.assertCountEqual(replies, [(200, {"approved": True}), (404, {"error": "not_found"})])
        self.assertEqual([row[0] for row in self.store.listing()], ["customer", "customer"])
        self.assertEqual(self.api(cookies[1])[1]["requests"], [])

    def test_owner_changes_while_reading_request(self):
        first = self.owner()
        first_id = next(self.store.listing())[1]
        self.store.signin("trial", "other", False)
        other_id = self.store.approve(1)
        with patch.object(self.provider, "exchange", return_value=("trial", "other")):
            other = self.login()
        self.store.signin("trial", "waiting", False)
        handler = self.server.RequestHandlerClass
        read = handler.body

        def during(change):
            def body(request, **kwargs):
                change()
                return read(request, **kwargs)
            with patch.object(handler, "body", body):
                return self.answer(first, 2)

        self.assertEqual(during(lambda: self.store.owner(None)), (404, {"error": "not_found"}))
        self.store.owner(first_id)
        self.assertEqual(during(lambda: self.store.owner(other_id)), (404, {"error": "not_found"}))
        self.assertNotIn("requests", self.api(first)[1])
        self.assertEqual(together(lambda c: self.answer(c, 2), [first, other]),
                         [(404, {"error": "not_found"}), (200, {"approved": True})])

    def test_approval_during_provider_deletion(self):
        owner = self.owner()
        self.store.signin("trial", "gone", False)
        self.store.signin("trial", "racing", False)

        def gone(subjects):
            self.assertIn("racing", subjects)
            self.assertEqual(self.answer(owner, 2), (200, {"approved": True}))
            return ["gone", "racing"]

        with patch.object(self.provider, "gone", side_effect=gone):
            self.web.follow_provider()
        self.assertEqual(self.answer(owner, 1), (404, {"error": "not_found"}))
        self.assertEqual(self.api(owner)[1]["requests"], [])
        self.assertEqual([row[0] for row in self.store.listing()], ["customer", "customer"])
        with patch.object(self.provider, "gone", side_effect=lambda batch: ["racing"] if "racing" in batch else []):
            self.web.follow_provider()
        self.assertEqual([row[0] for row in self.store.listing()], ["customer", "closed"])

    def test_origin_and_json_for_every_change(self):
        cookie = self.login()
        for method, path in (("POST", "/people"), ("POST", "/codes"), ("DELETE", "/devices/1"),
                             ("PUT", "/people/1"), ("DELETE", "/session"), ("DELETE", "/sessions")):
            for origin in ("", "null", PUBLIC, self.public + "/"):
                self.assertEqual(self.api(cookie, method, path, {}, Origin=origin)[:2], (403, {"error": "bad_origin"}))
            self.assertEqual(self.api(cookie, method, path, {}, **{"Content-Type": "text/plain"})[0], 400)
        self.assertEqual(self.api(cookie + "; " + cookie)[0], 401)
        for person in (True, "1", 2**64, None, []):
            self.assertEqual(self.api(cookie, "POST", "/codes", {"person": person})[0], 400)

    def test_login_binding_replay_failure_and_cancellation(self):
        path, cookie = self.start()
        for bad in ("", LOGIN + "=" + secret(), cookie + "; " + cookie):
            self.assertEqual(self.call("GET", path, bad)[2]["Location"], "/?error=failed")
        self.assertEqual(self.call("GET", path, cookie)[2]["Location"], "/")
        self.assertEqual(self.call("GET", path, cookie)[2]["Location"], "/?error=failed")
        path, cookie = self.start()
        self.now += 600
        self.assertEqual(self.call("GET", path, cookie)[2]["Location"], "/?error=failed")
        path, cookie = self.start()
        self.assertEqual(self.call("GET", path.replace("iss=", "iss=x"), cookie)[2]["Location"], "/?error=failed")
        path, cookie = self.start(True)
        cancelled = path.split("&code=")[0] + "&error=access_denied"
        self.assertEqual(self.call("GET", cancelled, cookie)[2]["Location"], "/connect?error=cancelled")
        path, cookie = self.start(True)
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            with patch.object(self.provider, "exchange", side_effect=TimeoutError("private details")):
                self.assertEqual(self.call("GET", path, cookie)[2]["Location"], "/connect?error=failed")
        self.assertEqual(out.getvalue() + err.getvalue(), "")
        self.assertEqual(self.call("GET", path, cookie)[2]["Location"], "/?error=failed")
        self.store.signups = "invited"
        with patch.object(self.provider, "exchange", return_value=("trial", "unknown")):
            for device, destination in ((True, "/connect"), (False, "/")):
                reply = self.call("GET", *self.start(device))[2]
                self.assertEqual(reply["Location"], destination + "?error=not_invited")
                _, given = reply.get_all("Set-Cookie")
                self.assertRegex(given, "^__Host-pureline-request=[1-9][0-9]{3}; Path=/; Secure; SameSite=Strict; Max-Age=600$")
                if device:
                    number = given
                self.assertEqual(given, number)
            with patch("accounts.MAX_WAITING", 1), patch.object(self.provider, "exchange", return_value=("trial", "another")):
                reply = self.call("GET", *self.start())[2]
                self.assertEqual(reply["Location"], "/?error=not_invited")
                self.assertIn("__Host-pureline-request=; ", reply.get_all("Set-Cookie")[1])

    def test_session_expiry_cannot_slide(self):
        ordinary, limited = self.login(), self.login(True)
        self.now += 599
        self.add(limited)
        self.now += 1
        self.assertEqual(self.api(limited)[0], 401)
        self.now += 30 * 86400 - 601
        self.assertEqual(self.api(ordinary)[0], 200)
        self.now += 1
        self.assertEqual(self.api(ordinary)[0], 401)

    def test_rate_limits(self):
        with patch("account_http.time.monotonic", return_value=600) as clock:
            cookie = self.login()
            person = self.add(cookie)
            for _ in range(11):
                self.start()
            self.assertEqual(self.call("GET", "/account/signin")[0], 429)
            for _ in range(30):
                self.assertEqual(self.api(cookie, "POST", "/codes", {"person": person})[0], 200)
            self.assertEqual(self.api(cookie, "POST", "/codes", {"person": person})[:2], (429, {"error": "slow_down"}))
            clock.return_value += 60
            self.start()

    def test_static_allowlist_and_off(self):
        for route, name in account_http.FILES.items():
            (self.site / name).write_text(name)
            status, data, headers = self.call("GET", route if route == "/app.js" else route + "?error=failed")
            self.assertEqual((status, data), (200, name.encode()))
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            csp = headers["Content-Security-Policy"]
            self.assertIn("default-src 'none'", csp)
            self.assertNotIn("unsafe", csp)
        (self.site / "qr.js").unlink()
        (self.site / "qr.js").symlink_to(self.db)
        for path in ("/qr.js", "//account.js", "/%2e%2e/service.py", "/../service.py", "/index.html",
                     "/account.js/..", "/join.js%00", "/connect.html", "/account/../account.js", "/site/account.css",
                     "/app.html", "/app?ticket=x", "/app.js?x", "/app?error=other"):
            self.assertEqual(self.call("GET", path)[0], 404)
        headers = self.api("")[2]
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        for path in ("/v1/device", "/v1/apps", "/other"):
            headers = self.call("GET", path)[2]
            self.assertNotIn("Referrer-Policy", headers)
            self.assertNotIn("X-Content-Type-Options", headers)
        self.server.RequestHandlerClass = handler_for(self.devices)
        for path in (*account_http.FILES, "/account/signin", "/account/callback", "/v1/account", "/v1/account/people",
                     "/v1/account/requests/1", "/v1/account/token", "/v1/account/ticket",
                     "/v1/account/people/1/apps", "/v1/account/people/1/apps/telegram"):
            for method in "GET", "POST", "DELETE", "PUT":
                status, body, headers = self.call(method, path)
                expected = (400, "bad_request") if method == "POST" else (404, "refused")
                self.assertEqual((status, body), (expected[0], {"error": expected[1]}))
                self.assertEqual(list(headers), ["Server", "Date", "Content-Type", "Cache-Control", "Content-Length"])

    def test_accounts_off_request_replies_match_v21(self):
        ref = V21 + ":server/pureline-devices/service.py"
        source = subprocess.check_output(["git", "show", ref], cwd=Path(__file__).parent)
        old = {"__name__": "v21"}
        exec(compile(source, ref, "exec"), old)

        def replies(factory):
            self.server.RequestHandlerClass = factory(self.devices)
            results = []
            for method in ("GET", "POST", "PUT", "DELETE"):
                for path in ("/v1/account", "/v1/account/people/1", "/v1/account/requests/1", "/account/callback?error=not_invited"):
                    status, raw, headers = self.call(method, path, body={"approve": True}, raw=True)
                    del headers["Date"]
                    results.append((status, raw, headers.items()))
            return results

        self.assertEqual(replies(handler_for), replies(old["handler_for"]))

    def test_configuration_and_no_app_redirect(self):
        options = dict(public=PUBLIC, accounts_db=self.store.path, client_id=CLIENT, public_key=KEY, signups="invited")
        for field in ("public", "accounts_db", "client_id"):
            self.assertIsNone(configured(SimpleNamespace(**(options | {field: None})), self.r))
        with self.assertRaisesRegex(ValueError, "--public-key"):
            configured(SimpleNamespace(**(options | {"public_key": None})), self.r)
        for bad in ("http://example.org", "http://127.0.0.1.evil:1", "https://join.example/path", self.public):
            with self.assertRaises(ValueError):
                configured(SimpleNamespace(**(options | {"public": bad})), self.r)
        for bad in (PUBLIC, "http://127.0.0.1.evil:1", "http://0.0.0.0:1", "http://127.0.0.1:1@evil.org"):
            with self.assertRaisesRegex(ValueError, "loopback"):
                StandIn(bad)
        for query in ("app=ios", "app=loopback&port=1234", "for=device&for=device", "for=other"):
            self.assertEqual(self.call("GET", "/account/signin?" + query)[0], 400)

    def test_failed_code_insert_does_not_spend_session(self):
        token = self.login(True)
        person = self.add(token)
        # Fail after the registry insert, while consuming the device session in the other file.
        with self.store.transaction() as (db, _):
            db.execute("CREATE TRIGGER fail BEFORE DELETE ON sessions BEGIN SELECT RAISE(ABORT,'busy'); END")
        self.assertEqual(self.api(token, "POST", "/codes", {"person": person})[0], 503)
        self.assertEqual(self.r.read("SELECT count(*) FROM codes"), [(0,)])
        with self.store.transaction() as (db, _):
            db.execute("DROP TRIGGER fail")
        self.assertEqual(self.api(token, "POST", "/codes", {"person": person})[0], 200)

    def test_disabled_session_and_fresh_login(self):
        token = self.login()
        self.store.disable(list(self.store.listing())[0][1])
        self.assertEqual(self.api(token)[0], 401)
        self.assertEqual(self.call("GET", *self.start())[2]["Location"], "/?error=not_invited")

    def test_configured_provider_does_not_persist_tokens(self):
        options = SimpleNamespace(public=PUBLIC, accounts_db=self.store.path, client_id=CLIENT,
                                  public_key=KEY, signups="open")
        web = configured(options, self.r)
        self.server.RequestHandlerClass = handler_for(self.devices, web)
        start, login = self.start()
        code = secret()
        now = int(time.time())
        claims = dict(iss=provider.ISSUER, aud=provider.RESOURCE, scope=provider.SCOPE,
                      client_id=CLIENT, sub=SUBJECT, iat=now, exp=now + 900)
        access = signed(claims)
        callback = f"/account/callback?code={code}&state={params(start)['state']}&iss={provider.ISSUER}"
        response = dict(token_type="Bearer", access_token=access, scope=provider.SCOPE, expires_in=900)
        with patch("provider.post", return_value=response) as post:
            self.assertEqual(self.call("GET", callback, login)[2]["Location"], "/")
        self.assertEqual(post.call_count, 1)
        for value in (access, code):
            for path in (self.store.path, self.db):
                self.assertNotIn(value.encode(), path.read_bytes())


    @unittest.skipUnless(os.environ.get("ITORAH_CHECKOUT"), "set ITORAH_CHECKOUT for the real iTorah loopback test")
    def test_itorah_loopback(self):
        checkout = Path(os.environ["ITORAH_CHECKOUT"]).expanduser().resolve(strict=True)
        with patch.object(sys, "path", [str(checkout), *sys.path]), patch.object(sys, "dont_write_bytecode", True):
            import server as itorah
            import token_auth
        self.assertEqual(Path(itorah.__file__).resolve(), checkout / "server.py")
        self.assertEqual(Path(token_auth.__file__).resolve(), checkout / "token_auth.py")
        urls = token_auth.service_urls("pureline")
        self.assertEqual((urls["issuer"], urls["resource"], urls["scope"]),
                         (provider.ISSUER, provider.RESOURCE, provider.SCOPE))
        self.assertTrue(all(provider.SUBJECT.fullmatch(owner) for owner in token_auth.OWNER_SUBJECTS))
        for prefix in ("itorah-account:", "itorah-customer:", "transit-customer:"):
            subject = prefix + secret()
            self.assertTrue(token_auth.CUSTOMER_SUBJECT.fullmatch(subject) and provider.SUBJECT.fullmatch(subject))

        now = int(time.time())
        path = self.db.with_name("itorah.sqlite3")
        client = itorah.Store(path).register_pureline(PUBLIC + "/account/callback", now)
        oauth = JoinServer(("127.0.0.1", 0), itorah.Handler)
        self.addCleanup(oauth.server_close)
        with patch.dict(os.environ, ITORAH_PURELINE_CLIENT=client):
            oauth.store = itorah.Store(path)
        oauth.key = Ed25519PrivateKey.generate()
        public_key = self.db.with_name("test.pem")
        public_key.write_bytes(oauth.key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
        threading.Thread(target=oauth.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(oauth.shutdown)
        identity = oauth.store.customer_credentials("trial@example.invalid", "FixtureOnlyPassword", "signup", "local", now)
        with closing(oauth.store.connect()) as db, db:
            oauth.store.record_customer(db, identity)
        subject = identity[0]
        fresh = oauth.store.create_customer_session(subject, "trial-parent", now, fresh=True)
        options = SimpleNamespace(public=PUBLIC, accounts_db=self.store.path, client_id=client,
                                  public_key=public_key, signups="open")
        web = configured(options, self.r)
        self.server.RequestHandlerClass = handler_for(self.devices, web)

        def visit(method, path, form=None, expected=303, origin=token_auth.PUBLIC):
            # iTorah chooses the host of its sign-in page, so stay on the one it answered with.
            headers = {"Cookie": itorah.USER_COOKIE + "=" + fresh, "Origin": origin,
                       "X-Forwarded-Host": urlsplit(origin).netloc,
                       "Content-Type": "application/x-www-form-urlencoded"}
            with closing(HTTPConnection("127.0.0.1", oauth.server_port, timeout=5)) as connection:
                connection.request(method, path, form, headers)
                reply = connection.getresponse()
                reply.read()
                self.assertEqual(reply.status, expected)
                return urlsplit(reply.headers.get("Location", ""))

        def approve(authorize, cookie, destination):
            self.assertTrue(authorize.startswith(provider.ISSUER + "/authorize?"))
            approval = visit("GET", authorize.removeprefix(token_auth.PUBLIC))
            self.assertEqual(approval.path, itorah.UNIFIED_APPROVAL_PATH)
            origin = approval.scheme + "://" + approval.netloc
            visit("GET", approval.path + "?" + approval.query, expected=200, origin=origin)
            callback = visit("POST", approval.path, approval.query + "&decision=approve", origin=origin)
            self.assertEqual(callback._replace(query="").geturl(), PUBLIC + "/account/callback")
            with local_token_server(oauth.server_port):
                status, _, headers = self.call("GET", callback.path + "?" + callback.query, cookie)
            self.assertTrue(status == 303 and headers["Location"] == destination)
            return headers.get_all("Set-Cookie")[-1].split(";")[0]

        session = approve(*self.start(), "/")
        verifier = secret()
        proof = provider.challenge(verifier)
        _, _, start = self.call("GET", "/account/signin?for=app&challenge=" + proof)
        self.assertTrue(proof not in start["Location"])
        handoff = approve(start["Location"], start["Set-Cookie"].split(";")[0], "/app")
        ticket = self.api(handoff, "POST", "/ticket", self.confirmation(handoff), Origin=PUBLIC)[1]["ticket"]
        token = self.exchange(ticket, verifier)[1]["token"]
        status, answer, _ = self.api(session)
        self.assertEqual((status, answer["people"]), (200, []))
        self.assertEqual(self.app(token), (status, answer))
        with self.store.transaction() as (db, _):
            self.assertIsNotNone(db.execute("SELECT 1 FROM identities WHERE provider='itorah' AND subject=?",
                                            (subject,)).fetchone())

        with local_token_server(oauth.server_port):
            web.follow_provider()
            self.assertEqual(self.api(session)[0], 200)
            self.assertEqual(self.api(session, "POST", "/people", {"name": "Child"}, Origin=PUBLIC)[0], 200)
            self.assertEqual(self.app(token)[1]["people"][0]["name"], "Child")
            oauth.store.delete_account(None, fresh, now)
            with patch.object(oauth.store, "pureline_client", None), self.assertRaises(ValueError):
                web.follow_provider()  # the older iTorah release answers 404
            self.assertEqual(self.api(session)[0], 200)
            web.follow_provider()
        self.assertEqual(self.api(session)[0], 401)
        self.assertEqual(self.app(token)[0], 401)
        self.assertEqual([row[0] for row in self.store.listing()], ["closed"])


class RoutingTest(unittest.TestCase):
    def test_new_admission_paths_and_complete_bodies(self):
        def ready(line, body=b"{}", enabled=True):
            receiver, sender = socket.socketpair()
            with receiver, sender:
                sender.sendall(line.encode() + b" HTTP/1.1\r\nContent-Length: 2\r\n\r\n" + body)
                return ready_device(receiver, enabled)

        allowed = {"GET /app", "GET /app.js", "GET /app?error=not_invited", "POST /v1/account/ticket",
                   "GET /v1/account", "GET /v1/account/ticket", "DELETE /v1/account/ticket", "DELETE /v1/account/session",
                   "PUT /v1/account/people/12", "POST /v1/account/token", "GET /v1/account/people/12/apps", "PUT /v1/account/people/12/apps/telegram"}
        for route in allowed:
            self.assertTrue(ready(route))
            self.assertIsNone(ready(route, b"{"))
            self.assertFalse(ready(route, enabled=False))
            for method in ("GET", "DELETE", "PUT", "POST"):
                line = method + " " + route.split()[1]
                if line not in allowed:
                    self.assertFalse(ready(line))
        for bad in ("GET /app/", "GET /app.js/other", "POST /v1/account/ticket/", "POST /v1/account/token?x",
                    "GET /v1/account/people/01/apps", "PUT /v1/account/people/1/apps/a/b", "PUT /v1/account/people/1/apps/-"):
            self.assertFalse(ready(bad))

    def test_open_join_transaction(self):
        source = Path(__file__).resolve().parents[2] / "deploy/pureline-devices-join"
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        live = root / "Caddyfile"
        script = root / "open_join.sh"
        original = (source / script.name).read_text()
        target = "/pds/caddy/etc/caddy/Caddyfile"
        self.assertEqual(original.count(target), 1)
        script.write_text(original.replace(target, str(live)))
        for block in source.glob("Caddyfile*.block"):
            (root / block.name).write_bytes(block.read_bytes())
        prefix, suffix = b"a.test {}\r\n", b"b.test {}\n"
        old = prefix + (root / "Caddyfile.block").read_bytes() + suffix
        new = prefix + (root / "Caddyfile.accounts.block").read_bytes() + suffix
        docker = root / "docker"
        docker.write_text("""#!/bin/bash
set -eu
if [[ $2 == -i ]]; then
    [[ $5 == validate && $7 == - ]]
    cat >validated
    cp Caddyfile during
    if [[ $FAIL == edit-before ]]; then echo edit >>Caddyfile; fi
    [[ $FAIL != validate ]]
else
    [[ $4 == reload && $6 == /etc/caddy/Caddyfile ]]
    cp Caddyfile reload-$(wc -l <calls)
    echo reload >>calls
    if [[ $FAIL == edit-after ]]; then echo edit >>Caddyfile; exit 1; fi
    [[ $FAIL != recovery && ( $FAIL != reload || $(wc -l <calls) == 2 ) ]]
fi
""")
        docker.chmod(0o700)

        def run(before, args, fail, after, reloads, message=b""):
            live.write_bytes(before)
            inode = live.stat().st_ino
            (root / "calls").write_bytes(b"")
            result = subprocess.run(["bash", script, *args], cwd=root, capture_output=True,
                                    env=dict(os.environ, PATH=f"{root}:/usr/bin:/bin", FAIL=fail))
            self.assertEqual(result.returncode == 0, not fail, result.stderr)
            self.assertIn(message, result.stderr)
            self.assertEqual(live.stat().st_ino, inode)
            self.assertEqual(live.read_bytes(), after)
            self.assertEqual((root / "calls").read_bytes(), b"reload\n" * len(reloads))
            for i, data in enumerate(reloads):
                self.assertEqual((root / f"reload-{i}").read_bytes(), data)
            if fail not in ("locked", "args", "markers"):
                self.assertEqual((root / "during").read_bytes(), before)
                self.assertEqual((root / "validated").read_bytes(), new if args else old)

        run(new, [], "", old, [old])
        run(old, ["accounts"], "", new, [new])
        run(old, ["account"], "args", old, [], b"usage")
        run(old + old, [], "markers", old + old, [], b"ambiguous")
        run(old, ["accounts"], "validate", old, [old], b"verified and reloaded")
        run(old, ["accounts"], "reload", old, [new, old], b"verified and reloaded")
        run(old, ["accounts"], "recovery", old, [new, old], b"RECOVERY FAILED")
        run(old, ["accounts"], "edit-before", old + b"edit\n", [], b"refusing")
        run(old, ["accounts"], "edit-after", new + b"edit\n", [new], b"refusing")
        with live.open() as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            run(old, ["accounts"], "locked", old, [], b"locked")

    def test_exact_proxy_routes_and_staging(self):
        root = Path(__file__).resolve().parents[2]
        folder = root / "deploy/pureline-devices-join"
        original = subprocess.check_output(["git", "show", V21 + ":deploy/pureline-devices-join/Caddyfile.block"])
        self.assertEqual((folder / "Caddyfile.block").read_bytes(), original)
        block = (folder / "Caddyfile.accounts.block").read_text()
        device = original.decode().split("@device expression")[1].split("\n\thandle {")[0]
        self.assertIn("@device expression" + device, block)
        self.assertIn("log_skip", block)
        self.assertRegex(block, r"handle_errors\s*\{\s*respond ")
        self.assertIn("header_up X-Real-IP {remote_host}", block)
        route = next(line for line in block.splitlines() if "@account expression" in line)
        paths = set(account_http.FILES) | {"/account/signin", "/account/callback", "/v1/account"}
        self.assertEqual(set(re.findall(r"'(/[^']*)'", route.split(" || ")[0])), paths - {"/app", "/app.js"})
        self.assertIn("method('GET')", route.split(" || ")[0])
        self.assertIn("method('POST') && (path('/v1/account/people', '/v1/account/codes')", route)
        self.assertEqual(re.findall(r"method\('([A-Z]+)'\)", route), ["GET", "GET", "POST", "PUT", "PUT", "DELETE"])
        self.assertIn("(method('GET', 'DELETE') && {http.request.orig_uri} == '/v1/account/ticket')", route)
        self.assertEqual(route.count("method("), 7)
        self.assertEqual(route.count("path_regexp("), 3)
        self.assertEqual(route.count("path("), 3)
        # Caddy path() ignores case and cleans slashes. Compare the original URI for the new routes.
        pattern, exchange, setting = re.findall(r"\{http.request.orig_uri\}.matches\('([^']+)'\)", route)
        self.assertIn(f"method('GET') && {{http.request.orig_uri}}.matches('{pattern}')", route)
        self.assertIn(f"method('PUT') && {{http.request.orig_uri}}.matches('{setting}')", route)
        self.assertIn(exchange, route.split("method('POST')")[1].split("method('PUT')")[0])
        self.assertEqual(exchange, "^/v1/account/(ticket|token)$")
        for good in ("/app", "/app.js", "/app?error=not_invited", "/app?error=failed", "/app?error=cancelled"):
            self.assertRegex(good, pattern)
        for bad in ("/APP", "//app", "/app?extra=1", "/app.js/", "/app.html", "/app?error=other"):
            self.assertNotRegex(bad, pattern)
        self.assertRegex("/v1/account/people/12/apps", pattern)
        for bad in ("/0/apps", "/01/apps", "/1", "/1/apps/", "/1/apps/chat", "/1/apps?x"):
            self.assertNotRegex("/v1/account/people" + bad, pattern)
        pattern = re.search(r"path_regexp\('request_id', '([^']+)'", route)[1]
        self.assertRegex("/v1/account/requests/12", pattern)
        for bad in ("/v1/account/requests/0", "/v1/account/requests/1/2", "/v1/account/requests/", "/v1/account/requests"):
            self.assertNotRegex(bad, pattern)
        pattern = re.search(r"method\('PUT'\) && path_regexp\('person_id', '([^']+)'\)", route)[1]
        self.assertRegex("/v1/account/people/12", pattern)
        for app in app_catalog():
            self.assertRegex("/v1/account/people/12/apps/" + app, setting)
        for bad in ("", "/0", "/01", "/-1", "/1/2", "/1/", "/12345678901234567890", "/1/apps", "/1/apps/",
                    "/1/apps/-chat", "/1/apps/Chat", "/1/apps/a/b", "/1/apps/..", "/01/apps/a"):
            self.assertNotRegex("/v1/account/people" + bad, pattern)
            self.assertNotRegex("/v1/account/people" + bad, setting)
        self.assertIn("method('DELETE') && (path('/v1/account/session', '/v1/account/sessions')", route)
        pattern = re.search(r"path_regexp\('device_id', '([^']+)'", route)[1]
        self.assertRegex("/v1/account/devices/12", pattern)
        for bad in ("/v1/account/devices/-1", "/v1/account/devices/1/2", "/v1/account/devices/../2"):
            self.assertNotRegex(bad, pattern)
        stage = (root / "server/pureline-smart-compat/stage_candidate.py").read_text()
        compile(stage, "stage_candidate.py", "exec")
        for name in ("Caddyfile.block", "Caddyfile.accounts.block", "provider.py", "accounts.py", "account_http.py",
                     *account_http.FILES.values()):
            self.assertIn(f'"{name}"', stage)
        self.assertNotIn("check_accounts.py", stage)


if __name__ == "__main__":
    unittest.main()
