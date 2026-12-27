"""Pureline accounts. Only family operations need the device registry attached."""
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from provider import SECRET, challenge, decode
from registry import (Refused, check_capacity, clean_name, code_ref, digest, issue_code, person_apps,
                      save_choice, save_leave, save_level)

LOGIN_SECONDS = 600
DEVICE_SECONDS = 600
TICKET_SECONDS = 60
ONCE_SECONDS = 600
SESSION_SECONDS = 30 * 86400
MAX_PENDING = 512
MAX_WAITING = 256
WAIT_SECONDS = 30 * 86400
APPROVE_SECONDS = 600
SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, disabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS identities(provider TEXT, subject TEXT, account TEXT NOT NULL REFERENCES accounts,
  PRIMARY KEY(provider,subject));
CREATE TABLE IF NOT EXISTS waiting(id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT, subject TEXT,
  UNIQUE(provider,subject));
CREATE TABLE IF NOT EXISTS owner(singleton INTEGER PRIMARY KEY CHECK(singleton=1), account TEXT NOT NULL REFERENCES accounts);
CREATE TRIGGER IF NOT EXISTS forget_owner AFTER UPDATE OF disabled ON accounts WHEN NEW.disabled
BEGIN
  DELETE FROM owner WHERE account=NEW.id;
END;
CREATE TABLE IF NOT EXISTS pending(state BLOB PRIMARY KEY, browser BLOB, device INTEGER, expires INTEGER);
CREATE TABLE IF NOT EXISTS sessions(token BLOB PRIMARY KEY, account TEXT REFERENCES accounts,
  device INTEGER NOT NULL, expires INTEGER);
