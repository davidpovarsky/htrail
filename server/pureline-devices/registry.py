"""Customers, the people in a household, and their devices.

A device makes its own WireGuard key and sends only the public half, so no private key
is ever stored here. Joining needs a one-time code that belongs to one person.
"""
import base64
import hashlib
import ipaddress
import os
import secrets
import sqlite3
import sys
import time
from functools import cache
from pathlib import Path
from contextlib import closing, contextmanager

# Clear of the server's own networks (10.42/16, Docker, Tailscale) and of the tunnel DNS.
NETWORK = ipaddress.ip_network("10.64.0.0/10")
# "low" and "medium" are missing on purpose: what they hide is not decided yet, and a
# level that silently behaves like another one would mislead the customer.
LEVELS = ("high", "none", "blocked")
PLATFORMS = ("ios", "macos", "windows", "android", "linux")
CODE_SECONDS = 15 * 60
JOINED_SECONDS = 86400
CHOICE_TABLES = {"person": "people", "device": "devices"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT UNIQUE, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE, name TEXT NOT NULL, level TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices(id INTEGER PRIMARY KEY AUTOINCREMENT,
  person INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE, name TEXT NOT NULL, platform TEXT NOT NULL,
  public_key TEXT NOT NULL UNIQUE, address TEXT NOT NULL UNIQUE, token BLOB NOT NULL UNIQUE, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS codes(code BLOB PRIMARY KEY,
  person INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS person_app_choices(
  person INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE, app TEXT NOT NULL,
  choice TEXT NOT NULL CHECK(choice IN ('block','open')), PRIMARY KEY(person,app));
CREATE TABLE IF NOT EXISTS device_app_choices(
  device INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE, app TEXT NOT NULL,
  choice TEXT NOT NULL CHECK(choice IN ('block','open')), PRIMARY KEY(device,app));
"""


# The manager's rows come last, replacing any device choice for the same app.
CHOICES = """
SELECT d.address,c.app,c.choice,0 AS managed FROM devices d JOIN device_app_choices c ON c.device=d.id
UNION ALL
SELECT d.address,c.app,c.choice,1 AS managed FROM devices d JOIN person_app_choices c ON c.person=d.person
"""


def check_schema(db):
    # Prepare the queries even for empty tables. Never repair missing policy data with empty rows.
    db.execute(CHOICES + " LIMIT 0")
    db.execute("SELECT d.undecided,d.choice_version,p.choice_version FROM devices d,people p LIMIT 0")
    triggers = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    if any(f"{owner}_choice_{op}" not in triggers for owner in CHOICE_TABLES for op in ("insert", "update", "delete")):
        raise sqlite3.DatabaseError("missing app choice triggers")


def upgrade(db):
    # Also accept an intact, unmarked database from the first app-choice implementation.
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    existing = any(row[1] == "undecided" for row in db.execute("PRAGMA table_info(devices)"))
    if existing or tables & {"person_app_choices", "device_app_choices"}:
        db.execute(CHOICES + " LIMIT 0")
        db.execute("SELECT undecided FROM devices LIMIT 0")
    for statement in SCHEMA.strip().rstrip(";").split(";"):
        db.execute(statement)
    if not existing:
        db.execute("ALTER TABLE devices ADD COLUMN undecided TEXT NOT NULL DEFAULT 'today'"
                   " CHECK(undecided IN ('today','block'))")
    for owner, table in CHOICE_TABLES.items():
        db.execute(f"ALTER TABLE {table} ADD COLUMN choice_version INTEGER NOT NULL DEFAULT 0")
        for op, ids in (("insert", f"NEW.{owner}"), ("delete", f"OLD.{owner}"), ("update", f"OLD.{owner},NEW.{owner}")):
            db.execute(f"CREATE TRIGGER {owner}_choice_{op} AFTER {op} ON {owner}_app_choices BEGIN"
                       f" UPDATE {table} SET choice_version=choice_version+1 WHERE id IN ({ids}); END")
    db.execute("PRAGMA user_version=1")


def upgrade_leave(db):
    policy = any(row[1] == "leave" for row in db.execute("PRAGMA table_info(people)"))
    history = any(row[1] == "connected" for row in db.execute("PRAGMA table_info(devices)"))
    if policy != history:
        raise sqlite3.DatabaseError("incomplete leave policy")
    if not policy:
        db.execute("ALTER TABLE people ADD COLUMN leave TEXT NOT NULL DEFAULT 'approval'"
                   " CHECK(leave IN ('approval','free'))")
        # v21 cannot observe handshakes, including for enrollments during rollback.
        db.execute("ALTER TABLE devices ADD COLUMN connected INTEGER NOT NULL DEFAULT 1 CHECK(connected IN (0,1))")
        db.execute("UPDATE people SET leave='free'")


def save_choice(db, owner, key, app, choice):
    table = owner + "_app_choices"
    if choice is None:
        db.execute(f"DELETE FROM {table} WHERE {owner}=? AND app=?", (key, app))
    else:
        db.execute(f"INSERT INTO {table} VALUES(?,?,?) ON CONFLICT({owner},app)"
                   " DO UPDATE SET choice=excluded.choice WHERE choice<>excluded.choice", (key, app, choice))


@cache
def app_catalog():
    # Staging puts both server components in one directory.
    folder = Path(__file__).resolve().parent
    if not (folder / "tls_compatibility.py").exists():
        folder = folder.parent / "pureline-smart-compat"
        sys.path.insert(0, str(folder))
    from tls_compatibility import read_policy
    return read_policy(folder / "tls-compatibility.json", catalog=folder / "cloudflare-do-not-inspect.json",
                       apps=folder / "unfiltered-apps.json").apps


class Refused(ValueError):
    """The request cannot be granted; the text is safe to return."""


def digest(secret):
    return hashlib.sha256(secret.encode()).digest()


def clean_key(value):
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        raw = b""
    if len(raw) != 32 or raw == bytes(32):
        raise Refused("bad_public_key")
    return base64.b64encode(raw).decode()


def stored_code(code):
    return digest(str(code).strip().upper())


def clean_name(value):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 60 or not value.isprintable():
        raise Refused("bad_name")
    return value.strip()


def save_level(db, person, level):
    if level not in LEVELS:
        raise Refused("unknown_level")
    if not db.execute("UPDATE people SET level=? WHERE id=?", (level, person)).rowcount:
        raise Refused("unknown_person")


def person_apps(db, person):
    own = dict(db.execute("SELECT app,choice FROM person_app_choices WHERE person=?", (person,)))
    return {"apps": [{"ios": [], "android": [], **info, "choice": own.get(app)}
                     for app, info in app_catalog().items()]}


def save_leave(db, person, leave, *, customer=None):
    if leave not in ("approval", "free"):
        raise Refused("bad_leave" if customer is None else "bad_request")
    if not db.execute("UPDATE people SET leave=? WHERE id=? AND (? IS NULL OR customer=?)",
                      (leave, person, customer, customer)).rowcount:
        raise Refused("unknown_person" if customer is None else "not_found")


def check_capacity(db, customer, *, people=0, devices=0):
    if people and db.execute("SELECT count(*) FROM people WHERE customer=?", (customer,)).fetchone()[0] + people > 12:
        raise Refused("too_many_people")
    if devices:
        count, = db.execute("SELECT count(*) FROM devices d JOIN people p ON p.id=d.person WHERE p.customer=?",
                            (customer,)).fetchone()
        if count + devices > 30:
            raise Refused("too_many_devices")


def code_ref(stored):
    """Names a code without giving it away."""
    return hashlib.sha256(b"join-ref" + stored).hexdigest()[:20]


def issue_code(db, person, now):
    code = base64.b32encode(secrets.token_bytes(7)).decode()[:10]
    expires = int(now) + CODE_SECONDS
    db.execute("DELETE FROM codes WHERE expires<=?", (now,))
    db.execute("INSERT INTO codes VALUES(?,?,?)", (digest(code), person, expires))
    return {"code": code, "expires": expires}


class Registry:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = str(path), clock
        self.account_limits = False
        # Not WAL: the proxy opens this file read-only, and WAL readers must write.
        with self.write() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                upgrade(db)
            elif version != 1:
                raise sqlite3.DatabaseError("unknown registry version")
            check_schema(db)
            upgrade_leave(db)

    @contextmanager
    def write(self):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        finally:
            db.close()  # rolls back when COMMIT was not reached

    def read(self, sql, *values):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            return db.execute(sql, values).fetchall()

    def add_customer(self, account=None):
        with self.write() as db:
            return db.execute("INSERT INTO customers(account,created) VALUES(?,?)", (account, int(self.clock()))).lastrowid

    def add_person(self, customer, name, level="high"):
        if level not in LEVELS:
            raise Refused("unknown_level")
        with self.write() as db:
            row = db.execute("SELECT account FROM customers WHERE id=?", (customer,)).fetchone()
            if not row:
                raise Refused("unknown_customer")
            if self.account_limits and row[0] is not None:
                check_capacity(db, customer, people=1)
            return db.execute("INSERT INTO people(customer,name,level) VALUES(?,?,?)", (customer, clean_name(name), level)).lastrowid

    def set_level(self, person, level):
        with self.write() as db:
            save_level(db, person, level)

    def set_leave(self, person, leave):
        with self.write() as db:
            save_leave(db, person, leave)

    def apps(self, address):
        rows = self.read(f"SELECT * FROM ({CHOICES}) WHERE address=? ORDER BY managed", address)
        effective = {app: (choice, bool(managed)) for _, app, choice, managed in rows}
        result = []
        for app, info in app_catalog().items():
            choice, managed = effective.get(app, (None, False))
            result.append({**info, "choice": choice, "managed": managed})
        undecided, = self.read("SELECT undecided FROM devices WHERE address=?", address)[0]
        return {"undecided": undecided, "apps": result}

    @staticmethod
    def check_choice(app, choice):
        if app not in app_catalog():
            raise Refused("unknown_app")
        if choice not in ("block", "open", None):
            raise Refused("bad_choice")

    def set_person_choice(self, person, app, choice):
        self.check_choice(app, choice)
        with self.write() as db:
            if not db.execute("SELECT 1 FROM people WHERE id=?", (person,)).fetchone():
                raise Refused("unknown_person")
            save_choice(db, "person", person, app, choice)

    def set_device_choice(self, device, app, choice):
        self.check_choice(app, choice)
        with self.write() as db:
            # Check and write in one transaction, also when clearing an override.
            row = db.execute("SELECT person FROM devices WHERE id=?", (device,)).fetchone()
            if not row:
                raise Refused("unknown_device")
            if db.execute("SELECT 1 FROM person_app_choices WHERE person=? AND app=?", (row[0], app)).fetchone():
                raise Refused("managed")
            save_choice(db, "device", device, app, choice)

    def make_code(self, person):
        # 50 random bits for 15 minutes: guessing is hopeless, so no lockout that others could trigger.
        with self.write() as db:
            if not db.execute("SELECT 1 FROM people WHERE id=?", (person,)).fetchone():
                raise Refused("unknown_person")
            return issue_code(db, person, self.clock())["code"]

    def enroll(self, code, public_key, name, platform, app_choices=False):
        if type(app_choices) is not bool:
            raise Refused("bad_request")
        undecided = "block" if app_choices else "today"
        key, name = clean_key(public_key), clean_name(name)
        if platform not in PLATFORMS:
            raise Refused("bad_platform")
        token = secrets.token_urlsafe(32)
        with self.write() as db:
            row = db.execute("DELETE FROM codes WHERE code=? AND expires>? RETURNING person",
                             (stored_code(code), self.clock())).fetchone()
            if row is None:
                raise Refused("bad_code")
            if db.execute("SELECT 1 FROM devices WHERE public_key=?", (key,)).fetchone():
                raise Refused("key_in_use")
            if self.account_limits:
                owner = db.execute("SELECT c.id FROM customers c JOIN people p ON p.customer=c.id"
                                   " WHERE p.id=? AND c.account IS NOT NULL", row).fetchone()
                if owner:
                    check_capacity(db, owner[0], devices=1)
            device = db.execute("INSERT INTO devices(person,name,platform,public_key,address,token,created,undecided)"
                                " VALUES(?,?,?,?,?,?,?,?)",
                                (row[0], name, platform, key, "", digest(token), int(self.clock()), undecided)).lastrowid
            if device >= NETWORK.num_addresses - 1:
                raise Refused("network_full")
            # From the row number, which is never reused: a new device cannot inherit
            # connections or remembered decisions of a removed one.
            address = str(NETWORK[device])
            db.execute("UPDATE devices SET address=?,connected=0 WHERE id=?", (address, device))
        return {"device": device, "address": address, "token": token}

    def follow_accounts(self):
        """Only with accounts on. A table of its own: v21 and the proxy never read it, and a removed device clears its row."""
        with self.write() as db:
            db.execute("CREATE TABLE IF NOT EXISTS joined(device INTEGER PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,"
                       " ref TEXT NOT NULL)")
        self.account_limits = True

    def forget_joined(self):
        """The mark only serves the page that shows the code."""
        with self.write() as db:
            db.execute("DELETE FROM joined WHERE device IN (SELECT id FROM devices WHERE created<?)", (self.clock() - JOINED_SECONDS,))

    def record_joined(self, device, code):
        with self.write() as db:
            db.execute("INSERT INTO joined VALUES(?,?)", (device, code_ref(stored_code(code))))

    def remove_device(self, device):
        with self.write() as db:
            if not db.execute("DELETE FROM devices WHERE id=?", (device,)).rowcount:
                raise Refused("unknown_device")

    def observe_handshakes(self, read, leaving=None):
        """Remember which tunnels have connected. With `leaving`, remove that device if it may leave by itself."""
        # One transaction, so a change of policy or another sample cannot come in between.
        with self.write() as db:
            if leaving is not None:
                row = db.execute("SELECT d.public_key,d.connected,p.leave FROM devices d"
                                 " JOIN people p ON p.id=d.person WHERE d.id=?", (leaving,)).fetchone()
                if not row:
                    raise Refused("unknown_device")
                public, connected, policy = row
                if policy != "free" and connected:
                    return False
            # A device that may leave anyway does not depend on WireGuard being readable.
            handshakes = {} if leaving is not None and policy == "free" else read()
            removed = leaving is not None and (policy == "free" or handshakes[public] == 0)
            if removed:
                db.execute("DELETE FROM devices WHERE id=?", (leaving,))
            # Also on a refusal. Zero never erases history.
            db.executemany("UPDATE devices SET connected=1 WHERE public_key=? AND connected=0",
                           ((key,) for key, stamp in handshakes.items() if stamp))
            return removed

    def device_by_token(self, token):
        rows = self.read("SELECT d.id,d.name,d.platform,d.address,p.name,p.level,p.leave FROM devices d"
                         " JOIN people p ON p.id=d.person"
                         " WHERE d.token=?", digest(token))
        return dict(zip(("device", "name", "platform", "address", "person", "level", "leave"), rows[0])) if rows else None

    def peers(self):
        return self.read("SELECT public_key,address FROM devices ORDER BY id")


def enrollment_id(device, token_digest):
    # A restored registry can reuse both a row number and its tunnel address.
    return f"{device}-" + hashlib.sha256(b"opening-id" + token_digest).hexdigest()


class Levels:
    """The proxy's read-only view: tunnel address -> level, reloaded only after a change."""

    def __init__(self, path):
        self.path, self.db, self.version, self.known = str(path), None, None, {}
        self.identity = None
        self.enrollments = {}
        self.choices = {}
        self.undecided = {}
        self.has_choices = False
        self.cache = {}

    def owner_choices(self, cache, owner, key, version):
        stamp = (owner, key, version)
        if stamp not in cache:
            rows = self.cache.get(stamp)
            if rows is None:
                rows = dict(self.db.execute(f"SELECT app,choice FROM {owner}_app_choices WHERE {owner}=?", (key,)))
                if any(choice not in ("block", "open") for choice in rows.values()):
                    raise ValueError("invalid stored choice")
            cache[stamp] = rows
        return cache[stamp]

    def file_identity(self):
        info = os.stat(self.path)
        return info.st_dev, info.st_ino

    def refresh(self):
        """Return removed addresses and those with a changed level or effective app choice."""
        identity = self.file_identity()
        if identity != self.identity:
            # Both SQLite's data_version and owner counters can repeat in a restored file.
            # Keep the published snapshot until the replacement passes every read.
            db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=.01)
            if self.db is not None:
                self.db.close()
            self.db, self.identity, self.version, self.cache = db, identity, None, {}
        version = self.db.execute("PRAGMA data_version").fetchone()[0]
        if version == self.version:
            return set()
        choices, cache, fresh, undecided, enrollments = {}, {}, {}, {}, {}
        # Publish one complete snapshot. After upgrade a missing table is a read failure.
        with self.db:
            self.db.execute("BEGIN")
            if self.has_choices or self.db.execute("PRAGMA user_version").fetchone()[0] or self.db.execute(
                "SELECT 1 FROM pragma_table_info('devices') WHERE name='undecided' UNION ALL "
                "SELECT 1 FROM sqlite_master WHERE name IN ('device_app_choices','person_app_choices')"
            ).fetchone():
                check_schema(self.db)
                rows = self.db.execute("SELECT d.address,p.level,d.undecided,d.id,d.choice_version,p.id,p.choice_version,d.token"
                                       " FROM devices d JOIN people p ON p.id=d.person")
                for address, level, start, device, dv, person, pv, token in rows:
                    stamp = ("enrollment", device, token)
                    enrollments[address] = cache[stamp] = self.cache.get(stamp) or enrollment_id(device, token)
                    fresh[address], undecided[address] = level, start
                    own = self.owner_choices(cache, "device", device, dv)
                    managed = self.owner_choices(cache, "person", person, pv)
                    if own or managed:
                        choices[address] = own | managed if managed else own
                has_choices = True
            else:
                rows = self.db.execute("SELECT d.address,p.level,d.id,d.token FROM devices d JOIN people p ON p.id=d.person")
                for address, level, device, token in rows:
                    fresh[address] = level
                    stamp = ("enrollment", device, token)
                    enrollments[address] = cache[stamp] = self.cache.get(stamp) or enrollment_id(device, token)
                undecided = dict.fromkeys(fresh, "today")
                has_choices = False
        if self.file_identity() != identity:
            raise sqlite3.OperationalError("registry replaced during refresh")
        changed = {a for a, level in self.known.items()
                   if enrollments.get(a) != self.enrollments.get(a) or fresh.get(a) != level
                   or choices.get(a) != self.choices.get(a)
                   or undecided.get(a) != self.undecided.get(a)}
        self.enrollments = enrollments
        self.choices, self.undecided, self.cache = choices, undecided, cache
        self.has_choices = has_choices
        self.known, self.version = fresh, version
        return changed

    def get(self, address):
        return self.known.get(address)
