"""Require actual native close acknowledgements and normal process exit."""
import argparse
import json
from pathlib import Path

from check_ip_family_receipt import ALL, RAW


def assess(receipt, status):
    problems = []
    phases = receipt.get("phases", [])
    expected = ["idle_sigterm", "idle_sigint"] + ["active_"+signal+"_"+str(repeat)
                for repeat in (1, 2, 3) for signal in ("sigterm", "sigint")]
    if [x["label"] for x in phases] != expected:
        problems.append("phase_identity")
    observations = joins = 0
    for phase in phases:
        label = phase["label"]
        lifecycle = phase.get("native_lifecycle", {})
        if (phase.get("server_exit") != 0 or phase.get("harness_error")
                or phase.get("forced_kill_after_deadline") or phase.get("client_forced_kill")
                or not phase.get("alive_before_stop")
                or not phase.get("server_reaped_before_namespace_teardown")):
            problems.append(label+":process_exit")
        if (lifecycle.get("phase") != "stopped" or not lifecycle.get("success")
                or not lifecycle.get("loop_running") or lifecycle.get("pid") != phase.get("server_pid")
                or lifecycle.get("pending_tasks") != 0 or lifecycle.get("connections_end") != 0
                or lifecycle.get("close_errors") != 0 or lifecycle.get("wait_errors") != 0
                or lifecycle.get("listeners_closed", 0) < 1
                or lifecycle.get("native_waits_requested", 0) < 1
                or lifecycle.get("native_waits_requested") != lifecycle.get("native_waits_completed")):
            problems.append(label+":native_close_contract")
        joins += lifecycle.get("native_waits_completed", 0)
        if not phase.get("idle_only"):
            active = phase.get("active_before_stop", {})
            hold_before = active.get("hold", {}).get("counts", {})
            hold_after = phase.get("hold_after_stop", {}).get("counts", {})
            if (not active.get("client_alive") or active.get("tcp_clients", 0) < 1
                    or active.get("udp_clients", 0) < 1 or hold_before.get("http_success", 0) < 1
                    or hold_before.get("dns_success", 0) < 1 or phase.get("client_exit") != 0
                    or hold_after.get("cycles", 0) <= hold_before.get("cycles", 0)
                    or hold_after.get("http_failure", 0) < 1 or hold_after.get("dns_failure", 0) < 1):
                problems.append(label+":active_traffic_control")
            rows = {x["label"]: x for x in phase.get("client", {}).get("results", [])}
            observations += len(rows)
            if set(rows) != ALL or {k for k,v in rows.items() if v["success"]} != ALL-RAW:
                problems.append(label+":traffic_regression")
            if any(not row.get("tls_verified") for name,row in rows.items()
                   if name.startswith("https_") and name != "https_untrusted_ca_rejected"):
                problems.append(label+":tls_verification")
        if any(phase.get("echo_delta", {}).get(k, 0) for k in ("udp4", "udp6", "tcp4", "tcp6")):
            problems.append(label+":raw_forwarding")
    if any(status.get(k) for k in ("owned_processes_remaining", "candidate_apport_files", "runtime_core_files")):
        problems.append("retained_process_or_core")
    return {"schema":1,"passed":not problems,"problems":problems,
            "process_stops":len(phases),"active_stops":sum(not x.get("idle_only") for x in phases),
            "traffic_observations":observations,"native_close_acknowledgements":joins,
            "scope":"No-inference, real WG namespace lifecycle controls; full-model integration remains separate"}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("summary", type=Path)
    p.add_argument("status", type=Path)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    result = assess(json.loads(args.summary.read_text()), json.loads(args.status.read_text()))
    text = json.dumps(result, indent=2)+"\n"
    with args.output.open("x") as target:
        target.write(text)
    print(text, end="")
    raise SystemExit(0 if result["passed"] else 1)