CREATE TABLE IF NOT EXISTS app_pending(state BLOB PRIMARY KEY, browser BLOB, proof BLOB, lifetime INTEGER, expires INTEGER);
CREATE TABLE IF NOT EXISTS app_grants(token BLOB PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE,
  proof BLOB NOT NULL, lifetime INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS asked(provider TEXT PRIMARY KEY, subject TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS session_account ON sessions(account);
CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
"""


def secret():
    return secrets.token_urlsafe(32)


def app_secret(value):
    if not isinstance(value, str) or not SECRET.fullmatch(value):
        return False
    try:
        decode(value)  # canonical unpadded base64url
        return True
    except ValueError:
        return False


def grant(db, kind, account, proof, lifetime, expires):
    # Separate digest domains also keep the previous release from accepting these as cookies.
    token = secret()
    stored = digest(kind + ":" + token)
    db.execute("INSERT INTO sessions VALUES(?,?,0,?)", (stored, account, expires))
    db.execute("INSERT INTO app_grants VALUES(?,?,?)", (stored, proof, lifetime))
    return token


def take_grant(db, kind, token, now):
    if not isinstance(token, str) or not SECRET.fullmatch(token):
        return None
    stored = digest(kind + ":" + token)
    row = db.execute("SELECT s.account,g.proof,g.lifetime FROM sessions s JOIN app_grants g ON g.token=s.token"
                     " JOIN accounts a ON a.id=s.account WHERE s.token=? AND s.expires>? AND a.disabled=0",
                     (stored, now)).fetchone()
    if row:
        db.execute("DELETE FROM sessions WHERE token=?", (stored,))
    return row


def create_account(db, provider, subject, now):
    account = secret()
    db.execute("INSERT INTO accounts(id) VALUES(?)", (account,))
    db.execute("INSERT INTO identities VALUES(?,?,?)", (provider, subject, account))
    db.execute("DELETE FROM waiting WHERE provider=? AND subject=?", (provider, subject))
    customer = db.execute("INSERT INTO customers(account,created) VALUES(?,?)", (account, now)).lastrowid
    return account, customer


def free_number(db):
    while True:
        number = 1000 + secrets.randbelow(9000)
        if not db.execute("SELECT 1 FROM waiting WHERE number=?", (number,)).fetchone():
            return number


def wait(db, provider, subject, now):
    db.execute("DELETE FROM waiting WHERE asked<=?", (now - WAIT_SECONDS,))
    row = db.execute("SELECT number FROM waiting WHERE provider=? AND subject=?", (provider, subject)).fetchone()
    if row:
        return row[0]
    if db.execute("SELECT count(*) FROM waiting").fetchone()[0] >= MAX_WAITING:
        return None
    number = free_number(db)
    db.execute("INSERT INTO waiting(provider,subject,number,asked) VALUES(?,?,?,?)", (provider, subject, number, now))
    return number


def take_waiting(db, key, now):
    row = db.execute("DELETE FROM waiting WHERE id=? AND asked>? RETURNING provider,subject",
                     (key, now - WAIT_SECONDS)).fetchone()
    if not row:
        raise Refused("not_found")
    return row


def standing(db, provider, subject):
    return (db.execute("SELECT a.id,a.disabled FROM identities i JOIN accounts a ON a.id=i.account"
                       " WHERE i.provider=? AND i.subject=?", (provider, subject)).fetchone(),
            db.execute("SELECT s.token FROM identities i JOIN sessions s ON s.account=i.account"
                       " WHERE i.provider=? AND i.subject=? ORDER BY s.token", (provider, subject)).fetchall())


def lock(db, account):
    db.execute("UPDATE accounts SET disabled=1 WHERE id=?", (account,))
    db.execute("DELETE FROM sessions WHERE account=?", (account,))
    db.execute("DELETE FROM codes WHERE person IN (SELECT p.id FROM people p JOIN customers c ON c.id=p.customer"
               " WHERE c.account=?)", (account,))


def family(db, customer, device_session, now):
    if device_session:
        rows = db.execute("SELECT id,name,level FROM people WHERE customer=? ORDER BY id", (customer,))
        return {"people": [dict(id=key, name=name, level=level, devices=[], codes=[]) for key, name, level in rows]}
    people = {}
    for person, name, level, leave, device, label, platform, joined, ref in db.execute(
            "SELECT p.id,p.name,p.level,p.leave,d.id,d.name,d.platform,d.created,j.ref FROM people p"
            " LEFT JOIN devices d ON d.person=p.id LEFT JOIN joined j ON j.device=d.id WHERE p.customer=? ORDER BY p.id,d.id", (customer,)):
        row = people.setdefault(person, dict(id=person, name=name, level=level, leave=leave, devices=[], codes=[]))
        if device is not None:
            row["devices"].append(dict(id=device, name=label, platform=platform, joined=joined, ref=ref))
    for person, stored, expires in db.execute(
            "SELECT person,code,expires FROM codes JOIN people ON people.id=codes.person"
            " WHERE customer=? AND expires>? ORDER BY codes.rowid", (customer, now)):
        people[person]["codes"].append(dict(ref=code_ref(stored), left=expires - now))
    return {"people": list(people.values())}


class Accounts:
    def __init__(self, path, registry, signups="invited"):
        self.path, self.registry, self.signups = Path(path), registry, signups
        if self.path.exists() and self.path.samefile(registry.path):
            raise ValueError("accounts need a separate file")
        if not self.path.exists():
            self.path.touch(mode=0o600)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)
        with self.transaction() as (db, now):
            # Keep the AUTOINCREMENT sequence. Older releases insert only provider and subject.
            if "number" not in {row[1] for row in db.execute("PRAGMA table_info(waiting)")}:
                db.execute("ALTER TABLE waiting ADD COLUMN number INTEGER")
                db.execute("ALTER TABLE waiting ADD COLUMN asked INTEGER")
                db.execute("CREATE UNIQUE INDEX waiting_number ON waiting(number)")
            for key, in db.execute("SELECT id FROM waiting WHERE number IS NULL").fetchall():
                db.execute("UPDATE waiting SET number=?,asked=? WHERE id=?", (free_number(db), now, key))
        registry.follow_accounts()

    @contextmanager
    def transaction(self, *, attach=False, read=False):
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            if attach:
                db.execute("ATTACH DATABASE ? AS registry", (self.registry.path,))
            db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
            yield db, int(self.registry.clock())
            db.execute("COMMIT")

    def expire_waiting(self):
        with self.transaction() as (db, now):
            db.execute("DELETE FROM waiting WHERE asked<=?", (now - WAIT_SECONDS,))

    def start(self, device, app_challenge=None, lifetime=None):
        state, verifier = secret(), secret()
        with self.transaction() as (db, now):
            for table in ("pending", "app_pending", "sessions"):
                db.execute(f"DELETE FROM {table} WHERE expires<=?", (now,))
            if db.execute("SELECT (SELECT count(*) FROM pending) + (SELECT count(*) FROM app_pending)").fetchone()[0] >= MAX_PENDING:
                raise Refused("slow_down")
            # The browser cookie itself is the server's PKCE verifier. Only its digest goes to disk.
            if app_challenge:
                db.execute("INSERT INTO app_pending VALUES(?,?,?,?,?)",
                           (digest(state), digest(verifier), digest(app_challenge), lifetime, now + LOGIN_SECONDS))
            else:
                db.execute("INSERT INTO pending VALUES(?,?,?,?)",
                           (digest(state), digest(verifier), device, now + LOGIN_SECONDS))
        return state, verifier

    def consume(self, state, verifier):
        if SECRET.fullmatch(state) and SECRET.fullmatch(verifier):
            with self.transaction() as (db, now):
                values = digest(state), digest(verifier), now
                return (db.execute("DELETE FROM pending WHERE state=? AND browser=? AND expires>?"
                                   " RETURNING device,NULL,NULL", values).fetchone()
                        or db.execute("DELETE FROM app_pending WHERE state=? AND browser=? AND expires>?"
                                      " RETURNING 0,proof,lifetime", values).fetchone())

    def signin(self, provider, subject, device, previous="", proof=None, lifetime=None):
        """Return (token, lifetime), a waiting number, or None when disabled or full."""
        with self.transaction(attach=True) as (db, now):
            row = db.execute("SELECT account,disabled FROM identities JOIN accounts ON id=account"
                             " WHERE provider=? AND subject=?", (provider, subject)).fetchone()
            if not row:
                if self.signups != "open":
                    return wait(db, provider, subject, now)
                account, _ = create_account(db, provider, subject, now)
            elif row[1]:
                return None
            else:
                account = row[0]
            if SECRET.fullmatch(previous):
                db.execute("DELETE FROM sessions WHERE token IN (?,?)", (digest(previous), digest("handoff:" + previous)))
            if proof is not None:
                return grant(db, "handoff", account, proof, lifetime, now + LOGIN_SECONDS), LOGIN_SECONDS
            token = secret()
            ttl = DEVICE_SECONDS if device else SESSION_SECONDS
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(token), account, device, now + ttl))
            return token, ttl

    def ticket(self, cookie):
        with self.transaction() as (db, now):
            row = take_grant(db, "handoff", cookie, now)
            if not row:
                raise Refused("signed_out")
            return {"ticket": grant(db, "ticket", *row, now + TICKET_SECONDS)}

    def exchange(self, ticket, verifier):
        with self.transaction() as (db, now):
            row = take_grant(db, "ticket", ticket, now)
            if row and app_secret(verifier):
                account, proof, lifetime = row
                if secrets.compare_digest(digest(challenge(verifier)), proof):
                    token = secret()
                    db.execute("INSERT INTO sessions VALUES(?,?,0,?)", (digest("app:" + token), account, now + lifetime))
                    return {"token": token, "expires_in": lifetime}
        # Commit the deletion even when the verifier was wrong.
        raise Refused("bad_ticket")

    def request(self, token, action, value=None, *, bearer=False):
        deciding = action in ("check_owner", "answer")
        denied = "not_found" if deciding else "signed_out"
        if not SECRET.fullmatch(token):
            raise Refused(denied)
        stored = digest("app:" + token if bearer else token)
        with self.transaction(attach=True, read=action in ("family", "check_owner", "apps", "check_person")) as (db, now):
            row = db.execute("SELECT c.id,a.id,s.device,s.expires,o.account IS NOT NULL FROM sessions s"
                             " JOIN accounts a ON a.id=s.account LEFT JOIN owner o ON o.account=a.id"
                             " JOIN customers c ON c.account=a.id WHERE s.token=? AND s.expires>? AND a.disabled=0",
                             (stored, now)).fetchone()
            if not row:
                raise Refused(denied)
            customer, account, device_session, expires, owner = row
            if deciding:
                if not owner or device_session or bearer:
                    raise Refused("not_found")
                # Ordinary sessions have a fixed lifetime, including those issued before the upgrade.
                if not 0 <= now - (expires - SESSION_SECONDS) <= APPROVE_SECONDS:
                    raise Refused("sign_in_again")
                if action == "check_owner":
                    return
                key, approve = value
                identity = take_waiting(db, key, now)
                if approve:
                    create_account(db, *identity, now)
                return {"approved": approve}, False
            if device_session and action not in ("family", "people", "codes", "session"):
                raise Refused("not_allowed")
            if action == "family":
                result = family(db, customer, device_session, now)
                if owner and not device_session and not bearer:
                    rows = db.execute("SELECT id,number,asked FROM waiting WHERE asked>? ORDER BY asked,id",
                                      (now - WAIT_SECONDS,))
                    result["requests"] = [dict(id=key, number=number, asked=asked) for key, number, asked in rows]
                return result, False
            if action == "people":
                name = clean_name(value)
                check_capacity(db, customer, people=1)
                person = db.execute("INSERT INTO people(customer,name,level) VALUES(?,?,'high')",
                                    (customer, name)).lastrowid
                return dict(id=person, name=name, level="high"), False
            if action == "leave":
                person, leave = value
                save_leave(db, person, leave, customer=customer)
                return {}, False
            if action in ("codes", "level", "apps", "choice", "check_person"):
                person = value if action == "codes" else value[0]
                if type(person) is not int or not 0 < person < 2**63:
                    raise Refused("bad_request")
                if not db.execute("SELECT 1 FROM people WHERE id=? AND customer=?", (person, customer)).fetchone():
                    raise Refused("not_found")
                if action == "check_person":
                    return
                if action == "level":
                    save_level(db, person, value[1])
                    return {}, False
                if action == "apps":
                    return person_apps(db, person), False
                if action == "choice":
                    _, app, choice = value
                    self.registry.check_choice(app, choice)
                    save_choice(db, "person", person, app, choice)
                    return {"choice": choice}, False
                check_capacity(db, customer, devices=1)
                result = issue_code(db, value, now)
                result |= dict(ref=code_ref(digest(result["code"])), left=result["expires"] - now)
                if device_session:
                    db.execute("DELETE FROM sessions WHERE token=?", (stored,))
                return result, bool(device_session)
            if action == "remove":
                if not db.execute("DELETE FROM devices WHERE id=? AND person IN"
                                  " (SELECT id FROM people WHERE customer=?)", (value, customer)).rowcount:
                    raise Refused("not_found")
                return {"removed": True}, False
            if action == "session":
                db.execute("DELETE FROM sessions WHERE token=?", (stored,))
            elif action == "sessions":
                db.execute("DELETE FROM sessions WHERE account=?", (account,))
            else:
                raise Refused("not_found")
            return {"signed_out": True}, True

    def listing(self):
        with self.transaction(attach=True, read=True) as (db, now):
            for key, provider, subject in db.execute("SELECT id,provider,subject FROM waiting WHERE asked>? ORDER BY id",
                                                     (now - WAIT_SECONDS,)):
                yield "waiting", key, provider, digest(subject).hex()[:12]
            for key, provider, subject, disabled in db.execute(
                    "SELECT c.id,i.provider,i.subject,a.disabled FROM accounts a JOIN customers c ON c.account=a.id"
                    " LEFT JOIN identities i ON i.account=a.id ORDER BY c.id"):
                if subject is None:
                    yield "closed", key, "-", "-"  # its provider account was deleted
                else:
                    yield "disabled" if disabled else "customer", key, provider, digest(subject).hex()[:12]

    def approve(self, key):
        with self.transaction(attach=True) as (db, now):
            return create_account(db, *take_waiting(db, key, now), now)[1]

    def owner(self, customer):
        with self.transaction(attach=True) as (db, _):
            db.execute("DELETE FROM owner")
            if customer is not None:
                if not db.execute("INSERT INTO owner SELECT 1,a.id FROM accounts a JOIN customers c ON c.account=a.id"
                                  " WHERE c.id=? AND a.disabled=0", (customer,)).rowcount:
                    raise Refused("not_found")

    def disable(self, customer):
        with self.transaction(attach=True) as (db, _):
            row = db.execute("SELECT id FROM accounts WHERE id=(SELECT account FROM customers WHERE id=?)", (customer,)).fetchone()
            if not row:
                raise Refused("not_found")
            lock(db, row[0])

    def batch(self, provider, after, last, size):
        """The next accounts to ask about, each with what is known of it now."""
        with self.transaction(read=True) as (db, _):
            rows = db.execute("SELECT subject FROM identities WHERE provider=:p AND subject>:a AND subject<=:l"
                              " UNION SELECT subject FROM waiting WHERE provider=:p AND subject>:a AND subject<=:l"
                              " ORDER BY subject LIMIT :n", dict(p=provider, a=after, l=last, n=size)).fetchall()
            return {subject: standing(db, provider, subject) for subject, in rows}

    def place(self, provider):
        with self.transaction(read=True) as (db, _):
            row = db.execute("SELECT subject FROM asked WHERE provider=?", (provider,)).fetchone()
            return row[0] if row else ""

    def remember_place(self, provider, subject):
        with self.transaction() as (db, _):
            db.execute("INSERT INTO asked VALUES(?,?) ON CONFLICT(provider) DO UPDATE SET subject=excluded.subject"
                       " WHERE subject<>excluded.subject", (provider, subject))

    def close(self, provider, deleted):
        """The provider deleted these accounts. People, devices and levels stay; only reopen() gives the family a new manager."""
        with self.transaction(attach=True) as (db, _):
            for subject, before in deleted.items():
                if standing(db, provider, subject) != before:
                    continue  # signed in, approved or changed since the question; the next round asks again
                row = db.execute("DELETE FROM identities WHERE provider=? AND subject=? RETURNING account",
                                 (provider, subject)).fetchone()
                if row:
                    lock(db, row[0])
                db.execute("DELETE FROM waiting WHERE provider=? AND subject=?", (provider, subject))
                if db.execute("DELETE FROM asked WHERE provider=? AND subject=?", (provider, subject)).rowcount:
                    # Keep the same position without retaining a deleted subject at the round boundary.
                    db.execute("INSERT INTO asked SELECT :p, subject FROM identities WHERE provider=:p AND subject<:s"
                               " UNION ALL SELECT :p, subject FROM waiting WHERE provider=:p AND subject<:s"
                               " ORDER BY subject DESC LIMIT 1", dict(p=provider, s=subject))

    def reopen(self, customer, key):
        with self.transaction(attach=True) as (db, now):
            account = db.execute("SELECT a.id FROM accounts a JOIN customers c ON c.account=a.id"
                                 " WHERE c.id=? AND a.disabled=1", (customer,)).fetchone()
            person = take_waiting(db, key, now)
            if not account:
                raise Refused("not_found")
            db.execute("DELETE FROM identities WHERE account=?", account)
            db.execute("INSERT INTO identities VALUES(?,?,?)", person + account)
            db.execute("UPDATE accounts SET disabled=0 WHERE id=?", account)

    def move(self, person, customer):
        with self.transaction(attach=True) as (db, _):
            if not db.execute("SELECT 1 FROM customers c JOIN accounts a ON c.account=a.id"
                              " WHERE c.id=? AND a.disabled=0", (customer,)).fetchone():
                raise Refused("not_found")
            if not db.execute("SELECT 1 FROM people p JOIN customers c ON c.id=p.customer"
                              " WHERE p.id=? AND c.account IS NULL", (person,)).fetchone():
                raise Refused("not_found")
            count, = db.execute("SELECT count(*) FROM devices WHERE person=?", (person,)).fetchone()
            check_capacity(db, customer, people=1, devices=count)
            db.execute("DELETE FROM codes WHERE person=?", (person,))
            db.execute("UPDATE people SET customer=? WHERE id=?", (customer, person))
