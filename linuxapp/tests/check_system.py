"""The installed package against the real parts of a Fedora system: NetworkManager, the certificate store, the keyring.

Only inside a throwaway container with its own network (tests/run_system.sh): it takes over the whole connection and
changes which certificates are trusted. With a join code it also makes one real connection to the live server and leaves.
Prints one line of JSON; without a code only the parts that need no server are checked.
"""
import json
import os
import ssl
import subprocess
import sys
import time
from pathlib import Path

if not (Path("/run/.containerenv").exists() or Path("/.dockerenv").exists()):
    sys.exit("Only inside the throwaway container.")
sys.path.insert(0, "/usr/share/pureline")
from pureline import Problem, health, network, sentence
from pureline.certificate import HELPER, Certificates
from pureline.device import Device
from pureline.guard_client import ask
from pureline.join import Joined, JoinService, new_keys
from pureline.vault import Keyring

PAGE = "https://en.wikipedia.org/wiki/Torah"
PICTURE = ("https://upload.wikimedia.org/wikipedia/commons/thumb/e/ec/Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg/"
           "250px-Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg")
results, STARTED = {}, time.monotonic()


def run(*command, given=None):
    done = subprocess.run(command, input=given, capture_output=True, text=True)
    return done.stdout + (done.stderr if done.returncode else "")


def get(address):
    return run("curl", "-sS", "--max-time", "20", "-o", "/dev/null", "-w", "%{http_code} %header{x-local-image-filter}", address).strip()


def check(name, value, seen=""):
    results[name] = bool(value)
    print(f"{time.monotonic() - STARTED:5.1f}s {name} {'ok' if value else 'FAILED'}", file=sys.stderr, flush=True)
    if not value:
        print(f"{name}: {str(seen)[:600]}", file=sys.stderr)


def key_file():
    return Path("/etc/NetworkManager/system-connections/Pureline.nmconnection")


def through_tunnel(address):
    return f"dev {network.INTERFACE} " in run("ip", "route", "get", address)


def make_certificates():
    folder = Path("/tmp/certificate")
    folder.mkdir()
    for name, extra in (("root", []), ("leaf", ["-addext", "basicConstraints=critical,CA:FALSE"])):
        run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN=Test {name}", "-days", "2", "-addext", "subjectAltName=IP:203.0.113.9",
            "-keyout", str(folder / (name + ".key")), "-out", str(folder / name), *extra)


def certificate_store():
    folder = Path("/tmp/certificate")
    pem, store = (folder / "root").read_text(), Certificates(command=(HELPER,))
    before = store.bundle.read_text()
    store.trust(pem)
    check("certificate_trusted", store.trusted(pem))
    lists = {kind: "# Pureline\n" in (store.bundle.parent / f"{kind}-ca-bundle.pem").read_text() for kind in ("tls", "email", "objsign")}
    check("certificate_for_websites_only", lists == {"tls": True, "email": False, "objsign": False}, lists)
    store.remove(pem)
    check("certificate_removed", not store.trusted(pem) and store.bundle.read_text() == before)
    for bad in ((folder / "leaf").read_text(), pem + pem, "", (folder / "root.key").read_text(), pem + "x" * 20000):
        check("helper_refuses", results.get("helper_refuses", True) and subprocess.run([HELPER, "add"], input=bad, text=True,
              capture_output=True).returncode != 0 and not Path("/etc/pki/ca-trust/source/pureline.pem").exists())


