"""Small shared operations. A copy travels with each standalone rollback."""
import base64
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import shutil
import subprocess
import tempfile
import time


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def install_atomic(data, path, mode=0o644):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".pureline-smart-")
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(fd, mode)
            if f.write(data) != len(data):
                raise OSError("short write")
            f.flush()
            os.fsync(fd)
        os.replace(name, path)
        sync(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)


def release_lock(base):
    root = base / "rollback"
    root.mkdir(mode=0o700, exist_ok=True)
    lock = (root / ".lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        active = root / "active"
        if active.exists():
            attempt = Path(active.read_text())
            require(attempt.parent.parent == root and (attempt / "complete.json").is_file()
                    and not (attempt / "recovery.json").exists()
                    and not (attempt / "recovering").exists()
                    and (attempt / "activation-receipt.json").is_file()
                    and json.loads((attempt / "activation-receipt.json").read_text()).get("state") == "activated",
                    f"unfinished switch, check {attempt}/rollback.py")
        return lock
    except BaseException:
        lock.close()
        raise


# All commands in this single-process switch draw on the same monotonic clock.
FORWARD = 180
RETURN = 420
_start = _end = None
_recovering = False
_pending = {}


@contextmanager
def budget(start, seconds, *, recovery=False):
    global _start, _end, _recovering
    _recovering = recovery
    _start, _end = start, start + seconds
    try:
        yield
    finally:
        _start = _end = None
        _recovering = False


def limit(seconds):
    if _end is None:
        return seconds
    left = _end - time.monotonic()
    if left <= 0:
        raise TimeoutError("switch time budget exhausted")
    return min(seconds, left)


def progress(message):
    if _start is not None:
        try:
            print(f"+{time.monotonic() - _start:.1f}s {message}", file=sys.stderr, flush=True)
        except OSError:
            pass  # Losing the terminal must not prevent a return.


def show(unit, *fields, timeout=15, once=False):
    cmd = ["systemctl", "show", unit, "--all", *("-p" + f for f in fields)]
    while True:
        remaining = limit(timeout)
        try:
            out = subprocess.check_output(cmd, text=True, timeout=remaining)
            return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        except (OSError, subprocess.SubprocessError):
            # During filter recovery the outer loop gives the other units a turn first.
            if not _recovering or once:
                raise
            progress(f"retrying status for {unit}")
            time.sleep(limit(1))


def switch_command(script):
    return ("systemd-run --unit=pureline-switch --collect --wait --pipe --service-type=exec "
            "--property=KillMode=control-group /usr/bin/python3 -B " + shlex.quote(str(Path(script).resolve())))


def require_switch_unit(script):
    try:
        state = show("pureline-switch.service", "MainPID", "KillMode", "Transient")
    except subprocess.SubprocessError as error:
        raise RuntimeError("run as root with " + switch_command(script)) from error
    require(state.get("MainPID") == str(os.getpid()) and state.get("KillMode") == "control-group"
            and state.get("Transient") == "yes", "run as root with " + switch_command(script))


class PendingJob(RuntimeError):
    pass


def duration(value):
    # systemctl prints e.g. "1min 30s" for TimeoutStartUSec.
    units = {"h": 3600, "min": 60, "s": 1, "ms": .001, "us": .000001}
    return sum(float(n) * units[u] for n, u in re.findall(r"([0-9.]+)(min|ms|us|s|h)", value))


def settle(unit, *, once=False):
    # A timed-out client leaves a manager job. Charge time already spent in that client.
    action, since = _pending.get(unit, ("restart", time.monotonic()))
    state = show(unit, "Job", "TimeoutStartUSec", "TimeoutStopUSec", timeout=5, once=once)
    job = state.get("Job")
    if job in ("", "0"):
        _pending.pop(unit, None)
        return
    if once:
        raise PendingJob(f"{unit} job {job} still pending")
    start = duration(state.get("TimeoutStartUSec", "")) or 90
    stop = duration(state.get("TimeoutStopUSec", "")) or 90
    wait = {"start": start, "stop": stop, "restart": start + stop}.get(action, stop)
    progress(f"waiting for {unit} job {job}")
    for _ in range(int(wait) + 1):
        left = since + wait - time.monotonic()
        if left <= 0:
            break
        time.sleep(limit(min(1, left)))
        if show(unit, "Job", timeout=min(5, left)).get("Job") in ("", "0"):
            _pending.pop(unit, None)
            return
    raise PendingJob(f"{unit} job {job} still pending")


def control(*args, timeout=None, forward=False, once=False):
    action, unit = args[0], args[-1]
    starting = action in ("start", "restart")
    timeout = timeout or (160 if starting or action == "stop" else 15)
    for attempt in range(2):
        progress(" ".join(args))
        began = time.monotonic()
        try:
            if starting:
                subprocess.check_call(["systemctl", "reset-failed", unit], timeout=limit(15))
            subprocess.check_call(["systemctl", *args], timeout=limit(10 if forward and attempt else timeout))
            return
        except subprocess.TimeoutExpired:
            if unit.endswith((".service", ".timer")):
                _pending[unit] = action, began
                # Let recovery deal with late candidate jobs in filter-first order.
                if not forward and not once:
                    settle(unit)
            raise
        except (OSError, subprocess.CalledProcessError):
            if once or not starting or attempt or time.monotonic() - began >= 5:
                raise
            time.sleep(limit(1))


def flag(unit, key):
    code = subprocess.run(["systemctl", "is-" + key, "--quiet", unit], timeout=limit(15)).returncode
    require(code in (0, 3 if key == "active" else 1), "unknown " + key + " state for " + unit)
    return code == 0


CADDY = Path("/pds/caddy/etc/caddy/Caddyfile")
ROOM = 500 << 20
MARKER = re.compile(rb"^# (BEGIN|END) PURELINE DEVICE JOIN(?:\r?\n|\Z)", re.M)


def marked(data):
    markers = list(MARKER.finditer(data))
    if [m[1] for m in markers] != [b"BEGIN", b"END"]:
        raise RuntimeError("the marked block must exist exactly once")
    return data[markers[0].start():markers[1].end()]


def require_room(*places):
    # A disk that fills up in the middle of a switch is what makes a return hard, so refuse to begin.
    for place in places:
        require(shutil.disk_usage(place).free >= ROOM, f"less than {ROOM >> 20} MB free for {place}")


@contextmanager
def verified_public(folder, block, host):
    # The helper released its lock before the final service checks. Exclude open_join.sh through commit.
    with CADDY.open("rb") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def verify():
            file.seek(0)
            require(marked(file.read()) == block and os.path.samefile(file.fileno(), CADDY),
                    "public join block changed before completion")

        verify()
        accounts = block == (folder / "Caddyfile.accounts.block").read_bytes()
        require(accounts or block == (folder / "Caddyfile.block").read_bytes(), "unknown public join block")
        # The apps and enrollment routes answer identically in both modes.
        reply = subprocess.run(["curl", "-q", "--noproxy", "*", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                                "--max-time", "10", f"https://{host}/v1/account"],
                               capture_output=True, text=True, timeout=limit(15))
        require(not reply.returncode and reply.stdout == ("401" if accounts else "404"), "wrong public account mode")
        verify()
        yield


class CaddyChanged(RuntimeError):
    pass


def caddy_stop(back, cause, release=None, shared=None):
    # Diagnostics must work even when the selector itself cannot be read.
    if isinstance(cause, CaddyChanged) and " confirm-checked-file " in str(cause):
        return cause
    folders = [back]
    try:
        folders.extend(p for p in back.iterdir() if re.fullmatch(r"caddy-pair-[a-z0-9_]+", p.name))
    except OSError:
        folders.append(back / "caddy-pair-*")
    candidates = ", ".join(str(folder / name) for folder in folders for name in ("caddy-before", "caddy-after"))
    release = release or back.parent.parent.parent / "releases" / back.parent.name
    command = shlex.join(["/usr/bin/python3", "-B", str(release / "open_choices.py"), "confirm-checked-file", str(back)])
    reason = str(cause) or type(cause).__name__
    return CaddyChanged(f"Caddy: {reason}. Selector {back / 'caddy-current'}. Compare the entire shared file "
                        f"{shared or CADDY} with the candidate saved images {candidates}. Repair anything torn "
                        "by hand, keep newer edits of other sites and validate the whole file with Caddy. "
                        f"Only after checking it, run {command}")


def caddy_pair(back, release=None, shared=None):
    """Read the selector once and verify the selected images and their single intent or completion record."""
    pointer = back / "caddy-current"
    try:
        folder = back
        require(not pointer.is_symlink(), "invalid Caddy backup pointer")
        try:
            name = pointer.read_bytes()
        except FileNotFoundError:
            # An older attempt may have only the original pair. Never guess after a refresh.
            require(not any(p.name.startswith("caddy-pair-") for p in back.iterdir()),
                    f"missing selector {pointer} after refresh")
        else:
            if name != b"original":
                require(re.fullmatch(rb"caddy-pair-[a-z0-9_]+", name), "invalid Caddy backup pointer")
                folder = back / name.decode("ascii")
                require(folder.is_dir() and not folder.is_symlink(), "missing or invalid selected Caddy pair")

        markers = [p for p in folder.iterdir() if p.name == "caddy-hashes.json"
                   or p.name.startswith(("caddy-write", "caddy-undo"))]
        paths = folder / "caddy-before", folder / "caddy-after"
        if (not markers and folder == back and not (back / "complete.json").exists()
                and not any(p.exists() for p in paths) and not pointer.exists()):
            return None, ()  # Standalone installation before its first backup.
        require(markers, f"missing Caddy write intent or hash file in {folder}")
        require(len(markers) == 1, "ambiguous Caddy write backup")
        marker = markers[0]
        require(re.fullmatch(r"caddy-(hashes|(write|undo)(-\d+)*)\.json", marker.name), "invalid Caddy write intent")
        try:
            hashes = json.loads(marker.read_text())
        except ValueError:
            raise CaddyChanged(f"invalid Caddy write hashes in {marker}") from None
        require(isinstance(hashes, list) and len(hashes) == 2, f"invalid Caddy write hashes in {marker}")
        images = tuple(path.read_bytes() for path in paths)
        for path, data, digest in zip(paths, images, hashes):
            require(hashlib.sha256(data).hexdigest() == digest, f"damaged Caddy write backup {path}")
        return marker, images
    except (OSError, RuntimeError, ValueError) as error:
        raise caddy_stop(back, error, release, shared) from None


def caddy_folder(back):
    marker, _ = caddy_pair(back)
    return marker.parent if marker else back


def save_caddy(back, before, after):
    # Keep the original layout for the first pair. A refresh must never overwrite the active images.
    # Confirmation must also retire a pair whose first image is missing.
    pointer = back / "caddy-current"
    refresh = (back / "complete.json").exists() or (back / "caddy-before").exists() or pointer.exists()
    # Keep the original selectable if the first refresh dies before publishing its new pair.
    if refresh and not pointer.exists() and not any(p.name.startswith("caddy-pair-") for p in back.iterdir()):
        install_atomic(b"original", pointer, 0o600)
    folder = Path(tempfile.mkdtemp(dir=back, prefix="caddy-pair-")) if refresh else back
    for name, data in (("caddy-before", before), ("caddy-after", after)):
        install_atomic(data, folder / name, 0o600)
        require((folder / name).read_bytes() == data, "damaged Caddy write backup")
    hashes = [hashlib.sha256(data).hexdigest() for data in (before, after)]
    marker = folder / "caddy-write.json"
    install_atomic(json.dumps(hashes).encode(), marker, 0o600)
    require(json.loads(marker.read_text()) == hashes, "damaged Caddy write backup")
    if folder != back:
        sync(back)
        install_atomic(folder.name.encode(), pointer, 0o600)


def pending_caddy(back):
    marker, _ = caddy_pair(back)
    return marker if marker and marker.name != "caddy-hashes.json" else None


def finish_caddy(back):
    pending = pending_caddy(back)
    if pending:
        pending.replace(pending.with_name("caddy-hashes.json"))
        sync(pending.parent)


def command(text, field="ExecStart"):
    lines = [line.split("=", 1)[1] for line in text.splitlines() if line.startswith(field + "=") and line != field + "="]
    require(len(lines) == 1, "expected one " + field)
    return shlex.split(lines[0])


def process_matches(pid, expected):
    if pid == "0":
        return False
    actual = Path("/proc", pid, "cmdline").read_bytes().rstrip(b"\0").decode().split("\0")
    # The kernel prepends the virtual environment's shebang interpreter to mitmdump.
    if Path(expected[0]).name == "mitmdump" and len(actual) == len(expected) + 1:
        if Path(actual[0]).parent != Path(expected[0]).parent or not Path(actual[0]).name.startswith("python"):
            return False
        actual = actual[1:]
    return actual == expected


def check_unit(path, drop=None, running=False):
    unit = path.name
    props = show(unit, "LoadState", "NeedDaemonReload", "FragmentPath", "DropInPaths", "Job",
                 "ActiveState", "MainPID", "ExecStart", "ExecStartPre", "ExecStartPost", "User",
                 "Environment", "UnsetEnvironment")
    require(props.get("Job") in ("", "0"), unit + " has a queued job")
    require(props["LoadState"] == "loaded" and props["NeedDaemonReload"] == "no"
            and props["FragmentPath"] == str(path), unit + " missing or awaiting daemon-reload")
    drops = [str(drop)] if drop else []
    if unit == "pureline-poc.service":
        diagnostics = drop.with_name("81-transport-diagnostics.conf")
        if diagnostics.is_file():
            drops.insert(0, str(diagnostics))
    on_disk = sorted(str(f) for f in path.with_name(unit + ".d").glob("*.conf") if not f.name.startswith("."))
    require(props["DropInPaths"].split() == drops == on_disk, "unexpected drop-ins for " + unit)
    if unit.endswith(".timer") or unit == "pureline-devices-net.service":
        return
    text = (drop or path).read_text()
    for field in ("ExecStart", "ExecStartPre", "ExecStartPost"):
        if field != "ExecStart" and field + "=" not in text:
            continue
        argv = command(text, field)
        require(props[field].count("argv[]=") == 1 and "argv[]=" + " ".join(argv) + " ;" in props[field],
                unit + " loaded " + field + " differs from disk")
    if running:
        require(props["ActiveState"] == "active" and process_matches(props["MainPID"], command(text)),
                "unexpected running command for " + unit)
    if drop:
        require(props["User"] == "chatgpt-agent", "unexpected service user for " + unit)
        env = dict(item.split("=", 1) for item in shlex.split(props["Environment"]))
        for line in text.splitlines():
            if line.startswith("Environment="):
                key, value = line[len("Environment="):].split("=", 1)
                require(env.get(key) == value, unit + " environment mismatch for " + key)
        require({"PURELINE_BATCH_CROPS", "PURELINE_FP16"} == set(props["UnsetEnvironment"].split()),
                "unexpected picture settings for " + unit)


def engine_ready(base, app, engine, gate=True):
    from http.client import HTTPConnection
    from contextlib import closing
    token = (base / "modal-client/relay.token").read_text().strip()

    def request(port, path, data=None):
        with closing(HTTPConnection("127.0.0.1", port, timeout=limit(60 if data else 3))) as conn:
            conn.request("POST" if data else "GET", path, data,
                         headers={"X-Pureline-Token": token, "X-Image-Mime": "image/png"})
            reply = conn.getresponse()
            require(reply.status == 200, f"unhealthy service on {port}")
            return json.loads(reply.read(65536))

    # /engine is cached and /warm is asynchronous. A completed inspection wakes a sleeping worker.
    image = base64.b64decode(
        b"iVBORw0KGgoAAAANSUhEUgAAAIAAAACACAIAAABMXPacAAAAyElEQVR42u3RMQEAMAjAsDGXyEMThpABRyqhiax+2utbAACA"
        b"AAAQAAACAEAAAAgAAAEAIAAABACAAAAQAAACAEAAAAgAAAEAIAAABACAAAAQAAACAEAAAAgAAAEAIAAABACAAAAQAAACAEAA"
        b"AAgAAAEAIAAAAAgAAAEAIAAABACAAAAQAAACAEAAAAgAAAEAIAAABACAAAAQAAACAEAAAAgAAAEAIAAABACAAAAQAAACAEAA"
        b"AAgAAAEAIAAABACAAAAQAAACcKEBvOECzSoZufsAAAAASUVORK5CYII="
    )
    answer = request(18220, "/filter", image)
    require(answer.get("ok") is True and answer.get("app") == app and answer.get("engine") == engine
            and answer.get("outcome", {}).get("content_hash") == hashlib.sha256(image).hexdigest(),
            "wrong picture engine or image")
    if gate:
        require(request(18240, "/health").get("ready") is True, "video gate unavailable")
