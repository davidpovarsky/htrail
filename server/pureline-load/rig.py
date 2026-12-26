"""An isolated copy of the Pureline proxy with many simulated devices. Needs root, Linux.

Run: unshare -m python3 -B rig.py FOLDER SCENARIOS.json RESULTS.jsonl
Everything lives in two network namespaces and a private /srv, and is removed at the end.
The proxy (release, add-ons, order, kernel WireGuard entrance) is the real one. Websites and
the engine are stand-ins, so no GPU is used and nothing leaves this machine.
"""
import json, os, pathlib, signal, subprocess, sys, time, urllib.request

F = pathlib.Path(sys.argv[1]).resolve()
REL = next((F / "release").iterdir())
S, C = "plload-s", "plload-c"
SERVER, ORIGIN = "93.184.215.1", "93.184.215.14"
USER = os.environ["RIG_USER"]
WG, LOAD = F / "wgpkg/usr/bin/wg", F / "load"
DEVICES = int(os.environ.get("RIG_DEVICES", "120"))
PROXY_CPU, OTHER_CPU = "0", "2,3"  # separate physical cores
TOKEN = "t" * 40
running = []


def sh(*a, text=None):
    r = subprocess.run([str(x) for x in a], input=text, text=True, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"{a}: {r.stderr[:300]}")
    return r.stdout.strip()


def spawn(ns, cpu, *a, **k):
    p = subprocess.Popen(["ip", "netns", "exec", ns, "taskset", "-c", cpu, *map(str, a)], **k)
    running.append(p)
    return p


def cpu(pid):  # the program itself, seconds
    f = pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(f[11]) + int(f[12])) / 100


def cores():
    out = {}
    for line in open("/proc/stat"):
        if line.startswith("cpu") and line[3].isdigit():
            v = list(map(int, line.split()[1:9]))
            out[line.split()[0]] = (sum(v) - v[3] - v[4], sum(v))
    return out


