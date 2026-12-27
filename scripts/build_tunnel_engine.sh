#!/usr/bin/env bash
# Builds Packages/PurelineTunnelEngine for the platform that Xcode is building, as an Xcode build
# phase or by hand on a Mac:  PLATFORM_NAME=iphoneos scripts/build_tunnel_engine.sh OUTPUT_ROOT
set -euo pipefail

output="${1:?usage: build_tunnel_engine.sh OUTPUT_ROOT}"
platform="${PLATFORM_NAME:?set PLATFORM_NAME to iphoneos, iphonesimulator or macosx}"
engine="$(cd "$(dirname "$0")/../Packages/PurelineTunnelEngine" && pwd)"

case "$platform" in
  iphoneos) target=aarch64-apple-ios ;;
  # The simulator runs the Mac's own kind of code, and GitHub's Intel Macs are the ones that are free.
  iphonesimulator) if [[ "$(uname -m)" == x86_64 ]]; then target=x86_64-apple-ios; else target=aarch64-apple-ios-sim; fi ;;
  macosx) target=aarch64-apple-darwin ;;
  *) echo "error: the tunnel engine is not built for $platform" >&2; exit 1 ;;
esac

export PATH="$HOME/.cargo/bin:/opt/homebrew/opt/rustup/bin:/opt/homebrew/bin:/usr/local/opt/rustup/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
if ! command -v cargo >/dev/null; then
  echo "error: Rust is missing. Install it from https://rustup.rs; rust-toolchain.toml selects the version." >&2
  exit 1
fi

# Xcode's own variables, SDKROOT above all, would send cargo's helper programs to the iPad's SDK.
cd "$engine"
env -i HOME="$HOME" PATH="$PATH" ${DEVELOPER_DIR:+DEVELOPER_DIR="$DEVELOPER_DIR"} \
  IPHONEOS_DEPLOYMENT_TARGET="${IPHONEOS_DEPLOYMENT_TARGET:-17.0}" \
  MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-14.0}" \
  CARGO_TARGET_DIR="$output/cargo" \
  cargo build --release --locked --target "$target"

mkdir -p "$output/$platform"
cp "$output/cargo/$target/release/libpureline_tunnel_engine.a" "$output/$platform/"
