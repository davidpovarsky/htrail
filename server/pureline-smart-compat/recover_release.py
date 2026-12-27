"""Standalone recovery for the current activation attempt."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import time

from release_ops import (FORWARD, RETURN, CaddyChanged, PendingJob, budget, caddy_stop, check_unit, command, control,
                         engine_ready, flag, install_atomic, limit, process_matches, progress, require,
                         require_switch_unit, settle, show, switch_command, sync, verified_public)

back = Path(__file__).resolve().parent
active = back.parents[1] / "active"
resume = switch_command(back / "rollback.py")
proxy, relay = "pureline-poc.service", "pureline-modal-relay.service"
gate, join = "pureline-video-gate.service", "pureline-devices-join.service"
catalog, timer = "pureline-catalog.service", "pureline-catalog.timer"


def step(name, work, *args, tries=1):
    previous = results.get(name)
    for _ in range(tries):
        try:
            done = work(*args) is not False
            results[name] = "ok" if done else "restarted"
            return done
        except Exception as error:
            if name == "restore public":
                results[name] = str(caddy_stop(back, error, new))
            else:
                results[name] = str(error) if isinstance(error, PendingJob) else type(error).__name__
    if results[name] != previous:
        # The last words may be a command the operator needs to copy.
        progress(f"{name} failed. {results[name]}")
    return False


saved = {proxy: "previous-pureline.conf", relay: "previous-relay.conf", gate: "previous-gate.service",
         join: "rollback-join.service", catalog: catalog, timer: timer}


def verified(path, digest):
    try:
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() == digest:
                return data
    except OSError:
        pass  # Another copy may still be usable.


def installed(unit):
    target, _, digest = files[unit]
    return verified(Path(target), digest) is not None if digest else not Path(target).exists()


def restore(unit):
    target, staged, digest = files[unit]
    target, staged = Path(target), Path(staged)
    if installed(unit):
        return
    if not digest:
        target.unlink()
    elif verified(staged, digest) is not None:
        staged.replace(target)
    else:
        source = back / saved[unit]
        data = verified(source, digest)
        require(data is not None, "no verified copy of " + unit)
        try:
            install_atomic(data, target)
        except OSError:
            # Transfer the last good copy if there is no space for another.
            source.replace(target)
            sync(source.parent)
    sync(target.parent)


def running(unit, *, once=False):
    state = show(unit, "ActiveState", "MainPID", once=once)
    if unit == proxy and state["ActiveState"] == "activating":
        raise PendingJob(unit + " is starting")
    if state["ActiveState"] != "active" or state["MainPID"] == "0":
        return False
    target, _, digest = files[unit]
    data = verified(Path(target), digest)
    require(data is not None, "installed file changed for " + unit)
    return process_matches(state["MainPID"], command(data.decode()))


def ensure(unit):
    settle(unit, once=True)
    if unit == gate and not flags[gate]["active"]:
        control("stop", gate, once=True)
    elif not running(unit, once=True):
        control("restart", unit, once=True)
        return False  # Check the process on the next pass, after its dependencies.
    return True


def enroll():
    settle(join)
    state = show(join, "ActiveState")
    if state["ActiveState"] == "active" and not (installed(join) and running(join)):
        try:
            control("stop", join)
        except (OSError, subprocess.SubprocessError):
            if show(join, "ActiveState")["ActiveState"] != "inactive":
                raise
    require(hashlib.sha256((old / "service.py").read_bytes()).hexdigest() == plan["service"],
            "rollback join service changed")
    restore(join)
    control("daemon-reload")
    ready = runpy.run_path(str(old / "check_app_release.py"))["proxy_ready"]
    while True:
        if step(proxy, ensure, proxy) and limit(3) == 3 and ready(choices_only=True):
            if not running(join):
                control("start", join)
            require(running(join), "unexpected join command")
            return
        time.sleep(limit(1))


def probe(script, *args, timeout=35):
    answer = subprocess.run(["/usr/bin/python3", "-B", str(new / script), *args], capture_output=True, text=True, timeout=limit(timeout))
    if answer.returncode:
        time.sleep(limit(1))
        # Only the helper's deliberate diagnostic belongs in the return report.
        if script == "open_choices.py":
            if answer.stderr.startswith("Caddy: "):
                raise CaddyChanged(answer.stderr.splitlines()[0])
            raise RuntimeError(f"Caddy helper exited with status {answer.returncode}")
        raise RuntimeError("route unavailable")


def recover_core():
    progress("restoring filter units")
    core = [proxy, relay]
    if files[gate][2] or Path(files[gate][0]).exists():
        core.append(gate)
    loaded = set()
    while True:
        # Load all available files before restarting any dependent unit.
        prepared = [u for u in core if u not in loaded
                    and (not files[u][2] or step("restore " + u, restore, u))]
        if prepared and step("reload core", control, "daemon-reload"):
            loaded.update(prepared)
        # A relay restart can make the proxy exit cleanly after we already checked it.
        stable = True
        for unit in core:
            if unit not in loaded or not step(unit, ensure, unit):
                stable = False
        if stable:
            break
        time.sleep(limit(1))
    if Path(files[gate][0]).exists():
        if not step("gate enablement", control, "enable" if flags[gate]["enabled"] else "disable", gate):
            return
        if not files[gate][2] and step("remove gate", restore, gate):
            step("reload without gate", control, "daemon-reload")
    progress("filter restart steps finished")


def restore_public():
    # A locked or edited shared file must never hold the filter on the failed release.
    if hashlib.sha256((back / "rollback-join.caddy").read_bytes()).hexdigest() != plan["block"]:
        raise RuntimeError("rollback address changed")
    probe("open_choices.py", "restore-public", "-", str(back), timeout=75)


def pause_catalog():
    stopped = True
    if Path(files[timer][0]).exists():
        settle(timer)
        stopped = step("stop timer", control, "stop", timer)
        stopped = step("disable timer", control, "disable", "--now", timer) and stopped
    if Path(files[catalog][0]).exists():
        settle(catalog)
        stopped = step("stop refresh", control, "stop", catalog) and stopped
    return stopped


def restore_catalog():
    if installed(catalog) and installed(timer) and timer_matches():
        return
    if not pause_catalog():
        return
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
            if limit(3) == 3 and ready(choices_only=False):
                engine_ready(old.parent.parent, plan["app"], plan["engine"], flags[gate]["active"])
                return
        except (OSError, RuntimeError, ValueError):
            pass
        time.sleep(limit(1))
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
    # Rename the reserved marker under the release lock. A full disk must not halt a return.
    warning = None
    try:
        (back / "recovery-ready").replace(back / "recovering")
    except FileNotFoundError:
        pass  # Already returning.
    except OSError as error:
        warning = error
    if step("filter", recover_core):
        recover_other_services()
    if warning:
        progress(f"cannot mark recovery ({warning})")
    if results.get("verify return") == "ok" and all(value == "ok" for value in results.values()):
        if step("finish return", finish_return):
            return
    save_results()
    raise RuntimeError("unfinished steps")


def save_results():
    try:
        install_atomic(json.dumps(results).encode(), log, 0o600)
    except OSError as error:
        progress(f"cannot write recovery.json ({error})")


def finish_return():
    block = verified(back / "rollback-join.caddy", plan["block"])
    with verified_public(old, block, plan["host"]):
        save_results()
        previous = back / "previous-active"
        if previous.exists():
            previous.replace(active)
        else:
            active.unlink()
        # The old script already lost ownership. Replaying it cannot finish this sync.
        warning = None
        try:
            sync(active.parent)
        except OSError:
            warning = "Return complete. The previous release is running. Only the directory sync needs repeating. Run sync"
            if "on_return" not in globals():
                raise SystemExit(warning) from None
        if "on_return" in globals():
            on_return(warning)


def recover_other_services():
    progress("checking enrollment and refresh")
    if step(join, enroll):
        step("local routes", probe, routes, "routes", tries=6)
    step("catalogue", restore_catalog)
    progress("checking public routes")
    if results.get(join) == "ok" and step("restore public", restore_public, tries=6):
        step("public routes", probe, routes, "routes", "--host", plan["host"], tries=6)
    if results.get(join) == "ok":
        step("verify return", verify_return)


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
        started = globals().get("switch_start", time.monotonic())
        with budget(started, RETURN + (FORWARD if "switch_start" in globals() else 0), recovery=True):
            recover()
            progress("previous release verified")
    except Exception as error:
        print(json.dumps(results), flush=True)
        raise SystemExit("rollback incomplete. Resume with " + resume) from error
if "lock_fd" not in globals():
    print("ROLLBACK_COMPLETE")
