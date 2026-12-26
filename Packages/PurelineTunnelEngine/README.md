# Tunnel engine

The WireGuard engine of the iPad and Mac apps: [GotaTun](https://github.com/mullvad/gotatun), which Mullvad maintains and
uses in its own iOS app. This crate only puts it behind the C functions that WireGuardKit calls, so the Swift code in
`Vendor/WireGuard` stays unmodified. `docs/DECISIONS.md` (2026-12-26) says why.

- `src/lib.rs`: the C functions of `wireguard.h`.
- `src/tunnel.rs`: reads WireGuardKit's settings and applies them without dropping the session.
- `src/udp.rs`: the outer socket, replaced on every change of network.
- `src/tun.rs`: the system's packet interface.

`scripts/build_tunnel_engine.sh` builds it as a phase of the Xcode projects. A Mac needs [rustup](https://rustup.rs);
`rust-toolchain.toml` selects the version. `cargo test` here runs two engines against each other on any Mac or Linux
machine, without privileges and without touching its routes.

To update GotaTun, change its version in `Cargo.toml` and in `wgVersion` and run the tests. Its text interface (UAPI) up
to 0.11.0 makes an existing peer anew on every change, which loses the session; that is why `tunnel.rs` uses the Rust one.