def tunnel_without_server():
    # A peer with our own public key would be ignored, so it gets another one.
    net, (private, _), (_, public) = network.Network(), new_keys(), new_keys()
    net.install(Joined("10.64.0.9", "t", "10.0.0.53", "192.0.2.1:51822", public, "", ("0.0.0.0/0", "::/0")), private)
    time.sleep(1)
    check("does_not_start_by_itself", net.state() == "stopped")
    check("key_only_for_system", key_file().stat().st_mode & 0o77 == 0 and key_file().stat().st_uid == 0)
    for command in ("ip link add home type dummy", "ip addr add 10.0.0.77/24 dev home", "ip link set home up"):
        run(*command.split())  # a home network with the numbers that the filter's name server uses
    before = run("ip", "route", "get", "1.1.1.1")
    net.start()
    check("tunnel_up", net.state() == "running")
    check("ipv4_through_tunnel", through_tunnel("1.1.1.1"), run("ip", "route", "get", "1.1.1.1"))
    check("ipv6_through_tunnel", through_tunnel("2606:4700::1111"), run("ip", "-6", "route", "get", "2606:4700::1111"))
    check("home_network_does_not_take_names", through_tunnel("10.0.0.53") and through_tunnel("192.0.2.2")
          and "dev home " in run("ip", "route", "get", "10.0.0.9"), run("ip", "route", "get", "10.0.0.53"))
    shown = run("wg", "show", network.INTERFACE)
    check("tunnel_settings", "persistent keepalive: every 25 seconds" in shown and "0.0.0.0/0, ::/0, 10.0.0.53/32, 192.0.2.2/32" in shown and
          "mtu 1280" in run("ip", "link", "show", network.INTERFACE), shown.replace(public, ""))
    names = run("resolvectl", "status", network.INTERFACE)
    check("names_through_tunnel", "DNS Servers: 10.0.0.53" in names and "DNS Domain: ~." in names and "+DefaultRoute" in names, names)
    started = time.monotonic()
    check("silence_is_not_on", health.ready() is False and time.monotonic() - started < 9)
    net.stop()
    check("tunnel_down", net.state() == "stopped" and run("ip", "route", "get", "1.1.1.1") == before)
    net.remove()
    run("ip", "link", "del", "home")
    check("connection_removed", not net.exists() and not key_file().exists())


# Stands in for the filter's own answer, at its own address, on the far side of a real tunnel.
FAR = """
import http.server, json, sys, time, urllib.parse
class Answer(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_GET(self):
        nonce = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("nonce", [""])[0]
        data = json.dumps({"schema": 1, "nonce": nonce, "ready": True, "runtime_manifest": "0" * 64,
                           "timestamp": int(time.time()), "coverage": {"ipv4": "filtered", "ipv6": "blocked"}}).encode()
        self.send_response(200); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)
http.server.HTTPServer(("192.0.2.2", 80), Answer).serve_forever()
"""


# The join service as the internet sees it, not through the tunnel.
ACCOUNT = """
import http.server, json, pathlib, ssl, time
level = pathlib.Path("/tmp/level")
seen = pathlib.Path("/tmp/seen")
class Answer(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_GET(self):
        value = level.read_text()
        if self.path != "/v1/device" or self.headers.get("Authorization") != "Bearer " + "t" * 43:
            value = "removed"
        seen.write_text(value)
        if value == "timeout":
            time.sleep(10)
            return
        data = json.dumps({"person": "Test", "level": value, "address": "10.64.0.9"}).encode()
        self.send_response(500 if value == "error" else 401 if value in ("removed", "wrong") else 200)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
server = http.server.ThreadingHTTPServer(("203.0.113.9", 443), Answer)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/tmp/certificate/root", "/tmp/certificate/root.key")
wrong = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
wrong.load_cert_chain("/tmp/certificate/leaf", "/tmp/certificate/leaf.key")
def choose(link, name, default):
    if level.read_text() == "wrong":
        link.context = wrong
        seen.write_text("handshake")
context.sni_callback = choose
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
"""


