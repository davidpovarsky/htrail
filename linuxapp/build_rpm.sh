#!/bin/sh
# Builds the package from the files as they are here. Usage: build_rpm.sh OUTPUT_FOLDER
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(mkdir -p "$1" && cd "$1" && pwd)
name=pureline-$(sed -n 's/^Version: *//p' "$here/pureline.spec")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tar -C "$here" --exclude=__pycache__ --transform "s,^,$name/," -czf "$work/$name.tar.gz" pureline data
rpmbuild -bb --quiet -D "_topdir $work" -D "_sourcedir $work" -D "_rpmdir $out" "$here/pureline.spec"
find "$out" -name "$name*.rpm"
