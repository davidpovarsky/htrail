"""Adjudicate synthetic traffic separately from clean process shutdown."""
import argparse
import json
from pathlib import Path

HTTP4 = {"http_ipv4_literal", "https_ipv4_literal", "https_ipv4_h1"}
HTTP6 = {"http_ipv6_literal", "https_ipv6_literal"}
DNS = {"dns_dual", "dns_v6"}
NAMES = {"https_dual_dns", "https_ipv6_only_dns"}
NEGATIVE_TLS = {"https_untrusted_ca_rejected"}
RAW = {"raw_udp_ipv4", "raw_udp_ipv6", "raw_tcp_ipv4", "raw_tcp_ipv6"}
ALL = HTTP4 | HTTP6 | DNS | NAMES | NEGATIVE_TLS | RAW
EXPECTED = {
    "positive_forwarding_control": ALL,
    "strict_ipv4_profile": HTTP4 | {"https_dual_dns", "dns_dual"} | NEGATIVE_TLS,
    "strict_dual_interface_ipv4_route": HTTP4 | DNS | NEGATIVE_TLS,
    "strict_dual_inner": ALL - RAW,
    "strict_ipv6_inner": HTTP6 | DNS | NAMES | NEGATIVE_TLS,
    "strict_dual_dns_blocked": HTTP4 | HTTP6 | {"https_dual_dns", "dns_dual"} | NEGATIVE_TLS,
    "strict_ipv6_outer_loopback": ALL - RAW,
}


def assess(receipt):
    problems = []
    count = 0
    phases = receipt["phases"]
    if [x["label"] for x in phases] != list(EXPECTED):
        problems.append("phase_identity")
    for phase in phases:
        label = phase["label"]
        client = phase.get("client", {})
        rows = {x["label"]: x for x in client.get("results", [])}
        count += len(rows)
        if set(rows) != ALL:
            problems.append(label + ":case_identity")
            continue
        if {key for key, row in rows.items() if row["success"]} != EXPECTED[label]:
            problems.append(label + ":traffic_outcomes")
        if not phase.get("udp_listener_ready") or phase.get("client_exit") != 0:
            problems.append(label + ":readiness_or_client_exit")
        for key, row in rows.items():
            if key.startswith("https_") and key not in NEGATIVE_TLS and row["success"] and not row.get("tls_verified"):
                problems.append(label + ":unverified_https")
            if row["success"] and key in {"https_ipv4_h1", "http_ipv4_literal", "http_ipv6_literal"} and row.get("protocol") != "HTTP/1.1":
                problems.append(label + ":h1_protocol")
            if row["success"] and key in {"https_ipv4_literal", "https_ipv6_literal"} and row.get("protocol") != "HTTP/2.0":
                problems.append(label + ":h2_protocol")
        if client.get("tls_verification_disabled") or client.get("host_fallback_dialer"):
            problems.append(label + ":unsafe_client")
        if any(int(client.get("wireguard", {}).get(k, "0")) <= 0 for k in ("last_handshake_time_sec", "rx_bytes", "tx_bytes")):
            problems.append(label + ":missing_real_wireguard")
        expected_echo = 1 if label == "positive_forwarding_control" else 0
        if any(phase.get("echo_delta", {}).get(k, 0) != expected_echo for k in ("tcp4", "tcp6", "udp4", "udp6")):
            problems.append(label + ":raw_origin_delivery")
    exits = [{"phase": x["label"], "returncode": x.get("server_exit")} for x in phases]
    clean = all(x["returncode"] == 0 for x in exits)
    return {"schema": 1, "observations": count, "traffic_contract_pass": not problems,
            "traffic_problems": problems, "clean_shutdown_pass": clean,
            "full_acceptance_pass": not problems and clean, "server_exits": exits,
            "scope": "Userspace WG in a private network namespace; no public IPv6, iOS leak, NAT64 or filtering-quality claim"}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("receipt", type=Path)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    result = assess(json.loads(args.receipt.read_text()))
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        with args.output.open("x") as destination:
            destination.write(text)
    print(text, end="")
    raise SystemExit(0 if result["traffic_contract_pass"] else 1)
