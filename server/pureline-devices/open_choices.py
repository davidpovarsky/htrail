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


def install_unit(text):
    UNIT.write_text(text)
    subprocess.check_call(["systemctl", "daemon-reload"])
    subprocess.check_call(["systemctl", "restart", UNIT.name])


def install_caddy(text):
    CADDY.write_text(text)  # in place: the web server's container sees this very file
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
    for action in (lambda: install_caddy(with_block(CADDY.read_text(), block)), lambda: install_unit(unit)):
        try:
            action()
        except Exception as error:
            failed.append(repr(error))
    if failed:
        raise RuntimeError("not everything was put back: " + "; ".join(failed))


def main(action, host=None):
    if os.geteuid() != 0 or action not in ("open", "close") or (action == "open" and not host):
        raise SystemExit("run as root: open HOST | close")
    saved_unit, saved_block = BACK / "previous-join.service", BACK / "previous-join.caddy"
    if action == "close":
        close(saved_unit.read_text(), saved_block.read_text())
        return print("closed")
    check("proxy", None)
    new_unit = with_release(UNIT.read_text(), HERE)
    new_caddy = with_block(CADDY.read_text(), (HERE / "Caddyfile.block").read_text())
    BACK.mkdir(mode=0o700, exist_ok=True)
    copy = BACK / "devices-before.sqlite3"
    if not saved_block.exists():  # written last: a second attempt must keep the first, original state
        copy.unlink(missing_ok=True)
        with closing(sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True)) as live, closing(sqlite3.connect(copy)) as kept:
            live.backup(kept)
        copy.chmod(0o600)
        saved_unit.write_text(UNIT.read_text())
        saved_block.write_text(BLOCK.search(CADDY.read_text())[0])
    try:
        install_unit(new_unit)
        passes("service", None)
        install_caddy(new_caddy)
        passes("public", host)
    except BaseException:
        close(saved_unit.read_text(), saved_block.read_text())
        print("failed, the earlier join service and address are back")
        raise
    print("open")


if __name__ == "__main__":
    main(*sys.argv[1:])
