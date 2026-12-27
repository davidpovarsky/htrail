"""Standalone recovery for the current activation attempt."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import time

back = Path(__file__).resolve().parent
active = back.parents[1] / "active"
resume = f"python3 -B {back}/rollback.py"
proxy, relay = "pureline-poc.service", "pureline-modal-relay.service"
gate, join = "pureline-video-gate.service", "pureline-devices-join.service"
catalog, timer = "pureline-catalog.service", "pureline-catalog.timer"


def step(name, work, *args, tries=1):
    if results.get(name) == "ok":
        return True
    for _ in range(tries):
        try:
            work(*args)
            results[name] = "ok"
            return True
        except Exception as error:
            results[name] = type(error).__name__
    return False


def control(*args):
    subprocess.check_call(["systemctl", *args], timeout=160)


def restore(unit, check=False):
    target, staged, digest = files[unit]
    target, staged = Path(target), Path(staged)
    if digest is None:
        if not check:
            target.unlink(missing_ok=True)
        return
    source = staged if staged.exists() else target
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise RuntimeError("rollback file changed")
    if not check and source == staged:
        staged.replace(target)


def running(unit, release=None):
    # After daemon-reload ExecStart describes the next process, not the running one.
    rows = subprocess.check_output(["systemctl", "show", unit, "-p", "ActiveState", "-p", "MainPID"],
                                   text=True, timeout=15)
    state = dict(line.split("=", 1) for line in rows.splitlines() if "=" in line)
    if state["ActiveState"] != "active" or state["MainPID"] == "0":
        return False
    return release is None or (str(release) + "/").encode() in Path("/proc", state["MainPID"], "cmdline").read_bytes()


def ensure(unit, release):
    if not running(unit, release):
        control("start" if unit == join else "restart", unit)
        if not running(unit, release):
            raise RuntimeError("unexpected running release")


def enroll(release):
    ready = runpy.run_path(str(release / "check_app_release.py"))["proxy_ready"]
    for _ in range(15):
        if running(proxy, release) and ready(choices_only=True):
            ensure(join, release)
            return
        time.sleep(1)
    raise RuntimeError("proxy has not loaded app choices")


def probe(script, *args, timeout=35):
    answer = subprocess.run(["/usr/bin/python3", "-B", str(new / script), *args], capture_output=True, timeout=timeout)
    if answer.returncode:
        time.sleep(1)
        raise RuntimeError("route unavailable")


def pause_join():
    # A failed receipt write can leave us without progress even though the switch finished.
    if running(join, old) and running(proxy, old) and running(relay, old):
        return
    try:
        control("stop", join)
    except (OSError, subprocess.SubprocessError):
        if running(join):
            raise


def recover_core():
    if not step("pause join", pause_join):
        return
    restored = True
    if not flags[gate]["enabled"] and Path(files[gate][0]).exists():
        restored = step("disable gate", control, "disable", "--now", gate, tries=2)
    restored = restored and all(step("restore " + u, restore, u, tries=2) for u in (join, gate, relay, proxy))
    if not restored or not step("reload core", control, "daemon-reload", tries=2):
        # No manager reload yet. Reopen the still-running set if it matches.
        results.pop("pause join")
        results.pop("resume current join", None)
        step("resume current join", enroll, old if running(proxy, old) else new, tries=2)
        return
    results.pop("resume current join", None)
    if flags[gate]["enabled"]:
        step("enable gate", control, "enable", gate)
    for unit in (gate, relay, proxy):
        if unit == gate and not flags[gate]["active"]:
            continue
        if not step(unit, ensure, unit, old, tries=2) and running(unit, new):
            control("stop", unit)  # Never serve against the other release's engine.
    if not flags[gate]["active"] and Path(files[gate][0]).exists():
        step("stop gate", control, "stop", gate)
    joined = results[proxy] == "ok" and step(join, enroll, old, tries=2)
    if joined:
        step("local routes", probe, routes, "routes", tries=6)
    return joined


def restore_public():
    # A locked or edited shared file must never hold the filter on the failed release.
    if hashlib.sha256((back / "rollback-join.caddy").read_bytes()).hexdigest() != plan["block"]:
        raise RuntimeError("rollback address changed")
    probe("open_choices.py", "restore-public", "-", str(back), timeout=75)


def pause_catalog():
    stopped = True
    if Path(files[timer][0]).exists():
        stopped = step("stop timer", control, "stop", timer)
        stopped = step("disable timer", control, "disable", "--now", timer) and stopped
    if Path(files[catalog][0]).exists():
        stopped = step("stop refresh", control, "stop", catalog) and stopped
    return stopped


def restore_catalog():
    for unit in (catalog, timer):
        if not step("restore " + unit, restore, unit):
            return
    if not step("reload catalogue", control, "daemon-reload"):
        return
    if flags[timer]["enabled"]:
        step("enable timer", control, "enable", timer)
    for unit in (catalog, timer):
        if flags[unit]["active"]:
            step("start " + unit, control, "start", unit)


def recover():
    if not active.exists() or active.read_text() != str(back):
        raise SystemExit("finished or superseded attempt, no services touched")
    if hashlib.sha256((old / "service.py").read_bytes()).hexdigest() != plan["service"]:
        raise RuntimeError("rollback join service changed")
    for unit in (proxy, relay, gate, join):
        restore(unit, check=True)
        if results.get(unit) == "ok" and not running(unit, old):
            del results[unit]
            if unit in (proxy, join):
                for name in ("pause join", join, "local routes", "public routes"):
                    results.pop(name, None)
    catalog_ok = all(step("check " + u, restore, u, True) for u in (catalog, timer))
    paused = pause_catalog()
    joined = recover_core()
    if catalog_ok and paused and results.get(proxy) == "ok":
        restore_catalog()
    if joined and step("restore public", restore_public, tries=6):
        step("public routes", probe, routes, "routes", "--host", plan["host"], tries=6)
    tmp = log.with_suffix(".tmp")
    tmp.write_text(json.dumps(results))
    step("publish progress", tmp.replace, log, tries=2)
    if any(value != "ok" for value in results.values()):
        raise RuntimeError("unfinished steps")
    previous = back / "previous-active"
    if previous.exists():
        previous.replace(active)
    else:
        active.unlink()


if os.geteuid() != 0 or not (back / "complete.json").is_file():
    raise SystemExit("incomplete backup, no services touched")
with (os.fdopen(os.dup(lock_fd), "a") if "lock_fd" in globals() else (active.parent / ".lock").open("a")) as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    plan = json.loads((back / "complete.json").read_text())
    old, new = Path(plan["old"]), Path(plan["new"])
    files, flags = plan["files"], plan["flags"]
    routes = "check_app_release.py"
    log = back / "recovery.json"
    results = json.loads(log.read_text()) if log.exists() else {}
    try:
        recover()
    except Exception as error:
        print(json.dumps(results), flush=True)
        raise SystemExit("rollback incomplete. Resume with " + resume) from error
if "lock_fd" not in globals():
    print("ROLLBACK_COMPLETE")
