#!/bin/bash
# Adds the public join address to the shared web server. Run as root on the server.
# Other projects use the same file, so it only appends, validates, and puts the old file back on failure.
set -euo pipefail
here=$(dirname "$(readlink -f "$0")") file=/pds/caddy/etc/caddy/Caddyfile
if grep -q "BEGIN PURELINE DEVICE JOIN" "$file"; then echo "already open"; exit 0; fi
backup="$file.before-pureline-join-$(date -u +%Y%m%d-%H%M%S)"
cp -p "$file" "$backup"
undo() { cat "$backup" > "$file"; docker exec caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile || true; echo "put back"; }
trap undo ERR
{ echo; cat "$here/Caddyfile.block"; } >> "$file"
docker exec caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1
docker exec caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1
echo "open; previous file: $backup"
