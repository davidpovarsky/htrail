"""Pureline sign-in, using local fixtures only."""
import io
import json
import secrets
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import account_http
import manage
import provider
from account_http import LOGIN, SESSION, Website, configured
from accounts import Accounts
from check_accounts import StandIn
from provider import ITorah, encode
from registry import Levels, Refused
from service import Devices, JoinServer, handler_for
from test_devices import Case, FakeTunnel, key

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
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, cookie="", body=None, **extra):
        headers = {"Cookie": cookie, "Origin": self.public, "Content-Type": "application/json"} | extra
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(method, path, None if body is None else json.dumps(body), headers)
            reply = conn.getresponse()
            data = reply.read()
            if reply.headers.get_content_type() == "application/json":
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

    def login(self, device=False):
        status, _, headers = self.call("GET", *self.start(device))
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/connect" if device else "/")
        clear, session = headers.get_all("Set-Cookie")
        self.assertIn("Max-Age=0", clear)
        self.assertTrue(session.startswith(SESSION + "="))
        self.assertIn("Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=" + ("600" if device else "2592000"), session)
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

    def test_full_browser_path(self):
        cookie = self.login()
        self.assertEqual(self.api(cookie, "POST", "/people", {"name": " "})[:2], (400, {"error": "bad_name"}))
        person = self.add(cookie)
        joined = self.enroll(cookie, person)
        auth = dict(Authorization="Bearer " + joined["token"])
        self.assertEqual(self.call("GET", "/v1/device", **auth)[1]["person"], "Child")
        device = dict(id=joined["device"], name="phone", platform="ios", joined=int(self.now))
        self.assertEqual(self.api(cookie)[1], {"people": [dict(id=person, name="Child", level="high", devices=[device])]})
        self.assertEqual(self.api(cookie, "DELETE", "/devices/" + str(device["id"]))[1], {"removed": True})
        self.assertEqual(self.devices.tunnel.peers, [])
        self.assertEqual(self.call("GET", "/v1/device", **auth)[0], 401)
        status, body, headers = self.api(cookie, "DELETE", "/session")
        self.assertEqual((status, body), (200, {"signed_out": True}))
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(self.api(cookie)[:2], (401, {"error": "signed_out"}))

    def test_device_session_permissions_and_one_code_under_race(self):
        ordinary = self.login()
        person = self.add(ordinary)
        device = self.enroll(ordinary, person)["device"]
        limited = self.login(True)
        self.assertEqual(self.api(limited)[1]["people"], [dict(id=person, name="Child", level="high", devices=[])])
        for path in (f"/devices/{device}", "/sessions"):
            self.assertEqual(self.api(limited, "DELETE", path)[:2], (403, {"error": "not_allowed"}))
        self.assertEqual(self.api(ordinary)[1]["people"][0]["devices"][0]["id"], device)
        new = self.add(limited)
        self.assertEqual(self.api(limited, "POST", "/codes", {"person": self.person})[0], 404)
        results = together(lambda p: self.api(limited, "POST", "/codes", {"person": p}), [new, person])
        self.assertEqual(sorted(result[0] for result in results), [200, 401])
        self.assertIn("Max-Age=0", next(h["Set-Cookie"] for status, _, h in results if status == 200))
        self.assertEqual(self.r.read("SELECT count(*) FROM codes"), [(1,)])
        self.assertEqual(self.api(limited, "POST", "/codes", {"person": person})[0], 401)
        self.assertEqual(self.api(limited)[0], 401)
        self.assertEqual(self.api(ordinary)[0], 200)
        self.assertEqual(self.api(self.login(True), "DELETE", "/session")[0], 200)

    def test_no_cross_family_access_or_bearer_sessions(self):
        first, limited = self.login(), self.login(True)
        person = self.add(first)
        joined = self.enroll(first, person)
        with patch.object(self.provider, "exchange", return_value=("trial", "second")):
            second = self.login()
            other = self.login(True)
        self.assertEqual(self.api(second)[1], {"people": []})
        for cookie in second, other:
            self.assertEqual(self.api(cookie, "POST", "/codes", {"person": person})[:2], (404, {"error": "not_found"}))
        self.assertEqual(self.api(second, "DELETE", "/devices/" + str(joined["device"]))[:2],
                         (404, {"error": "not_found"}))
        self.assertEqual(self.api(second, "POST", "/people", {"name": "X", "customer": 2})[0], 400)
        self.add(second)
        self.assertEqual(len(self.api(first)[1]["people"]), 1)
        auth = {"Authorization": "Bearer " + first.split("=")[1]}
        for method, path, body in (("GET", "", None), ("POST", "/codes", {"person": person}),
                                    ("POST", "/people", {"name": "X"}), ("DELETE", "/devices/1", None),
                                    ("DELETE", "/session", None), ("DELETE", "/sessions", None)):
            self.assertEqual(self.api("", method, path, body, **auth)[0], 401)
        self.assertEqual(self.api("", "POST", "/session", {})[0], 404)
        self.assertEqual(self.call("GET", "/v1/device", **auth)[0], 401)
        self.assertEqual(self.api(second, "DELETE", "/session")[0], 200)
        self.assertEqual(self.api(other)[0], 200)
        self.assertEqual(self.api(first, "DELETE", "/sessions")[0], 200)
        for old in first, limited:
            self.assertEqual(self.api(old)[0], 401)
        self.assertEqual(self.api(other)[0], 200)
        self.assertIsNotNone(self.r.device_by_token(joined["token"]))

    def test_origin_and_json_for_every_change(self):
        cookie = self.login()
        for method, path in (("POST", "/people"), ("POST", "/codes"), ("DELETE", "/devices/1"),
                             ("DELETE", "/session"), ("DELETE", "/sessions")):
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
            status, data, headers = self.call("GET", route + "?error=failed")
            self.assertEqual((status, data), (200, name.encode()))
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            csp = headers["Content-Security-Policy"]
            self.assertIn("default-src 'none'", csp)
            self.assertNotIn("unsafe", csp)
        (self.site / "qr.js").unlink()
        (self.site / "qr.js").symlink_to(self.db)
        for path in ("/qr.js", "//account.js", "/%2e%2e/service.py", "/../service.py", "/index.html",
                     "/account.js/..", "/join.js%00", "/connect.html", "/account/../account.js", "/site/account.css"):
            self.assertEqual(self.call("GET", path)[0], 404)
        self.server.RequestHandlerClass = handler_for(self.devices)
        for path in (*account_http.FILES, "/account/signin", "/account/callback", "/v1/account", "/v1/account/people"):
            for method in "GET", "POST", "DELETE":
                self.assertEqual(self.call(method, path)[0], 404)

    def test_configuration_and_no_app_redirect(self):
        options = dict(public=PUBLIC, accounts_db=self.store.path, client_id=CLIENT, public_key=None, signups="invited")
        for field in ("public", "accounts_db", "client_id"):
            self.assertIsNone(configured(SimpleNamespace(**(options | {field: None})), self.r))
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
                                  public_key=None, signups="open")
        web = configured(options, self.r)
        self.server.RequestHandlerClass = handler_for(self.devices, web)
        start, login = self.start()
        code, refresh = secret(), secret()
        now = int(time.time())
        claims = dict(iss=provider.ISSUER, aud=provider.RESOURCE, scope=provider.SCOPE,
                      client_id=CLIENT, sub=SUBJECT, iat=now, exp=now + 900)
        access = ".".join([encode(b'{"typ":"at+jwt","alg":"EdDSA"}'), encode(json.dumps(claims).encode()), encode(bytes(64))])
        callback = f"/account/callback?code={code}&state={params(start)['state']}&iss={provider.ISSUER}"
        response = dict(token_type="Bearer", access_token=access, refresh_token=refresh)
        with patch("provider.post", side_effect=[response, None]) as post:
            self.assertEqual(self.call("GET", callback, login)[2]["Location"], "/")
        self.assertEqual(post.call_count, 2)
        for value in (access, refresh, code):
            for path in (self.store.path, self.db):
                self.assertNotIn(value.encode(), path.read_bytes())


if __name__ == "__main__":
    unittest.main()
