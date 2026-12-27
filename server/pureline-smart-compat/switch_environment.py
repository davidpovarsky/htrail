"""Move the live proxy to another Python environment, and back by itself if a check fails.

Run as root: python3 -B switch_environment.py OLD_ENV NEW_ENV WORK
The release, the engine relay and the device entrance stay as they are; only the proxy restarts.
WORK holds staging-receipt.json (made with NEW_ENV) and images-receipt.json for the live release.
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

from release_ops import PendingJob, control, install_atomic, release_lock, require
from release_names import work_name

B = pathlib.Path("/srv/pureline-poc")
CONF = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
UNIT = "pureline-poc.service"
OTHERS = ("pureline-modal-relay.service", "pureline-video-gate.service",
          "pureline-devices-net.service", "pureline-devices-join.service")
ROLLBACK = '''"""Return the live proxy to the environment it used before."""
from pathlib import Path
from release_ops import control, install_atomic, release_lock, require
with release_lock(Path({base!r})):
    conf = Path({conf!r})
    require(conf.read_text() == {after!r}, "configuration changed, use its own rollback")
    install_atomic({before!r}, conf)
    control("daemon-reload")
    control("restart", {unit!r})
print("ROLLBACK_COMPLETE")
'''


def run(*args, timeout=90, **more):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, **more)
    if r.returncode:
        raise RuntimeError(f"{args[0]} failed ({r.returncode}): {(r.stderr or r.stdout)[-600:]}")
    return r.stdout


def install(text):
    install_atomic(text.encode(), CONF)
    control("daemon-reload")


def state(unit):
    return dict(x.split("=", 1) for x in run("systemctl", "show", unit, "-p", "MainPID", "-p", "ActiveState",
                                             "-p", "NRestarts").splitlines())


def main(old, new, work):
    with release_lock(B):
        switch(old, new, work)


def switch(old, new, work):
    old, new, work = (pathlib.Path(p).resolve() for p in (old, new, work))
    require(os.geteuid() == 0 and old != new and all(p.parent == B and (p / "bin/mitmdump").is_file()
                                                    for p in (old, new)), "invalid environment switch")
    before = CONF.read_text()
    release, = set(re.findall(r"releases/([^/]+)/", before))
    suite = B / "modal-client" / work_name(release) / "smart_compat_test_suite.py"
    require(suite.is_file(), "missing staged release checks")
    manifest = json.loads((B / "releases" / release / "runtime-manifest.json").read_text())["identity"]
    require(f"PURELINE_RUNTIME_MANIFEST_ID={manifest}\n" in before, "unexpected live manifest")
    staged = json.loads((work / "staging-receipt.json").read_text())
    require(staged["passed"] and staged["integration"]["manifest"] == manifest and staged["environment"] == str(new),
            "staging receipt mismatch")
    require(json.loads((work / "images-receipt.json").read_text()) == {"passed": True, "manifest": manifest},
            "image receipt mismatch")
    require(before.count(f"{old}/bin/") == 2, "the live service does not run from OLD_ENV")
    after = before.replace(f"{old}/bin/", f"{new}/bin/")
    back = B / "rollback" / f"{release}{new.name}"
    back.mkdir(mode=0o700, exist_ok=True)
    shutil.copyfile(pathlib.Path(__file__).with_name("release_ops.py"), back / "release_ops.py")
    (back / "rollback.py").write_text(ROLLBACK.format(base=str(B), conf=str(CONF), after=after,
                                                       before=before.encode(), unit=UNIT))
    others = {u: state(u) for u in OTHERS}
    require(all(s["ActiveState"] == "active" for s in others.values()) and state(UNIT)["ActiveState"] == "active",
            "inactive service")
    try:
        install(after)
        control("restart", UNIT)
        run("runuser", "-u", "chatgpt-agent", "--", "env", f"PURELINE_VENV={new}", f"PURELINE_TEST_OUT={work}",
            str(new / "bin/python"), "-B", str(suite),
            "production", timeout=180)
        live = state(UNIT)
        require(live["ActiveState"] == "active" and live["NRestarts"] == "0", "unstable proxy")
        # What the process really loaded, not what the configuration says.
        loaded = pathlib.Path(f"/proc/{live['MainPID']}/maps").read_text()
        require(f"{new}/lib" in loaded and f"{old}/lib" not in loaded, "unexpected loaded libraries")
        require({u: state(u) for u in OTHERS} == others, "another service was disturbed")
    except PendingJob:
        raise
    except BaseException as error:
        require(CONF.read_text() == after, "configuration changed during switch, refusing to overwrite")
        install(before)
        control("restart", UNIT)
        print(json.dumps({"state": "rolled_back", "error": f"{type(error).__name__}: {str(error)[:600]}", "after": state(UNIT)}, indent=2))
        sys.exit(1)
    print(json.dumps({"state": "switched", "release": release, "environment": str(new), "after": live,
                      "configuration": hashlib.sha256(after.encode()).hexdigest(), "rollback": str(back / "rollback.py")}, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:4])
