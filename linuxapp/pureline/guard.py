"""The computer's lock. Only this service writes it, one request at a time."""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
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
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            json.dump(value, file)
            file.flush()
            os.fsync(file.fileno())
        new.replace(path)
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
        self.held = self.removed = None
        if path.exists():
            self.held = json.loads(path.read_text())
            if not self.held:
                raise ValueError("Invalid lock")
            if "profile" not in self.held:  # upgrade from the first lock, which left the token in the keyring
                self.save(dict(self.held, profile=network.profile(), owner=None, pending=True, person="", level=""))
        elif self.removal.exists():
            self.removed = json.loads(self.removal.read_text())

    def save(self, value):
        changed = (self.held is None) != (value is None)
        write(self.path, value)
        self.held = value
        if changed:
            self.reload()

    def state(self, uid):
        held = self.held
        record = held or self.removed
        mine = bool(record and record["owner"] == uid)
        return dict(locked=bool(held), mine=mine, removed=bool(self.removed and mine),
                    person=record["person"] if mine else "", level=record["level"] if mine else "",
                    trusted=mine and self.certificates.trusted(record["certificate"]),
                    pending=bool(held and held.get("pending") and (mine or held["owner"] is None)))

    def request(self, action, code="", token="", server="", receipt="", *, uid):
        with self.gate:
            held = self.held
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
        self.save(dict(salt=salt, digest=derive(code, salt), wrong=0, until=0, owner=uid, pending=True,
                       token=token, server=server, certificate=pem, profile=profile, **account))

    def unlock(self, code, uid):
        held = self.held
        if held["until"] > time.time():
            raise Problem("lock.wait")
        if hmac.compare_digest(held["digest"], derive(code, held["salt"])):
            if held.get("pending") and held["owner"] not in (None, uid):
                raise Problem("lock.notReady")
            receipt = secrets.token_hex(32)
            self.save(dict(held, recipient=uid, receipt=receipt))
            return {key: self.held[key] for key in ("token", "certificate", "person", "level", "server", "receipt")}
        wrong = held["wrong"] + 1
        until = 0 if wrong < 5 else time.time() + 60 * min(60, 1 << min(6, wrong - 5))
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
                    write(self.removal, removed)
                    self.removed = removed
                    self.save(None)
                elif any(self.held.get(k) != v for k, v in account.items()):
                    self.save(dict(self.held, **account))
        except (OSError, Problem):
            pass

    def keep_on(self):
        with self.gate:
            if not self.held:
                return
            try:
                self.network.restore(self.held["profile"])
            except (Problem, Cancelled, GLib.Error):
                pass
            pem = self.held["certificate"]
            try:
                if not self.certificates.trusted(pem):
                    self.certificates.trust(pem)
            except (Problem, Cancelled):
                pass


def serve(guard, listener):
    while True:
        link, _ = listener.accept()
        with link:
            link.settimeout(1)
            try:
                packet = link.recv(LIMIT + 1)
                if len(packet) > LIMIT:
                    continue
                request = json.loads(packet)
                if not isinstance(request, dict) or not all(isinstance(v, str) for v in request.values()):
                    continue
                answer = guard.request(uid=peer_uid(link), **request)
            except Problem as problem:
                answer = problem.key
            except Exception:
                answer = "error.system"  # exceptions can include the request
            try:
                link.sendall(json.dumps(answer).encode())
            except OSError:
                pass


def main():
    guard = Guard(Network(interactive=False), Certificates(command=(HELPER,)))
    pending = False

    def restore():
        nonlocal pending
        pending = False
        guard.keep_on()

    def changed():
        nonlocal pending
        if guard.held and not pending:
            pending = True
            GLib.timeout_add(500, restore)

    def check():
        if guard.held:
            guard.keep_on()
            threading.Thread(target=guard.check_account, daemon=True).start()
        return True

    guard.network.watch(changed)
    GLib.timeout_add_seconds(CHECK_EVERY, check)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        Path(SOCKET).unlink(missing_ok=True)
        listener.bind(SOCKET)
        os.chmod(SOCKET, 0o666)
        listener.listen(8)
        threading.Thread(target=serve, args=(guard, listener), daemon=True).start()
        check()
        GLib.MainLoop().run()


if __name__ == "__main__":
    if sys.argv[1:] == ["device"]:
        read_device()
    else:
        main()
