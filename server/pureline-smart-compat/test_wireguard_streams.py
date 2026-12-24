"""Messaging and mail through a real WireGuard client, beside the live server.

Run as root on the server: test_wireguard_streams.py <release dir>. Uses throwaway
keys, a private network namespace and a loopback port; needs no account anywhere.
"""
import json, os, pathlib, socket, ssl, struct, subprocess, sys, tempfile, time
from base64 import b64decode

BASE = pathlib.Path("/srv/pureline-poc")
NS, DEV = "plwgtest", "plwgtest0"


def attr(kind, data):
    raw = struct.pack("HH", 4 + len(data), kind) + data
    return raw + b"\0" * (-len(raw) % 4)


def configure(private, peer, port):
    """The `wg` tool is not installed, so speak the kernel's netlink API."""
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 16)
    s.bind((0, 0))

    def call(family, command, version, attrs):
        body = struct.pack("BBH", command, version, 0) + attrs
        s.send(struct.pack("IHHII", 16 + len(body), family, 5, 1, 0) + body)
        reply = s.recv(65536)
        if struct.unpack_from("H", reply, 4)[0] == 2 and struct.unpack_from("i", reply, 16)[0]:
            raise OSError(-struct.unpack_from("i", reply, 16)[0], "netlink")
        return reply

    reply, at, family = call(16, 3, 1, attr(2, b"wireguard\0")), 20, None
    while at < struct.unpack_from("I", reply)[0]:
        size, kind = struct.unpack_from("HH", reply, at)
        if kind == 1:
            family = struct.unpack_from("H", reply, at + 4)[0]
        at += size + (-size % 4)
    s.close()
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 16)
    s.bind((0, 0))
    allowed = attr(0x8000, attr(1, struct.pack("H", 2)) + attr(2, bytes(4)) + attr(3, b"\0"))
    endpoint = struct.pack("H", 2) + struct.pack("!H", port) + socket.inet_aton("127.0.0.1") + bytes(8)
    call(family, 1, 1, attr(2, DEV.encode() + b"\0") + attr(3, private)
         + attr(0x8008, attr(0x8000, attr(1, peer) + attr(4, endpoint) + attr(0x8009, allowed))))
    s.close()


