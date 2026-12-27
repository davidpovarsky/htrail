"""Pureline accounts. Only family operations need the device registry attached."""
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from provider import SECRET
from registry import Refused, check_capacity, clean_name, code_ref, digest, issue_code

LOGIN_SECONDS = 600
DEVICE_SECONDS = 600
SESSION_SECONDS = 30 * 86400
MAX_PENDING = 512
MAX_WAITING = 256
SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, disabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS identities(provider TEXT, subject TEXT, account TEXT NOT NULL REFERENCES accounts,
  PRIMARY KEY(provider,subject));
CREATE TABLE IF NOT EXISTS waiting(id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT, subject TEXT,
  UNIQUE(provider,subject));
CREATE TABLE IF NOT EXISTS pending(state BLOB PRIMARY KEY, browser BLOB, device INTEGER, expires INTEGER);
CREATE TABLE IF NOT EXISTS sessions(token BLOB PRIMARY KEY, account TEXT REFERENCES accounts,
  device INTEGER NOT NULL, expires INTEGER);
CREATE TABLE IF NOT EXISTS asked(provider TEXT PRIMARY KEY, subject TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS session_account ON sessions(account);
CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
"""


def secret():
    return secrets.token_urlsafe(32)


def create_account(db, provider, subject, now):
    account = secret()
    db.execute("INSERT INTO accounts(id) VALUES(?)", (account,))
    db.execute("INSERT INTO identities VALUES(?,?,?)", (provider, subject, account))
    db.execute("DELETE FROM waiting WHERE provider=? AND subject=?", (provider, subject))
    customer = db.execute("INSERT INTO customers(account,created) VALUES(?,?)", (account, now)).lastrowid
    return account, customer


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
    for person, name, level, device, label, platform, joined, ref in db.execute(
            "SELECT p.id,p.name,p.level,d.id,d.name,d.platform,d.created,j.ref FROM people p"
            " LEFT JOIN devices d ON d.person=p.id LEFT JOIN joined j ON j.device=d.id WHERE p.customer=? ORDER BY p.id,d.id", (customer,)):
        row = people.setdefault(person, dict(id=person, name=name, level=level, devices=[], codes=[]))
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

    def start(self, device):
        state, verifier = secret(), secret()
        with self.transaction() as (db, now):
            for table in ("pending", "sessions"):
                db.execute(f"DELETE FROM {table} WHERE expires<=?", (now,))
            if db.execute("SELECT count(*) FROM pending").fetchone()[0] >= MAX_PENDING:
                raise Refused("slow_down")
            # The browser cookie itself is the server's PKCE verifier. Only its digest goes to disk.
            db.execute("INSERT INTO pending VALUES(?,?,?,?)",
                       (digest(state), digest(verifier), device, now + LOGIN_SECONDS))
        return state, verifier

    def consume(self, state, verifier):
        if SECRET.fullmatch(state) and SECRET.fullmatch(verifier):
            with self.transaction() as (db, now):
                return db.execute("DELETE FROM pending WHERE state=? AND browser=? AND expires>?"
                                  " RETURNING device",
                                  (digest(state), digest(verifier), now)).fetchone()

    def signin(self, provider, subject, device, previous=""):
        with self.transaction(attach=True) as (db, now):
            row = db.execute("SELECT account,disabled FROM identities JOIN accounts ON id=account"
                             " WHERE provider=? AND subject=?", (provider, subject)).fetchone()
            if not row:
                if self.signups != "open":
                    db.execute("INSERT OR IGNORE INTO waiting(provider,subject) VALUES(?,?)", (provider, subject))
                    db.execute("DELETE FROM waiting WHERE id IN"
                               " (SELECT id FROM waiting ORDER BY id DESC LIMIT -1 OFFSET ?)", (MAX_WAITING,))
                    return None
                account, _ = create_account(db, provider, subject, now)
            elif row[1]:
                return None
            else:
                account = row[0]
            if SECRET.fullmatch(previous):
                db.execute("DELETE FROM sessions WHERE token=?", (digest(previous),))
            token = secret()
            ttl = DEVICE_SECONDS if device else SESSION_SECONDS
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(token), account, device, now + ttl))
            return token, ttl

    def request(self, token, action, value=None):
        if not SECRET.fullmatch(token):
            raise Refused("signed_out")
        with self.transaction(attach=True, read=action == "family") as (db, now):
            row = db.execute("SELECT c.id,a.id,s.device FROM sessions s JOIN accounts a ON a.id=s.account"
                             " JOIN customers c ON c.account=a.id WHERE s.token=? AND s.expires>? AND a.disabled=0",
                             (digest(token), now)).fetchone()
            if not row:
                raise Refused("signed_out")
            customer, account, device_session = row
            if device_session and action in ("remove", "sessions"):
                raise Refused("not_allowed")
            if action == "family":
                return family(db, customer, device_session, now), False
            if action == "people":
                name = clean_name(value)
                check_capacity(db, customer, people=1)
                person = db.execute("INSERT INTO people(customer,name,level) VALUES(?,?,'high')",
                                    (customer, name)).lastrowid
                return dict(id=person, name=name, level="high"), False
            if action == "codes":
                if type(value) is not int or not 0 < value < 2**63:
                    raise Refused("bad_request")
                if not db.execute("SELECT 1 FROM people WHERE id=? AND customer=?", (value, customer)).fetchone():
                    raise Refused("not_found")
                check_capacity(db, customer, devices=1)
                result = issue_code(db, value, now)
                result |= dict(ref=code_ref(digest(result["code"])), left=result["expires"] - now)
                if device_session:
                    db.execute("DELETE FROM sessions WHERE token=?", (digest(token),))
                return result, bool(device_session)
            if action == "remove":
                if not db.execute("DELETE FROM devices WHERE id=? AND person IN"
                                  " (SELECT id FROM people WHERE customer=?)", (value, customer)).rowcount:
                    raise Refused("not_found")
                return {"removed": True}, False
            if action == "session":
                db.execute("DELETE FROM sessions WHERE token=?", (digest(token),))
            elif action == "sessions":
                db.execute("DELETE FROM sessions WHERE account=?", (account,))
            else:
                raise Refused("not_found")
            return {"signed_out": True}, True

    def listing(self):
        with self.transaction(attach=True, read=True) as (db, _):
            for key, provider, subject in db.execute("SELECT id,provider,subject FROM waiting ORDER BY id"):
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
            row = db.execute("SELECT provider,subject FROM waiting WHERE id=?", (key,)).fetchone()
            if not row:
                raise Refused("not_found")
            return create_account(db, *row, now)[1]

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
        with self.transaction(attach=True) as (db, _):
            account = db.execute("SELECT a.id FROM accounts a JOIN customers c ON c.account=a.id"
                                 " WHERE c.id=? AND a.disabled=1", (customer,)).fetchone()
            person = db.execute("DELETE FROM waiting WHERE id=? RETURNING provider,subject", (key,)).fetchone()
            if not account or not person:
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
