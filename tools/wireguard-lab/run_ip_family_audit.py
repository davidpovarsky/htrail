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
    parser.add_argument("--lifecycle", action="store_true", help="compare bounded drain and normal stop signals")
    parser.add_argument("--drain-all", action="store_true", help="two bounded SIGTERM controls after TCP and UDP idle")
    parser.add_argument("--active-shutdown-trial", action="store_true", help="keep owned clients sending across shutdown with explicit native-close addon")
    args = parser.parse_args()
    if args.active_shutdown_trial and (not args.lifecycle or args.drain_all):
        raise SystemExit("active shutdown requires lifecycle without all-flow drain")
    if args.drain_all and not args.lifecycle:
        raise SystemExit("--drain-all requires --lifecycle")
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
    if args.lifecycle:
        plan = [("idle_" + name.lower(), True, "unchanged", "ipv4", "dual", True, name, True)
                for name in ("SIGTERM", "SIGINT")]
        plan += [("drained_" + name.lower() + "_" + str(repeat), True, "unchanged", "ipv4", "dual", True, name, False)
                 for repeat in range(1, 4) for name in ("SIGTERM", "SIGINT")]
        if args.drain_all:
            plan = [("all_drained_sigterm_" + str(repeat), True, "unchanged", "ipv4", "dual", True, "SIGTERM", False)
                    for repeat in (1, 2)]
    else:
        plan = [(*phase, "SIGINT", False) for phase in plan]
    if args.active_shutdown_trial:
        plan = [(label.replace("drained_", "active_"), strict, dns_policy, outer, inner, allow6, stop_signal, idle_only) for label, strict, dns_policy, outer, inner, allow6, stop_signal, idle_only in plan]
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    try:
        for label, strict, dns_policy, outer, inner, allow6, stop_signal, idle_only in plan:
            phase = args.runtime / label
            endpoint = "[::1]:18921" if outer == "ipv6" else "127.0.0.1:18921"
            initialize(phase, endpoint)
            counter_path = phase / "synthetic-counters.json"
            env = os.environ.copy()
            env.update(PYTHONPATH=str(args.repo / "deploy/pureline-wireguard-20261128"),
                       PURELINE_IP_AUDIT_STRICT="1" if strict else "0",
                       PURELINE_IP_AUDIT_COUNTERS=str(counter_path),
                       PURELINE_IP_AUDIT_SHUTDOWN="1" if args.active_shutdown_trial else "0",
                       PURELINE_TRANSPORT_LIFECYCLE_PATH=str(phase/"native-lifecycle.json"))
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
                    "server_pid":server.pid,"stop_signal":stop_signal,"idle_only":idle_only,
                    "before_echo_counts": before, "started_utc": dt.datetime.now(dt.timezone.utc).isoformat()}
            phases.append(item)
            active_client = None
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
                if idle_only:
                    time.sleep(0.25)
                    continue
                output = phase / "client-receipt.json"
                command = [str(args.binary), "--config", str(phase / "client.json"),
                           "--family", inner, "--ca", str(ca), "--output", str(output)]
                if args.lifecycle:
                    command += ["--disconnect-drain-ms", "500"]
                if allow6:
                    command += ["--allowed6"]
                if args.active_shutdown_trial:
                    command += ["--hold-traffic-ms", "8000"]
                    active_client = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    deadline = time.monotonic() + 30
                    progress = Path(str(output)+".hold-progress.json")
                    while time.monotonic() < deadline:
                        if active_client.poll() is not None:
                            raise RuntimeError("active client exited early")
                        if output.exists() and progress.exists() and counter_path.exists():
                            observed = json.loads(counter_path.read_text())
                            hold = json.loads(progress.read_text())
                            if observed.get("active_tcp_clients",0)>0 and observed.get("active_udp_clients",0)>0 and hold["counts"]["http_success"]>0 and hold["counts"]["dns_success"]>0:
                                item["active_before_stop"] = {"client_alive":True,"tcp_clients":observed["active_tcp_clients"],"udp_clients":observed["active_udp_clients"],"hold":hold}
                                break
                        time.sleep(0.05)
                    if "active_before_stop" not in item:
                        raise RuntimeError("active traffic readiness deadline")
                else:
                    client = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=35)
                    item["client_exit"] = client.returncode
                if output.exists():
                    item["client"] = json.loads(output.read_text())
            except Exception as exc:
                item["harness_error"] = type(exc).__name__
            finally:
                if args.lifecycle and not args.active_shutdown_trial and counter_path.exists():
                    drain_start = time.monotonic()
                    while time.monotonic() - drain_start < (25 if args.drain_all else 3):
                        snapshot = json.loads(counter_path.read_text())
                        if snapshot.get("active_tcp_clients") == 0 and (not args.drain_all or snapshot.get("active_udp_clients") == 0):
                            time.sleep(0.2)
                            snapshot = json.loads(counter_path.read_text())
                            if snapshot.get("active_tcp_clients") == 0 and (not args.drain_all or snapshot.get("active_udp_clients") == 0):
                                break
                        time.sleep(0.05)
                    item["drain_before_stop"] = {"elapsed_ms":round(1000*(time.monotonic()-drain_start)),
                                                 "tcp_clients":snapshot.get("active_tcp_clients"),
                                                 "udp_clients":snapshot.get("active_udp_clients")}
                item["alive_before_stop"] = server.poll() is None
                item["stop_started_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
                server.send_signal(getattr(signal, stop_signal)) if server.poll() is None else None
                try:
                    server.wait(timeout=10 if args.active_shutdown_trial else 5)
                except subprocess.TimeoutExpired:
                    item["forced_kill_after_deadline"] = True
                    server.kill()
                    server.wait(timeout=3)
                if active_client is not None:
                    try:
                        active_client.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        item["client_forced_kill"] = True
                        active_client.kill()
                        active_client.wait(timeout=3)
                    item["client_exit"] = active_client.returncode
                    progress = phase / "client-receipt.json.hold-progress.json"
                    if progress.exists():item["hold_after_stop"] = json.loads(progress.read_text())
                lifecycle = phase/"native-lifecycle.json"
                if lifecycle.exists():item["native_lifecycle"] = json.loads(lifecycle.read_text())
                item["server_exit"] = server.returncode
                item["server_reaped_before_namespace_teardown"] = not Path("/proc/"+str(server.pid)).exists()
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
               "active_shutdown_trial":args.active_shutdown_trial,"lifecycle_controls":args.lifecycle,"drain_all":args.drain_all,"namespace_initial_interfaces": [x["ifname"] for x in links], "phases": phases}
    (args.runtime / "summary.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"summary": str(args.runtime / "summary.json"), "phases": len(phases),
                      "completed": sum("client" in x for x in phases)}))


if __name__ == "__main__":
    main()