def eventually(condition, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if condition():
                return True
        except (Problem, FileNotFoundError):
            pass
        time.sleep(0.1)
    return False


def released():
    for command in ("stop", "disable", "mask"):
        done = subprocess.run(["systemctl", command, "pureline-guard"], capture_output=True)
        check("released_" + command, done.returncode == 0 and
              run("systemctl", "is-active", "pureline-guard").strip() == "inactive")
    check("mask_effective", run("systemctl", "is-enabled", "pureline-guard").strip() == "masked")
    subprocess.run(["systemctl", "unmask", "pureline-guard"], check=True)
    subprocess.run(["systemctl", "enable", "--now", "pureline-guard"], check=True)
    check("released_restart", eventually(lambda: not ask("state")["locked"]))


def admin_checks(device):
    Path("/tmp/level").write_text("high")
    device.lock("1234")
    check("admin_locked", not device.error and ask("state")["locked"], device.error)
    # Give the receipt, but not the code or token, to a different user.
    receipt = ask("unlock", code="1234")["receipt"]
    child = run("runuser", "-u", "child", "--", sys.executable, "-B", "-c", """
import sys
sys.path.insert(0, "/usr/share/pureline")
from pureline import Problem
from pureline.guard_client import ask
try:
    ask("saved", receipt=sys.stdin.read())
except Problem as error:
    print(error.key)
""", given=receipt)
    check("receipt_bound_to_uid", child.strip() == "lock.held" and ask("state")["locked"])
    # A regular login can unlock with the code, lock again and read its own level without a token.
    child = run("runuser", "-u", "child", "--", "dbus-run-session", "sh", "-c", """
cd "$HOME"
export XDG_RUNTIME_DIR=$(mktemp -d)
mkdir -p ~/.cache ~/.local/share/keyrings
printf test | gnome-keyring-daemon --unlock --components=secrets >/dev/null
export PYTHONPATH=/usr/share/pureline
python3 -B - <<'PY'
import subprocess, sys
from pureline.certificate import Certificates
from pureline.device import Device
from pureline.network import Network
from pureline.vault import Keyring
device = Device(Network(), Certificates(), Keyring(), None, None)
assert device.state().locked and not device.state().person
device.unlock("1234")
assert device.member and device.member == Keyring().load() and not device.state().locked
device.lock("4321")
assert not device.error and device.member is None and device.state().person == "Test"
subprocess.run([sys.executable, "-B", "-c", "from pureline.vault import Keyring; assert Keyring().load() is None"], check=True)
print("private")
PY
""")
    check("regular_user_handoff", "private" in child and not device.state().person, child[-300:])
    device.unlock("4321")
    check("code_opens", not device.error and not device.state().locked and device.member == Keyring().load())
    released()
    subprocess.run(["nmcli", "connection", "modify", "uuid", network.UUID, "wireguard.mtu", "1380"], check=True)
    time.sleep(1)
    check("released_change", run("nmcli", "-g", "wireguard.mtu", "connection", "show", "uuid", network.UUID).strip() == "1380")
    device.network.remove()
    time.sleep(1)
    check("released_delete", not device.network.exists())


def lock_checks(device):
    level, seen = Path("/tmp/level"), Path("/tmp/seen")
    saved = Path("/var/lib/pureline/lock")
    level.write_text("high")
    try:
        ask("lock", code="1234", token="i" * 43, server=device.member.server)
    except Problem as problem:
        check("unknown_token_refused", problem.key == "lock.notReady" and seen.read_text() == "removed")
    else:
        check("unknown_token_refused", False)
    device.lock("1234")
    check("first_lock", not device.error and ask("state") is True and Keyring().load() == device.member
          and "profile" not in json.loads(saved.read_text()), device.error)
    for count in range(1, 6):
        device.unlock("bad")
        check(f"wrong_{count}", device.error == "lock.wrong")
    subprocess.run(["dnf", "-y", "-q", "--disablerepo=*", "upgrade",
                    next(Path("/root/upgrade").glob("*.rpm"))], check=True)
    # The first app still speaks the old protocol. Open the upgraded app in this keyring session.
    subprocess.run([sys.executable, "-B", __file__, "migrated"], check=True)


def migrated_lock():
    level, seen = Path("/tmp/level"), Path("/tmp/seen")
    saved = Path("/var/lib/pureline/lock")
    pem = Keyring().load().certificate

    def locked():
        return ask("state")["locked"]

    def restart():
        subprocess.run(["systemctl", "kill", "--kill-whom=main", "--signal=TERM", "pureline-guard"], check=True)

    check("upgrade_keeps_lock", eventually(locked, 10) and json.loads(saved.read_text())["wrong"] == 5)
    device = Device(network.Network(), Certificates(command=(HELPER,)), Keyring(), JoinService, health.ready)
    record = json.loads(saved.read_text())
    check("migration", record["profile"] and record["owner"] == os.getuid() and not record["pending"]
          and Keyring().load() is None)
    device.unlock("1234")
    check("upgrade_keeps_wait", device.error == "lock.wait")
    # The first lock saved no name or level. The first HTTPS check supplies both.
    check("guard_has_membership", device.member is None and eventually(
        lambda: device.state().person == "Test" and device.state().level == "high", 10))
    other = run(sys.executable, "-B", "-c", """
import sys
sys.path.insert(0, "/usr/share/pureline")
from pureline.vault import Keyring
print(Keyring().load() is None)
""")
    check("keyring_empty_in_second_program", other.strip() == "True")
    for command in ("stop", "disable", "mask"):
        done = subprocess.run(["systemctl", command, "pureline-guard"], capture_output=True)
        check("protected_" + command, (command != "stop" or done.returncode != 0) and locked()
              and run("systemctl", "is-active", "pureline-guard").strip() == "active"
              and run("systemctl", "is-enabled", "pureline-guard").strip() == "generated", done.returncode)
    run("systemctl", "unmask", "pureline-guard")
    subprocess.run(["nmcli", "connection", "modify", "uuid", network.UUID, "wireguard.mtu", "1380"], check=True)
    check("repair_change", eventually(lambda: run("nmcli", "-g", "wireguard.mtu", "connection", "show",
                                                 "uuid", network.UUID).strip() == "1280"))
    device.network.remove()
    check("repair_deletion", eventually(lambda: device.network.exists() and device.network.state() == "running"))
    active = device.network._active()[0]
    time.sleep(1.5)
    check("stable_after_repair", active and device.network._active()[0] == active)
    check("root_only", saved.stat().st_mode & 0o777 == 0o600 and saved.parent.stat().st_mode & 0o777 == 0o700
          and saved.stat().st_uid == saved.parent.stat().st_uid == 0)
    for operation in (device.turn_off, device.leave):
        operation()
        check("held_" + operation.__name__, device.error == "lock.held" and device.network.state() == "running")
    child = run("runuser", "-u", "child", "--", sys.executable, "-B", "-c", """
import os, sys
sys.path.insert(0, "/usr/share/pureline")
from pureline.guard_client import ask
from pureline.network import Network
state = ask("state")
assert os.getuid() != 0 and state["locked"] and not state["person"] and not state["level"]
assert "token" not in state and not os.access("/var/lib/pureline/lock", os.R_OK)
net = Network()
assert net.state() == "running"
net.stop()
print("stopped")
""")
    check("child_stopped", "stopped" == child.strip(), child)
    check("back_up", eventually(lambda: device.network.state() == "running"))
    backup = saved.with_suffix(".bak")
    check("private_backup", backup.read_bytes() == saved.read_bytes() and backup.stat().st_mode & 0o777 == 0o600)
    saved.unlink()
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    check("backup_protects_startup", run("systemctl", "is-enabled", "pureline-guard").strip() == "generated")
    refused = subprocess.run(["rpm", "-e", "pureline"], capture_output=True, text=True)
    check("uninstall_refused", refused.returncode != 0 and "Unlock Pureline" in refused.stderr and "הנעילה" in refused.stderr
          and locked() and device.network.exists() and device.certificates.trusted(pem))
    refused = subprocess.run(["dnf", "-y", "-q", "--disablerepo=*", "remove", "pureline"], capture_output=True)
    check("dnf_refused", run("rpm", "-q", "pureline").startswith("pureline-") and locked(), refused.returncode)
    restart()
    check("backup_repairs_lock", eventually(lambda: saved.exists() and locked(), 10))
    # Hold the guard still long enough to observe the removal before it can repair it.
    subprocess.run(["systemctl", "kill", "--kill-whom=main", "--signal=STOP", "pureline-guard"], check=True)
    try:
        device.certificates.remove(pem)
        check("approval_removed", not device.certificates.trusted(pem))
    finally:
        subprocess.run(["systemctl", "kill", "--kill-whom=main", "--signal=CONT", "pureline-guard"], check=True)
    for value in ("error", "timeout", "wrong", "removed"):
        seen.unlink(missing_ok=True)
        level.write_text(value)
        restart()
        expected = "handshake" if value == "wrong" else value
        check("asked_" + value, eventually(lambda: seen.read_text() == expected, 15))
        if value == "removed":
            check("account_opens", eventually(lambda: not locked()) and not saved.exists() and not backup.exists())
            break
        time.sleep(8.5 if value == "timeout" else 0.3)
        device.unlock("1234")
        check("still_locked_" + value, device.error == "lock.wait" and locked())
        check("approval_back_" + value, device.certificates.trusted(pem))
    released()
    check("removed_in_app", device.state().removed and device.state().joined)
    device.leave()
    check("removed_cleanup", not device.state().joined and not device.network.exists() and not device.certificates.trusted(pem))


def news_around_the_tunnel(device, service):
    """The far side drops this computer, as the live server does with a blocked or removed one."""
    for command in ("FAR ip addr add 203.0.113.9/32 dev lo", "ip route add default via 198.51.100.2 dev far0 metric 1"):
        run(*command.replace("FAR", "nsenter --net=/run/netns/far").split())
    account = subprocess.Popen(["nsenter", "--net=/run/netns/far", sys.executable, "-c", ACCOUNT])
    peer = run("nsenter", "--net=/run/netns/far", "wg", "show", "wgfar", "peers").strip()
    run("nsenter", "--net=/run/netns/far", "wg", "set", "wgfar", "peer", peer, "remove")
    time.sleep(1)
    ordinary, device.service = device.service, lambda: JoinService("https://203.0.113.9")
    try:
        if sys.argv[1:] == ["admin"]:
            return admin_checks(device)
        if sys.argv[1:] == ["lock"]:
            return lock_checks(device)
        Path("/tmp/level").write_text("high")
        check("around_needed", through_tunnel("203.0.113.9") and "000" == run(
            "curl", "-s", "--max-time", "3", "-o", "/dev/null", "-w", "%{http_code}", "https://203.0.113.9/v1/device"))
        for level in ("blocked", "high", "removed"):
            Path("/tmp/level").write_text(level)
            device.level_read = float("-inf")
            device.refresh()
            check(f"around_hears_{level}", device.state().removed if level == "removed" else device.state().level == level, device.state())
    finally:
        account.kill()
        device.service, device.removed = ordinary, False
        run("nsenter", "--net=/run/netns/far", "wg", "set", "wgfar", "peer", peer, "allowed-ips", "10.64.0.9/32")
        run("ip", "route", "del", "default", "via", "198.51.100.2", "dev", "far0", "metric", "1")


def tunnel_with_a_server_here():
    """Joins a stand-in service and sees the state follow a real tunnel, with the real keyring."""
    private, public = new_keys()
    Path("/tmp/far.key").write_text(private)
    for command in ("ip netns add far", "ip link add far0 type veth peer name far1 netns far", "ip addr add 198.51.100.1/30 dev far0",
                    "ip link set far0 up", "FAR ip addr add 198.51.100.2/30 dev far1", "FAR ip link set far1 up",
                    "FAR ip link set lo up", "FAR ip link add wgfar type wireguard",
                    "FAR wg set wgfar listen-port 51822 private-key /tmp/far.key",
                    "FAR ip addr add 192.0.2.2/32 dev wgfar", "FAR ip link set wgfar up", "FAR ip route add 10.64.0.0/16 dev wgfar"):
        # Not "ip -n": it also mounts /sys, which a container may not do.
        run(*command.replace("FAR", "nsenter --net=/run/netns/far").split())
    far = subprocess.Popen(["nsenter", "--net=/run/netns/far", sys.executable, "-c", FAR])
    pem = Path("/tmp/certificate/root").read_text()

    class Service:
        level, gone, reachable = "high", False, True

        def join(self, code, key, name):
            run("nsenter", "--net=/run/netns/far", "wg", "set", "wgfar", "peer", key, "allowed-ips", "10.64.0.9/32")
            return Joined("10.64.0.9", "t" * 43, "10.0.0.53", "198.51.100.2:51822", public, pem, ("0.0.0.0/0", "::/0"))

        def read(self, token, around=None):
            return "Test", self.level

        def apps(self, token, around=None):
            raise Problem("join.unreachable")  # an older server, without the list of apps

        def address(self):
            return "203.0.113.9"

        def leave(self, token):
            # Like the live server: the peer goes first, so an answer through the tunnel would be lost.
            peer = run("nsenter", "--net=/run/netns/far", "wg", "show", "wgfar", "peers").strip()
            if self.reachable:
                run("nsenter", "--net=/run/netns/far", "wg", "set", "wgfar", "peer", peer, "remove")
            if through_tunnel("1.1.1.1") or not self.reachable:
                raise Problem("join.unreachable")
            self.gone = True

    service, net, store = Service(), network.Network(), Certificates(command=(HELPER,))
    device = Device(net, store, Keyring(), lambda: service, health.ready)
    device.join("x", "x")
    check("local_joined", device.state().joined, device.state().error)
    if not device.state().joined:
        return far.kill()
    check("local_kept_in_keyring", Keyring().load() == device.member and Keyring().load() is not None)
    device.turn_on()
    check("local_asks_for_approval", wait_for(device, "status.approval"))
    device.trust()
    check("local_on", wait_for(device, "status.on"))
    if sys.argv[1:] in (["lock"], ["admin"]):
        news_around_the_tunnel(device, service)
        return far.kill()
    service.level, device.level_read = "blocked", float("-inf")
    check("local_level_changes", wait_for(device, "status.blocked"))
    service.level, device.level_read = "high", float("-inf")
    check("local_on_again", wait_for(device, "status.on"))
    news_around_the_tunnel(device, service)
    device.level_read = float("-inf")
    check("local_on_after_news", wait_for(device, "status.on"))
    service.reachable = False
    device.leave()
    check("local_failed_leave_filters_again", device.state().joined and wait_for(device, "status.on"), device.state().error)
    service.reachable = True
    far.kill()
    device.refresh()
    check("local_not_on_without_an_answer", device.state().phase != "on")
    device.leave()
    check("local_left", service.gone and not device.state().joined and not net.exists() and not store.trusted(pem)
          and Keyring().load() is None, device.state().error)


def app_opens():
    """The installed program itself, on a screen that nobody sees."""
    seen = run("env", "GSK_RENDERER=cairo", "LANG=he_IL.UTF-8", "xvfb-run", "-a", "timeout", "20", sys.executable, "-B", "-c", """
import sys; sys.path.insert(0, "/usr/share/pureline")
from pureline.main import App, GLib
app = App()
GLib.timeout_add_seconds(5, lambda: (print("shown", app.window.shown), print("asks", app.window.entry.get_visible()), app.quit()) and False)
app.run([])
import os; sys.stdout.flush(); os._exit(0)""")
    check("app_opens", "shown State(joined=False" in seen and "error=None" in seen and "asks True" in seen, seen)


def wait_for(device, key):
    for _ in range(12):
        device.refresh()
        if sentence.sentence(device.state())[0] == key:
            return True
        time.sleep(2)
    print(device.state().phase, device.state().error, file=sys.stderr)
    return False


def live(code):
    net, store = network.Network(), Certificates(command=(HELPER,))
    device = Device(net, store, Keyring(), JoinService, health.ready)
    direct = get(PICTURE)
    try:
        device.join(code, "Linux check")
        state = device.state()
        check("joined", state.joined and state.level == "high" and not state.error, state.error)
        if not state.joined:
            return
        token = device.member.token
        check("kept_in_keyring", Device(net, store, Keyring(), JoinService, health.ready).state().joined)
        device.turn_on()
        check("asks_for_approval", wait_for(device, "status.approval"))
        check("not_trusted_yet", not get(PAGE).startswith("200"))
        device.trust()
        check("on", wait_for(device, "status.on"))
        check("page", get(PAGE).startswith("200"), get(PAGE))
        seen = get(PICTURE)
        check("picture_blurred", seen == "200 blur", seen)
        check("ipv6_stopped", not run("curl", "-6sS", "--max-time", "4", "-o", "/dev/null", "-w", "%{http_code}", PAGE).startswith("200"))
        device.level_read = float("-inf")
        try:
            check("level_through_tunnel", JoinService().read(token)[1] == "high")
        except Exception as error:
            check("level_through_tunnel", False, error)
        device.turn_off()
        check("off", device.state().phase == "off")
        check("direct_when_off", get(PICTURE) == direct, get(PICTURE))
        device.turn_on()
        check("on_again", wait_for(device, "status.on"))
        pem = device.member.certificate
        device.leave()
        check("left_while_on", not device.state().joined and not device.state().error, device.state().error)
        if device.member is not None:
            device.turn_off()
            device.leave()
            check("left_after_off", not device.state().joined, device.state().error)
        check("nothing_left", not net.exists() and not store.trusted(pem) and Keyring().load() is None)
        try:
            JoinService().read(token)
            check("server_forgot", False)
        except Exception as error:
            check("server_forgot", getattr(error, "key", "") == "join.removed", error)
        check("direct_after_leaving", get(PICTURE) == direct)
    finally:
        if device.member is not None:
            device.turn_off()
            device.leave()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["migrated"]:
            migrated_lock()
        elif sys.argv[1:] == ["basic"]:
            make_certificates()
            app_opens()
            certificate_store()
            tunnel_without_server()
            # Leave a connection in place for the package to remove.
            private, _ = new_keys()
            network.Network().install(Joined("10.64.0.9", "t", "10.0.0.53", "192.0.2.1:51822",
                                             new_keys()[1], "", ("0.0.0.0/0", "::/0")), private)
        else:
            make_certificates()
            tunnel_with_a_server_here()
            if code := os.environ.get("CODE"):
                live(code)
    except Exception as error:
        results["error"] = f"{type(error).__name__} {getattr(error, 'key', '')}"
        raise
    finally:
        print(json.dumps(results))
    sys.exit(0 if all(v is True for v in results.values()) else 1)
