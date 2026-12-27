"""The computer's lock. Only this service writes it, one request at a time."""
import errno
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import selectors
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from gi.repository import GLib

from . import Cancelled, Problem
from .certificate import Certificates, HELPER
from .guard_client import LIMIT, SOCKET, peer_uid
from .join import JoinService
from .network import Network

FILE = Path("/var/lib/pureline/lock")
CHECK_EVERY = 30
BOOT = Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def uptime():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def delay(wrong):
    return 0 if wrong < 5 else 60 * min(60, 1 << min(6, wrong - 5))


def checksum(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def read_lock(path):
    record = json.loads(path.read_text())
    # Only the two earlier formats lack a checksum. Never ask about a damaged token:
    # a 401 for the wrong token would release a computer still on the account.
    if not isinstance(record, dict):
        raise ValueError
    if "checksum" in record:
        if record.pop("checksum") != checksum(record):
            raise ValueError
    elif "boot" in record:
        raise ValueError
    if not (re.fullmatch("[0-9a-f]{32}", record["salt"]) and re.fullmatch("[0-9a-f]{64}", record["digest"])
            and re.fullmatch("[a-zA-Z0-9_-]{20,100}", record["token"])
            and isinstance(record["server"], str) and isinstance(record["certificate"], str)
            and type(record["wrong"]) is int and record["wrong"] >= 0
            and isinstance(record["until"], (int, float))):
        raise ValueError
    if "profile" not in record:
        record.update(profile="", owner=None, pending=True, person="", level="")
    if not (all(isinstance(record[k], str) for k in ("person", "level", "profile"))
            and (record["owner"] is None or type(record["owner"]) is int)
            and type(record["pending"]) is bool):
        raise ValueError
    return record


def derive(code, salt):
    return hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt), 200_000).hex()


def approved():
    # Never let a socket client supply a certificate that root will install later.
    return subprocess.run(["/usr/bin/openssl", "x509", "-in", "/etc/pki/ca-trust/source/pureline.pem"],
                          capture_output=True, text=True, timeout=3).stdout


