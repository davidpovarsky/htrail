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
from contextlib import closing, suppress
from pathlib import Path

from check_app_release import check
from release_ops import CADDY, caddy_folder, control, finish_caddy, install_atomic, marked, pending_caddy, save_caddy, sync

HERE = Path(__file__).resolve().parent
BASE = Path("/srv/pureline-poc")
BACK = BASE / "rollback" / HERE.name
REGISTRY = BASE / "devices/devices.sqlite3"
UNIT = Path("/etc/systemd/system/pureline-devices-join.service")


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
        data = repair_image(back, data, known)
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


def caddy_images(marker):
    paths = marker.parent / "caddy-before", marker.parent / "caddy-after"
    images = tuple(path.read_bytes() for path in paths)
    hashes = json.loads(marker.read_text())
    if not isinstance(hashes, list) or len(hashes) != 2:
        raise CaddyChanged(f"invalid Caddy write hashes in {marker}")
    for path, data, digest in zip(paths, images, hashes):
        if hashlib.sha256(data).hexdigest() != digest:
            raise CaddyChanged(f"damaged Caddy write backup {path}")
    return images


def written_prefix(marker, images, data):
    before, after = images
    if not re.fullmatch(r"caddy-(write|undo)(-\d+)*\.json", marker.name):
        raise CaddyChanged("invalid Caddy write intent")
    _, direction, *lengths = marker.stem.split("-")
    if direction == "undo":
        before, after = after, before
    # Each reversal starts from the exact partial image of the previous write.
    source = before
    for length in lengths:
        n = int(length)
        if not 0 < n <= len(after):
            raise CaddyChanged("invalid Caddy write length")
        source = after[:n] + source[n:]
        before, after = after, before
    n = len(os.path.commonprefix([after, data]))
    if data != after and data != after[:n] + source[n:]:
        raise CaddyChanged("shared file differs from both saved images and any interrupted write")
    return after, n


def repair_image(back, data, known=()):
    marker = pending_caddy(back)
    if not marker:
        return data
    images = caddy_images(marker)
    # Reload may have stopped after a complete write. Other sites can legitimately have changed since.
    with suppress(RuntimeError):
        if marked(data) in known:
            return data
    target, _ = written_prefix(marker, images, data)
    return data if data in images else target


def begin_caddy(back, actual, proposed, *, whole=False):
    pending = pending_caddy(back)
    marker = pending or caddy_folder(back) / "caddy-hashes.json"
    if not marker.exists() and not (back / "complete.json").exists():
        return save_caddy(back, actual, proposed)
    images = caddy_images(marker)
    if proposed not in images or (actual not in images and (whole or not pending)):
        # A manual mode switch or neighboring site edit can require a different pair.
        return save_caddy(back, actual, proposed)
    if actual in images:
        name = "caddy-write" if proposed == images[1] else "caddy-undo"
    else:
        target, n = written_prefix(marker, images, actual)
        name = marker.stem if proposed == target else f"{marker.stem}-{n}"
    if name != marker.stem:
        marker.replace(marker.with_name(name + ".json"))
    sync(marker.parent)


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
            nonlocal expected
            f.seek(0)
            written = f.write(data)
            expected = data[:written] + expected[written:]
            if written != len(data):
                raise OSError("short Caddyfile write")
            verify(expected)
            f.truncate(len(data))
            expected = data
            os.fsync(f.fileno())

        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        actual = f.read()
        logical = repair_image(back, actual, (marked(before),)) if back else actual
        if logical != before:
            raise CaddyChanged("Caddyfile changed before installation")
        verify(actual)
        validate(proposed)
        if proposed != actual:
            if back:
                begin_caddy(back, actual, proposed, whole=actual == before)
            verify(actual)
            expected = actual
            try:
                update(proposed)
            except BaseException:
                verify(expected)
                # Never roll back to a torn source. Its existing intent already covers a retry.
                if expected != actual and actual == logical:
                    if back:
                        begin_caddy(back, expected, actual)
                    verify(expected)
                    update(actual)
                    verify(actual)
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
    if caddy_images(pending_caddy(back)) != (original, proposed):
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
        try:
            before = checked_caddy(previous, block, back)
            if block != block_for(previous):
                raise RuntimeError("rollback block does not match the join unit")
            if action == "restore-public":
                install_caddy(before, block, back)
        except RuntimeError as error:
            folder = caddy_folder(back)
            raise CaddyChanged(f"Caddy: {error}. Shared file {CADDY}, saved pair {folder / 'caddy-before'} "
                               f"and {folder / 'caddy-after'}. If repairing by hand, restore only the block "
                               "between the markers and keep the rest of the shared file unchanged.") from None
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
    try:
        main(*sys.argv[1:])
    except CaddyChanged as error:
        raise SystemExit(str(error)) from None
