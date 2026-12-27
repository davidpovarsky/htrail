"""The optional same-origin website and family API on the join service."""
import re
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from accounts import Accounts, LOGIN_SECONDS, ONCE_SECONDS, SESSION_SECONDS, app_secret
from provider import ASK_AT_ONCE, Busy, ITorah
from registry import Refused, digest

# iTorah allows 60 questions per rolling minute. service.follow_provider leaves a minute before every round, also after a
# start, so any number of restarts stays below this.
QUESTIONS_PER_ROUND = 28
LOGIN = "__Host-pureline-login"
SESSION = "__Host-pureline"
APP = "__Host-pureline-app"
REQUEST = "__Host-pureline-request"
SITE = Path(__file__).with_name("site")
FILES = {"/": "index.html", "/connect": "connect.html", "/join": "join.html",
         "/account.js": "account.js", "/connect.js": "connect.js", "/join.js": "join.js",
         "/app": "app.html", "/app.js": "app.js", "/account.css": "account.css", "/qr.js": "qr.js"}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
STATUS = {"signed_out": 401, "bad_origin": 403, "not_allowed": 403, "not_yours": 403, "sign_in_again": 403, "not_found": 404,
          "unknown_app": 404, "changed": 409, "slow_down": 429, "unavailable": 503}
PERSON = r"/v1/account/people/([1-9][0-9]{0,18})"
APP_PAGE = r"/app([.]js|[?]error=(not_invited|failed|cancelled))?"
APP_LIST = PERSON + "/apps"
APP_CHOICE = APP_LIST + "/([a-z0-9][a-z0-9-]*)"


def configured(args, registry):
    if not (args.accounts_db and args.public and args.client_id):
        return None
    if not args.public_key:
        raise ValueError("--public-key is needed to check iTorah's answers")
    url = urlsplit(args.public)
    if (not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?", args.public)
            or not url.hostname or url.port == 0):
        raise ValueError("--public must be an HTTPS origin without a trailing slash")
    provider = ITorah(args.public, args.client_id, args.public_key)
    return Website(Accounts(args.accounts_db, registry, args.signups), args.public, provider)


def cookie(name, value="", ttl=0):
    return "Set-Cookie", f"{name}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={ttl}"


def read_cookie(headers, name):
    values = [item.strip().partition("=")[2] for line in headers.get_all("Cookie", [])
              for item in line.split(";") if item.strip().partition("=")[0] == name]
    return values[0] if len(values) == 1 else ""


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise Refused("bad_request")
    return dict(pairs)


def query_params(query):
    pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=10)
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


def redirect(handler, location, *cookies):
    handler.send_bytes(303, b"", "text/plain", ("Location", location), *cookies)


