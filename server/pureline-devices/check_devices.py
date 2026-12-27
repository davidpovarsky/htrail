"""Several real WireGuard devices against a real proxy, inside private network namespaces.

Run as root on the server: python3 -B check_devices.py RELEASE_DIR [path to wg]
Touches neither the live service nor the host's own network. A stand-in marks responses
that would have been filtered; the image engine itself is not part of this check.
"""
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from registry import NETWORK, Registry
from tunnel import Tunnel, set_up

VENV = os.environ.get("PURELINE_VENV", "/srv/pureline-poc/.venv-20261226b") + "/bin/"
USER = "chatgpt-agent"
S, O, CLIENTS = "pldev-s", "pldev-o", ("pldev-a", "pldev-b", "pldev-c")
SERVER, ORIGIN, PRIVATE = "93.184.215.1", "93.184.215.14", "10.42.9.9"
PORT, API = 51821, 18260
MARK = 'def response(flow):\n    flow.response.headers["x-would-filter"] = "1"\n'


def sh(*command, **k):
    return subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True, timeout=30, **k).stdout.strip()


def inside(ns, code, *args, wait=True):
    command = ["ip", "netns", "exec", ns, sys.executable, "-B", "-c", CLIENT + code, *map(str, args)]
    if not wait:
        return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    return done.stdout.strip() or "none"


CLIENT = r'''
import socket, sys
def get(ip, port=80, path="/", source=None, host="site.test"):
    try:
        s = socket.create_connection((ip, int(port)), 3, (source, 0) if source else None); s.settimeout(3)
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        data = b""
        while part := s.recv(4096): data += part
        return data.decode()
    except OSError: return ""
def kind(text): return "filtered" if "x-would-filter" in text else "open" if "hello" in text else "none"
'''
GET = "print(kind(get(sys.argv[1], sys.argv[2], source=sys.argv[3] if len(sys.argv) > 3 else None)))"
# Two requests on one connection, the second when told to.
KEEP = r'''
s = socket.create_connection((sys.argv[1], 80), 3); s.settimeout(4)
for _ in range(2):
    try:
        s.sendall(b"GET / HTTP/1.1\r\nHost: site.test\r\n\r\n"); text = ""
        for part in iter(lambda: s.recv(4096).decode(), ""):  # headers and body may arrive apart
            text += part
            if "hello" in text: break
        print(kind(text), flush=True)
    except OSError: print("none", flush=True)
    sys.stdin.readline()
'''
DNS = r'''
import struct
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.settimeout(4)
u.sendto(struct.pack("!6H", 7, 256, 1, 0, 0, 0) + b"\4site\4test\0\0\1\0\1", ("10.0.0.53", 53))
print(socket.inet_ntoa(u.recv(4096)[-4:]))
'''
WEB = r'''
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", "5"); self.end_headers(); self.wfile.write(b"hello")
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), H).serve_forever()
'''


NAMES = r'''
import socket, sys
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.bind(("0.0.0.0", 53))
for _ in iter(int, 1):
    q, peer = u.recvfrom(512); end = q.index(b"\0", 12) + 5
    known = q[12:end] == b"\4site\4test\0\0\1\0\1"
    u.sendto(q[:2] + (b"\x81\x80" if known else b"\x81\x83") + b"\0\1" + (b"\0\1" if known else b"\0\0") + bytes(4) + q[12:end]
             + (b"\xc0\x0c\0\1\0\1\0\0\0\x3c\0\4" + socket.inet_aton(sys.argv[1]) if known else b""), peer)
'''


def until(test, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.2)
    return False


