"""Customers, the people in a household, and their devices.

A device makes its own WireGuard key and sends only the public half, so no private key
is ever stored here. Joining needs a one-time code that belongs to one person.
"""
import base64
import hashlib
import ipaddress
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager

# Clear of the server's own networks (10.42/16, Docker, Tailscale) and of the tunnel DNS.
NETWORK = ipaddress.ip_network("10.64.0.0/10")
# "low" and "medium" are missing on purpose: what they hide is not decided yet, and a
# level that silently behaves like another one would mislead the customer.
LEVELS = ("high", "none", "blocked")
PLATFORMS = ("ios", "macos", "windows", "android", "linux")
CODE_SECONDS = 15 * 60
SCHEMA = """
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT UNIQUE, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE, name TEXT NOT NULL, level TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices(id INTEGER PRIMARY KEY AUTOINCREMENT,
  person INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE, name TEXT NOT NULL, platform TEXT NOT NULL,
  public_key TEXT NOT NULL UNIQUE, address TEXT NOT NULL UNIQUE, token BLOB NOT NULL UNIQUE, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS codes(code BLOB PRIMARY KEY,
  person INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
"""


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


def clean_name(value):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 60 or not value.isprintable():
        raise Refused("bad_name")
    return value.strip()


class Registry:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = str(path), clock
        # Not WAL: the proxy opens this file read-only, and WAL readers must write.
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)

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
            if not db.execute("SELECT 1 FROM customers WHERE id=?", (customer,)).fetchone():
                raise Refused("unknown_customer")
            return db.execute("INSERT INTO people(customer,name,level) VALUES(?,?,?)", (customer, clean_name(name), level)).lastrowid

    def set_level(self, person, level):
        if level not in LEVELS:
            raise Refused("unknown_level")
        with self.write() as db:
            if not db.execute("UPDATE people SET level=? WHERE id=?", (level, person)).rowcount:
                raise Refused("unknown_person")

    def make_code(self, person):
        # 50 random bits for 15 minutes: guessing is hopeless, so no lockout that others could trigger.
        code = base64.b32encode(secrets.token_bytes(7)).decode()[:10]
        with self.write() as db:
            if not db.execute("SELECT 1 FROM people WHERE id=?", (person,)).fetchone():
                raise Refused("unknown_person")
            db.execute("DELETE FROM codes WHERE expires<=?", (self.clock(),))
            db.execute("INSERT INTO codes VALUES(?,?,?)", (digest(code), person, int(self.clock()) + CODE_SECONDS))
        return code

    def enroll(self, code, public_key, name, platform):
        key, name = clean_key(public_key), clean_name(name)
        if platform not in PLATFORMS:
            raise Refused("bad_platform")
        token = secrets.token_urlsafe(32)
        with self.write() as db:
            row = db.execute("DELETE FROM codes WHERE code=? AND expires>? RETURNING person",
                             (digest(str(code).strip().upper()), self.clock())).fetchone()
            if row is None:
                raise Refused("bad_code")
            if db.execute("SELECT 1 FROM devices WHERE public_key=?", (key,)).fetchone():
                raise Refused("key_in_use")
            device = db.execute("INSERT INTO devices(person,name,platform,public_key,address,token,created) VALUES(?,?,?,?,?,?,?)",
                                (row[0], name, platform, key, "", digest(token), int(self.clock()))).lastrowid
            if device >= NETWORK.num_addresses - 1:
                raise Refused("network_full")
            # From the row number, which is never reused: a new device cannot inherit
            # connections or remembered decisions of a removed one.
            address = str(NETWORK[device])
            db.execute("UPDATE devices SET address=? WHERE id=?", (address, device))
        return {"device": device, "address": address, "token": token}

    def remove_device(self, device):
        with self.write() as db:
            if not db.execute("DELETE FROM devices WHERE id=?", (device,)).rowcount:
                raise Refused("unknown_device")

    def device_by_token(self, token):
        rows = self.read("SELECT d.id,d.name,d.platform,d.address,p.name,p.level FROM devices d JOIN people p ON p.id=d.person"
                         " WHERE d.token=?", digest(token))
        return dict(zip(("device", "name", "platform", "address", "person", "level"), rows[0])) if rows else None

    def peers(self):
        return self.read("SELECT public_key,address FROM devices ORDER BY id")


class Levels:
    """The proxy's read-only view: tunnel address -> level, reloaded only after a change."""

    def __init__(self, path):
        self.path, self.db, self.version, self.known = str(path), None, None, {}

    def refresh(self):
        """Return the addresses whose level changed or that were removed."""
        if self.db is None:
            self.db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=1)
        version = self.db.execute("PRAGMA data_version").fetchone()[0]
        if version == self.version:
            return set()
        fresh = dict(self.db.execute("SELECT d.address,p.level FROM devices d JOIN people p ON p.id=d.person"))
        changed = {a for a, level in self.known.items() if fresh.get(a) != level}
        self.known, self.version = fresh, version
        return changed

    def get(self, address):
        return self.known.get(address)
