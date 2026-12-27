"""Atomic activation with automatic rollback on failure."""
import argparse
import ast
import datetime
from functools import partial
import hashlib
import json
import os
import pathlib
import pwd
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from release_ops import (CADDY, FORWARD, budget, check_unit, command, control, engine_ready, flag, install_atomic,
                         limit, progress, release_lock, require, require_room, require_switch_unit, show, switch_command, sync, verified_public)
from release_names import NAME, PREVIOUS, work_name

control = partial(control, forward=True)
B = pathlib.Path("/srv/pureline-poc")
REL = B / "releases" / NAME
PREV = B / "releases" / PREVIOUS
STATE = B / "tls-state"
S = B / "modal-client" / work_name(NAME)
ACTIVE = B / "rollback/active"
BACK = B / "rollback" / NAME
M = pathlib.Path("/etc/systemd/system/pureline-poc.service.d/90-verified-candidate.conf")
R = pathlib.Path("/etc/systemd/system/pureline-modal-relay.service.d/90-v6-modal.conf")

require(os.geteuid() == 0, "run as root")
require_switch_unit(sys.argv[0])
manifest = json.loads((REL / "runtime-manifest.json").read_text())["identity"]
staging = json.loads((S / "staging-receipt.json").read_text())
require(staging["passed"] and staging["integration"]["manifest"] == manifest, "staging receipt mismatch")
venv = pathlib.Path(staging["environment"])
require(venv.parent == B and venv.name != "..", "unexpected tested environment")

engine = staging["integration"]["engine"]
if not isinstance(engine, str) or not re.fullmatch("[0-9a-f]{64}", engine):
    raise RuntimeError("staged engine fingerprint missing")

require(NAME not in M.read_text() and f"releases/{PREV.name}/" in M.read_text(),
        f"this release only follows {PREV.name}")
require(json.loads((S / "images-receipt.json").read_text()) == {"passed": True, "manifest": manifest},
        "run check_images.py on this release first")