def main():
    srv = pathlib.Path("/srv")
    sh("mount", "--make-rprivate", "/")
    sh("mount", "-t", "tmpfs", "tmpfs", srv)  # only this program sees it
    root = srv / "pureline-poc"
    sh("tar", "-C", root.parent, "-xzf", F / "ext.tgz", "--one-top-level=pureline-poc")
    for d in ("modal-client", "cache/v", "diagnostics", "work", "config", "models"):
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "modal-client/relay.token").write_text(TOKEN)
    (root / "source").symlink_to(F / "src/source")
    import shutil
    shutil.copytree(REL, root / "rel")
    rel, work = root / "rel", root / "work"
    text = (rel / "production.toml").read_text()
    for old, new in ((f"/srv/pureline-poc/cache/{REL.name}/decisions.sqlite3", work / "d.sqlite3"),
                     ("/srv/pureline-poc/cache/verdicts/verdicts.sqlite3", work / "verdicts.sqlite3"),
                     (f"/srv/pureline-poc/diagnostics/{REL.name}", root / "diagnostics")):
        assert text.count(old) == 1
        text = text.replace(old, str(new))
    if q := os.environ.get("RIG_QUEUE"):
        text = text.replace("max_queued_images = 24", f"max_queued_images = {q}")
    (rel / "production.toml").write_text(text)
    sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=load test",
       "-addext", "subjectAltName=DNS:*.site.test,DNS:*.cdn.test", "-keyout", work / "o.key", "-out", work / "o.pem")
    sys.path.insert(0, str(rel))
    from registry import Registry
    from tunnel import Tunnel, set_up
    for ns in (S, C):
        sh("ip", "netns", "add", ns); sh("ip", "-n", ns, "link", "set", "lo", "up")
    sh("ip", "-n", S, "link", "add", "up0", "type", "veth", "peer", "name", "up1", "netns", C)
    for ns, dev, a in ((S, "up0", SERVER), (C, "up1", ORIGIN)):
        sh("ip", "-n", ns, "addr", "add", a + "/24", "dev", dev); sh("ip", "-n", ns, "link", "set", dev, "up")
    key = sh(WG, "genkey")
    db = work / "devices.sqlite3"
    reg = Registry(db)
    person = reg.add_person(reg.add_customer(), "a", "high")
    links = []
    for i in range(1, DEVICES + 1):
        priv = sh(WG, "genkey")
        d = reg.enroll(reg.make_code(person), sh(WG, "pubkey", text=priv), f"d{i}", "ios")
        links.append((i, priv, d["address"]))
    (work / "peers.json").write_text(json.dumps([key, [list(p) for p in reg.peers()]]))
    sh("ip", "netns", "exec", S, sys.executable, "-c", f"""
import sys, json; sys.path.insert(0, {str(rel)!r})
from tunnel import Tunnel, set_up, tear_down
key, peers = json.load(open({str(work / 'peers.json')!r}))
t = Tunnel('wgpure0', key, 51822, {str(WG)!r}); set_up(t, 'pltun0', {USER!r}); t.sync([tuple(p) for p in peers])""")
    pub = sh(WG, "pubkey", text=key)
    kf = work / "k"
    batch = ""
    for i, priv, address in links:
        kf.write_text(priv)
        sh("ip", "-n", C, "link", "add", f"d{i}", "type", "wireguard")
        sh("ip", "netns", "exec", C, WG, "set", f"d{i}", "private-key", kf, "peer", pub, "endpoint", f"{SERVER}:51822", "allowed-ips", "0.0.0.0/0")
        batch += f"addr add {address}/32 dev d{i}\nlink set d{i} mtu 1420 up\nroute add default dev d{i} table {1000+i}\nrule add from {address} table {1000+i}\n"
        assert address == f"10.64.{i >> 8}.{i & 255}", address
    sh("ip", "-n", C, "-batch", "-", text=batch)
    # Devices ask for an address that only the tunnel can reach; the proxy meets it on the other side.
    site = ORIGIN
    sh("ip", "netns", "exec", C, "sysctl", "-qw", "net.ipv4.conf.all.rp_filter=0", "net.ipv4.conf.default.rp_filter=0")
    # The kernel would answer its own address locally, so give the origin a namespace-local alias instead.
    sh("ip", "-n", C, "addr", "del", ORIGIN + "/24", "dev", "up1")
    sh("ip", "-n", C, "addr", "add", "93.184.215.2/24", "dev", "up1")
    sh("ip", "netns", "exec", C, "nft", "-f", "-", text=f"table ip o {{\nchain p {{\ntype nat hook prerouting priority -100;\niifname up1 ip daddr {site} tcp dport 443 dnat to 93.184.215.2:8443\n}}\n}}\n")
    sh("ip", "-n", S, "route", "add", site + "/32", "via", "93.184.215.2")
    sh("chown", "-R", USER, root / "models", root / "official-candidate", root / "work", root / "cache", root / "diagnostics")
    ids = ("setpriv", "--reuid", USER, "--regid", USER, "--init-groups")
    quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    spawn(C, OTHER_CPU, LOAD, "origin", "-addr", "93.184.215.2:8443", "-cert", work / "o.pem", "-key", work / "o.key", **quiet)
    spawn(S, OTHER_CPU, LOAD, "engine", "-addr", "127.0.0.1:18220", "-token", TOKEN, "-places", os.environ.get("RIG_PLACES", "8"), **quiet)
    log = open(F / "proxy.log", "w")
    args = [*ids, "env", "PYTHONDONTWRITEBYTECODE=1", "PURELINE_RUNTIME_MANIFEST_ID=" + json.loads((rel / "runtime-manifest.json").read_text())["identity"],
            f"PURELINE_TRANSPORT_DIAGNOSTICS_PATH={work}/t.json", f"PURELINE_TRANSPORT_LIFECYCLE_PATH={work}/l.json", f"PURELINE_DEVICES_DB={db}",
            F / "venv/bin/mitmdump", "--mode", "tun:pltun0", "--listen-host", "0.0.0.0", "-q"]
    for o in (f"confdir={work}/certs", f"local_image_filter_config={rel}/production.toml", "flow_detail=0", "connection_strategy=lazy", "ssl_insecure=false",
              "pureline_http3_mode=tcp", "pureline_quic_fast_reject=true", f"ssl_verify_upstream_trusted_ca={work}/o.pem"):
        args += ["--set", o]
    for a in ("device_addon.py", "media_route.py", "modal_addon.py", "video_addon.py", "network_policy.py", "transport_diagnostics_v3.py", "pureline_health.py"):
        args += ["-s", rel / a]
    proxy = spawn(S, PROXY_CPU, *args, stdout=log, stderr=log)
    time.sleep(9)
    assert proxy.poll() is None, (F / "proxy.log").read_text()[-3000:]
    out = open(sys.argv[3], "a")
    for sc in json.loads(pathlib.Path(sys.argv[2]).read_text()):
        c0, k0, t0 = cpu(proxy.pid), cores(), time.time()
        length = sc.pop("length", 40); warm = sc.pop("warm", 10); label = sc.pop("label", "")
        jobs, first = [], 1
        for part in sc["parts"]:
            a = [LOAD, "browse", "-addr", f"{site}:443", "-first", first, "-length", f"{length}s", "-warm", f"{warm}s"]
            for k, v in part.items():
                a += [f"-{k}", v]
            first += part["n"]
            jobs.append(spawn(C, OTHER_CPU, *a, stdout=subprocess.PIPE, text=True))
        time.sleep(warm)
        c1, k1, t1 = cpu(proxy.pid), cores(), time.time()
        time.sleep(length - warm - 1)
        c2, k2, t2 = cpu(proxy.pid), cores(), time.time()
        parts = [json.loads(j.communicate(timeout=90)[0]) for j in jobs]
        busy = {c: round((k2[c][0] - k1[c][0]) / max(1, k2[c][1] - k1[c][1]), 2) for c in k1}
        rss = int(next(l for l in open(f"/proc/{proxy.pid}/status") if l.startswith("VmRSS")).split()[1]) // 1024
        row = {"label": label, "proxy_core": round((c2 - c1) / (t2 - t1), 2), "cores": busy, "rss_mb": rss, "parts": parts,
               "env": {k: v for k, v in os.environ.items() if k.startswith("RIG_")}}
        out.write(json.dumps(row) + "\n"); out.flush(); print(json.dumps(row), flush=True)
        time.sleep(3)


try:
    main()
finally:
    for p in reversed(running):
        p.send_signal(signal.SIGTERM)
    time.sleep(2)
    for ns in (S, C):
        for pid in subprocess.run(["ip", "netns", "pids", ns], capture_output=True, text=True).stdout.split():
            subprocess.run(["kill", "-9", pid])
        subprocess.run(["ip", "netns", "del", ns])
