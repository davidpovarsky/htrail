"""Standalone recovery for the current activation attempt."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import time

from release_ops import (PendingJob, check_unit, command, control, engine_ready, flag, install_atomic,
                         process_matches, require, require_switch_unit, settle, show, switch_command, sync)

back = Path(__file__).resolve().parent
active = back.parents[1] / "active"
resume = switch_command(back / "rollback.py")
proxy, relay = "pureline-poc.service", "pureline-modal-relay.service"
gate, join = "pureline-video-gate.service", "pureline-devices-join.service"
catalog, timer = "pureline-catalog.service", "pureline-catalog.timer"


def step(name, work, *args, tries=1):
    for _ in range(tries):
        try:
            work(*args)
            results[name] = "ok"
            return True
        except PendingJob:
            raise
        except Exception as error:
            results[name] = type(error).__name__
    return False


saved = {proxy: "previous-pureline.conf", relay: "previous-relay.conf", gate: "previous-gate.service",
         join: "rollback-join.service", catalog: catalog, timer: timer}


def installed(unit):
    target, _, digest = files[unit]
    path = Path(target)
    return (path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest
            if digest else not path.exists())


def restore(unit, check=False):
    target, staged, digest = files[unit]
    target, staged = Path(target), Path(staged)
    if digest:
        source = back / saved[unit]
        require(hashlib.sha256(source.read_bytes()).hexdigest() == digest, "rollback file changed")
        if staged.exists():
            require(hashlib.sha256(staged.read_bytes()).hexdigest() == digest, "staged unit changed")
    if check or installed(unit):
        return
    if not digest:
        target.unlink()
    elif staged.exists():
        staged.replace(target)
    else:
        install_atomic(source.read_bytes(), target)
    sync(target.parent)


def running(unit, release=None):
    state = show(unit, "ActiveState", "MainPID")
    if state["ActiveState"] != "active" or state["MainPID"] == "0":
        return False
    if release == old:
        return process_matches(state["MainPID"], command((back / saved[unit]).read_text()))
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
    if running(join, old) and running(proxy, old):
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
        step(unit, ensure, unit, old, tries=2)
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
    elif Path(files[timer][0]).exists():
        step("disable timer", control, "disable", timer)
    if not flags[timer]["active"] and Path(files[timer][0]).exists():
        step("stop timer", control, "stop", timer)
    for unit in (catalog, timer):
        if flags[unit]["active"]:
            step("start " + unit, control, "start", unit)


def health():
    ready = runpy.run_path(str(old / "check_app_release.py"))["proxy_ready"]
    for _ in range(15):
        try:
            if ready(choices_only=False):
                engine_ready(old.parent.parent, plan["app"], plan["engine"], flags[gate]["active"])
                return
        except (OSError, RuntimeError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError("full filter health unavailable")


def timer_matches():
    if files[timer][2] is None:
        return not Path(files[timer][0]).exists()
    return all(flag(timer, key) == value for key, value in flags[timer].items())


def verify_return():
    for unit, (target, _, digest) in files.items():
        require(installed(unit), "installed unit changed: " + unit)
        if digest:
            path = Path(target)
            drop = path if unit in (proxy, relay) else None
            check_unit(path.parent.parent / unit if drop else path, drop,
                       running=unit in (proxy, relay, join) or unit == gate and flags[gate]["active"])
    require(timer_matches(), "catalogue timer state changed")
    health()


def recover():
    if not active.exists() or active.read_text() != str(back):
        raise SystemExit("finished or superseded attempt, no services touched")
    require_switch_unit(back / "rollback.py")
    if hashlib.sha256((old / "service.py").read_bytes()).hexdigest() != plan["service"]:
        raise RuntimeError("rollback join service changed")
    for unit in files:
        if Path(files[unit][0]).exists() or files[unit][2]:
            settle(unit)
    for unit in (proxy, relay, gate, join):
        restore(unit, check=True)
    # Progress is a report only. Reconcile with disk and the manager even after a clean previous write.
    install_atomic(b"", back / "recovering", 0o600)
    catalog_ok = all(step("check " + u, restore, u, True) for u in (catalog, timer))
    refresh = not (installed(catalog) and installed(timer) and running(proxy, old))
    paused = not refresh or pause_catalog()
    joined = recover_core()
    if catalog_ok and paused and results.get(proxy) == "ok":
        if refresh or not timer_matches():
            restore_catalog()
    if joined and step("restore public", restore_public, tries=6):
        step("public routes", probe, routes, "routes", "--host", plan["host"], tries=6)
    if joined and all(results.get(u) == "ok" for u in (proxy, relay)):
        step("verify return", verify_return)
    install_atomic(json.dumps(results).encode(), log, 0o600)
    if not joined or any(value != "ok" for value in results.values()):
        raise RuntimeError("unfinished steps")
    previous = back / "previous-active"
    if previous.exists():
        install_atomic(previous.read_bytes(), active)
    else:
        active.unlink()
        sync(active.parent)


if os.geteuid() != 0 or not (back / "complete.json").is_file():
    raise SystemExit("incomplete backup, no services touched")
with (os.fdopen(os.dup(lock_fd), "a") if "lock_fd" in globals() else (active.parent / ".lock").open("a")) as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    plan = json.loads((back / "complete.json").read_text())
    old, new = Path(plan["old"]), Path(plan["new"])
    files, flags = plan["files"], plan["flags"]
    routes = "check_app_release.py"
    log = back / "recovery.json"
    results = {}
    try:
        recover()
    except Exception as error:
        print(json.dumps(results), flush=True)
        raise SystemExit("rollback incomplete. Resume with " + resume) from error
if "lock_fd" not in globals():
    print("ROLLBACK_COMPLETE")