def prepare_state():
    # A release switch must never replace or recursively chown an existing state tree.
    user = pwd.getpwnam("chatgpt-agent")
    try:
        STATE.mkdir(mode=0o700)
    except FileExistsError:
        created = False
    else:
        created = True
    fd = os.open(STATE, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if created:
            os.fchown(fd, user.pw_uid, user.pw_gid)
        if os.fstat(fd).st_uid != user.pw_uid:
            raise RuntimeError("unexpected TLS state owner")
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def status(unit):
    return show(unit, "MainPID", "ActiveState", "NRestarts", "MemoryCurrent")


def run(args, timeout):
    r = subprocess.run(args, capture_output=True, text=True, timeout=limit(timeout))
    if r.returncode:
        raise RuntimeError(f"{args[0]} failed ({r.returncode}): {(r.stderr or r.stdout)[-400:]}")
    return r.stdout

# Backup current production drop-ins
prev_main = M.read_bytes()
prev_relay = R.read_bytes()
proposed_main = f"""[Unit]
Wants=pureline-modal-relay.service pureline-video-gate.service pureline-devices-net.service
After=pureline-modal-relay.service pureline-video-gate.service pureline-devices-net.service

# Cold-start handling, Cloudflare catalog + Modal EU T4 V6 filtering engine ({NAME}).
[Service]
Environment=PYTHONDONTWRITEBYTECODE=1
UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16
Environment=PURELINE_RUNTIME_MANIFEST_ID={manifest}
Environment=PURELINE_EXPECTED_ENGINE={engine}
Environment=PURELINE_TRANSPORT_DIAGNOSTICS_PATH=/srv/pureline-poc/diagnostics/{NAME}/transport.json
Environment=PURELINE_OPENINGS_PATH={STATE}/openings.json
Environment=PURELINE_REFUSED_ADDRESSES_PATH={STATE}/refused.json
Environment=PURELINE_DEVICES_DB=/srv/pureline-poc/devices/devices.sqlite3
# The new entrance needs this one device node; every other one stays closed.
PrivateDevices=no
DevicePolicy=closed
DeviceAllow=/dev/net/tun rw
Environment=PURELINE_TRANSPORT_LIFECYCLE_PATH=/srv/pureline-poc/diagnostics/{NAME}/transport-lifecycle.json
ExecStartPre=
ExecStartPre={venv}/bin/python -B {REL}/verify_release.py
ExecStart=
ExecStart={venv}/bin/mitmdump --mode wireguard@51820 --mode regular@127.0.0.1:18530 --mode tun:pltun0 --listen-host 0.0.0.0 --set confdir=/srv/pureline-poc/wg-profile --set local_image_filter_config={REL}/production.toml --set flow_detail=0 --set connection_strategy=lazy --set ssl_insecure=false --set pureline_http3_mode=tcp --set pureline_quic_fast_reject=true -q -s {REL}/device_addon.py -s {REL}/media_route.py -s {REL}/modal_addon.py -s {REL}/video_addon.py -s {REL}/network_policy.py -s {REL}/transport_diagnostics_v3.py -s {REL}/pureline_health.py -s {REL}/wireguard_lifecycle.py
""".encode("utf-8")

proposed_relay = f"""[Unit]
StartLimitIntervalSec=600
StartLimitBurst=2
[Service]
Environment=MODAL_CONFIG_PATH=/home/chatgpt-agent/.modal.toml
Environment=PYTHONDONTWRITEBYTECODE=1
UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16
ExecStart=
ExecStart=/srv/pureline-poc/modal-client/.venv/bin/python -B {REL}/modal_relay.py
Restart=on-failure
RestartSec=20
MemoryMax=512M
CPUQuota=50%
TasksMax=120
TimeoutStopSec=10
TimeoutStartSec=135
ExecStartPost=/srv/pureline-poc/modal-client/.venv/bin/python -B {REL}/relay_wait.py
""".encode("utf-8")

G = pathlib.Path("/etc/systemd/system/pureline-video-gate.service")
previous_gate = G.read_bytes() if G.exists() else None
proposed_gate = f"""[Unit]
Description=Pureline loopback video filter for native apps
After=network-online.target pureline-modal-relay.service

[Service]
Type=simple
User=chatgpt-agent
Group=chatgpt-agent
WorkingDirectory={REL}
Environment=PYTHONDONTWRITEBYTECODE=1
UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16
ExecStart=/srv/pureline-poc/video-gate/venv-2/bin/python -B {REL}/gateway.py
Restart=always
RestartSec=2
TimeoutStopSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
MemoryMax=1200M
CPUQuota=100%
CPUWeight=50
TasksMax=64
LimitNOFILE=4096
OOMScoreAdjust=700
StandardOutput=null
StandardError=journal

[Install]
WantedBy=multi-user.target
""".encode("utf-8")

timer = G.with_name("pureline-catalog.timer")
catalog = timer.with_suffix(".service")


def install_catalog():
    for unit in (catalog, timer):
        install_atomic((REL / unit.name).read_bytes(), unit)
    control("daemon-reload", timeout=15)
    control("enable", timer.name, timeout=30)
    control("start", timer.name, timeout=30)
    require(flag(timer.name, "enabled") and flag(timer.name, "active"), "catalogue timer unavailable")


class JoinParser(argparse.ArgumentParser):
    def error(self, message):
        raise RuntimeError(f"invalid join arguments for {self.prog}: {message}")


def join_parser(folder):
    # Read the literal declarations in main(), including its loop of required names.
    # Never import the service, open the registry or start the tunnel as root.
    path = folder / "service.py"
    parser = JoinParser(prog=folder.name, add_help=False, allow_abbrev=False)
    accepted = set()
    try:
        tree = ast.parse(path.read_bytes(), filename=str(path))
        [main] = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main"]
        init, *statements = main.body
        if ast.unparse(init) != "p = argparse.ArgumentParser()":
            raise ValueError("expected a literal argument parser")
        for stmt in statements:
            if isinstance(stmt, ast.Assign) and ast.unparse(stmt.value) == "p.parse_args()":
                if not accepted:
                    raise ValueError("no join options")
                return parser, accepted
            names = None
            if isinstance(stmt, ast.For) and not stmt.orelse:
                names = ast.literal_eval(stmt.iter)
                [body] = stmt.body
                if not isinstance(names, (tuple, list)) or not names or not isinstance(stmt.target, ast.Name):
                    raise ValueError("expected literal option names")
                variable, stmt = stmt.target.id, body
            if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call) or ast.unparse(stmt.value.func) != "p.add_argument":
                raise ValueError(f"unsupported parser statement on line {stmt.lineno}")
            call = stmt.value
            [arg] = call.args
            if names is None:
                names = [ast.literal_eval(arg)]
            elif not isinstance(arg, ast.Name) or arg.id != variable:
                raise ValueError("unexpected loop argument")
            kwargs = {kw.arg: int if kw.arg == "type" and ast.unparse(kw.value) == "int"
                      else ast.literal_eval(kw.value) for kw in call.keywords}
            for name in names:
                if not isinstance(name, str) or not name.startswith("--"):
                    raise ValueError("expected a long option")
                parser.add_argument(name, **kwargs)
                accepted.add(name)
        raise ValueError("missing parse_args()")
    except (OSError, SyntaxError, ValueError, TypeError, argparse.ArgumentError) as error:
        raise RuntimeError(f"cannot read join parser in {path}: {error}") from error