def client(ca):
    def dns(name):
        q = struct.pack("!6H", 7, 256, 1, 0, 0, 0) + b"".join(bytes([len(x)]) + x.encode() for x in name.split(".")) + b"\0\0\1\0\1"
        for _ in range(3):
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.settimeout(4); u.sendto(q, ("10.0.0.53", 53))
            try:
                r = u.recv(4096)
            except TimeoutError:
                continue
            at = len(q)
            for _ in range(struct.unpack_from("!H", r, 6)[0]):
                at += 2 if r[at] >= 192 else r.index(b"\0", at) + 1 - at
                kind, _, _, size = struct.unpack_from("!HHIH", r, at); at += 10
                if kind == 1:
                    return socket.inet_ntoa(r[at:at + 4])
                at += size
        raise OSError("no address for " + name)

    def talk(host, port, data=b"", tls=None, size=1):
        s = socket.create_connection((host if host[0].isdigit() else dns(host), port), 8); s.settimeout(8)
        if tls:
            s = tls.wrap_socket(s, server_hostname=host)
        if data:
            s.sendall(data)
        return s.recv(4096), s

    results = {}

    def check(name, fn):
        try:
            results[name] = bool(fn())
        except Exception as e:
            results[name] = f"{type(e).__name__}: {str(e)[:80]}"

    def closed(host, port, data):
        try:
            return talk(host, port, data)[0] == b""
        except (ConnectionError, TimeoutError):
            return True

    public = ssl.create_default_context()
    filtered = ssl.create_default_context(cafile=ca)
    nonce = os.urandom(16)
    message = bytes(8) + struct.pack("<QI", (int(time.time()) << 32), 20) + struct.pack("<I", 0xBE7E8EF1) + nonce
    telegram = b"\xef" + bytes([len(message) // 4]) + message
    hello = b"\x12\x22\x0a\x20" + os.urandom(32)
    whatsapp = b"WA\x06\x03" + len(hello).to_bytes(3, "big") + hello
    get = b"GET / HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n"

    check("telegram_replies", lambda: nonce in talk("149.154.167.51", 443, telegram)[0])
    check("whatsapp_443_replies", lambda: len(talk("g.whatsapp.net", 443, whatsapp)[0]) > 40)
    check("whatsapp_5222_replies", lambda: len(talk("g.whatsapp.net", 5222, whatsapp)[0]) > 40)
    for host in ("chat.signal.org", "cdn2.signal.org"):
        # Signal pins its own root: the certificate must arrive unchanged.
        check(host + "_untouched", lambda h=host: b"Signal" in talk_cert(h, dns(h)))
    for host, port in (("imap.gmail.com", 993), ("smtp.gmail.com", 465), ("imap.mail.me.com", 993),
                       ("outlook.office365.com", 993), ("imap.mail.yahoo.com", 993)):
        check(f"{host}_{port}", lambda h=host, p=port: talk(h, p, tls=public)[0][:4] in (b"* OK", b"220 "))
    for host in ("smtp.gmail.com", "smtp.mail.me.com", "smtp.office365.com"):
        check(host + "_587", lambda h=host: talk(h, 587)[0].startswith(b"220"))
    check("unknown_raw_blocked", lambda: closed("1.1.1.1", 443, telegram))
    check("telegram_other_port_blocked", lambda: closed("149.154.167.51", 8443, telegram))
    check("web_on_telegram_filtered", lambda: talk("web.telegram.org", 443, get % b"web.telegram.org", filtered)[0].startswith(b"HTTP"))
    check("web_on_mail_host_filtered", lambda: talk("outlook.office365.com", 443, get % b"outlook.office365.com", filtered)[0].startswith(b"HTTP"))

    print(json.dumps(results))


def talk_cert(host, address):
    return subprocess.run(["openssl", "s_client", "-connect", f"{address}:443", "-servername", host], input=b"",
                         capture_output=True, timeout=12).stdout


def main(release):
    release = pathlib.Path(release)
    manifest = json.loads((release / "runtime-manifest.json").read_text())["identity"]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    with tempfile.TemporaryDirectory(prefix="plwg-") as tmp:
        tmp = pathlib.Path(tmp); os.chmod(tmp, 0o755); work = tmp / "w"; work.mkdir()
        conf = work / "p.toml"
        conf.write_text((release / "production.toml").read_text().replace("enabled = true", "enabled = false"))
        subprocess.check_call(["chown", "-R", "chatgpt-agent", work])
        env = ["env", "PURELINE_RELAY_PORT=18220", f"PURELINE_RUNTIME_MANIFEST_ID={manifest}", "PYTHONDONTWRITEBYTECODE=1",
               f"PURELINE_TRANSPORT_DIAGNOSTICS_PATH={work}/t.json", f"PURELINE_TRANSPORT_LIFECYCLE_PATH={work}/l.json"]
        args = ["sudo", "-n", "-u", "chatgpt-agent", *env, str(BASE / ".venv/bin/mitmdump"), "--mode", f"wireguard@127.0.0.1:{port}", "-q"]
        for o in (f"confdir={work}/c", f"local_image_filter_config={conf}", "flow_detail=0", "connection_strategy=lazy",
                  "ssl_insecure=false", "pureline_http3_mode=tcp", "pureline_quic_fast_reject=true"):
            args += ["--set", o]
        for name in ("media_route.py", "modal_addon.py", "video_addon.py", "network_policy.py", "transport_diagnostics_v3.py", "pureline_health.py", "wireguard_lifecycle.py"):
            args += ["-s", str(release / name)]
        proxy = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            keys, ca = work / "c/wireguard.conf", work / "c/mitmproxy-ca-cert.pem"
            for _ in range(100):
                if keys.exists() and ca.exists():
                    break
                time.sleep(0.2)
            time.sleep(8)  # the first round of address lookups
            keys = json.loads(keys.read_text())
            peer = subprocess.check_output([BASE / ".venv/bin/python", "-c", "import mitmproxy_rs,sys;print(mitmproxy_rs.wireguard.pubkey(sys.stdin.read()))"],
                                           input=keys["server_key"].encode())
            subprocess.check_call(["ip", "netns", "add", NS])
            # Made here and then moved: its encrypted packets keep using this side.
            subprocess.check_call(["ip", "link", "add", DEV, "type", "wireguard"])
            configure(b64decode(keys["client_key"]), b64decode(peer), port)
            subprocess.check_call(["ip", "link", "set", DEV, "netns", NS])
            for c in (["addr", "add", "10.0.0.1/32", "dev", DEV], ["link", "set", DEV, "mtu", "1280", "up"], ["route", "add", "default", "dev", DEV]):
                subprocess.check_call(["ip", "-n", NS, *c])
            (tmp / "ca.pem").write_bytes(ca.read_bytes())
            out = subprocess.run(["ip", "netns", "exec", NS, sys.executable, "-B", __file__, "--client", tmp / "ca.pem"],
                                 capture_output=True, text=True, timeout=180)
            results = json.loads(out.stdout) if out.stdout else {"client": out.stderr[-300:]}
        finally:
            proxy.terminate(); proxy.wait(20)
            subprocess.run(["ip", "netns", "del", NS], capture_output=True)
            subprocess.run(["ip", "link", "del", DEV], capture_output=True)
    print(json.dumps(results, indent=1))
    return 0 if results and all(v is True for v in results.values()) else 1


if __name__ == "__main__":
    if sys.argv[1] == "--client":
        client(sys.argv[2])
    else:
        sys.exit(main(sys.argv[1]))
