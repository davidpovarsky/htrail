"""Private, date-only summaries. No device identifier crosses the file boundary."""
from collections import OrderedDict
from contextlib import contextmanager
from datetime import date, datetime, UTC
import fcntl
import json
import os
from pathlib import Path
import secrets
import stat

MAX_ROWS = 256
MAX_COUNT = 128
MAX_KEYS = 4096
MAX_BYTES = 131072


@contextmanager
def directory(path):
    # The owner tool also runs against a directory writable by the proxy.
    fd = os.open("/", os.O_DIRECTORY)
    try:
        for part in Path(path).absolute().parent.parts[1:]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def replace_json(folder, name, data, mode=0o600):
    payload = json.dumps(data, separators=(",", ":")).encode("ascii")
    if len(payload) > MAX_BYTES:
        raise ValueError("oversized address file")
    tmp = ".refused-" + secrets.token_hex(12)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=folder)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(payload)
            out.flush()
            if mode == 0o600 and os.geteuid() == 0:
                # A root dismissal must leave the proxy able to read its file.
                os.fchown(out.fileno(), os.fstat(folder).st_uid, -1)
            os.fchmod(out.fileno(), mode)
            os.fsync(out.fileno())
        os.replace(tmp, name, src_dir_fd=folder, dst_dir_fd=folder)
    finally:
        try:
            os.unlink(tmp, dir_fd=folder)
        except FileNotFoundError:
            pass


def write_private(folder, name, data):
    replace_json(folder, name, {"version": 1, "data": data})


def private_json(folder, name):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as src:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_uid != os.fstat(folder).st_uid or info.st_size > MAX_BYTES):
            raise ValueError("unsafe refusals file")
        raw = src.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("oversized refusals file")
    value = json.loads(raw)
    if (not isinstance(value, dict) or value.keys() != {"version", "data"}
            or type(value["version"]) is not int or value["version"] != 1 or value["data"] is None):
        raise ValueError("unknown TLS state format")
    return value["data"]


def read_rows(folder, name, today, host_name, kinds):
    rows = private_json(folder, name)
    if rows is None:
        return {}, False
    if not isinstance(rows, dict) or len(rows) > MAX_ROWS:
        raise ValueError("invalid refusals file")
    dirty = False
    for host, row in list(rows.items()):
        if isinstance(row, dict) and "opened" in row:
            dirty = True
            if row.pop("opened") is not False:
                del rows[host]
                continue
        if (not host or host_name(host) != host or not isinstance(row, dict)
                or row.keys() != {"first", "last", "count", "devices", "kind"}
                or type(row["count"]) is not int or not 1 <= row["count"] <= MAX_COUNT
                or not (row["devices"] == "3+" or type(row["devices"]) is int and row["devices"] in (1, 2))
                or row["kind"] not in kinds):
            raise ValueError("invalid refusal")
        first, last = (date.fromisoformat(row[field]) for field in ("first", "last"))
        if first > last or last > today or str(first) != row["first"] or str(last) != row["last"]:
            raise ValueError("invalid refusal dates")
        if (today - last).days >= 14:
            dirty = True
            del rows[host]
    return rows, dirty


def utc_day():
    return datetime.now(UTC).date()


def remember(mapping, key, value):
    mapping[key] = value
    mapping.move_to_end(key)
    if len(mapping) > MAX_KEYS:
        mapping.popitem(last=False)


