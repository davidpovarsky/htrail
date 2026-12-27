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
from .guard_client import LIMIT, SOCKET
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
        print(json.dumps(str(ipaddress.IPv4Address(device["address"]))))
    except Problem as problem:
        if problem.key != "join.removed":
            sys.exit(1)
        print("null")  # only a verified HTTPS 401


class Guard:
    def __init__(self, network, certificates, path=FILE):
        self.network, self.certificates, self.path = network, certificates, path
        self.gate = threading.Lock()
        try:
            self.held = json.loads(path.read_text())
            if not self.held:
                raise ValueError("Invalid lock")
        except FileNotFoundError:
            self.held = None

    def save(self, value):
        if value is None:
            self.path.unlink()
        else:
            new = self.path.with_suffix(".new")
            with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
                json.dump(value, file)
                file.flush()
                os.fsync(file.fileno())
            new.replace(self.path)
        self.held = value
        directory = os.open(self.path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def request(self, action, code="", token="", server=""):
        with self.gate:
            if action == "lock":
                self.lock(code, token, server)
            elif action == "unlock" and self.held:
                self.unlock(code)
            elif action not in ("state", "unlock"):
                raise Problem("error.system")
            return self.held is not None

    def lock(self, code, token, server):
        if self.held:
            raise Problem("lock.held")
        # Windows and Android count UTF-16 units, including both halves of a surrogate pair.
        if not 4 <= len(code.encode("utf-16-le")) // 2 <= 64:
            raise Problem("lock.short")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{20,100}", token) or self.network.state() != "running":
            raise Problem("lock.notReady")
        try:
            address = membership(token, str(ipaddress.IPv4Address(server)) if server else "")
        except (Problem, ValueError):
            raise Problem("lock.notReady") from None
        pem = approved()
        if not address or address != self.network.address() or not pem or not self.certificates.trusted(pem):
            raise Problem("lock.notReady")
        salt = secrets.token_hex(16)
        self.save(dict(salt=salt, digest=derive(code, salt), wrong=0, until=0,
                       token=token, server=server, certificate=pem))

    def unlock(self, code):
        held = self.held
        if held["until"] > time.time():
            raise Problem("lock.wait")
        if hmac.compare_digest(held["digest"], derive(code, held["salt"])):
            self.save(None)
            return
        wrong = held["wrong"] + 1
        until = 0 if wrong < 5 else time.time() + 60 * min(60, 1 << min(6, wrong - 5))
        self.save(dict(held, wrong=wrong, until=until))
        raise Problem("lock.wrong")

    def check_account(self):
        current = self.held
        if current:
            try:
                if membership(current["token"], current["server"]) is None:
                    with self.gate:
                        if self.held and self.held["salt"] == current["salt"]:
                            self.save(None)
            except (OSError, Problem):
                pass

    def keep_on(self):
        with self.gate:
            if not self.held:
                return
            try:
                if self.network.state() == "stopped":
                    self.network.activate()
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
                answer = guard.request(**request)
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
