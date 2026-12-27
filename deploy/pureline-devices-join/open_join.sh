#!/bin/bash
# Run as root. Only our marked block may change in the shared, bind-mounted file.
set -euo pipefail
here=$(dirname "$(readlink -f "$0")") file=/pds/caddy/etc/caddy/Caddyfile
case "$#:${1-}" in
    0:) block=Caddyfile.block ;;
    1:accounts) block=Caddyfile.accounts.block ;;
    *) echo "usage: $0 [accounts]" >&2; exit 2 ;;
esac
backup=$(mktemp "$file.before-pureline-join-$(date -u +%Y%m%d-%H%M%S).XXXXXX")
cp -p "$file" "$backup"
candidate=$(mktemp "$file.join.XXXXXX")
trap 'rm -f "$candidate"' EXIT
python3 - "$backup" "$here/$block" > "$candidate" <<'PY'
import sys
from pathlib import Path

old, block = (Path(name).read_bytes() for name in sys.argv[1:])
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
    result = b"".join(lines[:begin] + [block] + lines[finish + 1:])
sys.stdout.buffer.write(result)
PY
cmp -s "$backup" "$file" || { echo "shared file changed, stopping"; exit 1; }
caddy() { docker exec caddy caddy "$1" --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; }
undo() {
    trap - ERR
    cat "$backup" > "$file"
    caddy reload || echo "reload failed, check Caddy"
    echo "put back $backup"
}
trap undo ERR
cat "$candidate" > "$file"
caddy validate
caddy reload
echo "open; previous file: $backup"