def join_units(unit):
    [command] = re.findall(r"^ExecStart=(.*)$", unit, re.M)
    match = re.fullmatch(r"/usr/bin/python3 -B (\S+)/service\.py (.+)", command)
    if not match or pathlib.Path(match[1]) != PREV:
        raise RuntimeError("unexpected previous join release")
    arguments = match[2]
    argv = shlex.split(arguments)
    previous, _ = join_parser(PREV)
    args = previous.parse_args(argv)
    require(args.db == str(B / "devices/devices.sqlite3") and args.listen == 18260,
            "unexpected join registry or listen port")
    require(shutil.which(args.wg), "missing WireGuard command for enrollment")
    require(all(pathlib.Path(name).is_file() for name in (args.key_file, args.certificate)),
            "missing join key or certificate")
    current, _ = join_parser(REL)
    current.parse_args(argv)
    line = f"ExecStart=/usr/bin/python3 -B {REL}/service.py {arguments}"
    return re.sub(r"^ExecStart=.*$", lambda _: line, unit, flags=re.M)


NET = G.with_name("pureline-devices-net.service")
JOIN = G.with_name("pureline-devices-join.service")
old_join = JOIN.read_text()
expected_join = join_units(old_join)


def probe(url):
    return run(["curl", "-q", "--noproxy", "*", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                "--max-time", "10", url], 15)

def entrance():
    return {"services": [status(u.name)["ActiveState"] for u in (NET, JOIN)],
            "without_a_token": probe("http://127.0.0.1:18260/v1/device"), "network_unit": sha(NET)}

