#!/bin/sh
# Installs the package in a throwaway Fedora container and runs check_system.py there.
# The container has a network of its own, so its full tunnel never touches this computer.
# Usage: run_system.sh PACKAGE.rpm    (a join code on standard input adds the live check; use </dev/null without one)
set -eu
package=$(realpath "$1")
here=$(cd "$(dirname "$0")" && pwd)
read -r CODE || CODE=
box=pureline-system-$$
trap 'podman rm -f -t 0 "$box" >/dev/null 2>&1' EXIT
trap 'exit 1' INT TERM
podman run -d --name "$box" --systemd=always --privileged --dns=none pureline-test /usr/sbin/init >/dev/null
inside() { podman exec -i "$box" "$@"; }
podman cp "$package" "$box:/root/"
podman cp "$here/check_system.py" "$box:/root/"
# Names as on an ordinary Fedora: systemd-resolved, which first knows only the container's own name server.
inside sh -eu -c '
  mkdir -p /etc/systemd/resolved.conf.d
  printf "[Resolve]\nDNS=169.254.1.1\n" > /etc/systemd/resolved.conf.d/box.conf
  systemctl restart systemd-resolved
  ln -sf /run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
  systemctl start NetworkManager polkit
  dnf -y -q --disablerepo=\* install /root/pureline-*.rpm  # refuses when the system lacks something the package needs
  pkaction --action-id com.davidpovarsky.pureline.certificate --verbose | grep -q "implicit active: *auth_admin$"
  desktop-file-validate /usr/share/applications/com.davidpovarsky.Pureline.desktop'
code=0
inside env CODE="$CODE" dbus-run-session sh -c '
  mkdir -p ~/.cache ~/.local/share/keyrings
  printf test | gnome-keyring-daemon --unlock --components=secrets >/dev/null
  exec python3 -B /root/check_system.py' || code=$?
# Uninstalling takes everything along.
inside sh -eu -c '
  rpm -e pureline
  test -z "$(nmcli -t -f NAME connection show | grep Pureline)"
  test ! -e /etc/pki/ca-trust/source/pureline.pem -a ! -e /usr/share/pureline' && echo uninstalled cleanly || code=1
exit $code
