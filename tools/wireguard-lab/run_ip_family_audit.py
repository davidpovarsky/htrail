#!/usr/bin/env python3
"""Run only fixed, synthetic traffic in a NEW network namespace, no inference.

Invoke with unshare --net. The caller should bound the entire process tree with
a cgroup. Keys remain in the private runtime directory and are never receipts.
"""
import argparse
from collections import Counter
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--binary", required=True, type=Path)
    args = parser.parse_args()
    # An isolated namespace must have only its loopback interface before setup.
    links = json.loads(subprocess.check_output(["ip", "-j", "link"], text=True))
    if [item["ifname"] for item in links] != ["lo"]:
        raise SystemExit("Refuse to alter a non-isolated network namespace")
    args.runtime.mkdir(mode=0o700, parents=False, exist_ok=False)
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    subprocess.run(["ip", "addr", "add", "192.0.2.2/32", "dev", "lo"], check=True)
    subprocess.run(["ip", "-6", "addr", "add", "2001:db8:189::2/128", "dev", "lo"], check=True)
    sys.path.insert(0, str(args.repo / "tools/wireguard-lab"))
    from init_protocol_lab import initialize

    counts = Counter()
    stop = threading.Event()
    listeners = []

    def echo(family, transport):
        address = "192.0.2.2" if family == socket.AF_INET else "2001:db8:189::2"
        sock = socket.socket(family, socket.SOCK_DGRAM if transport == "udp" else socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((address, 18927 if transport == "udp" else 18928))
        if transport == "tcp":
            sock.listen(4)
        sock.settimeout(0.2)
        listeners.append(sock)
        label = transport + ("4" if family == socket.AF_INET else "6")
        while not stop.is_set():
            try:
                if transport == "udp":
                    data, sender = sock.recvfrom(128)
                    counts[label] += 1
                    sock.sendto(data, sender)
                else:
                    conn, _ = sock.accept()
                    with conn:
                        conn.settimeout(1)
                        data = conn.recv(128)
                        counts[label] += 1
                        conn.sendall(data)
            except socket.timeout:
                continue
            except OSError:
                break

    threads = []
    for family in (socket.AF_INET, socket.AF_INET6):
        for transport in ("udp", "tcp"):
            thread = threading.Thread(target=echo, args=(family, transport), daemon=True)
            thread.start()
            threads.append(thread)
    deadline = time.monotonic() + 2
    while len(listeners) < 4 and time.monotonic() < deadline:
        time.sleep(0.01)
    if len(listeners) != 4:
        raise RuntimeError("synthetic echo listeners failed")

    def udp_ready():
        for table in ("/proc/net/udp", "/proc/net/udp6"):
            for row in Path(table).read_text().splitlines()[1:]:
                fields = row.split()
                if len(fields) > 1 and fields[1].rsplit(":", 1)[-1] == format(18921, "04X"):
                    return True
        return False

    phases = []
    plan = [
        ("positive_forwarding_control", False, "unchanged", "ipv4", "dual", True),
        ("strict_ipv4_profile", True, "unchanged", "ipv4", "ipv4", False),
        ("strict_dual_interface_ipv4_route", True, "unchanged", "ipv4", "dual", False),
        ("strict_dual_inner", True, "unchanged", "ipv4", "dual", True),
        ("strict_ipv6_inner", True, "unchanged", "ipv4", "ipv6", True),
        ("strict_dual_dns_blocked", True, "blocked", "ipv4", "dual", True),
        ("strict_ipv6_outer_loopback", True, "unchanged", "ipv6", "dual", True),
    ]
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    try:
        for label, strict, dns_policy, outer, inner, allow6 in plan:
            phase = args.runtime / label
            endpoint = "[::1]:18921" if outer == "ipv6" else "127.0.0.1:18921"
            initialize(phase, endpoint)
            counter_path = phase / "synthetic-counters.json"
            env = os.environ.copy()
            env.update(PYTHONPATH=str(args.repo / "deploy/pureline-wireguard-20261128"),
                       PURELINE_IP_AUDIT_STRICT="1" if strict else "0",
                       PURELINE_IP_AUDIT_COUNTERS=str(counter_path))
            command = ["/srv/pureline-poc/.venv/bin/mitmdump", "-q",
                       "--mode", "wireguard:" + str(phase / "wireguard.json") + "@18921",
                       "--listen-host", "::1" if outer == "ipv6" else "127.0.0.1",
                       "--set", "confdir=" + str(phase / "ca"),
                       "--set", "connection_strategy=lazy", "--set", "upstream_cert=false",
                       "--set", "block_global=false", "--set", "flow_detail=0",
                       "--set", "termlog_verbosity=error", "--set", "ssl_insecure=false",
                       "-s", str(args.repo / "tools/wireguard-lab/ip_family_fixture.py")]
            if strict:
                command += ["--set", "pureline_http3_mode=tcp", "--set", "pureline_ipv6_dns=" + dns_policy]
            # mitmproxy startup may print generated private client configuration;
            # never capture or persist that output, even for a synthetic peer.
            server = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            before = dict(counts)
            item = {"label": label, "strict": strict, "dns_policy": dns_policy,
                    "before_echo_counts": before, "started_utc": dt.datetime.now(dt.timezone.utc).isoformat()}
            phases.append(item)
            try:
                deadline = time.monotonic() + 12
                ca = phase / "ca/mitmproxy-ca-cert.pem"
                # Startup source checks and CA generation must finish first.
                while time.monotonic() < deadline:
                    if server.poll() is not None:
                        raise RuntimeError("synthetic proxy startup failed")
                    if ca.exists() and udp_ready():
                        time.sleep(0.25)
                        break
                    time.sleep(0.05)
                if not ca.exists() or not udp_ready():
                    raise RuntimeError("synthetic CA or UDP listener unavailable")
                item["udp_listener_ready"] = True
                output = phase / "client-receipt.json"
                command = [str(args.binary), "--config", str(phase / "client.json"),
                           "--family", inner, "--ca", str(ca), "--output", str(output)]
                if allow6:
                    command += ["--allowed6"]
                client = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=35)
                item["client_exit"] = client.returncode
                if output.exists():
                    item["client"] = json.loads(output.read_text())
            except Exception as exc:
                item["harness_error"] = type(exc).__name__
            finally:
                server.send_signal(signal.SIGINT) if server.poll() is None else None
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=3)
                item["server_exit"] = server.returncode
                item["echo_delta"] = {k: counts[k] - before.get(k, 0) for k in counts}
                if counter_path.exists():
                    item["server_counters"] = json.loads(counter_path.read_text())
                item["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    finally:
        stop.set()
        for listener in listeners:
            listener.close()
        for thread in threads:
            thread.join(timeout=1)
    receipt = {"schema": 1, "started_utc": started, "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
               "scope": "Only synthetic fixtures in a fresh network namespace; no Internet, model, global route, production key or trust-store changes",
               "namespace_initial_interfaces": [x["ifname"] for x in links], "phases": phases}
    (args.runtime / "summary.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"summary": str(args.runtime / "summary.json"), "phases": len(phases),
                      "completed": sum("client" in x for x in phases)}))


if __name__ == "__main__":
    main()
