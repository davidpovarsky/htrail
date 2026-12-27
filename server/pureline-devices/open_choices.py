"""Open the app choices to devices, after the proxy of the same release is live. Undoes itself on failure.

Run as root from the release folder: python3 -B open_choices.py open HOST | close
Order matters (README): the join service first, the public address last. Close before the proxy goes back to an older
release: that one ignores every block. The registry stays upgraded; older releases can read it.
"""
import fcntl
import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from check_app_release import check

HERE = Path(__file__).resolve().parent
BASE = Path("/srv/pureline-poc")
BACK = BASE / "rollback" / HERE.name
REGISTRY = BASE / "devices/devices.sqlite3"
UNIT = Path("/etc/systemd/system/pureline-devices-join.service")
CADDY = Path("/pds/caddy/etc/caddy/Caddyfile")
MARKER = re.compile(rb"^# (BEGIN|END) PURELINE DEVICE JOIN(?:\r?\n|\Z)", re.M)


def marked(data):
    markers = list(MARKER.finditer(data))
    if [m[1] for m in markers] != [b"BEGIN", b"END"]:
        raise RuntimeError("the marked block must exist exactly once")
    return data[markers[0].start():markers[1].end()]


def with_block(data, block):
    """Other projects share this file, so only our own marked part may change."""
    if marked(block) != block:
        raise RuntimeError("unexpected bytes outside the join block")
    return data.replace(marked(data), block, 1)


def with_release(unit, folder):
    text, count = re.subn(r"(?m)^(ExecStart=/usr/bin/python3 -B )\S+/service\.py ",
                          lambda m: f"{m[1]}{folder}/service.py ", unit)
    if count != 1:
        raise RuntimeError("unexpected join service unit")
    return text


def install_unit(text, *, restore=False):
    with tempfile.NamedTemporaryFile(dir=UNIT.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text.encode())
            f.flush()
            os.fsync(f.fileno())
            tmp.chmod(0o644)
            tmp.replace(UNIT)
        finally:
            tmp.unlink(missing_ok=True)
    subprocess.check_call(["systemctl", "daemon-reload"])
    if restore:
        folder = Path(re.search(r"(?m)^ExecStart=/usr/bin/python3 -B (\S+)/service\.py ", text)[1])
        subprocess.check_call(["/usr/bin/python3", "-B", str(folder / "check_app_release.py"), "proxy"])
    subprocess.check_call(["systemctl", "restart", UNIT.name])


class CaddyChanged(RuntimeError):
    pass


def install_caddy(before, block):
    # Keep the bind-mounted inode. Never truncate before the complete write.
    proposed = with_block(before, block)
    with CADDY.open("r+b", buffering=0) as f:
        def update(data):
            f.seek(0)
            if f.write(data) != len(data):
                raise OSError("short Caddyfile write")
            f.truncate()
            os.fsync(f.fileno())

        fcntl.flock(f, fcntl.LOCK_EX)
        if f.read() != before or not os.path.samestat(os.fstat(f.fileno()), CADDY.stat()):
            raise CaddyChanged("Caddyfile changed before installation")
        if proposed != before:
            try:
                update(proposed)
            except BaseException:
                update(before)
                raise
    for action in ("validate", "reload"):
        subprocess.check_call(["docker", "exec", "caddy", "caddy", action, "--config", "/etc/caddy/Caddyfile",
                               "--adapter", "caddyfile"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def passes(stage, host, tries=15):
    """A restarted service needs a moment before it answers."""
    for left in reversed(range(tries)):
        try:
            return check(stage, host)
        except Exception:
            if not left:
                raise
            time.sleep(1)


def restore_public(before, block, original):
    if marked(before) not in (block, original, (HERE / "Caddyfile.block").read_bytes()):
        raise RuntimeError("join address changed outside activation")
    install_caddy(before, block)


def close(unit, block):
    """Every part is tried, so one failure does not leave the other open."""
    failed = []
    try:
        before = CADDY.read_bytes() if block is not None else None
    except OSError as error:
        failed.append(repr(error))
        before = None

    def restore_join():
        subprocess.check_call(["systemctl", "stop", UNIT.name])
        install_unit(unit, restore=True)

    actions = [restore_join]
    if before is not None:
        actions.append(lambda: restore_public(before, block, block))
    for action in actions:
        try:
            action()
        except Exception as error:
            failed.append(repr(error))
    if failed:
        raise RuntimeError("not everything was put back: " + "; ".join(failed))


def prepare(back):
    original = CADDY.read_bytes()
    proposed = with_block(original, (HERE / "Caddyfile.block").read_bytes())
    rollback = back / "rollback-join.caddy"
    if rollback.exists():
        with_block(original, rollback.read_bytes())
    with tempfile.TemporaryFile(dir=CADDY.parent) as trial:
        trial.write(proposed)
        trial.flush()
        os.fsync(trial.fileno())
    copy = back / "devices-before.sqlite3"
    with closing(sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True)) as live, closing(sqlite3.connect(copy)) as kept:
        live.backup(kept)
        if kept.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("invalid registry backup")
    copy.chmod(0o600)
    (back / "previous-join.service").write_text(UNIT.read_text())
    (back / "previous-join.caddy").write_bytes(marked(original))
    (back / "caddy.sha256").write_text(hashlib.sha256(original).hexdigest())


def main(action, host=None, attempt=None):
    if os.geteuid() != 0:
        raise SystemExit("run as root")
    back = Path(attempt) if attempt else BACK
    saved_unit, saved_block = back / "previous-join.service", back / "previous-join.caddy"
    if action == "prepare":
        return prepare(back)
    if action == "restore-public":
        return restore_public(CADDY.read_bytes(), (back / "rollback-join.caddy").read_bytes(), saved_block.read_bytes())
    if action == "close":
        close(saved_unit.read_text(), saved_block.read_bytes())
        return print("closed")
    if action != "open" or not host:
        raise SystemExit("open HOST | close")
    before = CADDY.read_bytes()
    check("proxy", None)
    new_unit = with_release(UNIT.read_text(), HERE)
    new_block = (HERE / "Caddyfile.block").read_bytes()
    if not attempt:
        back.mkdir(mode=0o700, exist_ok=True)
        prepare(back)
    if (hashlib.sha256(before).hexdigest() != (back / "caddy.sha256").read_text()
            or UNIT.read_text() != saved_unit.read_text()):
        raise RuntimeError("join address changed since preflight")
    try:
        install_unit(new_unit)
        passes("service", None)
        install_caddy(before, new_block)
        passes("public", host)
    except BaseException as error:
        if attempt:
            raise  # Only the activation helper knows which proxy can resume enrollment.
        close(saved_unit.read_text(), None if isinstance(error, CaddyChanged) else saved_block.read_bytes())
        raise
    print("open")


if __name__ == "__main__":
    main(*sys.argv[1:])
