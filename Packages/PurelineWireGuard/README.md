# WireGuard manifest compatibility overlay

The upstream revision in Vendor/WireGuard declares Swift tools 5.3 while using macOS 12 and iOS 15 platform constants introduced in PackageDescription 5.5. This downstream manifest changes only the minimum tools API to 5.5. Sources are symlinked directly to the pinned, unmodified upstream submodule. The engine behind it is not upstream's wireguard-go but Packages/PurelineTunnelEngine, built by scripts/build_tunnel_engine.sh.

Apple SDK 27 requires an explicit sys/types.h import before the upstream kernel-control declarations. Our umbrella adds that import then includes the unmodified upstream header. Cryptographic implementation files are symlinks to upstream.
