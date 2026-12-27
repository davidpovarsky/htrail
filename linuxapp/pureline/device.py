"""This computer's membership and connection. Nothing here draws; every call may take seconds."""
import sys
import threading
import time
from dataclasses import dataclass, replace

from . import Cancelled, Problem
from .join import new_keys
from .vault import Membership

LEVEL_EVERY = 30


@dataclass(frozen=True)
class State:
    joined: bool = False
    profile: bool = False  # the computer has a connection, perhaps made by another user of it
    phase: str = "off"  # off, connecting, checking, on, unconfirmed, failed
    trusted: bool = False
    removed: bool = False
    person: str = ""
    level: str = ""
    busy: bool = False
    error: str | None = None
    offers_apps: bool = False  # the server has the list of apps that cannot be filtered; an older one does not


class Device:
    def __init__(self, network, certificates, vault, service, health):
        self.network, self.certificates, self.vault = network, certificates, vault
        self.service, self.health = service, health
        self.lock = threading.Lock()  # one operation at a time; the regular check never waits for it
        self.member = None
        self.removed = self.failed = self.answered = self.busy = self.offers_apps = False
        self.silent, self.level_read = 0, float("-inf")
        self.error = None
        try:
            self.member = vault.load()
        except Problem as problem:
            self.error = problem.key

    def state(self):
        member, tunnel = self.member, self.network.state()
        if tunnel == "running":
            phase = "on" if self.answered else "checking" if self.silent < 3 else "unconfirmed"
        elif tunnel == "starting":
            phase = "connecting"
        else:
            phase = "failed" if self.failed else "off"
        return State(member is not None, self.network.exists(), phase,
                     member is not None and self.certificates.trusted(member.certificate), self.removed,
                     member.person if member else "", member.level if member else "", self.busy, self.error,
                     self.offers_apps)

    def join(self, code, name):
        def work():
            service = self.service()
            private, public = new_keys()
            joined = service.join(code, public, name)
            try:
                self.network.install(joined, private)
                member = Membership(joined.token, joined.certificate, *service.read(joined.token), service.address())
                self.vault.save(member)
            except BaseException as error:
                # The code is spent, so a half-joined device must not stay on the server.
                for undo in (lambda: service.leave(joined.token), self.network.remove):
                    try:
                        undo()
                    except (Problem, Cancelled):
                        pass
                raise Problem("join.rejected") if isinstance(error, Cancelled) else error
            self.member, self.removed, self.failed = member, False, False
            self.level_read = float("-inf")  # the next check asks at once whether the server has the list of apps
        self._work(work)

    def trust(self):
        self._work(lambda: self.member and self.certificates.trust(self.member.certificate))

    def turn_on(self):
        self._work(self._start)

    def _tell_leaving(self):
        for attempt in (1, 2, 3):
            try:
                return self.service().leave(self.member.token)
            except Problem as problem:
                if problem.key != "join.unreachable" or attempt == 3:
                    raise
                time.sleep(1)  # the ordinary network may need a moment after the tunnel

    def _start(self):
        # Now, because a computer whose level is "blocked" cannot look names up afterwards.
        if self.member and self.network.state() == "stopped":
            try:
                address = self.service().address()
                if address and address != self.member.server:
                    self.member = replace(self.member, server=address)
                    self.vault.save(self.member)
            except Problem:
                pass  # only a help for later; filtering must start without it
        self.answered, self.silent, self.failed = False, 0, False
        try:
            self.network.start()
        except Problem:
            self.failed = True  # the sentence on screen says it; a second message would repeat it

    def turn_off(self):
        self.failed = False
        self._work(self.network.stop)

    def leave(self):
        """The server is told before anything is forgotten: a device it still knows could not join again cleanly."""
        def work():
            if self.member is None:
                return
            # Over the ordinary network: the server closes this computer's tunnel before it answers,
            # so through the tunnel the answer would never arrive.
            connected = self.network.state() != "stopped"
            self.network.stop()
            try:
                self._tell_leaving()
            except Problem as problem:
                if problem.key != "join.removed":
                    if connected:
                        self._start()  # still a member, so filtering must not stay off
                    raise
            # From here the membership is over. If the person refuses a step below, it can be repeated.
            self.removed = True
            self.network.remove()
            self.certificates.remove(self.member.certificate)
            self.vault.save(None)
            self.member, self.removed, self.failed, self.offers_apps = None, False, False, False
        self._work(work)

    def refresh(self):
        """Every few seconds: the filter's own answer, and now and then the level."""
        if self.network.state() == "running":
            answered = self.health()
            self.answered, self.silent = answered, 0 if answered else self.silent + 1
        else:
            self.answered, self.silent = False, 0
        member = self.member
        if member is None or self.busy or time.monotonic() - self.level_read < LEVEL_EVERY:
            return
        self.level_read = time.monotonic()
        try:
            person, level = self._ask(member, "read")
        except Problem as problem:  # offline: the last known level stays on screen
            self.removed = self.removed or (problem.key == "join.removed" and self.member is member)
            return
        if level == "high" and not self.offers_apps:
            self.apps()
        new = replace(member, person=person, level=level)
        if new != member and self.lock.acquire(blocking=False):
            try:
                if self.member is member:
                    self.member = new
                    self.vault.save(new)
            except Problem:
                pass  # shown correctly now, and read again next time
            finally:
                self.lock.release()

    def apps(self):
        """The apps that cannot be filtered, or None when the list cannot be read now."""
        member = self.member
        try:
            if member is None:
                return None
            found = self._ask(member, "apps")
            self.offers_apps = self.offers_apps or self.member is member
            return found
        except Problem as problem:
            self.removed = self.removed or (problem.key == "join.removed" and self.member is member)
            return None

    def choose(self, app, choice):
        """(the list as it is now or None, whether the choice was kept)."""
        try:
            self._ask(self.member, "choose", app, choice)
        except (Problem, AttributeError):
            pass
        # Always read again: saving closes this computer's connections, so the answer to it can get lost.
        now = self.apps()
        return now, now is not None and any(a.id == app and a.choice == choice for a in now.apps)

    def _ask(self, member, question, *values):
        ask = lambda **way: getattr(self.service(), question)(member.token, *values, **way)
        if self.network.state() == "stopped":
            return ask()
        try:
            return ask(around=member.server)
        except Problem as problem:
            if problem.key == "join.removed":
                raise
            return ask()  # some networks let only the tunnel out

    def _work(self, operation):
        with self.lock:
            self.busy, self.error = True, None
            try:
                operation()
            except Problem as problem:
                self.error = problem.key
            except Cancelled:
                pass
            except Exception as error:
                # Only the kind of failure: a message can hold addresses or keys.
                print(f"pureline: {type(error).__name__}", file=sys.stderr)
                self.error = "error.system"
            finally:
                self.busy = False
