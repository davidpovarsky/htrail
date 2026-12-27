"""Persist only authenticated, opaque lookup keys and their lifetimes."""
from collections import OrderedDict
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import threading
import time

from refusal_store import directory, private_json, write_private


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def policy_id(policy):
    return hashlib.sha256(encode([policy.revision, policy.rules, policy.suffixes,
                                  policy.label_endings, policy.owners, policy.families, policy.additions])).hexdigest()


class OpeningStore:
    def __init__(self, path, capacity, ttl):
        self.path = Path(path)
        self.key_name = self.path.name + ".key"
        self.capacity, self.ttl = capacity, ttl
        self.secret = None
        self.restored = OrderedDict()
        self.previous = None
        self.dirty = threading.Event()

    def mac(self, value):
        return hmac.new(self.secret, encode(value), "sha256").hexdigest()

    def tag(self, key, policy, approvals):
        domain = ".".join(key[0].rsplit(".", 2)[-2:])
        return self.mac(["opening", policy, approvals.get(key[0]), approvals.get(domain), key])

    def load(self, now, policy):
        self.restored.clear()
        self.secret = None
        try:
            with directory(self.path) as folder:
                data = private_json(folder, self.path.name)
                self.previous = data
                key = private_json(folder, self.key_name)
                if key is None:
                    key = secrets.token_hex(32)
                    write_private(folder, self.key_name, key)
                if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
                    return
                self.secret = bytes.fromhex(key)
            if data is None:
                return
            saved, rows, mac = data
            elapsed = time.time() - saved
            if (type(saved) not in (int, float) or not elapsed >= 0 or not isinstance(rows, list) or len(rows) > self.capacity
                    or not hmac.compare_digest(mac, self.mac(["file", policy, saved, rows]))):
                return
            live = OrderedDict()
            for tag, expiry, short in rows:
                if (not re.fullmatch("[0-9a-f]{64}", tag) or type(expiry) is not int
                        or type(short) is not bool or not 0 < expiry <= (3600 if short else self.ttl)):
                    return
                if expiry > elapsed:
                    live[tag] = (now + (expiry - elapsed), short)
            self.restored = live
            if len(live) != len(rows):
                self.dirty.set()
        except Exception:
            # Never publish a partial file or print its contents.
            return

    def take(self, key, policy, approvals):
        if self.restored:
            return self.restored.pop(self.tag(key, policy, approvals), None)

    def save(self, snapshot):
        if self.secret is None:
            return
        now, policy, approvals, restored, active = snapshot
        saved = time.time()
        rows = [[tag, int(expiry - now), short]
                for tag, (expiry, short) in restored if expiry - now >= 1]
        # Local release probes must start inspected again after a restart.
        rows.extend([self.tag(key, policy, approvals), int(expiry - now), short]
                    for key, expiry, short in active if expiry - now >= 1 and key[1] not in ("127.0.0.1", "::1"))
        rows = rows[-self.capacity:]
        with directory(self.path) as folder:
            # An older writer must not clobber a replacement key or a newer format at shutdown.
            if private_json(folder, self.key_name) != self.secret.hex():
                return
            if private_json(folder, self.path.name) != self.previous:
                return
            data = [saved, rows, self.mac(["file", policy, saved, rows])]
            write_private(folder, self.path.name, data)
            self.previous = data
