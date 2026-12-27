"""Open the app choices to devices, after the proxy of the same release is live. Undoes itself on failure.

Run as root from the release folder: python3 -B open_choices.py open HOST | close
Order matters (README): the join service first, the public address last. Close before the proxy goes back to an older
release: that one ignores every block. The registry stays upgraded; older releases can read it.
"""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from check_app_release import check
from release_ops import control, finish_caddy, install_atomic, pending_caddy, save_caddy, sync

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


def checked_caddy(previous_unit, restore=None, back=None):
    previous, _ = join_command(previous_unit)
    known = {path.read_bytes() for folder in (previous, HERE)
             for name in ("Caddyfile.block", "Caddyfile.accounts.block")
             if (path := folder / name).is_file()}
    if restore is not None and restore not in known:
        raise RuntimeError("unrecognized saved join block")
    with CADDY.open("rb") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = file.read()
    if back:
        data = repair_image(back, data)
    if marked(data) not in known:
        raise RuntimeError("join address changed outside activation")
    return data


def install_unit(text, *, restore=False, forward=False):
    install_atomic(text.encode(), UNIT)
    control("daemon-reload", timeout=30)
    if restore:
        folder, _ = join_command(text)
        subprocess.check_call(["/usr/bin/python3", "-B", str(folder / "check_app_release.py"), "proxy"])
    control("restart", UNIT.name, timeout=90, forward=forward)


class CaddyChanged(RuntimeError):
    pass


def caddy_images(back, marker):
    before, after = [(back / name).read_bytes() for name in ("caddy-before", "caddy-after")]
    if [hashlib.sha256(x).hexdigest() for x in (before, after)] != json.loads(marker.read_text()):
        raise CaddyChanged("damaged Caddy write backup")
    return before, after


def repair_image(back, data):
    marker = pending_caddy(back)
    if not marker:
        return data
    before, after = caddy_images(back, marker)
    if marker.name != "caddy-write.json":
        # A return can itself be interrupted while undoing a torn forward write.
        prefix = marker.stem.removeprefix("caddy-undo-")
        if prefix != "full":
            n = int(prefix)
            if not 0 < n <= len(after):
                raise CaddyChanged("invalid Caddy write length")
            after = after[:n] + before[n:]
            if data == after:
                return before  # The return was announced but its source is still torn.
        before, after = after, before
    # A single write at offset zero, interrupted before truncate, leaves exactly this suffix.
    n = len(os.path.commonprefix([after, data]))
    if data in (before, after):
        return data
    if n and data == after[:n] + before[n:]:
        return after
    raise CaddyChanged("shared file differs from both saved images and any interrupted write")


def begin_caddy(back, actual, logical, proposed):
    marker = pending_caddy(back) or back / "caddy-hashes.json"
    if marker.exists() or (back / "complete.json").exists():
        before, after = caddy_images(back, marker)
        if (actual, proposed) == (before, after):
            pending = back / "caddy-write.json"
        elif (logical, proposed) == (after, before):
            # Record the exact source by renaming the synced intent, without allocating another copy.
            prefix = "full" if actual == after else len(os.path.commonprefix([after, actual]))
            pending = back / f"caddy-undo-{prefix}.json"
        else:
            pending = None
        if pending:
            if marker != pending:
                marker.replace(pending)
            sync(back)
            return
    # A manual mode switch or neighboring site edit can require a different pair.
    save_caddy(back, actual, proposed)


def validate(data):
    subprocess.run(["docker", "exec", "-i", "caddy", "caddy", "validate", "--config", "-",
                    "--adapter", "caddyfile"], input=data, check=True, timeout=30,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install_caddy(before, block, back=None):
    # Keep the bind-mounted inode. Never truncate before the complete write.
    proposed = with_block(before, block)
    with CADDY.open("r+b", buffering=0) as f:
        def verify(expected):
            f.seek(0)
            if f.read() != expected or not os.path.samestat(os.fstat(f.fileno()), CADDY.stat()):
                raise CaddyChanged("Caddyfile changed before installation")

        def update(data):
            f.seek(0)
            if f.write(data) != len(data):
                raise OSError("short Caddyfile write")
            f.truncate()
            os.fsync(f.fileno())

        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        actual = f.read()
        logical = repair_image(back, actual) if back else actual
        if logical != before:
            raise CaddyChanged("Caddyfile changed before installation")
        verify(actual)
        validate(proposed)
        if proposed != actual:
            if back and not (actual != logical and logical == proposed):
                begin_caddy(back, actual, logical, proposed)
            verify(actual)
            try:
                update(proposed)
            except BaseException:
                update(actual)
                raise
        verify(proposed)
        subprocess.check_call(["docker", "exec", "caddy", "caddy", "reload", "--config", "/etc/caddy/Caddyfile",
                               "--adapter", "caddyfile"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=30)
        verify(proposed)
        if back:
            finish_caddy(back)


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
        control("stop", UNIT.name, timeout=90)
        install_unit(unit, restore=True)

    def restore_address():
        if saved_block is not None:
            block = saved_block.read_bytes()
            install_caddy(checked_caddy(unit, block, saved_block.parent), block, saved_block.parent)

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
        if marked(original) != old_block:
            raise RuntimeError("public block does not match previous join unit")
    validate(proposed)
    save_caddy(back, original, proposed)
    if caddy_images(back, back / "caddy-write.json") != (original, proposed):
        raise CaddyChanged("Caddy write backup differs from preflight")
    finish_caddy(back)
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
        plan = back / "complete.json"
        if action == "restore-public" and plan.exists():
            data = UNIT.read_bytes()
            if hashlib.sha256(data).hexdigest() != json.loads(plan.read_text())["files"][UNIT.name][2]:
                raise RuntimeError("installed join unit differs from rollback plan")
            previous = data.decode()
        else:
            previous = (back / "rollback-join.service").read_text()
        block = (back / "rollback-join.caddy").read_bytes()
        before = checked_caddy(previous, block, back)
        if block != block_for(previous):
            raise RuntimeError("rollback block does not match the join unit")
        if action == "restore-public":
            install_caddy(before, block, back)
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
        install_unit(new_unit, forward=bool(attempt))
        passes("service", None)
        install_caddy(before, new_block, back)
        passes("public", host)
    except BaseException as error:
        if attempt:
            raise  # Only the activation helper knows which proxy can resume enrollment.
        close(saved_unit.read_text(), None if isinstance(error, (BlockingIOError, CaddyChanged)) else saved_block)
        raise
    print("open")


if __name__ == "__main__":
    main(*sys.argv[1:])
