#!/bin/bash
# Run as root. Only our marked block may change in the shared, bind-mounted file.
set -euo pipefail
here=$(dirname "$(readlink -f "$0")") file=/pds/caddy/etc/caddy/Caddyfile
case "$#:${1-}" in
    0:) block=Caddyfile.block ;;
    1:accounts) block=Caddyfile.accounts.block ;;
    *) echo "usage: $0 [accounts]" >&2; exit 2 ;;
esac
exec 9<"$file"
flock -n 9 || { echo "shared Caddyfile is locked" >&2; exit 1; }
backup=$(mktemp "$file.before-pureline-join-$(date -u +%Y%m%d-%H%M%S).XXXXXX")
cp -p "$file" "$backup"
python3 -B - "$file" "$backup" "$here/$block" <<'PY'
import os
import subprocess
import sys
from pathlib import Path

file, backup, source = map(Path, sys.argv[1:])
old, block = backup.read_bytes(), source.read_bytes()
start, end = b"# BEGIN PURELINE DEVICE JOIN", b"# END PURELINE DEVICE JOIN"
if not (block.startswith(start + b"\n") and block.endswith(end + b"\n")
        and block.count(start) == block.count(end) == 1):
    raise SystemExit("invalid new join block")
if start not in old and end not in old:
    result = old + b"\n" + block
else:
    lines = old.splitlines(keepends=True)
    if old.count(start) != 1 or old.count(end) != 1:
        raise SystemExit("ambiguous join markers")
    begin = lines.index(start + b"\n")
    finish = lines.index(end + b"\n", begin + 1)
    if b"".join(lines[begin:finish + 1]) not in [
            source.with_name(name).read_bytes() for name in ("Caddyfile.block", "Caddyfile.accounts.block")]:
        raise SystemExit("unknown join block, refusing to overwrite")
    result = b"".join(lines[:begin] + [block] + lines[finish + 1:])


def caddy(action, data=None):
    # stdin works even when only the file itself is mounted in the container.
    cmd = ["docker", "exec"]
    if data is not None:
        cmd.append("-i")
    cmd += ["caddy", "caddy", action, "--config", "-" if data is not None else "/etc/caddy/Caddyfile",
            "--adapter", "caddyfile"]
    subprocess.run(cmd, input=data, check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


active = Path("/srv/pureline-poc/rollback/active")
attempt = Path(active.read_text()) if active.exists() else None
if attempt:
    if not (attempt / "release_ops.py").is_file():
        raise SystemExit("Active rollback has no release_ops.py. "
                         "Leave the plain block in place until the accounts release is active.")
    sys.path.insert(0, str(attempt))
    from release_ops import finish_caddy, save_caddy

with file.open("r+b", buffering=0) as live:
    def verify(expected):
        live.seek(0)
        if not os.path.samefile(9, file) or not os.path.samefile(9, live.fileno()) or live.read() != expected:
            raise SystemExit(f"STOP: shared Caddyfile changed, refusing to overwrite or reload. Backup: {backup}")

    # Track even a short write so that recovery only replaces our own bytes.
    expected = old

    def publish(data):
        global expected
        if attempt:
            verify(expected)
            save_caddy(attempt, expected, data)
        verify(expected)
        live.seek(0)
        written = live.write(data)
        expected = data[:written] + expected[written:]
        if written != len(data):
            raise OSError("short Caddyfile write")
        live.truncate()
        expected = data
        os.fsync(live.fileno())
        verify(data)
        if attempt:
            finish_caddy(attempt)

    try:
        caddy("validate", result)
        publish(result)
        caddy("reload")
        verify(result)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"join installation failed ({error}), checking backup {backup}", file=sys.stderr)
        try:
            if expected != old:
                publish(old)
            verify(old)
            caddy("reload")
            verify(old)
        except (OSError, subprocess.SubprocessError) as recovery:
            raise SystemExit(f"RECOVERY FAILED: check Caddy and {backup} immediately ({recovery})")
        raise SystemExit("previous Caddyfile verified and reloaded")
PY
echo "open; previous file: $backup"