def main(release, wg):
    release, results, running = pathlib.Path(release), {}, []

    def check(name, got, wanted):
        results[name] = True if got == wanted else f"got {got}, wanted {wanted}"

    def start(ns, *command, **k):
        running.append(subprocess.Popen(["ip", "netns", "exec", ns, *map(str, command)], stdout=subprocess.DEVNULL, **k))
        return running[-1]

    folder = tempfile.TemporaryDirectory(prefix="pldev-")
    tmp = pathlib.Path(folder.name)
    hosts = pathlib.Path("/etc/netns") / S
    try:
        os.chmod(tmp, 0o755)
        code = tmp / "release"
        shutil.copytree(release, code)
        for f in HERE.glob("*.py"):
            shutil.copy(f, code)
        for f in HERE.parent.glob("changed/*.py"):  # edited copies of files the release already has
            shutil.copy(f, code)
        (code / "mark.py").write_text(MARK)
        work = tmp / "work"
        work.mkdir()
        hosts.mkdir(parents=True)
        (hosts / "resolv.conf").write_text(f"nameserver {ORIGIN}\n")

        for ns in (S, O, *CLIENTS):
            sh("ip", "netns", "add", ns)
            sh("ip", "-n", ns, "link", "set", "lo", "up")
        sh("ip", "-n", S, "link", "add", "up0", "type", "veth", "peer", "name", "up1", "netns", O)
        for ns, dev, addresses in ((S, "up0", (SERVER + "/24", "10.42.9.1/24")), (O, "up1", (ORIGIN + "/24", PRIVATE + "/24"))):
            for a in addresses:
                sh("ip", "-n", ns, "addr", "add", a, "dev", dev)
            sh("ip", "-n", ns, "link", "set", dev, "up")

        key = sh(wg, "genkey")
        (work / "server.key").write_text(key)
        (work / "ca.pem").write_text("PUBLIC CERTIFICATE")
        db = work / "devices.sqlite3"
        registry = Registry(db)
        customer = registry.add_customer()
        people = [registry.add_person(customer, n, level) for n, level in (("a", "high"), ("b", "none"), ("c", "high"))]
        sh("chown", "-R", USER, work)
        os.chmod(work / "server.key", 0o600)
        # The same code that will set up the real server, run inside the namespace.
        sh("ip", "netns", "exec", S, sys.executable, "-B", "-c",
           "import sys; sys.path.insert(0, sys.argv[1]); from tunnel import *; "
           "set_up(Tunnel('wgpure0', '', 0), 'pltun0', sys.argv[2])", HERE, USER)

        start(O, sys.executable, "-c", WEB, 80)
        start(O, sys.executable, "-c", NAMES, ORIGIN)
        start(S, sys.executable, "-c", WEB, 8080)
        start(S, sys.executable, "-B", HERE / "service.py", "--db", db, "--key-file", work / "server.key", "--certificate",
              work / "ca.pem", "--endpoint", f"{SERVER}:{PORT}", "--listen", API, "--port", PORT, "--wg", wg)
        args = ["runuser", "-u", USER, "--", "env", f"PURELINE_DEVICES_DB={db}", "PYTHONDONTWRITEBYTECODE=1",
                f"PURELINE_TRANSPORT_LIFECYCLE_PATH={work}/stop.json", VENV + "mitmdump", "--mode", "tun:pltun0", "-q"]
        for o in (f"confdir={work}/c", "flow_detail=0", "connection_strategy=lazy", "pureline_http3_mode=tcp"):
            args += ["--set", o]
        for name in ("device_addon.py", "mark.py", "network_policy.py", "pureline_health.py", "wireguard_lifecycle.py"):
            args += ["-s", code / name]
        proxy = start(S, *args, stderr=(tmp / "proxy.log").open("w"))

        def api(method, path, body=None, token=None, expected=200):
            text = inside(S, "import urllib.request as u,urllib.error\n"
                          "r=u.Request(sys.argv[1],method=sys.argv[2],data=sys.argv[3].encode() or None,headers={'Authorization':'Bearer '+sys.argv[4]})\n"
                          "try: response=u.urlopen(r,timeout=8)\n"
                          "except urllib.error.HTTPError as e: response=e\n"
                          "if response.code == int(sys.argv[5]): print(response.read().decode())",
                          f"http://127.0.0.1:{API}{path}", method, json.dumps(body) if body else "", token or "x", expected)
            return json.loads(text) if text.startswith("{") else {}

        def join(index):
            ns, private = CLIENTS[index], sh(wg, "genkey")
            device = api("POST", "/v1/enroll", {"code": registry.make_code(people[index]), "name": ns, "platform": "linux",
                                                "public_key": sh(wg, "pubkey", input=private)})
            (tmp / "client.key").write_text(private)
            dev = f"pldev{index}"
            sh("ip", "-n", S, "link", "add", dev, "type", "wireguard")
            sh("ip", "netns", "exec", S, wg, "set", dev, "private-key", tmp / "client.key", "peer", device["server_public_key"],
               "endpoint", f"127.0.0.1:{PORT}", "allowed-ips", "0.0.0.0/0", "persistent-keepalive", "5")
            sh("ip", "-n", S, "link", "set", dev, "netns", ns)  # its encrypted side stays behind, next to the server
            sh("ip", "-n", ns, "addr", "add", device["address"] + "/32", "dev", dev)
            sh("ip", "-n", ns, "link", "set", dev, "mtu", "1420", "up")
            sh("ip", "-n", ns, "route", "add", "default", "dev", dev)
            return device

        def web(index, ip=ORIGIN, port=80, *source):
            return inside(CLIENTS[index], GET, ip, port, *source)

        until(lambda: api("GET", "/v1/device") == {} and inside(S, GET, "127.0.0.1", 8080) == "open")
        a, b = join(0), join(1)
        results["proxy_started"] = until(lambda: web(0) != "none", 25)
        check("filtered_person", web(0), "filtered")
        check("unfiltered_person", web(1), "open")
        check("dns", inside(CLIENTS[0], DNS), ORIGIN)
        check("dns_unfiltered_person", inside(CLIENTS[1], DNS), ORIGIN)
        nonce = "0" * 32
        check("health_page", nonce in inside(CLIENTS[0], "print(get('192.0.2.2', path=sys.argv[1], host='192.0.2.2'))",
                                             "/.well-known/pureline/health?nonce=" + nonce), True)

        sh("ip", "-n", CLIENTS[0], "addr", "add", b["address"] + "/32", "dev", "pldev0")
        check("cannot_pose_as_other_device", web(0, ORIGIN, 80, b["address"]), "none")
        sh("ip", "-n", CLIENTS[0], "addr", "del", b["address"] + "/32", "dev", "pldev0")
        check("private_network_reachable_by_server", inside(S, GET, PRIVATE, 80), "open")
        check("private_network_closed", [web(0, PRIVATE), web(1, PRIVATE)], ["none", "none"])
        check("server_itself_closed", [web(0, SERVER, 8080), web(1, SERVER, 8080), web(0, SERVER, API)], ["none"] * 3)
        listener = start(CLIENTS[1], sys.executable, "-c", WEB, 8080)
        until(lambda: inside(CLIENTS[1], GET, "127.0.0.1", 8080) == "open")
        check("other_device_closed", web(0, b["address"], 8080), "none")
        listener.terminate()

        old_a, old_b = (inside(ns, KEEP, ORIGIN, wait=False) for ns in CLIENTS[:2])
        first = [old_a.stdout.readline().strip(), old_b.stdout.readline().strip()]
        c = join(2)
        results["third_device_joins_live"] = until(lambda: web(2) == "filtered")
        registry.set_level(people[1], "high")
        time.sleep(2)
        for p in (old_a, old_b):
            p.stdin.write("\n")
        second = [old_a.stdout.readline().strip(), old_b.stdout.readline().strip()]
        check("open_connections", first, ["filtered", "open"])
        check("others_undisturbed_stricter_cut", second, ["filtered", "none"])
        check("stricter_level_applies", web(1), "filtered")
        old_a.kill(), old_b.kill()

        registry.set_level(people[2], "blocked")
        check("blocked_person", web(2), "none")
        check("device_reads_own_level", api("GET", "/v1/device", token=c["token"]).get("level"), "blocked")
        check("approval_required", api("GET", "/v1/device", token=a["token"]).get("leave"), "approval")
        check("device_cannot_leave", api("DELETE", "/v1/device", token=a["token"], expected=403), {"error": "needs_approval"})
        check("still_filtered", web(0), "filtered")
        registry.set_leave(people[0], "free")
        check("free_to_leave", api("GET", "/v1/device", token=a["token"]).get("leave"), "free")
        check("device_leaves", api("DELETE", "/v1/device", token=a["token"]), {"removed": True})
        check("removed_device_closed", web(0), "none")
        check("rest_still_work", web(1), "filtered")
        check("only_known_keys", len(sh("ip", "netns", "exec", S, wg, "show", "wgpure0", "peers").split()), 2)

        subprocess.run(["pkill", "-INT", "-f", f"^{VENV}python.*{work}/c"], check=False)
        results["proxy_stopped"] = until(lambda: proxy.poll() is not None)
        stop = json.loads((work / "stop.json").read_text())
        check("clean_shutdown", [stop["phase"], stop["native_servers"]], ["stopped", 1])
        if results["clean_shutdown"] is not True:
            print({k: v for k, v in stop.items() if "error" in k or "event" in k or "pending" in k})
    except Exception as error:
        results["error"] = f"{type(error).__name__}: {error} {getattr(error, 'stderr', '') or ''}"[:600]
    finally:
        for p in running:
            p.terminate()
        for ns in (S, O, *CLIENTS):
            pids = subprocess.run(["ip", "netns", "pids", ns], capture_output=True, text=True).stdout.split()
            if pids:
                subprocess.run(["kill", *pids], capture_output=True)
            subprocess.run(["ip", "netns", "del", ns], capture_output=True)
        shutil.rmtree(hosts, ignore_errors=True)
        log = tmp / "proxy.log"
        if log.exists() and not all(v is True for v in results.values()):
            print(log.read_text()[-3000:])
        folder.cleanup()
    print(json.dumps(results, indent=1))
    return 0 if len(results) > 20 and all(v is True for v in results.values()) else 1


if __name__ == "__main__":
    assert os.geteuid() == 0
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "wg"))