def verify_release(folder, main, relay, gate, join):
    meta = json.loads((folder / "runtime-manifest.json").read_text())
    files = {p.relative_to(folder).as_posix(): sha(p) for p in folder.rglob("*")
             if p.is_file() and p != folder / "runtime-manifest.json"}
    identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(files == meta["files"] and identity == meta["identity"], f"changed release files in {folder}")
    require(all(name in files for name in ("service.py", "check_app_release.py", "verify_release.py",
                                          "Caddyfile.block", "production.toml")), f"missing startup files in {folder}")
    app = "pureline-siglip2-private-t4-svg-20261227"
    require(meta["gpu_app"] == app and re.findall(r'^NAME="([^"]+)"$', (folder / "modal_relay.py").read_text(),
                                                  re.M) == [app], f"unexpected relay app in {folder}")
    require("Environment=MODAL_CONFIG_PATH=/home/chatgpt-agent/.modal.toml" in relay.splitlines()
            and all("UnsetEnvironment=PURELINE_BATCH_CROPS PURELINE_FP16" in text.splitlines()
                    for text in (main, relay)), "unexpected picture relay settings")
    env = [line.split("=", 1)[1] for line in main.splitlines() if line.startswith("Environment=")]
    require(len({entry.split("=", 1)[0] for entry in env}) == len(env), "duplicate proxy setting")
    for setting in (f"PURELINE_RUNTIME_MANIFEST_ID={identity}", f"PURELINE_EXPECTED_ENGINE={engine}",
                    f"PURELINE_OPENINGS_PATH={STATE}/openings.json", f"PURELINE_REFUSED_ADDRESSES_PATH={STATE}/refused.json",
                    f"PURELINE_DEVICES_DB={B}/devices/devices.sqlite3"):
        require(setting in env, "unexpected proxy setting " + setting.split("=")[0])
    pre = command(main, "ExecStartPre")
    python = pathlib.Path(pre[0])
    require(pre == [str(python), "-B", str(folder / "verify_release.py")] and python.name == "python"
            and python.parent.parent.parent == B and python.parent.name == "bin", "unexpected verifier command")
    expected = command(proposed_main.decode().replace(str(REL), str(folder)).replace(str(venv), str(python.parent.parent)))
    require(command(main) == expected, "unexpected previous proxy command")
    for field in ("ExecStart", "ExecStartPost"):
        require(command(relay, field) == command(proposed_relay.decode().replace(str(REL), str(folder)), field),
                "unexpected relay " + field)
    commands = [pre, expected, command(relay), command(relay, "ExecStartPost"), command(join)]
    if gate:
        require(command(gate) == command(proposed_gate.decode().replace(str(REL), str(folder))),
                "unexpected video gate command")
        commands.append(command(gate))
    for argv in commands:
        require(pathlib.Path(argv[0]).is_file() and os.access(argv[0], os.X_OK), "missing executable " + argv[0])
        for arg in argv[1:]:
            if arg.startswith(str(folder) + "/"):
                require(pathlib.Path(arg).is_file(), "missing startup file " + arg)
    run(["runuser", "-u", "chatgpt-agent", "--", "env", "-i", "PATH=/usr/bin:/bin",
         "HOME=/home/chatgpt-agent", *env, *pre], 120)
    return app


def preflight():
    for path, drop in ((G.with_name(units[0]), M), (G.with_name(units[1]), R), (JOIN, None), (NET, None),
                       (G, None), (catalog, None), (timer, None)):
        if drop or path in (NET, JOIN) or path.exists():
            check_unit(path, drop, running=bool(drop) or path == JOIN or path == G and flag(G.name, "active"))
    app = verify_release(PREV, prev_main.decode(), prev_relay.decode(),
                         previous_gate.decode() if previous_gate else None, old_join)
    verify_release(REL, proposed_main.decode(), proposed_relay.decode(), proposed_gate.decode(), expected_join)
    return app


