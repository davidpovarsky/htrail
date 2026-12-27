#!/bin/sh
# Installs the package in a throwaway Fedora container and runs check_system.py there.
# The container has a network of its own, so its full tunnel never touches this computer.
# Usage: run_system.sh PACKAGE.rpm    (a join code on standard input adds the live check; use </dev/null without one)
set -eu
package=$(realpath "$1")
here=$(cd "$(dirname "$0")" && pwd)
if [ "$#" -eq 1 ]; then
    sh "$0" "$package" basic </dev/null &
    basic=$!
    sh "$0" "$package" lock </dev/null &
    lock=$!
    sh "$0" "$package" admin </dev/null &
    admin=$!
    result=0
    sh "$0" "$package" connection || result=1
    wait "$lock" || result=1
    wait "$admin" || result=1
    wait "$basic" || result=1
    exit "$result"
fi
read -r CODE || CODE=
box=pureline-lock-$2-$$
trap 'podman rm -f -t 0 "$box" >/dev/null 2>&1' EXIT
trap 'exit 1' INT TERM
network=--network=none
if [ -n "$CODE" ]; then network=--dns=none; fi
podman run -d --name "$box" --systemd=always --privileged "$network" "${IMAGE:-pureline-test}" /usr/sbin/init >/dev/null
inside() { podman exec -i "$box" "$@"; }
podman cp "$package" "$box:/root/"
podman cp "$here/check_system.py" "$box:/root/"
if [ "$2" = lock ]; then
    inside mkdir /root/next
    for part in pureline data pureline.spec build_rpm.sh; do
        podman cp "$here/../$part" "$box:/root/next/"
    done
fi
# Names as on an ordinary Fedora: systemd-resolved, which first knows only the container's own name server.
inside env PART="$2" sh -eu -c '
  mkdir -p /etc/systemd/resolved.conf.d
  printf "[Resolve]\nDNS=169.254.1.1\n" > /etc/systemd/resolved.conf.d/box.conf
  systemctl restart systemd-resolved
  ln -sf /run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
  systemctl start NetworkManager polkit
  if test "$PART" = lock || test "$PART" = admin; then
      useradd -m child
      # No graphical login here. Give just the network-control right of a signed-in Fedora user.
      echo "polkit.addRule(function(a, s) { if (s.user == \"child\" && a.id == \"org.freedesktop.NetworkManager.network-control\") return polkit.Result.YES; });" > /etc/polkit-1/rules.d/00-child.rules
      mkdir -p /run/systemd/system/pureline-guard.service.d /run/test-join
      echo "import pureline; pureline.JOIN_URL = \"https://203.0.113.9\"" > /run/test-join/sitecustomize.py
      printf "[Service]\nEnvironment=PYTHONPATH=/run/test-join:/usr/share/pureline\n" > /run/systemd/system/pureline-guard.service.d/test.conf
  fi
  dnf -y -q --disablerepo=\* install /root/pureline-*.rpm  # refuses when the system lacks something the package needs
  systemctl is-enabled --quiet pureline-guard
  if test -d /root/next; then
      sed -i "s/^Release:.*/Release: 999/" /root/next/pureline.spec
      sh /root/next/build_rpm.sh /root/upgrade
  fi
  pkaction --action-id com.davidpovarsky.pureline.certificate --verbose | grep -q "implicit active: *auth_admin$"
  desktop-file-validate /usr/share/applications/com.davidpovarsky.Pureline.desktop'
code=0
printf "%s\n" "$CODE" | inside env PART="$2" dbus-run-session sh -c '
  read -r CODE
  export CODE
  mkdir -p ~/.cache ~/.local/share/keyrings
  printf test | gnome-keyring-daemon --unlock --components=secrets >/dev/null
  exec python3 -B /root/check_system.py "$PART"' || code=$?
# Uninstalling takes everything along.
inside sh -eu -c '
  rpm -e pureline
  test -z "$(nmcli -t -f NAME connection show | grep Pureline)"
  test ! -e /etc/pki/ca-trust/source/pureline.pem -a ! -e /usr/share/pureline
  test ! -e /var/lib/pureline -a ! -e /run/pureline -a ! -e /usr/lib/systemd/system/pureline-guard.service
  test ! -e /usr/lib/systemd/system-generators/pureline-guard-generator
  test ! -L /etc/systemd/system/multi-user.target.wants/pureline-guard.service' && echo uninstalled cleanly || code=1
exit $code
