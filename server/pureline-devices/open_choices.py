"""Open the app choices to devices, after the proxy of the same release is live. Undoes itself on failure.

Run as root from the release folder: python3 -B open_choices.py open HOST | close
Order matters (README): the join service first, the public address last. Close before the proxy goes back to an older
release: that one ignores every block. The registry stays upgraded; older releases can read it.
"""
import argparse
import fcntl
import hashlib
import os
import re
import shlex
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


def join_command(unit):
    [command] = re.findall(r"^ExecStart=/usr/bin/python3 -B (\S+)/service\.py (.+)$", unit, re.M)
    return Path(command[0]), shlex.split(command[1])


def block_for(unit):
    # Match account_http.configured, including empty values, repeated options and --name=value.
    folder, argv = join_command(unit)
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    for name in ("--accounts-db", "--public", "--client-id"):
        parser.add_argument(name)
    args, _ = parser.parse_known_args(argv)
    enabled = args.accounts_db and args.public and args.client_id
    return (folder / ("Caddyfile.accounts.block" if enabled else "Caddyfile.block")).read_bytes()


def checked_caddy(previous_unit, restore=None):
    previous, _ = join_command(previous_unit)
    known = {path.read_bytes() for folder in (previous, HERE)
             for name in ("Caddyfile.block", "Caddyfile.accounts.block")
             if (path := folder / name).is_file()}
    if restore is not None and restore not in known:
        raise RuntimeError("unrecognized saved join block")
    with CADDY.open("rb") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = file.read()
    if marked(data) not in known:
        raise RuntimeError("join address changed outside activation")
    return data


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
    subprocess.check_call(["systemctl", "daemon-reload"], timeout=30)
    if restore:
        folder, _ = join_command(text)
        subprocess.check_call(["/usr/bin/python3", "-B", str(folder / "check_app_release.py"), "proxy"])
    subprocess.check_call(["systemctl", "restart", UNIT.name], timeout=90)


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

        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
                                   "--adapter", "caddyfile"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=30)


def passes(stage, host, tries=15):
    """A restarted service needs a moment before it answers."""
    for left in reversed(range(tries)):
        try:
            return check(stage, host)
        except Exception:
            if not left:
                raise
            time.sleep(1)


def close(unit, saved_block):
    """Restore enrollment even when the shared file or its backup is unavailable."""
    failed = []

    def restore_join():
        subprocess.check_call(["systemctl", "stop", UNIT.name])
        install_unit(unit, restore=True)

    def restore_address():
        if saved_block is not None:
            block = saved_block.read_bytes()
            install_caddy(checked_caddy(unit, block), block)

    for action in (restore_join, restore_address):
        try:
            action()
        except Exception as error:
            failed.append(repr(error))
    if failed:
        raise RuntimeError("not everything was put back: " + "; ".join(failed))


def prepare(back):
    unit = UNIT.read_text()
    rollback = back / "rollback-join.service"
    previous = rollback.read_text() if rollback.exists() else unit
    original = checked_caddy(previous)
    block = block_for(with_release(unit, HERE))
    proposed = with_block(original, block)
    (back / "proposed-join.caddy").write_bytes(block)
    if rollback.exists():
        old_block = block_for(previous)
        with_block(original, old_block)
        (back / "rollback-join.caddy").write_bytes(old_block)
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
    (back / "previous-join.service").write_text(unit)
    (back / "previous-join.caddy").write_bytes(marked(original))
    (back / "caddy.sha256").write_text(hashlib.sha256(original).hexdigest())


def main(action, host=None, attempt=None):
    if os.geteuid() != 0:
        raise SystemExit("run as root")
    back = Path(attempt) if attempt else BACK
    saved_unit, saved_block = back / "previous-join.service", back / "previous-join.caddy"
    if action == "prepare":
        return prepare(back)
    if action in ("check-public", "restore-public"):
        previous = (back / "rollback-join.service").read_text()
        block = (back / "rollback-join.caddy").read_bytes()
        before = checked_caddy(previous, block)
        if block != block_for(previous):
            raise RuntimeError("rollback block does not match the join unit")
        if action == "restore-public":
            install_caddy(before, block)
        return
    if action == "close":
        close(saved_unit.read_text(), saved_block)
        return print("closed")
    if action != "open" or not host:
        raise SystemExit("open HOST | close")
    before = CADDY.read_bytes()
    check("proxy", None)
    new_unit = with_release(UNIT.read_text(), HERE)
    new_block = block_for(new_unit)
    if not attempt:
        back.mkdir(mode=0o700, exist_ok=True)
        prepare(back)
    if (hashlib.sha256(before).hexdigest() != (back / "caddy.sha256").read_text()
            or UNIT.read_text() != saved_unit.read_text() or new_block != (back / "proposed-join.caddy").read_bytes()):
        raise RuntimeError("join address changed since preflight")
    try:
        install_unit(new_unit)
        passes("service", None)
        install_caddy(before, new_block)
        passes("public", host)
    except BaseException as error:
        if attempt:
            raise  # Only the activation helper knows which proxy can resume enrollment.
        close(saved_unit.read_text(), None if isinstance(error, (BlockingIOError, CaddyChanged)) else saved_block)
        raise
    print("open")


if __name__ == "__main__":
    main(*sys.argv[1:])