def prepare_recovery():
    if ACTIVE.exists():
        previous = pathlib.Path(ACTIVE.read_text())
        require(previous.parent.name == PREV.name, "active attempt belongs to another release")
        (BACK / "previous-active").write_text(str(previous))
    run(["/usr/bin/python3", "-B", str(REL / "open_choices.py"), "prepare", "-", str(BACK)], 120)
    public_block = (BACK / "proposed-join.caddy").read_bytes()
    [public_host] = re.findall(r"^([a-z0-9.-]+) \{$", public_block.decode(), re.M)
    [old_host] = re.findall(r"^([a-z0-9.-]+) \{$", (BACK / "rollback-join.caddy").read_text(), re.M)
    require(probe(f"https://{old_host}/v1/apps") == "401", "previous public join route unavailable")
    prepare_state()
    if JOIN.read_text() != old_join or (BACK / "previous-join.service").read_text() != old_join:
        raise RuntimeError("join unit changed during preparation")
    shutil.copyfile(REL / "release_ops.py", BACK / "release_ops.py")
    rb_path.write_bytes((REL / "recover_release.py").read_bytes())
    rb_path.chmod(0o700)
    (BACK / "recovery-ready").touch()
    flags, files = {}, {}
    for unit in (G, catalog, timer):
        if unit.is_symlink():
            raise RuntimeError("unexpected service link")
        flags[unit.name] = {}
        for key in ("active", "enabled"):
            value = False
            if unit.exists() and not (unit == catalog and key == "enabled"):
                value = flag(unit.name, key)
            flags[unit.name][key] = value
        if unit.exists() and unit != G:
            (BACK / unit.name).write_bytes(unit.read_bytes())
    try:
        for unit, target, source in ((units[0], M, "previous-pureline.conf"), (units[1], R, "previous-relay.conf"),
                                     (G.name, G, "previous-gate.service"), (JOIN.name, JOIN, "rollback-join.service"),
                                     (catalog.name, catalog, catalog.name), (timer.name, timer, timer.name)):
            staged = target.with_name("." + BACK.name + "-" + target.name)
            saved = BACK / source
            files[unit] = [str(target), str(staged), sha(saved) if saved.exists() else None]
            if saved.exists():
                install_atomic(saved.read_bytes(), staged)
                sync(target.parent)
        for item in BACK.iterdir():
            sync(item)
        sync(BACK)
        sync(BACK.parent)
        plan = dict(app=app, engine=engine, old=str(PREV), new=str(REL), host=old_host, files=files, flags=flags,
                    service=sha(PREV / "service.py"), block=sha(BACK / "rollback-join.caddy"))
        install_atomic(json.dumps(plan).encode(), BACK / "complete.json")
        sync(BACK)
        with budget(time.monotonic(), 65):
            progress("warming the running picture engine")
            engine_ready(B, app, engine, flags[G.name]["active"])
            progress("picture engine ready")
        install_atomic(str(BACK).encode(), ACTIVE)
        return public_host, public_block
    except BaseException:
        if ACTIVE.exists() and ACTIVE.read_text() == str(BACK):
            raise
        (BACK / "complete.json").unlink(missing_ok=True)
        for _, staged, _ in files.values():
            pathlib.Path(staged).unlink(missing_ok=True)
        raise


units = ["pureline-poc.service", "pureline-modal-relay.service"]


