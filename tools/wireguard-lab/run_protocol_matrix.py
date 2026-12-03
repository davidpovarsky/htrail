"""Isolated, reproducible real-WireGuard protocol comparison; no inference.

Runtime directory must be dedicated to this test. It contains fresh secrets and
is mode0700. Nothing from the production WireGuard profile or CA is accessed.
Only numeric/status observations enter the receipt; no page content is saved.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

import mitmproxy_rs


def write_private(path, data):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as output:
        json.dump(data, output)


def terminate(process):
    if process is not None and process.poll() is None:
        process.send_signal(signal.SIGTERM)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def ready(port, process):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("laboratory process exited")
        try:
            with socket.create_connection(("127.0.0.1", port), .2):
                return
        except OSError:
            time.sleep(.1)
    raise TimeoutError("laboratory readiness")


def curl_case(url, protocol, ca=None, proxy=None, repeats=2):
    fmt = '{"status":%{http_code},"version":"%{http_version}","total_s":%{time_total},"first_byte_s":%{time_starttransfer},"connect_s":%{time_connect},"tls_s":%{time_appconnect},"new_connections":%{num_connects},"ssl_verify_result":%{ssl_verify_result},"bytes":%{size_download}}\n'
    cmd = ["curl", "--silent", "--show-error", "--max-time", "15", "--connect-timeout", "8",
           "--http1.1" if protocol == "http1" else "--http2", "-w", fmt]
    if ca: cmd += ["--cacert", str(ca)]
    if proxy: cmd += ["--proxy", proxy]
    else: cmd += ["--noproxy", "*"]
    for _ in range(repeats): cmd += ["--output", "/dev/null", url]
    output = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
    rows = []
    for line in output.stdout.splitlines():
        try: rows.append(json.loads(line))
        except ValueError: pass
    return {"curl_exit": output.returncode, "requests": rows, "certificate_verification": "required"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--receipt", required=True)
    parser.add_argument("--mode", choices=["baseline", "disabled", "policy"], default="baseline")
    parser.add_argument("--sites", default="example.com,www.google.com,www.cloudflare.com")
    parser.add_argument("--base-port", type=int, default=18620)
    parser.add_argument("--skip-direct", action="store_true")
    parser.add_argument("--policy-http3", choices=["auto", "tcp"], default="auto")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    runtime = Path(args.runtime)
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(runtime, 0o700)
    receipt = Path(args.receipt)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    base = args.base_port
    keys = runtime / "wireguard.json"
    profile = runtime / "client.json"
    if not keys.exists():
        values = {"server_key": mitmproxy_rs.wireguard.genkey(), "client_key": mitmproxy_rs.wireguard.genkey()}
        write_private(keys, values)
        write_private(profile, {"private_key": values["client_key"],
            "public_key": mitmproxy_rs.wireguard.pubkey(values["server_key"]),
            "endpoint": "127.0.0.1:%d" % (base+1), "address": "10.0.0.1", "dns": "10.0.0.53", "mtu": 1280})
        del values
    ca_dir = runtime / "ca"
    ca_dir.mkdir(mode=0o700, exist_ok=True)
    telemetry = runtime / (args.mode + "-transport.json")
    env = dict(os.environ, PURELINE_TRANSPORT_DIAGNOSTICS_PATH=str(telemetry), PYTHONDONTWRITEBYTECODE="1")
    command = ["/srv/pureline-poc/.venv/bin/mitmdump", "--mode", "wireguard:%s@127.0.0.1:%d" % (keys, base+1),
        "--mode", "regular@127.0.0.1:%d" % (base+2), "--set", "confdir="+str(ca_dir),
        "--set", "flow_detail=0", "--set", "connection_strategy=lazy", "--set", "ssl_insecure=false", "-q",
        "-s", str(repo/"deploy/pureline-wireguard-20261128/transport_diagnostics_v3.py")]
    if args.mode == "disabled": command += ["--set", "http3=false"]
    if args.mode == "policy":
        command += ["-s", str(repo/"deploy/pureline-wireguard-20261128/network_policy.py"),
                    "--set", "pureline_http3_mode="+args.policy_http3]
    output = {"schema": 1, "mode": args.mode, "policy_http3":args.policy_http3, "inference": False,
        "scope": "Real WireGuard encryption over direct loopback UDP; not iOS NE or Internet UDP reachability",
        "started_utc": datetime.now(timezone.utc).isoformat(), "cases": []}
    server = client = None
    try:
        server = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ready(base+2, server)
        ca = ca_dir / "mitmproxy-ca-cert.pem"
        for site in args.sites.split(","):
            case = {"public_test_site": site}
            if not args.skip_direct:
                case["direct_http1"] = curl_case("https://"+site+"/", "http1")
                case["direct_h2"] = curl_case("https://"+site+"/", "h2")
                direct_cmd = [sys.executable, str(repo/"tools/wireguard-lab/h3_probe.py"), "--host", site, "--port", "443",
                    "--server-name", site, "--ca", "/etc/ssl/certs/ca-certificates.crt", "--timeout", "8"]
                direct = subprocess.run(direct_cmd, capture_output=True, text=True, timeout=15)
                case["direct_h3"] = json.loads(direct.stdout) if direct.returncode == 0 else {"process_exit": direct.returncode}
            client = subprocess.Popen([str(runtime/"protocol-client"), "--config", str(profile),
                "--listen", "127.0.0.1:%d" % base, "--udp-listen", "127.0.0.1:%d" % (base+23),
                "--udp-target", site+":443"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ready(base, client)
            case["wireguard_http1"] = curl_case("https://"+site+"/", "http1", ca, "http://127.0.0.1:%d" % base)
            case["wireguard_h2"] = curl_case("https://"+site+"/", "h2", ca, "http://127.0.0.1:%d" % base)
            h3 = subprocess.run([sys.executable, str(repo/"tools/wireguard-lab/h3_probe.py"),
                "--port", str(base+23), "--server-name", site, "--ca", str(ca), "--timeout", "8"],
                capture_output=True, text=True, timeout=15)
            case["wireguard_h3"] = json.loads(h3.stdout) if h3.returncode == 0 else {"process_exit": h3.returncode}
            health = subprocess.run(["curl", "--silent", "--max-time", "2", "http://127.0.0.1:%d/__pureline_lab_health" % base], capture_output=True, text=True)
            case["wireguard_health"] = json.loads(health.stdout) if health.returncode == 0 else {"error": "health failed"}
            output["cases"].append(case)
            receipt.write_text(json.dumps(output, indent=2)+"\n")
            terminate(client);client=None
    except Exception as error:
        output["runner_error_class"] = type(error).__name__
        raise
    finally:
        terminate(client)
        terminate(server)
        if telemetry.exists():
            output["transport_diagnostics"] = json.loads(telemetry.read_text())
        output["finished_utc"] = datetime.now(timezone.utc).isoformat()
        output["isolated_processes_stopped"] = all(p is None or p.poll() is not None for p in (client, server))
        receipt.write_text(json.dumps(output, indent=2)+"\n")
        print(json.dumps({"receipt": str(receipt), "cases": len(output["cases"]), "mode": args.mode,
                          "runner_error_class": output.get("runner_error_class"), "processes_stopped": output["isolated_processes_stopped"]}))


if __name__ == "__main__":
    main()