def membership(token, server):
    # Include DNS and every attempt on every interface in one time limit.
    try:
        answer = subprocess.run([sys.executable, "-sP", "-m", "pureline.guard", "device"],
                                input=json.dumps([token, server]), text=True, capture_output=True, timeout=8)
        if answer.returncode == 0:
            return json.loads(answer.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    raise Problem("join.unreachable")


def read_device():
    token, server = json.load(sys.stdin)
    try:
        device = JoinService().device(token, around=server)
        address = str(ipaddress.IPv4Address(device["address"]))
        print(json.dumps(dict(address=address, person=str(device["person"])[:256], level=str(device["level"])[:64])))
    except Problem as problem:
        if problem.key != "join.removed":
            sys.exit(1)
        print("null")  # only a verified HTTPS 401


def write(path, value):
    if value is None:
        path.unlink(missing_ok=True)
    else:
        new = path.with_suffix(".new")
        try:
            with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
                json.dump(value, file)
                file.flush()
                os.fsync(file.fileno())
            new.replace(path)
        finally:
            new.unlink(missing_ok=True)
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def reload_units():
    subprocess.run(["/usr/bin/systemctl", "daemon-reload"], check=True, timeout=12)


class Guard:
    def __init__(self, network, certificates, path=FILE, reload=reload_units):
        self.network, self.certificates, self.path = network, certificates, path
        self.reload = reload
        self.gate = threading.Lock()
        self.removal = path.with_name("removed")
        self.backup = path.with_suffix(".bak")
        self.held = self.removed = None
        self.damaged = False
        for copy in (path, self.backup):
            try:
                held = read_lock(copy)
            except FileNotFoundError:
                continue
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                self.damaged = True
                continue
            self.damaged = False
            self.held = held
            try:
                # A reboot starts a new clock. Count time since boot against the
                # penalty. Old wall-clock deadlines get at most one fresh penalty.
                if held.get("boot") != BOOT:
                    start = 0 if "boot" in held else uptime()
                    held.update(boot=BOOT, until=start + delay(held["wrong"]) if held["until"] else 0)
                elif copy == path and self.backup.is_file() and self.backup.read_bytes() == path.read_bytes():
                    return
                self.save(held)
            except OSError:
                pass  # A failed repair must not prevent serving the good copy.
            return
        if not self.damaged:
            try:
                removed = json.loads(self.removal.read_text())
                if type(removed["owner"]) is int and all(isinstance(removed[k], str)
                                                         for k in ("certificate", "person", "level")):
                    self.removed = removed
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                pass

    def save(self, value):
        changed = (self.held is None) != (value is None)
        if value is None:
            write(self.backup, None)
            write(self.path, None)
        else:
            record = dict(value, checksum=checksum(value))
            try:
                write(self.path, record)
                write(self.backup, record)
            except OSError as error:
                # The original membership is already safe. Keep a receipt or
                # a new penalty in memory even when another file won't fit.
                if changed:
                    write(self.path, None)
                    raise
                if error.errno not in (errno.ENOSPC, errno.EDQUOT):
                    raise
        self.held = value
        if changed:
            self.reload()

    @property
    def locked(self):
        return self.damaged or self.held is not None

    def state(self, uid):
        held = self.held
        record = held or self.removed
        mine = bool(record and record["owner"] == uid)
        return dict(locked=self.locked, mine=mine, removed=bool(self.removed and mine),
                    person=record["person"] if mine else "", level=record["level"] if mine else "",
                    trusted=mine and self.certificates.trusted(record["certificate"]),
                    pending=bool(held and held.get("pending") and (mine or held["owner"] is None)))

    def request(self, action, code="", token="", server="", receipt="", *, uid):
        with self.gate:
            held = self.held
            if self.damaged and action != "state":
                raise Problem("error.system")
            if action == "lock":
                self.lock(code, token, server, uid)
            elif action == "unlock" and held:
                return self.unlock(code, uid)
            elif action == "saved":
                if not held or held.get("recipient") != uid or not receipt or not hmac.compare_digest(held["receipt"], receipt):
                    raise Problem("lock.held")
                self.save(None)
            elif action == "claim":
                if not held or held["owner"] is not None or not hmac.compare_digest(held["token"], token):
                    raise Problem("lock.held")
                self.save(dict(held, owner=uid))
            elif action in ("cleared", "cancel"):
                if not held or not held.get("pending") or held["owner"] not in (uid, None):
                    raise Problem("lock.held")
                if action == "cancel":
                    # The original token proves the keyring still has the membership.
                    if not hmac.compare_digest(held["token"], token):
                        raise Problem("lock.held")
                    self.save(None)
                else:
                    if held["owner"] is None and not hmac.compare_digest(held["token"], token):
                        raise Problem("lock.held")
                    self.save(dict(held, owner=uid, pending=False))
            elif action in ("cleanup", "left"):
                if not self.removed or self.removed["owner"] != uid:
                    raise Problem("error.system")
                if action == "cleanup":
                    return dict(locked=False, certificate=self.removed["certificate"])
                write(self.removal, None)
                self.removed = None
            elif action not in ("state", "unlock"):
                raise Problem("error.system")
            return self.state(uid)

    def lock(self, code, token, server, uid):
        if self.held:
            raise Problem("lock.held")
        # Windows and Android count UTF-16 units, including both halves of a surrogate pair.
        if not 4 <= len(code.encode("utf-16-le")) // 2 <= 64:
            raise Problem("lock.short")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{20,100}", token) or self.network.state() != "running":
            raise Problem("lock.notReady")
        try:
            account = membership(token, str(ipaddress.IPv4Address(server)) if server else "")
        except (Problem, ValueError):
            raise Problem("lock.notReady") from None
        pem = approved()
        if not account or account["address"] != self.network.address() or not pem or not self.certificates.trusted(pem):
            raise Problem("lock.notReady")
        salt = secrets.token_hex(16)
        profile = self.network.profile()
        if self.removed:
            write(self.removal, None)
            self.removed = None
        self.save(dict(salt=salt, digest=derive(code, salt), wrong=0, until=0, boot=BOOT, owner=uid, pending=True,
                       token=token, server=server, certificate=pem, profile=profile, **account))

    def unlock(self, code, uid):
        held = self.held
        if held["until"] > uptime():
            raise Problem("lock.wait")
        if hmac.compare_digest(held["digest"], derive(code, held["salt"])):
            receipt = secrets.token_hex(32)
            self.save(dict(held, recipient=uid, receipt=receipt))
            return {key: self.held[key] for key in ("token", "certificate", "person", "level", "server", "receipt")}
        wrong = held["wrong"] + 1
        until = uptime() + delay(wrong) if wrong >= 5 else 0
        self.save(dict(held, wrong=wrong, until=until))
        raise Problem("lock.wrong")

    def check_account(self):
        current = self.held
        if not current:
            return
        try:
            account = membership(current["token"], current["server"])
            with self.gate:
                if not self.held or self.held["salt"] != current["salt"]:
                    return
                if account is None:
                    removed = {k: self.held[k] for k in ("owner", "person", "level", "certificate")}
                    self.removed = removed
                    try:
                        write(self.removal, removed)
                    except OSError:
                        # Cleanup can wait. Deleting the lock also frees space.
                        self.save(None)
                        write(self.removal, removed)
                        return
                    self.save(None)
                elif any(self.held.get(k) != v for k, v in account.items()):
                    self.save(dict(self.held, **account))
        except (OSError, Problem):
            pass

    def keep_on(self):
        with self.gate:
            try:
                if self.damaged:
                    # NetworkManager may still have the only usable connection.
                    if self.network.state() == "stopped":
                        self.network.activate()
                    return
                if not self.held:
                    return
                if self.held["until"] and self.held["until"] <= uptime():
                    self.save(dict(self.held, until=0))
                if not self.held["profile"]:
                    self.save(dict(self.held, profile=self.network.profile()))
                self.network.restore(self.held["profile"])
            except (Problem, Cancelled, GLib.Error, KeyError, OSError):
                if not self.held:
                    return
            pem = self.held["certificate"]
            try:
                if not self.certificates.trusted(pem):
                    self.certificates.trust(pem)
            except (Problem, Cancelled):
                pass


def answer(guard, link):
    try:
        packet = link.recv(LIMIT + 1)
        if not packet or len(packet) > LIMIT:
            return
        request = json.loads(packet)
        if not isinstance(request, dict) or not all(isinstance(v, str) for v in request.values()):
            return
        response = guard.request(uid=peer_uid(link), **request)
    except Problem as problem:
        response = problem.key
    except Exception:
        response = "error.system"  # exceptions can include the request
    try:
        link.sendall(json.dumps(response).encode())
    except OSError:
        pass


def serve(guard, listener):
    # Wait for packets together. At capacity retire the oldest silent peer
    # so a new caller can always send a code, even during a flood.
    waiting = {}
    with selectors.DefaultSelector() as ready:
        ready.register(listener, selectors.EVENT_READ)
        while True:
            events = ready.select(1 if waiting else None)
            for key, _ in events:
                link = key.fileobj
                if link is listener:
                    link, _ = listener.accept()
                    link.setblocking(False)
                    waiting[link] = time.monotonic() + 1
                    ready.register(link, selectors.EVENT_READ)
                else:
                    ready.unregister(link)
                    del waiting[link]
                    with link:
                        answer(guard, link)
            while waiting:
                oldest = next(iter(waiting))
                if len(waiting) <= 128 and waiting[oldest] > time.monotonic():
                    break
                ready.unregister(oldest)
                del waiting[oldest]
                oldest.close()


def main():
    guard = Guard(Network(interactive=False), Certificates(command=(HELPER,)))
    pending = False

    def restore():
        nonlocal pending
        pending = False
        guard.keep_on()

    def changed():
        nonlocal pending
        if guard.locked and not pending:
            pending = True
            GLib.timeout_add(500, restore)

    def check():
        if guard.locked:
            guard.keep_on()
        if guard.held:
            threading.Thread(target=guard.check_account, daemon=True).start()
        return True

    guard.network.watch(changed)
    GLib.timeout_add_seconds(CHECK_EVERY, check)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        Path(SOCKET).unlink(missing_ok=True)
        listener.bind(SOCKET)
        os.chmod(SOCKET, 0o666)
        listener.listen(socket.SOMAXCONN)
        threading.Thread(target=serve, args=(guard, listener), daemon=True).start()
        check()
        GLib.MainLoop().run()


if __name__ == "__main__":
    if sys.argv[1:] == ["device"]:
        read_device()
    else:
        main()