def save():
    receipt["at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    install_atomic((json.dumps(receipt, indent=2) + "\n").encode(), BACK / "activation-receipt.json", 0o600)


with release_lock(B) as lock:
    if (M.read_bytes() != prev_main or R.read_bytes() != prev_relay or JOIN.read_text() != old_join
            or (G.read_bytes() if G.exists() else None) != previous_gate):
        raise RuntimeError("release changed during preparation")
    receipt = {
        "state": "preflight",
        "manifest": manifest,
        "previous_join_release": PREV.name,
        "old_main_sha": sha(M),
        "old_relay_sha": sha(R),
        "new_main_sha": hashlib.sha256(proposed_main).hexdigest(),
        "new_relay_sha": hashlib.sha256(proposed_relay).hexdigest(),
        "before": {u: status(u) for u in units},
        "entrance_before": entrance(),
    }

    require(all(x["ActiveState"] == "active" for x in receipt["before"].values()), "inactive proxy or relay")
    require(receipt["entrance_before"]["services"] == ["active"] * 2
            and receipt["entrance_before"]["without_a_token"] == "401", "device entrance unavailable")
    app = preflight()
    require_room(B, CADDY.parent)
    BACK.mkdir(parents=True, exist_ok=True)
    os.chmod(BACK, 0o700)
    BACK = pathlib.Path(tempfile.mkdtemp(dir=BACK, prefix="attempt-"))

    (BACK / "previous-pureline.conf").write_bytes(prev_main)
    (BACK / "previous-relay.conf").write_bytes(prev_relay)

    (BACK / "original-join.service").write_text(old_join)
    (BACK / "rollback-join.service").write_text(old_join)
    if previous_gate is not None:
        (BACK / "previous-gate.service").write_bytes(previous_gate)
    (BACK / "proposed-pureline.conf").write_bytes(proposed_main)
    (BACK / "proposed-relay.conf").write_bytes(proposed_relay)

    rb_path = BACK / "rollback.py"
    save()
    public_host, public_block = prepare_recovery()
    switch_start = time.monotonic()
    try:
        with budget(switch_start, FORWARD):
            sync(ACTIVE.parent)
            control("stop", JOIN.name, timeout=30)
            if timer.exists():
                control("disable", "--now", timer.name, timeout=30)
            if catalog.exists():
                control("stop", catalog.name, timeout=30)
            install_atomic(proposed_relay, R)
            install_atomic(proposed_main, M)
            install_atomic(proposed_gate, G)
            control("daemon-reload", timeout=15)
            control("enable", G.name, timeout=15)
            control("restart", G.name, timeout=30)
            receipt["state"] = "relay-starting"
            save()
            control("restart", "pureline-modal-relay.service", timeout=150)
            require(status(units[1])["ActiveState"] == "active", "relay did not start")
            receipt["state"] = "proxy-starting"
            save()
            control("restart", "pureline-poc.service", timeout=70)
            progress("checking production")
            receipt["state"] = "validating"
            save()
            run(["runuser", "-u", "chatgpt-agent", "--", "env", f"PURELINE_VENV={venv}", str(venv / "bin/python"), "-B",
                 str(S / "smart_compat_test_suite.py"), "production"], 180)
            prod = json.loads((S / "production-receipt.json").read_text())
            require(prod["passed"] and prod["integration"]["manifest"] == manifest, "production checks failed")
            if prod["integration"]["engine"] != engine:
                raise RuntimeError("production engine differs from staging")
            receipt["production_checks"] = prod
            receipt["after"] = {u: status(u) for u in units}
            require(all(x["ActiveState"] == "active" and x["NRestarts"] == "0" for x in receipt["after"].values()),
                    "unstable services")
            require(all(receipt["before"][u]["MainPID"] != receipt["after"][u]["MainPID"] for u in units),
                    "service did not restart")
            receipt["state"] = "opening-choices"
            save()
            progress("opening choices")
            run(["/usr/bin/python3", "-B", str(REL / "open_choices.py"), "open", public_host, str(BACK)], FORWARD)
            receipt["entrance_after"] = entrance()
            if receipt["entrance_after"] != receipt["entrance_before"] or JOIN.read_text() != expected_join:
                raise RuntimeError("unexpected device entrance change")
            receipt["apps"] = {"local": probe("http://127.0.0.1:18260/v1/apps"),
                               "public": probe(f"https://{public_host}/v1/apps")}
            if receipt["apps"] != {"local": "401", "public": "401"}:
                raise RuntimeError("app choices unavailable")
            install_catalog()
            with verified_public(REL, public_block, public_host):
                receipt["state"] = "activated"
                save()
            progress("activation complete")
    except BaseException as e:
        receipt["error"] = f"{type(e).__name__}: {str(e)[:300]}"

        def record_return(state, warning=None):
            receipt["state"] = state
            if warning:
                receipt["warning"] = warning
            try:
                save()
            except OSError:
                receipt["receipt_write_failed"] = True

        try:
            runpy.run_path(str(rb_path), init_globals={"lock_fd": lock.fileno(), "switch_start": switch_start,
                                                       "on_return": partial(record_return, "rolled_back")})
        except (Exception, SystemExit) as x:
            receipt["resume"] = switch_command(rb_path)
            receipt["rollback_error"] = type(x).__name__
            record_return("rollback_incomplete")
        print(json.dumps(receipt, indent=2), flush=True)
        sys.exit(1)

    print(json.dumps({
        "state": receipt["state"],
        "manifest": receipt["manifest"],
        "before": receipt["before"],
        "after": receipt["after"],
        "production_passed": receipt["production_checks"]["passed"],
        "rollback_script": str(rb_path),
        "rollback_command": switch_command(rb_path),
    }, indent=2), flush=True)