class Refusals:
    """Called under the TLS lock except for flush, which runs on the file worker."""
    def __init__(self, path, host_name, thresholds, disconnect, window, success_ttl):
        self.path = Path(path)
        self.host_name, self.thresholds, self.disconnect = host_name, thresholds, disconnect
        self.window, self.success_ttl = window, success_ttl
        self.pending = OrderedDict()
        self.successes = OrderedDict()
        self.retry = OrderedDict()
        self.deleting = set()
        self.evicted_success = {}
        self.changes = OrderedDict()
        self.devices = {}

    def expire(self, now):
        for entries in (self.pending, self.successes):
            while entries and next(iter(entries.values()))[0] <= now:
                entries.popitem(last=False)

    def suppressed(self, host, now):
        return host in self.successes or self.evicted_success.get(hash(host) % MAX_KEYS, 0) > now

    def event(self, key, cid, kind, now):
        self.expire(now)
        host, source = key
        if kind is None:
            if host not in self.successes and len(self.successes) >= MAX_KEYS:
                old, (expires,) = self.successes.popitem(last=False)
                # A collision can suppress a report, never turn a browser into a suspect app.
                self.evicted_success[hash(old) % MAX_KEYS] = expires
            remember(self.successes, host, (now + self.success_ttl,))
            self.changes.pop(host, None)
            for silent in (False, True):
                self.pending.pop((key, silent), None)
            return
        silent = kind == self.disconnect
        if not cid or self.suppressed(host, now):
            return
        # Spare connections must never supply the second certificate alert.
        bucket = key, silent
        day = str(utc_day())
        if bucket not in self.pending:
            remember(self.pending, bucket, (now + self.window, set(), day))
        _, ids, first = self.pending[bucket]
        if cid in ids or len(ids) >= MAX_COUNT:
            return
        ids.add(cid)
        required = 5 if silent else self.thresholds[kind]
        if len(ids) < required:
            return
        change = self.changes.setdefault(host, {"first": first, "count": 0, "sources": set()})
        change["first"] = min(change["first"], first)
        change["last"] = day
        change["count"] = min(MAX_COUNT, change["count"] + (required if len(ids) == required else 1))
        change["kind"] = kind
        sources = change["sources"]
        if len(sources) < 3:
            sources.add(source)
        if len(self.changes) > MAX_ROWS:
            self.changes.popitem(last=False)

    def flush(self, lock, now, today=None):
        today = today or utc_day()
        with lock:
            self.expire(now)
            # Only the worker owns the retry batch. Keep it until replacement succeeds.
            for host, change in self.changes.items():
                old = self.retry.pop(host, None)
                if old:
                    change["first"] = min(old["first"], change["first"])
                    change["count"] = min(MAX_COUNT, change["count"] + old["count"])
                    change["sources"] = set(list(change["sources"] | old["sources"])[:3])
                self.retry[host] = change
                if len(self.retry) > MAX_ROWS:
                    self.retry.popitem(last=False)
            self.changes.clear()
            self.deleting.update(h for h in self.devices if self.suppressed(h, now))
            for h in list(self.retry):
                if self.suppressed(h, now):
                    del self.retry[h]
        with directory(self.path) as folder:
            rows, dirty = read_rows(folder, self.path.name, today, self.host_name, self.thresholds)
            devices = {h: self.devices.get(h, set()) for h in rows}
            for host, change in self.retry.items():
                if (today - date.fromisoformat(change["last"])).days >= 14:
                    continue
                row = rows.setdefault(host, dict(first=change["first"], count=0, devices=1))
                sources = devices.setdefault(host, set())
                for source in change["sources"]:
                    if len(sources) < 3:
                        sources.add(source)
                if row["devices"] != "3+":
                    row["devices"] = "3+" if len(sources) >= 3 else max(row["devices"], len(sources))
                row.update(first=min(row["first"], change["first"]), last=change["last"],
                           count=min(MAX_COUNT, row["count"] + change["count"]),
                           kind=change["kind"])
                dirty = True
            with lock:
                # Keep only actual rows until publication, even if the one-day window ends.
                self.deleting = {h for h in rows if h in self.deleting or self.suppressed(h, now)}
                for host in self.deleting:
                    self.retry.pop(host, None)
                    del rows[host]
                    dirty = True
            while len(rows) > MAX_ROWS:
                del rows[min(rows, key=lambda h: rows[h]["last"])]
            if dirty:
                write_private(folder, self.path.name, rows)
            self.deleting.clear()
            self.retry.clear()
            self.devices = {h: devices[h] for h in rows}
