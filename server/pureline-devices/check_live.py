"""One real device through the live entrance: joins, browses with filtering, and is removed again.

Run as root on the server: python3 -B check_live.py DATABASE CERTIFICATE PORT JOIN_PORT
The device lives in its own network namespace, so the server's network is not changed.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from registry import Registry
from tunnel import run

NS, DEV = "pldev-live", "pldevlive"
PAGE = "https://example.com/"
PICTURE = "https://www.google.com/images/branding/googlelogo/2x/googlelogo_color_272x92dp.png"


def main(database, certificate, port, join_port):
    registry, results, token, api = Registry(database), {}, None, f"http://127.0.0.1:{join_port}/v1/"
    customer = registry.add_customer()

    def call(method, path, body=None):
        request = urllib.request.Request(api + path, method=method, data=json.dumps(body).encode() if body else None,
                                         headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=10) as answer:
            return json.loads(answer.read())

    def get(url, *more):
        for _ in range(4):  # the first packets may be lost while the tunnel starts
            done = subprocess.run(["ip", "netns", "exec", NS, "curl", "-sS", "--max-time", "20", "--cacert", certificate,
                                   "-o", "/dev/null", "-w", "%{http_code} %header{x-local-image-filter}", *more, url],
                                  capture_output=True, text=True)
            if done.returncode == 0:
                return done.stdout.split()
            time.sleep(1)
        return [done.stderr.strip()[-120:]]

    try:
        person = registry.add_person(customer, "Release check", "high")
        with tempfile.NamedTemporaryFile("w") as key:
            private = run("wg", "genkey")
            key.write(private)
            key.flush()
            device = call("POST", "enroll", {"code": registry.make_code(person), "name": "Release check", "platform": "linux",
                                             "public_key": run("wg", "pubkey", text=private + "\n")})
            token = device["token"]
            run("ip", "link", "add", DEV, "type", "wireguard")
            run("wg", "set", DEV, "private-key", key.name, "peer", device["server_public_key"], "endpoint",
                f"127.0.0.1:{port}", "allowed-ips", "0.0.0.0/0", "persistent-keepalive", "5")
        # The namespace's own name server file, so lookups go through the tunnel too.
        folder = pathlib.Path("/etc/netns") / NS
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "resolv.conf").write_text(f"nameserver {device['dns']}\n")
        run("ip", "netns", "add", NS)
        run("ip", "link", "set", DEV, "netns", NS)
        run("ip", "-n", NS, "addr", "add", device["address"] + "/32", "dev", DEV)
        run("ip", "-n", NS, "link", "set", DEV, "mtu", "1420", "up")
        run("ip", "-n", NS, "route", "add", "default", "dev", DEV)
        address = subprocess.run(["ip", "netns", "exec", NS, sys.executable, "-c", LOOKUP], capture_output=True, text=True).stdout.strip()
        results["names"] = bool(address)
        results["page"] = get(PAGE, "--resolve", f"example.com:443:{address}")[:1] == ["200"]
        google = subprocess.run(["ip", "netns", "exec", NS, sys.executable, "-c", LOOKUP, "www.google.com"],
                                capture_output=True, text=True).stdout.strip()
        picture = get(PICTURE, "--resolve", f"www.google.com:443:{google}")
        results["picture_was_checked"] = picture in (["200", "allow"], ["200", "blur"]) or picture
        current = call("GET", "device")
        results["level"] = current["level"] == "high"
        results["approval_required"] = current["leave"] == "approval"
        try:
            call("DELETE", "device")
            results["refused"] = False
        except urllib.error.HTTPError as error:
            with error:
                results["refused"] = error.code == 403 and json.load(error) == {"error": "needs_approval"}
        results["still_connected"] = get(PAGE, "--resolve", f"example.com:443:{address}")[:1] == ["200"]
        registry.set_leave(person, "free")
        results["free_to_leave"] = call("GET", "device")["leave"] == "free"
        results["removed"] = call("DELETE", "device") == {"removed": True}
        results["closed_after_removal"] = len(get(PAGE, "--resolve", f"example.com:443:{address}", "--max-time", "4")) == 1 and \
            get(PAGE, "--resolve", f"example.com:443:{address}", "--max-time", "4") != ["200"]
    except Exception as error:
        results["error"] = f"{type(error).__name__}: {error}"[:300]
    finally:
        with registry.write() as db:  # people, codes and devices go with the household
            db.execute("DELETE FROM customers WHERE id=?", (customer,))
        for command in (("ip", "netns", "del", NS), ("ip", "link", "del", DEV)):
            subprocess.run(command, capture_output=True)
        for path in ((pathlib.Path("/etc/netns") / NS / "resolv.conf"),):
            path.unlink(missing_ok=True)
        if (pathlib.Path("/etc/netns") / NS).exists():
            (pathlib.Path("/etc/netns") / NS).rmdir()
    print(json.dumps(results))
    return 0 if len(results) == 10 and all(v is True for v in results.values()) else 1


# Asks the tunnel's name server directly: the host's resolver could answer from outside the namespace.
LOOKUP = r'''
import socket, struct, sys
name = (sys.argv[1] if len(sys.argv) > 1 else "example.com").encode()
question = b"".join(bytes([len(p)]) + p for p in name.split(b".")) + b"\0\0\1\0\1"
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.settimeout(5)
for _ in range(4):
    try:
        u.sendto(struct.pack("!6H", 7, 256, 1, 0, 0, 0) + question, ("10.0.0.53", 53)); data = u.recv(4096); break
    except OSError: data = b""
place, count = 12 + len(question), struct.unpack("!H", data[6:8])[0] if data else 0
for _ in range(count):
    place += 2 if data[place] >= 192 else data.index(b"\0", place) + 1 - place
    kind, _, _, size = struct.unpack("!HHIH", data[place:place + 10]); place += 10
    if kind == 1: print(socket.inet_ntoa(data[place:place + 4])); break
    place += size
'''

if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
