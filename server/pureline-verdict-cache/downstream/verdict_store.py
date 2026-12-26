"""Verdicts of already judged images, kept on disk and shared by every user.

Exactly the same bytes, judged by exactly the same engine, get the same answer without
the GPU, also after a restart or a new release. A change of engine, model or threshold
changes the engine id, so older answers are simply never found again.

Privacy: a row holds no address, site, user or time of day, only the last day it was
used. Its name is a keyed hash, and its content (for a hidden image, the blurred copy)
is encrypted with a key that needs the original image. The disk alone, even together
with the secret file, cannot show or list any image.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = b"pureline-verdict-1"
MAX_BYTES = 512 * 1024 * 1024
MAX_RECORD = 1024 * 1024
IDLE_DAYS = 90
PRUNE_EVERY = 500
MAX_PENDING_WRITES = 64
ROW_OVERHEAD = 120
OPEN_ATTEMPTS = 10


def cacheable(result):
    """Failures and incomplete inspections must be judged again."""
    decision = result.get("decision", {})
    return (decision.get("action") in {"allow", "blur", "replace"}
            and decision.get("modelEvidenceComplete") is True)


class VerdictStore:
    """Any problem here is a miss: the image is then judged as if there were no store."""

    def __init__(self, path, *, max_bytes=MAX_BYTES, idle_days=IDLE_DAYS, today=None):
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.idle_days = idle_days
        self.today = today or (lambda: int(time.time() // 86400))
        self.metrics = Counter()
        self.pending = 0
        self.writes = 0
        self.total = 0
        self.db = None
        # One thread owns the connection, so the proxy's event loop never waits for the disk.
        self.thread = ThreadPoolExecutor(1, "pureline-verdicts")
        self.thread.submit(self._guard, self._open)

    def _guard(self, work, *args):
        try:
            return work(*args)
        except Exception:
            self.metrics["errors"] += 1
            return None

    def _open(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.secret = self._load_secret()
        for attempt in range(OPEN_ATTEMPTS):
            try:
                self.db = self._connect()
                break
            except sqlite3.OperationalError:
                # Another proxy process may be creating the file at this moment.
                if attempt == OPEN_ATTEMPTS - 1:
                    raise  # Locked or no space: the file itself may be fine.
                time.sleep(.2)
            except sqlite3.DatabaseError:
                # A damaged cache has nothing worth repairing.
                for suffix in ("", "-wal", "-shm"):
                    Path(str(self.path) + suffix).unlink(missing_ok=True)
                self.db = self._connect()
                break
        self._prune()

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=1, isolation_level=None, check_same_thread=False)
        try:
            os.chmod(self.path, 0o600)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("CREATE TABLE IF NOT EXISTS verdicts"
                       "(id BLOB PRIMARY KEY, day INTEGER NOT NULL, size INTEGER NOT NULL, sealed BLOB NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS verdicts_day ON verdicts(day)")
            self.total = db.execute("SELECT COALESCE(SUM(size), 0) FROM verdicts").fetchone()[0]
        except BaseException:
            db.close()
            raise
        return db

    def _load_secret(self):
        path = self.path.with_name("verdicts.key")
        if not path.exists():
            # Complete before it gets its name: a second proxy process starting at the same
            # moment read a half-written key, deleted it, and each kept a key of its own.
            handle, draft = tempfile.mkstemp(dir=path.parent, prefix="verdicts.key.")
            try:
                with os.fdopen(handle, "wb") as file:
                    file.write(os.urandom(32))
                os.link(draft, path)
            except FileExistsError:
                pass
            finally:
                os.unlink(draft)
        secret = path.read_bytes()
        if len(secret) != 32:
            path.unlink()  # Cut off while it was written; the next start makes a new one.
            raise ValueError("verdict key unusable")
        return secret

    def _keys(self, engine, content, mime):
        digest = hashlib.sha256(content).digest()
        identity = b"\0".join((FORMAT, engine.encode(), mime.lower().strip().encode(), digest))
        return (hmac.digest(self.secret, b"name\0" + identity, "sha256"),
                hmac.digest(self.secret, b"seal\0" + identity, "sha256"), digest.hex())

    def _read(self, engine, content, mime):
        if self.db is None:
            return None
        name, key, digest = self._keys(engine, content, mime)
        row = self.db.execute("SELECT day, sealed FROM verdicts WHERE id=?", (name,)).fetchone()
        if row is None:
            return None
        day, sealed = row
        # Decryption also proves that nobody changed the answer on disk.
        result = json.loads(AESGCM(key).decrypt(sealed[:12], sealed[12:], name))
        if result["content_hash"] != digest or not cacheable(result):
            raise ValueError("stored verdict invalid")
        if day != self.today():
            self.db.execute("UPDATE verdicts SET day=? WHERE id=?", (self.today(), name))
        self.metrics["hits"] += 1
        return result

    def _write(self, engine, content, mime, result):
        if self.db is None:
            return
        name, key, digest = self._keys(engine, content, mime)
        if result.get("content_hash") != digest:
            raise ValueError("verdict of another image")
        plain = json.dumps(result, separators=(",", ":")).encode()
        if len(plain) > MAX_RECORD:
            return
        nonce = os.urandom(12)
        sealed = nonce + AESGCM(key).encrypt(nonce, plain, name)
        size = len(sealed) + ROW_OVERHEAD
        added = self.db.execute("INSERT OR IGNORE INTO verdicts VALUES (?,?,?,?)",
                                (name, self.today(), size, sealed)).rowcount
        if added:
            self.total += size
            self.metrics["stored"] += 1
        self.writes += 1
        if self.total > self.max_bytes or self.writes % PRUNE_EVERY == 0:
            self._prune()

    def _prune(self):
        """Drop what nobody asked for lately, then the longest unused if still too big."""
        self.db.execute("DELETE FROM verdicts WHERE day < ?", (self.today() - self.idle_days,))
        self.total = self.db.execute("SELECT COALESCE(SUM(size), 0) FROM verdicts").fetchone()[0]
        excess = self.total - self.max_bytes * 9 // 10 if self.total > self.max_bytes else 0
        if excess > 0:
            drop = []
            for rowid, size in self.db.execute("SELECT rowid, size FROM verdicts ORDER BY day, rowid"):
                drop.append((rowid,))
                self.total -= size
                excess -= size
                if excess <= 0:
                    break
            self.db.execute("BEGIN")
            self.db.executemany("DELETE FROM verdicts WHERE rowid=?", drop)
            self.db.execute("COMMIT")

    async def get(self, engine, content, mime):
        if not engine:
            return None
        return await asyncio.get_running_loop().run_in_executor(
            self.thread, self._guard, self._read, engine, content, mime)

    def put(self, engine, content, mime, result):
        """Save in the background. A slow disk loses savings, never delays an image."""
        if not engine or not cacheable(result) or self.pending >= MAX_PENDING_WRITES:
            return
        self.pending += 1
        kept = {k: v for k, v in result.items() if k not in ("pureline_timings", "remote_timings")}
        self.thread.submit(self._guard, self._write, engine, content, mime, kept).add_done_callback(self._written)

    def _written(self, _):
        self.pending -= 1

    def close(self):
        def finish():
            if self.db is not None:
                self.db.close()
                self.db = None
        try:
            self.thread.submit(self._guard, finish)
        except RuntimeError:
            return  # Closed before.
        self.thread.shutdown(wait=True)
