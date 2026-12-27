"""The devices base with a whole release and the real image engine, beside the live service.

Run as root on the server: python3 -B check_images.py RELEASE_DIR WG LABELLED_FOLDER RESULTS_JSON [RECEIPT]
The proxy runs in the same private namespaces as check_devices.py, with today's entrance and the
new one together, loads every add-on in its live order, and has its own certificate, cache and relay. Only the GPU itself is
shared with the live service, so the number of pictures is kept small.
RESULTS_JSON is the output of ../pureline-siglip2/check_quality.py for the same engine.
"""
import concurrent.futures
import hashlib
import json
import os
import pathlib
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_devices import API, CLIENTS, O, ORIGIN, PORT, S, SERVER, USER, VENV, inside, sh, until
from registry import Registry

ROOT = pathlib.Path("/srv/pureline-poc")
CLIENT_PYTHON = ROOT / "modal-client/.venv/bin/python"
# Unlike runuser this becomes the program itself, so signals reach it.
AS_USER = ("setpriv", "--reuid", USER, "--regid", USER, "--init-groups")
RELAY, OLD_PORT, EACH = 18221, 51820, 12
OLD = "pldev-d"  # uses today's entrance, as the owner's iPad does
ADDONS = ("media_route.py", "modal_addon.py", "video_addon.py", "network_policy.py",
          "transport_diagnostics_v3.py", "pureline_health.py", "wireguard_lifecycle.py")
SITE = r'''
import http.server, pathlib, ssl, sys
folder = pathlib.Path(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_GET(self):
        name = self.path.split("?")[0].strip("/")
        if name == "":
            kind, body = "text/html", b"<!doctype html><title>t</title><p>hello"
        else:
            body = (folder / pathlib.Path(name).name).read_bytes()
            kind = {b"\x89PNG": "image/png", b"GIF8": "image/gif", b"RIFF": "image/webp"}.get(body[:4], "image/jpeg")
        self.send_response(200); self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
server = http.server.ThreadingHTTPServer(("0.0.0.0", 443), H)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(sys.argv[2], sys.argv[3])
server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
server.serve_forever()
'''
# A namespace has its own loopback, but a socket file crosses it.
BRIDGE = r'''
import os, socket, sys, threading
def address(text): return (socket.AF_UNIX, text) if "/" in text else (socket.AF_INET, ("127.0.0.1", int(text)))
def pump(a, b):
    try:
        while data := a.recv(65536): b.sendall(data)
    except OSError: pass
    for s, how in ((b, socket.SHUT_WR), (a, socket.SHUT_RD)):
        try: s.shutdown(how)
        except OSError: pass
def serve(near):
    try:
        family, where = address(sys.argv[2]); far = socket.socket(family); far.connect(where)
    except OSError: near.close(); return
    back = threading.Thread(target=pump, args=(far, near), daemon=True); back.start()
    pump(near, far); back.join(); near.close(); far.close()
family, where = address(sys.argv[1]); listener = socket.socket(family)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); listener.bind(where); listener.listen(64)
if family == socket.AF_UNIX: os.chmod(where, 0o600)
while True: threading.Thread(target=serve, args=(listener.accept()[0],), daemon=True).start()
'''


def live():
    """The live service must be the same process before and after."""
    return {u: sh("systemctl", "show", "-p", "MainPID,NRestarts,ActiveState", u).split()
            for u in ("pureline-poc", "pureline-modal-relay", "pureline-video-gate")}


def choose(folder, results):
    """Pictures the engine already judged, half hidden and half shown, plus the fixed pair."""
    files = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in sorted(pathlib.Path(folder).rglob("*"))
             if p.is_file() and 8_000 < p.stat().st_size < 1_000_000}
    chosen = [(ROOT / "official-candidate/fixtures/woman_portrait_1.jpg", True),
              (ROOT / "official-candidate/fixtures/nature.jpg", False)]
    rows = sorted((r for r in json.loads(pathlib.Path(results).read_text()) if r["sha"] in files), key=lambda r: r["sha"])
    for hidden in (True, False):
        # Clear cases only: this checks the path to the engine, not its judgement.
        fit = [r for r in rows if r["action"] == ("blur" if hidden else "allow")
               and r["exp"] == ("block" if hidden else "allow")]
        chosen += [(files[r["sha"]], hidden) for r in fit[:EACH]]
    return chosen


