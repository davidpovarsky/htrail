"""Open the app choices to devices, after the proxy of the same release is live. Undoes itself on failure.

Run as root from the release folder: python3 -B open_choices.py open HOST | close
Order matters (README): the join service first, the public address last. Close before the proxy goes back to an older
release: that one ignores every block. The registry stays upgraded; older releases can read it.
"""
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
BLOCK = re.compile(r"# BEGIN PURELINE DEVICE JOIN\n.*?# END PURELINE DEVICE JOIN\n", re.S)


def with_block(text, block):
    """Other projects share this file, so only our own marked part may change."""
    if len(BLOCK.findall(text)) != 1 or not BLOCK.fullmatch(block):
        raise RuntimeError("the marked block must exist exactly once")
    return BLOCK.sub(lambda _: block, text)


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


def install_caddy(text):
    # Keep the bind-mounted inode. Never truncate before the complete write.
    before = CADDY.read_bytes()
    with CADDY.open("r+b", buffering=0) as f:
        def update(data):
            f.seek(0)
            if f.write(data) != len(data):
                raise OSError("short Caddyfile write")
            f.truncate()
            os.fsync(f.fileno())

        if text.encode() != before:
            try:
                update(text.encode())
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


def close(unit, block):
    """Every part is tried, so one failure does not leave the other open."""
    failed = []
    def restore_join():
        subprocess.check_call(["systemctl", "stop", UNIT.name])
        install_unit(unit, restore=True)

    for action in (restore_join, lambda: install_caddy(with_block(CADDY.read_text(), block))):
        try:
            action()
        except Exception as error:
            failed.append(repr(error))
    if failed:
        raise RuntimeError("not everything was put back: " + "; ".join(failed))


def prepare(back):
    original = CADDY.read_text()
    proposed = with_block(original, (HERE / "Caddyfile.block").read_text())
    with tempfile.TemporaryFile(dir=CADDY.parent) as trial:
        trial.write(proposed.encode())
        trial.flush()
        os.fsync(trial.fileno())
    copy = back / "devices-before.sqlite3"
    with closing(sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True)) as live, closing(sqlite3.connect(copy)) as kept:
        live.backup(kept)
        if kept.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("invalid registry backup")
    copy.chmod(0o600)
    (back / "previous-join.service").write_text(UNIT.read_text())
    (back / "previous-join.caddy").write_text(BLOCK.search(original)[0])


def main(action, host=None, attempt=None):
    if os.geteuid() != 0:
        raise SystemExit("run as root")
    back = Path(attempt) if attempt else BACK
    saved_unit, saved_block = back / "previous-join.service", back / "previous-join.caddy"
    if action == "prepare":
        return prepare(back)
    if action == "restore-public":
        current = CADDY.read_text()
        previous = saved_block.read_text()
        if BLOCK.search(current)[0] not in (previous, (HERE / "Caddyfile.block").read_text()):
            raise RuntimeError("join address changed outside activation")
        return install_caddy(with_block(current, previous))
    if action == "close":
        close(saved_unit.read_text(), saved_block.read_text())
        return print("closed")
    if action != "open" or not host:
        raise SystemExit("open HOST | close")
    check("proxy", None)
    new_unit = with_release(UNIT.read_text(), HERE)
    new_caddy = with_block(CADDY.read_text(), (HERE / "Caddyfile.block").read_text())
    if not attempt:
        back.mkdir(mode=0o700, exist_ok=True)
        prepare(back)
    elif BLOCK.search(CADDY.read_text())[0] != saved_block.read_text():
        raise RuntimeError("join address changed since preflight")
    try:
        install_unit(new_unit)
        passes("service", None)
        install_caddy(new_caddy)
        passes("public", host)
    except BaseException:
        if attempt:
            raise  # Only the activation helper knows which proxy can resume enrollment.
        close(saved_unit.read_text(), saved_block.read_text())
        print("failed, the earlier join service and address are back")
        raise
    print("open")


if __name__ == "__main__":
    main(*sys.argv[1:])
