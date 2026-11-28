# Existing Oracle IPv6 feasibility — read-only assessment

No cloud, VNIC, subnet, route, security, host-network or credential change was
made. The existing authorized OCI DEFAULT profile was used for signed GETs on
the existing `torah-social` instance and its attached network resources. Only
hashed resource identities and categorical configuration entered the receipts.

## Observed configuration

At 21:49–21:51 UTC, the existing A1 Flex instance was RUNNING, its primary VNIC
AVAILABLE, and its Internet Gateway AVAILABLE and enabled. The VNIC belongs to
a public subnet. Both that subnet and its VCN have **zero IPv6 prefixes**.
The route table has an IPv4 default route to the Internet Gateway and no IPv6
route. The subnet security list permits IPv4 services and IPv4 egress only.
The attached NSG has one restricted-source IPv4 UDP 51820 ingress rule; it has
no IPv6 rule. No IPv6 object was created to probe capacity.

At 22:03:52 UTC the guest had no IPv6 default route. Its only observed global-scope
IPv6 interface was Tailscale with a unique-local address, not a public GUA. The
kernel has IPv6 enabled; the inspected netplan file explicitly enables DHCP4
and contains no explicit DHCP6 setting. This is a configuration gap, not
evidence of an IPv6-incapable CPU, WireGuard library, or operating system.

The separate actual-WireGuard namespace experiment demonstrated H1, verified
H2, DNS and both address families inside a synthetic network, including an IPv6
outer loopback transport. It does not supply public IPv6 egress to this VNIC.

## Feasible scope, risks and cost boundary

Oracle supports adding IPv6 to existing IPv4 VCNs. An Oracle GUA prefix and a
subnet prefix can provide public IPv6 through the existing Internet Gateway.
However, Oracle documents that enabling IPv6 on the VCN/subnet cannot later be
disabled. This makes it a persistent shared-infrastructure change, even when
the assigned VNIC address and individual rules can be removed later.

A future change would need a backed-up network configuration and coordinated
scope: enable the VCN/subnet prefixes, assign a VNIC address, add a specific IPv6
route, permit the required egress/return traffic and ICMPv6 Packet Too Big, and
configure the guest to learn its new address. Native IPv6 WireGuard ingress
would additionally need a deliberately scoped UDP 51820 rule and endpoint
selection. IPv6 egress can be evaluated separately while retaining the current
IPv4 outer tunnel. Existing public services must not become accidentally
reachable over IPv6.

No new VM, GPU, load balancer, paid tunnel or reboot is intrinsically part of
this proposal. Online guest reconfiguration still needs a concrete Ubuntu
networking plan and verification; its effect on the shared host's other work
has not been proven harmless. A broad `netplan apply`, network-service restart,
or change to shared security lists is not authorized by this read-only task.

Oracle's current public FAQ states that VCN creation/use is free, while other
services and data-transfer charges remain applicable. Its price page lists the
first 10 TB/month of public egress as free. This is **not** evidence of this
tenancy's remaining monthly allowance, current billing state, write permissions,
or a verified spend cap. None was inferred from historical usage.

## Current supported behavior and remaining gate

Keep the active profile's verified IPv4 path. Do not append `::/0` or advertise
public IPv6 support from these laboratory results. The app now requests
`includeAllNetworks=true` and `excludeLocalNetworks=false` for remote mode,
reports IPv6 as unsupported, and explains the IPv6-only limitation. Apple
documents system exceptions to all-network routing; this configuration is a
requested containment policy, not a physical iPad leak test.

Real dual-stack/IPv6-only iPad testing must check traffic during connect,
reconnect, lock, network change and tunnel failure. Endpoint DNS64/NAT64 and
system routing are also physical-device gates. Synthetic DNS AAAA removal
cannot substitute: the namespace audit proved IPv6 literals still work when
AAAA answers are stripped from an otherwise dual-stack profile.

## Evidence and primary references

Sanitized receipts: `evidence/network-20261128/network-audit/oci-ipv6-feasibility.json`,
`oci-ipv6-security.json`, `oracle-ipv6-guest.json` under `tools/wireguard-lab`.
See also `NETWORK_RAW_TCP_IPV6_2026-11-28.md` for the actual encrypted tunnel
controls, including failures and native-shutdown limitations.

- Oracle IPv6 support, existing-resource configuration and irreversible enablement:
  https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/ipv6.htm
- Oracle VCN billing boundary:
  https://www.oracle.com/cloud/networking/virtual-cloud-network/faq/
- Current network pricing:
  https://www.oracle.com/cloud/networking/virtual-cloud-network/pricing/
- Apple VPN routing scope and system exceptions:
  https://developer.apple.com/documentation/networkextension/routing-your-vpn-network-traffic
- mitmproxy's stated WireGuard IPv6 limitation:
  https://docs.mitmproxy.org/stable/concepts/modes/#wireguard