def main(release, wg, folder, results_file, receipt=None):
    release, results, running, numbers = pathlib.Path(release), {}, [], {}
    before = live()

    def check(name, got, wanted=True):
        results[name] = True if got == wanted else f"got {got}, wanted {wanted}"

    def start(ns, *command, log=False, **k):
        prefix = ["ip", "netns", "exec", ns] if ns else []
        running.append(subprocess.Popen(["nice", "-n", "10", *prefix, *map(str, command)], 
                                        stdout=k["stderr"] if log else subprocess.DEVNULL, **k))
        return running[-1]

    temporary = tempfile.TemporaryDirectory(prefix="pldev-")
    tmp = pathlib.Path(temporary.name)
    try:
        os.chmod(tmp, 0o755)
        code, work, pictures = tmp / "release", tmp / "work", tmp / "pictures"
        shutil.copytree(release, code)
        for f in (*HERE.glob("*.py"), *HERE.parent.glob("changed/*.py")):
            shutil.copy(f, code)
        config = (release / "production.toml").read_text()
        for old, new in ((f"/srv/pureline-poc/cache/{release.name}/decisions.sqlite3", work / "decisions.sqlite3"),
                         ("/srv/pureline-poc/cache/verdicts/verdicts.sqlite3", work / "verdicts.sqlite3"),
                         (f"/srv/pureline-poc/diagnostics/{release.name}", work / "diagnostics")):
            assert config.count(old) == 1, old  # never write into the live cache
            config = config.replace(old, str(new))
        (code / "production.toml").write_text(config)
        (work / "diagnostics").mkdir(parents=True)
        pictures.mkdir()
        chosen = []
        for n, (path, hidden) in enumerate(choose(folder, results_file)):
            shutil.copy(path, pictures / str(n))
            chosen.append((str(n), hidden, hashlib.sha256(path.read_bytes()).hexdigest()))
        numbers["pictures"] = {"hidden": sum(h for _, h, _ in chosen), "shown": sum(not h for _, h, _ in chosen)}
        assert len(chosen) >= 12

        sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=Test origin",
           "-addext", "subjectAltName=DNS:site.test", "-keyout", tmp / "site.key", "-out", tmp / "site.pem")
        for ns in (S, O, *CLIENTS, OLD):
            sh("ip", "netns", "add", ns)
            sh("ip", "-n", ns, "link", "set", "lo", "up")
        sh("ip", "-n", S, "link", "add", "up0", "type", "veth", "peer", "name", "up1", "netns", O)
        for ns, dev, address in ((S, "up0", SERVER), (O, "up1", ORIGIN)):
            sh("ip", "-n", ns, "addr", "add", address + "/24", "dev", dev)
            sh("ip", "-n", ns, "link", "set", dev, "up")

        (work / "server.key").write_text(sh(wg, "genkey"))
        (work / "ca.pem").write_text("PUBLIC CERTIFICATE")
        db = work / "devices.sqlite3"
        registry = Registry(db)
        customer = registry.add_customer()
        people = [registry.add_person(customer, n, level) for n, level in (("a", "high"), ("b", "none"), ("c", "high"))]
        sh("chown", "-R", USER, work)
        os.chmod(work / "server.key", 0o600)
        # Like the real server, whose own firewall refuses to forward anything unknown.
        sh("ip", "netns", "exec", S, "iptables", "-A", "FORWARD", "-j", "REJECT")
        network = ["ip", "netns", "exec", S, sys.executable, "-B", code / "tunnel.py"], ["--port", PORT, "--user", USER]
        for _ in range(2):  # the second time replaces what the first left
            sh(*network[0], "up", *network[1])

        def start_relay():
            process = start(None, *AS_USER, "env", f"PURELINE_RELAY_PORT={RELAY}", "PYTHONDONTWRITEBYTECODE=1",
                          "MODAL_CONFIG_PATH=/home/chatgpt-agent/.modal.toml", CLIENT_PYTHON, "-B", release / "modal_relay.py",
                          stderr=subprocess.DEVNULL, cwd=ROOT / "modal-client")
            return process

        def engine_awake():
            # Without the secret an awake relay answers 403. The proxy refuses to start before that.
            return until(lambda: subprocess.run(
                ["curl", "-s", "-m", "3", "-o", "/dev/null", "-w", "%{http_code}", f"http://127.0.0.1:{RELAY}/health"],
                capture_output=True, text=True).stdout == "403", 130)

        start(O, sys.executable, "-c", SITE, pictures, tmp / "site.pem", tmp / "site.key")
        start(S, sys.executable, "-B", HERE / "service.py", "--db", db, "--key-file", work / "server.key", "--certificate",
              work / "ca.pem", "--endpoint", f"{SERVER}:{PORT}", "--listen", API, "--port", PORT, "--wg", wg)
        relay = start_relay()
        start(None, *AS_USER, sys.executable, "-c", BRIDGE, work / "relay.sock", RELAY)
        until((work / "relay.sock").exists)
        start(S, *AS_USER, sys.executable, "-c", BRIDGE, "18220", work / "relay.sock")

        def proxy(modes, name):
            manifest = json.loads((release / "runtime-manifest.json").read_text())["identity"]
            args = [*AS_USER, "env", "PYTHONDONTWRITEBYTECODE=1", f"PURELINE_RUNTIME_MANIFEST_ID={manifest}",
                    f"PURELINE_TRANSPORT_DIAGNOSTICS_PATH={work}/{name}-transport.json",
                    f"PURELINE_TRANSPORT_LIFECYCLE_PATH={work}/{name}-stop.json",
                    f"PURELINE_DEVICES_DB={db}", VENV + "mitmdump",
                    *(x for mode in modes for x in ("--mode", mode)), "--listen-host", "0.0.0.0"]
            for o in (f"confdir={work}/{name}", f"local_image_filter_config={code}/production.toml", "flow_detail=0",
                      "connection_strategy=lazy", "ssl_insecure=false", "pureline_http3_mode=tcp",
                      "pureline_quic_fast_reject=true", f"ssl_verify_upstream_trusted_ca={tmp}/site.pem"):
                args += ["--set", o]
            for addon in ("device_addon.py", *ADDONS):
                args += ["-s", code / addon]
            return start(S, *args, stderr=(tmp / f"{name}.log").open("w"), log=True)

        def stop(process, name, servers):
            process.send_signal(signal.SIGINT)  # nice, ip and setpriv all replace themselves by the proxy
            ended = until(lambda: process.poll() is not None, 25)
            state = json.loads((work / f"{name}-stop.json").read_text())
            check(name + "_clean_shutdown", [ended, state["phase"], state["native_servers"]], [True, "stopped", servers])

        def connect(ns, dev, private, public, address, port):
            (tmp / "client.key").write_text(private)
            sh("ip", "-n", S, "link", "add", dev, "type", "wireguard")
            sh("ip", "netns", "exec", S, wg, "set", dev, "private-key", tmp / "client.key", "peer", public,
               "endpoint", f"127.0.0.1:{port}", "allowed-ips", "0.0.0.0/0", "persistent-keepalive", "5")
            sh("ip", "-n", S, "link", "set", dev, "netns", ns)
            sh("ip", "-n", ns, "addr", "add", address + "/32", "dev", dev)
            sh("ip", "-n", ns, "link", "set", dev, "mtu", "1420", "up")
            sh("ip", "-n", ns, "route", "add", "default", "dev", dev)

        def join(index):
            private = sh(wg, "genkey")
            body = {"code": registry.make_code(people[index]), "name": CLIENTS[index], "platform": "linux",
                    "public_key": sh(wg, "pubkey", input=private)}
            text = inside(S, "import urllib.request as u\nprint(u.urlopen(u.Request(sys.argv[1],method='POST',"
                          "data=sys.argv[2].encode()),timeout=8).read().decode())", f"http://127.0.0.1:{API}/v1/enroll", json.dumps(body))
            device = json.loads(text)
            connect(CLIENTS[index], f"pldev{index}", private, device["server_public_key"], device["address"], PORT)

        def get(ns, path, ca, seconds=60):
            """(verdict header, SHA-256 of the body, milliseconds), or None when nothing arrived."""
            out = tmp / f"get-{ns}-{path or 'page'}-{time.monotonic_ns()}"
            begun = time.monotonic()
            done = subprocess.run(["ip", "netns", "exec", ns, "curl", "-sS", "--noproxy", "*", "--cacert", str(ca), "--resolve",
                                   f"site.test:443:{ORIGIN}", "--max-time", str(seconds), "-o", str(out), "-w",
                                   "%{http_code} %header{x-local-image-filter}", f"https://site.test/{path}"],
                                  capture_output=True, text=True)
            if done.returncode or not out.exists():
                return None
            data = out.read_bytes()
            out.unlink()
            return done.stdout.partition(" ")[2], hashlib.sha256(data).hexdigest(), round((time.monotonic() - begun) * 1000)

        def all_pictures(ns, ca):
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                return list(pool.map(lambda c: get(ns, c[0], ca), chosen))

        def judged(answers):
            """Every hidden picture replaced, every other one untouched."""
            wrong = [n for (n, hidden, sha), a in zip(chosen, answers)
                     if a is None or a[0] != ("blur" if hidden else "allow") or (a[1] == sha) == hidden]
            return wrong

        def untouched(answers):
            return [n for (n, _, sha), a in zip(chosen, answers) if a is None or a[0] or a[1] != sha]

        def middle(answers):
            return round(statistics.median(a[2] for a in answers if a)) if any(answers) else None

        a, b, c = CLIENTS
        woman = chosen[0][0]
        until((lambda: inside(S, "import socket; socket.create_connection(('127.0.0.1', int(sys.argv[1])), 1); print('up')", API) == "up"))
        join(0), join(1)
        results["engine_ready"] = engine_awake()
        main_proxy = proxy((f"wireguard@{OLD_PORT}", "regular@127.0.0.1:18530", "tun:pltun0"), "tun")
        ours, theirs = work / "tun/mitmproxy-ca-cert.pem", tmp / "site.pem"
        results["proxy_started"] = until(lambda: ours.exists() and get(a, "", ours, 4) is not None, 40)
        assert results["proxy_started"], "proxy did not start"
        pair = json.loads((work / "tun/wireguard.conf").read_text())
        connect(OLD, "pldev9", pair["client_key"], sh(wg, "pubkey", input=pair["server_key"]), "10.0.0.1", OLD_PORT)
        results["todays_entrance_works"] = until(lambda: get(OLD, "", ours, 5) is not None, 30)

        check("encryption_opened_only_with_filtering", [get(a, "", theirs, 8) is None, get(b, "", theirs, 8) is not None,
                                                        get(b, "", ours, 8) is None], [True] * 3)
        with concurrent.futures.ThreadPoolExecutor(3) as pool:  # all at the same moment
            high, none, today = pool.map(all_pictures, (a, b, OLD), (ours, theirs, ours))
        check("high_level_pictures_wrong", judged(high), [])
        check("no_filtering_pictures_changed", untouched(none), [])
        check("todays_entrance_pictures_wrong", judged(today), [])
        join(2)
        again = all_pictures(c, ours)
        check("third_person_pictures_wrong", judged(again), [])
        numbers["median_ms"] = {"high_first_time": middle(high), "high_seen_before": middle(again), "no_filtering": middle(none)}
        numbers["slowest_ms"] = max((x[2] for x in high if x), default=None)

        registry.set_level(people[1], "high")
        time.sleep(2)
        check("raised_level_filters", judged(all_pictures(b, ours)), [])
        registry.set_level(people[2], "blocked")
        time.sleep(2)
        check("blocked_gets_nothing", [get(c, woman, ours, 6), get(c, "", ours, 6)], [None, None])
        check("todays_entrance_undisturbed", judged(all_pictures(OLD, ours)), [])

        # An engine that does not answer must never let a picture through unchecked. The
        # variant has other bytes, so no earlier answer fits it.
        variant = (pictures / woman).read_bytes() + b"\0"
        (pictures / "new").write_bytes(variant)
        registry.set_level(people[2], "none")
        time.sleep(2)  # the proxy reads levels every second or so; without this the last check can race it
        relay.send_signal(signal.SIGTERM)
        until(lambda: not sh("ss", "-ltnH", f"sport = :{RELAY}"))
        lost = get(a, "new", ours, 70)
        check("no_engine_no_picture", lost is None or lost[1] != hashlib.sha256(variant).hexdigest())
        numbers["without_engine"] = lost and [lost[0], lost[2]]
        check("no_engine_unfiltered_person", get(c, "new", theirs, 10) is not None)
        stop(main_proxy, "tun", 2)
        sh(*network[0], "down", *network[1])
        left = [sh("ip", "-n", S, "-o", "link"), sh("ip", "-n", S, "rule"), sh("ip", "netns", "exec", S, "nft", "list", "ruleset"),
                sh("ip", "netns", "exec", S, "iptables", "-S")]
        check("network_removed", [w for w in ("wgpure0", "pltun0", "pureline_devices", str(PORT)) if any(w in x for x in left)], [])
    except Exception as error:
        results["error"] = f"{type(error).__name__}: {error} {getattr(error, 'stderr', '') or ''}"[:600]
    finally:
        for p in running:
            p.terminate()
        for ns in (S, O, *CLIENTS, OLD):
            pids = subprocess.run(["ip", "netns", "pids", ns], capture_output=True, text=True).stdout.split()
            if pids:
                subprocess.run(["kill", *pids], capture_output=True)
            subprocess.run(["ip", "netns", "del", ns], capture_output=True)
        if not all(v is True for v in results.values()):
            for log in tmp.glob("*.log"):
                print(log.name, log.read_text()[-2500:])
        temporary.cleanup()
    check("live_service_untouched", live(), before)
    print(json.dumps({"results": results, "numbers": numbers}, indent=1))
    passed = len(results) >= 15 and all(v is True for v in results.values())
    if receipt and passed:  # the activation of a release asks for this
        pathlib.Path(receipt).write_text(json.dumps(
            {"passed": True, "manifest": json.loads((release / "runtime-manifest.json").read_text())["identity"]}))
    return 0 if passed else 1


if __name__ == "__main__":
    assert os.geteuid() == 0
    sys.exit(main(*sys.argv[1:6]))
