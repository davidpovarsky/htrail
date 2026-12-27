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
import errno
import hashlib
import hmac
import json
import os
import sqlite3
import shutil
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = b"pureline-verdict-1"
MAX_BYTES = 512 * 1024 * 1024
MAX_RECORD = 1024 * 1024
IDLE_DAYS = 90
PRUNE_EVERY = 500
MAX_PENDING_WRITES = 64
ROW_OVERHEAD = 120
SPACE_INTERVAL = 64 * 1024 * 1024
MIN_FREE = 700 * 1024 * 1024
JOURNAL_LIMIT = 4 * 1024 * 1024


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
        self.read_only = False
        self.next_space_check = 0
        self.bytes_written = 0
        self.writable = False
        self.db = None
        # One thread owns the connection, so the proxy's event loop never waits for the disk.
        self.thread = ThreadPoolExecutor(1, "pureline-verdicts")
        self.thread.submit(self._guard, self._open)

    def _guard(self, work, *args):
        try:
            return work(*args)
        except Exception as error:
            if (getattr(error, "errno", None) == errno.ENOSPC
                    or getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL):
                self.next_space_check = 0
            self.metrics["errors"] += 1
            return None

    def _open(self):
        self.read_only = not self._can_write()
        if self.read_only:
            if self.path.is_file():
                self.secret = self.path.with_name("verdicts.key").read_bytes()
                self.db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
                self._measure()
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.secret = self._load_secret()
        try:
            self.db = self._connect()
        except sqlite3.DatabaseError as error:
            if isinstance(error, sqlite3.OperationalError):
                raise  # Locked or no space: the file itself may be fine.
            # A damaged cache has nothing worth repairing.
            for suffix in ("", "-wal", "-shm"):
                Path(str(self.path) + suffix).unlink(missing_ok=True)
            self.db = self._connect()
        self._prune()

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=1, isolation_level=None, check_same_thread=False)
        try:
            os.chmod(self.path, 0o600)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(f"PRAGMA journal_size_limit={JOURNAL_LIMIT}")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("CREATE TABLE IF NOT EXISTS verdicts"
                       "(id BLOB PRIMARY KEY, day INTEGER NOT NULL, size INTEGER NOT NULL, sealed BLOB NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS verdicts_day ON verdicts(day)")
            self.total = db.execute("SELECT COALESCE(SUM(size), 0) FROM verdicts").fetchone()[0]
        except BaseException:
            db.close()
            raise
        return db

    def _can_write(self):
        now = time.monotonic()
        if now >= self.next_space_check or self.bytes_written >= SPACE_INTERVAL:
            self.bytes_written = 0
            self.next_space_check = now + 60
            self.writable = False
            try:
                folder = next(p for p in self.path.parents if p.exists())
                self.writable = shutil.disk_usage(folder).free >= MIN_FREE
            except OSError:
                pass
        return self.writable

    def _measure(self, written=0):
        allocated = 0
        for suffix in ("", "-wal", "-shm"):
            try:
                allocated += Path(str(self.path) + suffix).stat().st_blocks * 512
            except FileNotFoundError:
                pass
        # WAL growth can exceed payload size. Reused pages still count toward the next sample.
        self.bytes_written += max(written, allocated - self.metrics.get("disk_bytes", allocated))
        self.metrics["disk_bytes"] = allocated

    def _load_secret(self):
        path = self.path.with_name("verdicts.key")
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(handle, "wb") as file:
                file.write(os.urandom(32))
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
        today = self.today()
        if day < today - self.idle_days:
            self._discard(name, day, sealed)
            return None
        try:
            # Decryption also proves that nobody changed the answer on disk.
            result = json.loads(AESGCM(key).decrypt(sealed[:12], sealed[12:], name))
            if result["content_hash"] != digest or not cacheable(result):
                raise ValueError("stored verdict invalid")
        except (InvalidTag, ValueError, KeyError, TypeError):
            self._discard(name, day, sealed)
            raise
        if day != today and not self.read_only and self._can_write():
            self.db.execute("UPDATE verdicts SET day=? WHERE id=?", (today, name))
        self.metrics["hits"] += 1
        return result

    def _discard(self, name, day, sealed):
        if self.read_only or not self._can_write():
            return
        # INSERT OR IGNORE must not keep a bad row forever. A peer may already have refreshed it.
        self.db.execute("DELETE FROM verdicts WHERE id=? AND day=? AND sealed=?", (name, day, sealed))

    def _write(self, engine, content, mime, result):
        if not self._can_write():
            return
        if self.read_only:
            if self.db is not None:
                self.db.close()
                self.db = None
            self._open()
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
        self._measure(size if added else 0)
        if self.total > self.max_bytes or self.writes % PRUNE_EVERY == 0:
            self._prune()

    def _prune(self):
        """Drop what nobody asked for lately, then the longest unused if still too big."""
        self._measure()
        if not self._can_write():
            return
        self.db.execute("DELETE FROM verdicts WHERE day < ?", (self.today() - self.idle_days,))
        self.total = self.db.execute("SELECT COALESCE(SUM(size), 0) FROM verdicts").fetchone()[0]
        if self.total <= self.max_bytes:
            return
        # Keep rowids stable through deletion and release the writer lock even on a failed trim.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.total = self.db.execute("SELECT COALESCE(SUM(size), 0) FROM verdicts").fetchone()[0]
            if self.total <= self.max_bytes:
                return
            retained = self.total
            drop = []
            for rowid, size in self.db.execute("SELECT rowid, size FROM verdicts ORDER BY day, rowid"):
                drop.append((rowid,))
                retained -= size
                if retained <= self.max_bytes * 9 // 10:
                    break
            self.db.executemany("DELETE FROM verdicts WHERE rowid=?", drop)
        self.total = retained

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
