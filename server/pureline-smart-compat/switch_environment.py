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
import subprocess
import sys
import tempfile

from release_names import work_name

B = pathlib.Path("/srv/pureline-poc")
CONF = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
UNIT = "pureline-poc.service"
OTHERS = ("pureline-modal-relay.service", "pureline-video-gate.service",
          "pureline-devices-net.service", "pureline-devices-join.service")
ROLLBACK = '''"""Return the live proxy to the environment it used before."""
import os, pathlib, subprocess, tempfile
CONF = pathlib.Path("{conf}")
now = CONF.read_text()
assert "{new}/bin/" in now and "releases/{release}/" in now, "something newer is live: use its own rollback"
fd, name = tempfile.mkstemp(dir=CONF.parent, prefix=".pureline-rb-")
with os.fdopen(fd, "w") as f:
    f.write(now.replace("{new}/bin/", "{old}/bin/")); f.flush(); os.fsync(f.fileno())
os.chmod(name, 0o644); os.replace(name, CONF)
subprocess.check_call(["systemctl", "daemon-reload"])
subprocess.check_call(["systemctl", "restart", "{unit}"])
print("ROLLBACK_COMPLETE")
'''


def run(*args, timeout=90, **more):
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, **more)
    if r.returncode:
        raise RuntimeError(f"{args[0]} failed ({r.returncode}): {(r.stderr or r.stdout)[-600:]}")
    return r.stdout


def install(text):
    fd, name = tempfile.mkstemp(dir=CONF.parent, prefix=".pureline-env-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(name, 0o644)
    os.replace(name, CONF)
    run("systemctl", "daemon-reload")


def state(unit):
    return dict(x.split("=", 1) for x in run("systemctl", "show", unit, "-p", "MainPID", "-p", "ActiveState",
                                             "-p", "NRestarts").splitlines())


def main(old, new, work):
    old, new, work = (pathlib.Path(p).resolve() for p in (old, new, work))
    assert os.geteuid() == 0 and old != new and all(p.parent == B and (p / "bin/mitmdump").is_file() for p in (old, new))
    before = CONF.read_text()
    release, = set(re.findall(r"releases/([^/]+)/", before))
    suite = B / "modal-client" / work_name(release) / "smart_compat_test_suite.py"
    assert suite.is_file(), "missing staged release checks"
    manifest = json.loads((B / "releases" / release / "runtime-manifest.json").read_text())["identity"]
    assert f"PURELINE_RUNTIME_MANIFEST_ID={manifest}\n" in before
    staged = json.loads((work / "staging-receipt.json").read_text())
    assert staged["passed"] and staged["integration"]["manifest"] == manifest and staged["environment"] == str(new)
    assert json.loads((work / "images-receipt.json").read_text()) == {"passed": True, "manifest": manifest}
    assert before.count(f"{old}/bin/") == 2, "the live service does not run from OLD_ENV"
    after = before.replace(f"{old}/bin/", f"{new}/bin/")
    back = B / "rollback" / f"{release}{new.name}"
    back.mkdir(mode=0o700, exist_ok=True)
    (back / "rollback.py").write_text(ROLLBACK.format(conf=CONF, old=old, new=new, release=release, unit=UNIT))
    others = {u: state(u) for u in OTHERS}
    assert all(s["ActiveState"] == "active" for s in others.values()) and state(UNIT)["ActiveState"] == "active"
    try:
        install(after)
        run("systemctl", "restart", UNIT)
        run("runuser", "-u", "chatgpt-agent", "--", "env", f"PURELINE_VENV={new}", f"PURELINE_TEST_OUT={work}",
            str(new / "bin/python"), "-B", str(suite),
            "production", timeout=180)
        live = state(UNIT)
        assert live["ActiveState"] == "active" and live["NRestarts"] == "0"
        # What the process really loaded, not what the configuration says.
        loaded = pathlib.Path(f"/proc/{live['MainPID']}/maps").read_text()
        assert f"{new}/lib" in loaded and f"{old}/lib" not in loaded, "libraries of the old environment are loaded"
        assert {u: state(u) for u in OTHERS} == others, "another service was disturbed"
    except BaseException as error:
        install(before)
        run("systemctl", "restart", UNIT)
        print(json.dumps({"state": "rolled_back", "error": f"{type(error).__name__}: {str(error)[:600]}", "after": state(UNIT)}, indent=2))
        sys.exit(1)
    print(json.dumps({"state": "switched", "release": release, "environment": str(new), "after": live,
                      "configuration": hashlib.sha256(after.encode()).hexdigest(), "rollback": str(back / "rollback.py")}, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:4])