class Website:
    def __init__(self, store, public, provider, site=SITE):
        self.store, self.public, self.provider, self.site = store, public, provider, site
        self.lock = threading.Lock()
        self.minute, self.counts = None, Counter()
        self.junk = Counter()
        self.choice_probes = threading.BoundedSemaphore(2)

    def follow_provider(self):
        """One bounded round: ends the management of families whose iTorah account was deleted.

        An error changes nothing and ends the round. The next one goes on behind the failed batch, so that batch can't
        keep the others from being asked about. A batch that was only turned away for now comes first in the next round.
        """
        self.store.expire_waiting()
        self.store.registry.forget_joined()
        name = self.provider.name
        start = self.store.place(name)
        remaining = QUESTIONS_PER_ROUND
        for after, last in (start, "\U0010ffff"), ("", start):
            while remaining and (batch := self.store.batch(name, after, last, ASK_AT_ONCE)):
                remaining -= 1
                before, after = self.store.place(name), max(batch)
                self.store.remember_place(name, after)
                try:
                    gone = set(self.provider.gone(list(batch)))
                except Busy:
                    self.store.remember_place(name, before)  # not the previous batch's end: that account may be deleted
                    raise
                if gone:
                    self.store.close(name, {subject: batch[subject] for subject in gone})

    def limit(self, handler, action, per_peer, total):
        # Caddy replaces X-Real-IP. The global budget also bounds the number of counters.
        peer = digest(handler.headers.get("X-Real-IP") or handler.client_address[0])
        with self.lock:
            minute = int(time.monotonic() // 60)
            if minute != self.minute:
                self.minute = minute
                self.counts.clear()
                self.junk.clear()
            if action == "junk":
                # No shared budget for guesses, even when they come from many addresses.
                if self.junk[peer] >= per_peer:
                    raise Refused("slow_down")
                if peer not in self.junk and len(self.junk) >= 256:
                    del self.junk[next(iter(self.junk))]
                self.junk[peer] += 1
                return
            if self.counts[action] >= total or self.counts[action, peer] >= per_peer:
                raise Refused("slow_down")
            self.counts[action] += 1
            self.counts[action, peer] += 1

    def signin(self, handler, query):
        params = query_params(query)
        kind = params.get("for")
        lifetime = None
        if kind in ("app", "app-once"):
            if params.keys() != {"for", "challenge"} or not app_secret(params["challenge"]):
                raise Refused("bad_request")
            lifetime = SESSION_SECONDS if kind == "app" else ONCE_SECONDS
        elif params and params != {"for": "device"}:
            raise Refused("bad_request")
        self.limit(handler, "signin", 12, 120)
        state, verifier = self.store.start(kind == "device", params.get("challenge"), lifetime,
                                           read_cookie(handler.headers, APP))
        redirect(handler, self.provider.authorize(state, verifier), cookie(LOGIN, verifier, LOGIN_SECONDS))

    def finish(self, params, verifier, pending, previous):
        if params.get("iss") != self.provider.issuer:
            return "failed", None
        if "error" in params:
            cancelled = params["error"] == "access_denied" and "code" not in params
            return ("cancelled" if cancelled else "failed"), None
        identity = self.provider.exchange(params["code"], verifier)
        device, proof, lifetime, started = pending
        session = self.store.signin(*identity, device, previous, proof, lifetime, started)
        return ("not_invited" if session is None or isinstance(session, int) else None), session

    def callback(self, handler, query):
        destination, error = "/", "failed"
        cookies = []
        try:
            params = query_params(query)
            verifier = read_cookie(handler.headers, LOGIN)
            pending = self.store.consume(params.get("state", ""), verifier)
            if pending:
                cookies.append(cookie(LOGIN))
                destination = "/app" if pending[1] else "/connect" if pending[0] else "/"
                name = APP if pending[1] else SESSION
                error, session = self.finish(params, verifier, pending, read_cookie(handler.headers, name))
                if isinstance(session, int):
                    # For the page to show. Not in the address: a link could make somebody pass on another person's number.
                    cookies.append(("Set-Cookie", f"{REQUEST}={session}; Path=/; Secure; SameSite=Strict; Max-Age={LOGIN_SECONDS}"))
                elif session:
                    cookies.append(cookie(name, *session))
                elif error == "not_invited":
                    cookies.append(cookie(REQUEST))  # an earlier number belongs to another account
        except Exception:
            # No response body, redirect, identity or provider exception belongs in a log.
            error = "failed"
        redirect(handler, destination + ("?error=" + error if error else ""), *cookies)

    def static(self, handler, path):
        file = self.site / FILES[path]
        if self.site.is_symlink() or file.is_symlink() or not file.is_file():
            raise Refused("not_found")
        handler.send_bytes(200, file.read_bytes(), TYPES[file.suffix] + "; charset=utf-8",
                           ("Content-Security-Policy", CSP))

    def serve(self, handler, devices):
        try:
            path, _, query = handler.path.partition("?")
            if handler.requestline.split()[1] != handler.path:
                raise Refused("not_found")
            if handler.command == "GET":
                if path in FILES:
                    if path in ("/app", "/app.js") and not re.fullmatch(APP_PAGE, handler.path):
                        raise Refused("not_found")
                    return self.static(handler, path)
                if path == "/account/signin":
                    return self.signin(handler, query)
                if path == "/account/callback":
                    return self.callback(handler, query)
            self.api(handler, devices)
        except Refused as exc:
            handler.answer(STATUS.get(str(exc), 400), {"error": str(exc)})
        except (ValueError, RecursionError):
            handler.answer(400, {"error": "bad_request"})
        except Exception:
            handler.answer(503, {"error": "unavailable"})

    def token(self, handler):
        headers = handler.headers
        try:
            if ("Cookie" in headers or "Authorization" in headers or headers.get_all("Origin") not in (None, [self.public])
                    or len(headers.get_all("Content-Type", [])) != 1 or headers.get_content_type() != "application/json"):
                raise Refused("bad_ticket")
            body = handler.body(object_pairs_hook=unique_fields)
        except (ValueError, RecursionError):
            self.limit(handler, "junk", 12, None)
            raise Refused("bad_ticket") from None
        try:
            result = self.store.exchange(body, lambda: self.limit(handler, "token", 12, 120))
        except Refused as exc:
            if str(exc) == "bad_ticket":
                self.limit(handler, "junk", 12, None)
            raise
        except (ValueError, RecursionError):
            # JSON errors were handled above. A failure inside the store is a server error.
            raise Refused("unavailable") from None
        handler.answer(200, result)

    def api(self, handler, devices):
        method, path, headers = handler.command, handler.path, handler.headers
        bearer = "Authorization" in headers
        if bearer:
            if "Cookie" in headers or "Origin" in headers or len(headers.get_all("Authorization")) != 1:
                raise Refused("bad_request")
            authorization = headers["Authorization"]
            token = authorization[7:] if authorization.startswith("Bearer ") else ""
        else:
            token = read_cookie(headers, SESSION)
        if method == "POST" and path == "/v1/account/token":
            if bearer:
                self.store.request(token, "check_scope", bearer=True)
            return self.token(handler)
        value = None
        if method in ("GET", "POST", "DELETE") and path == "/v1/account/ticket":
            if bearer:
                self.store.request(token, "check_scope", bearer=True)
                raise Refused("bad_request")
            action = "ticket"
        elif method == "GET" and path == "/v1/account":
            action = "family"
        elif method == "POST" and path in ("/v1/account/people", "/v1/account/codes"):
            action = path.rsplit("/", 1)[1]
        elif method == "PUT" and (match := re.fullmatch(PERSON, path)):
            action, value = "person", int(match[1])
        elif method == "GET" and (match := re.fullmatch(APP_LIST, path)):
            action, value = "apps", int(match[1])
        elif method == "PUT" and (match := re.fullmatch(APP_CHOICE, path)):
            action, value, app = "choice", int(match[1]), match[2]
        elif method == "POST" and (match := re.fullmatch(r"/v1/account/requests/([1-9][0-9]{0,18})", path)):
            action, value = "answer", int(match[1])
        elif method == "DELETE" and path in ("/v1/account/session", "/v1/account/sessions"):
            action = path.rsplit("/", 1)[1]
        elif method == "DELETE" and (match := re.fullmatch(r"/v1/account/devices/([1-9][0-9]{0,18})", path)):
            action, value = "remove", int(match[1])
        else:
            raise Refused("not_found")
        if value is not None and value >= 2**63:
            raise Refused("not_found")
        if action == "answer":
            # Hide even validation errors from strangers. Recheck under the write lock after reading the body.
            self.store.request(token, "check_owner", bearer=bearer)
        if method != "GET":
            if not bearer and headers.get_all("Origin") != [self.public]:
                raise Refused("bad_origin")
            if len(headers.get_all("Content-Type", [])) != 1 or headers.get_content_type() != "application/json":
                raise Refused("bad_request")
        if action == "ticket":
            name = None
            try:
                if method != "GET":
                    body = handler.body(object_pairs_hook=unique_fields)
                    if body.keys() != {"handoff"} or not isinstance(body["handoff"], str):
                        raise Refused("bad_request")
                    name = body["handoff"]
                result = self.store.ticket(read_cookie(headers, APP), method, name,
                                           lambda: self.limit(handler, "ticket", 12, 120))
            except (ValueError, RecursionError) as exc:
                if str(exc) not in ("changed", "slow_down"):
                    self.limit(handler, "junk", 12, None)
                raise
            return handler.answer(200, result, *([] if method == "GET" else [cookie(APP)]))
        if method in ("PUT", "POST"):
            body = handler.body(object_pairs_hook=unique_fields)
        if action == "person":
            if len(body) != 1 or not body.keys() <= {"leave", "level"}:
                raise Refused("bad_request")
            action = next(iter(body))
            value = (value, body[action])
        if action in ("apps", "choice"):
            if action == "choice" and body.keys() != {"choice"}:
                raise Refused("bad_choice")
            value = (value,) if action == "apps" else (value, app, body["choice"])
            # Never hold the registry lock across a proxy round trip. Recheck ownership in the transaction.
            self.store.request(token, "check_person", value, bearer=bearer)
            if not self.choice_probes.acquire(timeout=.25):
                raise Refused("unavailable")
            try:
                if not devices.choices_ready():
                    raise Refused("unavailable")
            finally:
                self.choice_probes.release()
        if method == "POST":
            field = {"people": "name", "codes": "person", "answer": "approve"}[action]
            if body.keys() != {field}:
                raise Refused("bad_request")
            if action == "answer":
                if type(body[field]) is not bool:
                    raise Refused("bad_request")
                value = (value, body[field])
            else:
                value = body[field]
            if action == "codes":
                self.limit(handler, action, 30, 600)
        result, clear = self.store.request(token, action, value, bearer=bearer)
        if action == "remove":
            devices.sync()
        handler.answer(200, result, *([cookie(SESSION)] if clear and not bearer else []))
