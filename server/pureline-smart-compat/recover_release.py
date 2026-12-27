"""Standalone recovery copied into one private, completed activation backup."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import time

back = Path(__file__).resolve().parent
resume = f"python3 -B {back}/rollback.py"
if os.geteuid() != 0 or not (back / "complete.json").is_file():
    raise SystemExit("incomplete backup, no services touched")
plan = json.loads((back / "complete.json").read_text())
old, new = Path(plan["old"]), Path(plan["new"])
files, flags = plan["files"], plan["flags"]
proxy, relay = "pureline-poc.service", "pureline-modal-relay.service"
gate, join = "pureline-video-gate.service", "pureline-devices-join.service"
catalog, timer = "pureline-catalog.service", "pureline-catalog.timer"
results = {}


def step(name, work, ready=True):
    results[name] = "blocked"
    if ready:
        try:
            work()
            results[name] = "ok"
        except Exception as error:
            results[name] = type(error).__name__
    return results[name] == "ok"


def control(*args):
    subprocess.check_call(["systemctl", *args], timeout=160)


def restore(unit):
    target, staged, digest = files[unit]
    target, staged = Path(target), Path(staged)
    if digest is None:
        target.unlink(missing_ok=True)
        return
    # A resumed recovery may already have consumed the preallocated file.
    source = staged if staged.exists() else target
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise RuntimeError("rollback file changed")
    if source == staged:
        staged.replace(target)


def status(unit):
    rows = subprocess.check_output(["systemctl", "show", unit, "-p", "ActiveState", "-p", "ExecStart",
                                    "-p", "MainPID"], text=True, timeout=15)
    return dict(line.split("=", 1) for line in rows.splitlines() if "=" in line)


def running(unit, previous):
    state = status(unit)
    if (state["ActiveState"] != "active" or state["MainPID"] in ("0", previous)
            or str(old) + "/" not in state["ExecStart"]):
        raise RuntimeError("unexpected running release")


def probe(script, *args):
    for attempt in range(6):
        answer = subprocess.run(["/usr/bin/python3", "-B", str(script), *args], capture_output=True, timeout=35)
        if not answer.returncode:
            return
        time.sleep(1)
    raise RuntimeError("route or manifest unavailable")


def matching_proxy():
    # Enrollment depends on the previous release's choice snapshot, even if its relay is down.
    ready = runpy.run_path(str(old / "check_app_release.py"))["proxy_ready"]
    for _ in range(15):
        if ready(choices_only=True):
            return
        time.sleep(1)
    raise RuntimeError("previous proxy has not loaded app choices")


def pause(unit):
    if Path(files[unit][0]).exists():
        control("stop", unit)


timer_off = step("stop timer", lambda: pause(timer))
if Path(files[timer][0]).exists():
    timer_off = step("disable timer", lambda: control("disable", "--now", timer)) or timer_off
job_off = step("stop refresh", lambda: pause(catalog))
closed = step("stop join", lambda: control("stop", join))
if not flags[gate]["enabled"] and Path(files[gate][0]).exists():
    step("disable gate", lambda: control("disable", "--now", gate))

# Keep the unit available for a retry if its job could not be stopped.
safe = {timer: timer_off, catalog: job_off}
restored = {unit: step("restore " + unit, lambda: restore(unit), safe.get(unit, True)) for unit in files}
loaded = step("reload units", lambda: control("daemon-reload"))


def restart(unit, allowed=True, action="restart"):
    previous = {}
    ready = allowed and loaded and restored[unit]
    step("before " + unit, lambda: previous.update(status(unit)), ready)
    started = step(action + " " + unit, lambda: control(action, unit), ready)
    return step("verify " + unit, lambda: running(unit, previous.get("MainPID")), started)


if flags[gate]["enabled"]:
    step("enable gate", lambda: control("enable", gate), restored[gate] and loaded)
if flags[gate]["active"]:
    restart(gate)
restart(relay)
matched = restart(proxy, closed and timer_off and job_off)
if not flags[gate]["active"] and Path(files[gate][0]).exists():
    # The proxy's Wants can start even a previously disabled gate.
    step("stop gate", lambda: control("stop", gate))
matched = step("verify manifest", matching_proxy, matched)
joined = restart(join, matched, "start")
if matched and not joined:
    step("close unverified join", lambda: control("stop", join))
for unit in (catalog, timer):
    safe = matched and restored[catalog] and restored[timer]
    if flags[unit]["enabled"]:
        step("enable " + unit, lambda: control("enable", unit), safe)
    if flags[unit]["active"]:
        step("start " + unit, lambda: control("start", unit), safe)

routes = new / "check_app_release.py"
step("local routes", lambda: probe(routes, "routes"), joined)
step("restore public", lambda: probe(new / "open_choices.py", "restore-public", "-", str(back)))
step("public routes", lambda: probe(routes, "routes", "--host", plan["host"]), joined)
try:
    (back / "recovery.json").write_text(json.dumps(results))
except OSError:
    results["record"] = "failed"
if any(value != "ok" for value in results.values()):
    print(json.dumps(results), flush=True)
    raise SystemExit("rollback incomplete. Resume with " + resume)
print("ROLLBACK_COMPLETE")
