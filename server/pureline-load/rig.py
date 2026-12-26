"""An isolated copy of the Pureline proxy with many simulated devices. Needs root, Linux.

Run: unshare -m python3 -B rig.py FOLDER SCENARIOS.json RESULTS.jsonl
Everything lives in two network namespaces and a private /srv, and is removed at the end.
The proxy (release, add-ons, order, kernel WireGuard entrance) and the relay are the real ones.
Websites and the engine are stand-ins, so no GPU is used and nothing leaves this machine.

RIG_PARTS=N runs N proxy processes, RIG_PROXY_CPUS names a core for each. RIG_CHECK=1 checks, before
the scenarios, that every device is filtered by its own part and that parts do not disturb each other.
"""
import concurrent.futures, hashlib, json, os, pathlib, shutil, signal, subprocess, sys, time

F = pathlib.Path(sys.argv[1]).resolve()
REL = next((F / "release").iterdir())
S, C = "plload-s", "plload-c"
SERVER, ORIGIN = "93.184.215.1", "93.184.215.14"
USER = os.environ["RIG_USER"]
WG, LOAD = F / "wgpkg/usr/bin/wg", F / "load"
DEVICES = int(os.environ.get("RIG_DEVICES", "120"))
PARTS = int(os.environ.get("RIG_PARTS", "1"))
PROXY_CPUS = os.environ.get("RIG_PROXY_CPUS", "0,1").split(",")  # separate physical cores: see lscpu -e
OTHER_CPU = os.environ.get("RIG_OTHER_CPUS", "2,3")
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


def ours():  # seconds of processor time used by everything in the two namespaces
    total = 0
    for ns in (S, C):
        for pid in sh("ip", "netns", "pids", ns).split():
            try:
                total += cpu(pid)
            except OSError:
                pass
    return total


def cores():
    out = {}
    for line in open("/proc/stat"):
        if line.startswith("cpu") and line[3].isdigit():
            v = list(map(int, line.split()[1:9]))
            out[line.split()[0]] = (sum(v) - v[3] - v[4], sum(v))
    return out


def check(proxies, start, root, reg, links):
    """Stops with an error at the first thing that is not as it must be."""
    sys.path.insert(0, str(F / "stand_in"))
    from modal import hidden
    ca, plain = root / "work/certs/mitmproxy-ca-cert.pem", root / "work/o.pem"
    none, blocked, passed = DEVICES - 1, DEVICES, []

    def get(i, path, trust=ca, seconds=15, source=None, via=None):
        out = root / f"work/get-{i}-{time.monotonic_ns()}"
        done = subprocess.run(["ip", "netns", "exec", C, "curl", "-s", "--interface", source or links[i - 1][2], "--cacert", str(trust),
                               "--resolve", f"www.site.test:443:{ORIGIN}", "-m", str(seconds), "-o", str(out), "-w", "%header{x-local-image-filter}",
                               "-H", "Sec-Fetch-Dest: image", f"https://www.site.test{path}"], capture_output=True, text=True)
        data = out.read_bytes() if out.exists() else b""
        out.unlink(missing_ok=True)
        return done.stdout, data, done.returncode

    def must(name, truth):
        assert truth, "FAILED: " + name
        passed.append(name)

    filtered = list(range(1, DEVICES - 1))

    def right(i, tag):
        """This device's own picture: judged, hidden when it must be, otherwise untouched."""
        original = get(none, f"/img/{tag}/{i}", plain)[1]
        verdict, body, _ = get(i, f"/img/{tag}/{i}")
        return bool(original) and verdict == ("blur" if hidden(original) else "allow") and (body != original) == hidden(original)

    def everybody(tag, devices=filtered):
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            return {i: ok for i, ok in zip(devices, pool.map(lambda i: right(i, tag), devices))}

    def seen(n):  # pictures judged by this part, from its own summary file
        path = root / f"diagnostics/transport-summary{n or ''}.json"
        data = json.loads(path.read_text()) if path.exists() else {}
        return data.get("image_allow", 0) + data.get("image_blur", 0)

    first = [(i, get(i, "/img/first/1", t, 5)) for i, t in ((1, ca), (2, ca), (none, plain))]
    must("one picture each: " + str([(i, v, len(b), code) for i, (v, b, code) in first]), all(code == 0 for _, (_, _, code) in first))
    must("every device filtered", all(everybody("a").values()))
    must("no filtering: encryption not opened", get(none, "/", plain)[2] == 0 and get(none, "/", ca)[2] != 0)
    must("filtering: encryption opened", get(1, "/", plain)[2] != 0)
    must("blocked gets nothing", get(blocked, "/", ca, 4)[2] != 0 and get(blocked, "/", plain, 4)[2] != 0)
    for n in range(PARTS):  # 50 pictures make a part write its summary
        mine = [i for i in filtered if (i % 16) % PARTS == n]
        before = [seen(k) for k in range(PARTS)]
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda k: get(mine[k % len(mine)], f"/img/share{n}/{k}"), range(110)))
        after = [seen(k) for k in range(PARTS)]
        must(f"part {n} alone judged its devices", after[n] - before[n] >= 50 and all(a == b for k, (a, b) in enumerate(zip(after, before)) if k != n))
    # A picture one part judged is known to the others from the disk, without the engine.
    get(1, "/img/known/1"), time.sleep(.5)
    count = lambda: (F / "relay.log").read_text().count('"image_result"')
    before = count()
    must("an answer is shared by all parts", get(2, "/img/known/1")[0] in ("allow", "blur") and count() == before)
    if PARTS > 1:
        gone = PARTS - 1
        proxies[gone].kill(); proxies[gone].wait()
        time.sleep(1)
        states = {i: get(i, "/", ca, 3)[2] == 0 for i in filtered[:16]}
        must("a dead part: only its own devices stop", all(ok == ((i % 16) % PARTS != gone) for i, ok in states.items()))
        lost = next(i for i in filtered if (i % 16) % PARTS == gone)
        must("a dead part: nothing passes unfiltered", get(lost, "/", plain, 3)[2] != 0)
        proxies[gone] = start(gone)
        time.sleep(10)
        must("back after its restart", all(everybody("b").values()))
    reg.set_level(1, "blocked"); time.sleep(2.5)
    must("a new level reaches every part", not any(get(i, "/", ca, 3)[2] == 0 for i in filtered[:8]))
    reg.set_level(1, "high"); time.sleep(2.5)
    must("and back", all(everybody("c").values()))
    bad = [line for line in (F / "relay.log").read_text().splitlines() if "error" in line]
    must("no engine errors", not bad)
    print(json.dumps({"check": passed, "parts": PARTS}), flush=True)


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
    for ns in (S, C):
        sh("ip", "netns", "add", ns); sh("ip", "-n", ns, "link", "set", "lo", "up")
    sh("ip", "-n", S, "link", "add", "up0", "type", "veth", "peer", "name", "up1", "netns", C)
    for ns, dev, a in ((S, "up0", SERVER), (C, "up1", ORIGIN)):
        sh("ip", "-n", ns, "addr", "add", a + "/24", "dev", dev); sh("ip", "-n", ns, "link", "set", dev, "up")
    key = sh(WG, "genkey")
    db = work / "devices.sqlite3"
    reg = Registry(db)
    person = reg.add_person(reg.add_customer(), "a", "high")
    others = {DEVICES - 1: "none", DEVICES: "blocked"}
    others = {i: reg.add_person(reg.add_customer(), level, level) for i, level in others.items()}
    links = []
    for i in range(1, DEVICES + 1):
        priv = sh(WG, "genkey")
        d = reg.enroll(reg.make_code(others.get(i, person)), sh(WG, "pubkey", text=priv), f"d{i}", "ios")
        links.append((i, priv, d["address"]))
    (work / "peers.json").write_text(json.dumps([key, [list(p) for p in reg.peers()]]))
    sh("ip", "netns", "exec", S, sys.executable, "-c", f"""
import sys, json; sys.path.insert(0, {str(rel)!r})
from tunnel import Tunnel, set_up
key, peers = json.load(open({str(work / 'peers.json')!r}))
t = Tunnel('wgpure0', key, 51822, {str(WG)!r}); set_up(t, 'pltun0', {USER!r}, parts={PARTS}); t.sync([tuple(p) for p in peers])""")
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
    env = ("env", "PYTHONDONTWRITEBYTECODE=1", f"PURELINE_PARTS={PARTS}")
    relay_log = open(F / "relay.log", "w")
    spawn(S, OTHER_CPU, *ids, *env, f"PYTHONPATH={F}/stand_in", F / "venv/bin/python", "-B", rel / "modal_relay.py", stdout=relay_log, stderr=relay_log)
    log = open(F / "proxy.log", "w")

    def proxy(n):
        args = [*ids, *env, "PURELINE_RUNTIME_MANIFEST_ID=" + json.loads((rel / "runtime-manifest.json").read_text())["identity"],
                f"PURELINE_PART={n or ''}", f"PURELINE_TRANSPORT_DIAGNOSTICS_PATH={work}/t{n}.json",
                f"PURELINE_TRANSPORT_LIFECYCLE_PATH={work}/l{n}.json", f"PURELINE_DEVICES_DB={db}",
                F / "venv/bin/mitmdump", "--mode", f"tun:pltun{n}", "--listen-host", "0.0.0.0", "-q"]
        for o in (f"confdir={work}/certs", f"local_image_filter_config={rel}/production.toml", "flow_detail=0", "connection_strategy=lazy", "ssl_insecure=false",
                  "pureline_http3_mode=tcp", "pureline_quic_fast_reject=true", f"ssl_verify_upstream_trusted_ca={work}/o.pem"):
            args += ["--set", o]
        for a in ("device_addon.py", "media_route.py", "modal_addon.py", "video_addon.py", "network_policy.py", "transport_diagnostics_v3.py",
                  "pureline_health.py", "wireguard_lifecycle.py"):
            args += ["-s", rel / a]
        return spawn(S, PROXY_CPUS[n % len(PROXY_CPUS)], *args, stdout=log, stderr=log)

    # As on the server, where the certificate exists before any proxy starts.
    sh(*ids, F / "venv/bin/python", "-c", f"from mitmproxy.certs import CertStore; CertStore.from_store({str(work / 'certs')!r}, 'mitmproxy', 2048)")
    time.sleep(2)
    proxies = [proxy(n) for n in range(PARTS)]
    time.sleep(10)
    assert all(p.poll() is None for p in proxies), (F / "proxy.log").read_text()[-3000:]
    if os.environ.get("RIG_CHECK"):
        check(proxies, proxy, root, reg, links)
    out = open(sys.argv[3], "a")
    for sc in json.loads(pathlib.Path(sys.argv[2]).read_text()):
        c0, k0, t0 = [cpu(p.pid) for p in proxies], cores(), time.time()
        length = sc.pop("length", 40); warm = sc.pop("warm", 10); label = sc.pop("label", "")
        jobs, first = [], 1
        for part in sc["parts"]:
            a = [LOAD, "browse", "-addr", f"{site}:443", "-first", first, "-length", f"{length}s", "-warm", f"{warm}s"]
            for k, v in part.items():
                a += [f"-{k}", v]
            first += part["n"]
            jobs.append(spawn(C, OTHER_CPU, *a, stdout=subprocess.PIPE, text=True))
        time.sleep(warm)
        c1, k1, t1, u1 = [cpu(p.pid) for p in proxies], cores(), time.time(), ours()
        time.sleep(length - warm - 1)
        c2, k2, t2, u2 = [cpu(p.pid) for p in proxies], cores(), time.time(), ours()
        parts = [json.loads(j.communicate(timeout=90)[0]) for j in jobs]
        busy = {c: round((k2[c][0] - k1[c][0]) / max(1, k2[c][1] - k1[c][1]), 2) for c in k1}
        rss = [int(next(l for l in open(f"/proc/{p.pid}/status") if l.startswith("VmRSS")).split()[1]) // 1024 for p in proxies]
        # The kernel's own work and other programs on this machine. Far above the other rows
        # means that somebody else was busy here, and the row says nothing.
        rest = sum(k2[c][0] - k1[c][0] for c in k1) / 100 / (t2 - t1) - (u2 - u1) / (t2 - t1)
        row = {"label": label, "not_ours": round(rest, 2), "proxy_core": [round((b - a) / (t2 - t1), 2) for a, b in zip(c1, c2)], "cores": busy, "rss_mb": rss, "parts": parts,
               "env": {k: v for k, v in os.environ.items() if k.startswith("RIG_")}}
        out.write(json.dumps(row) + "\n"); out.flush(); print(json.dumps(row), flush=True)
        time.sleep(3)


try:
    main()
    if os.environ.get("RIG_CHECK"):
        tunnel = pathlib.Path("/srv/pureline-poc/rel/tunnel.py")
        proxies = [p for p in running if any("mitmdump" in str(a) for a in p.args)]
        for p in proxies:
            p.send_signal(signal.SIGINT) if p.poll() is None else None
        for p in proxies:
            p.wait(30)
        states = [json.loads(p.read_text()) for p in sorted(pathlib.Path("/srv/pureline-poc/work").glob("l[0-9]*.json"))]
        assert len(states) == PARTS and all(s["phase"] == "stopped" and s["success"] for s in states), states
        sh("ip", "netns", "exec", S, sys.executable, "-B", tunnel, "down", "--port", 51822, "--user", USER)
        left = [sh("ip", "-n", S, "-o", "link"), sh("ip", "-n", S, "rule"), sh("ip", "netns", "exec", S, "nft", "list", "ruleset"),
                sh("ip", "netns", "exec", S, "iptables", "-S")]
        assert not [w for w in ("wgpure0", "pltun", "pureline_devices", "776", "51822") if any(w in x for x in left)], left
        print('{"check": ["clean shutdown of every part", "network removed"]}')
finally:
    for p in reversed(running):
        p.send_signal(signal.SIGTERM)
    time.sleep(2)
    for ns in (S, C):
        for pid in subprocess.run(["ip", "netns", "pids", ns], capture_output=True, text=True).stdout.split():
            subprocess.run(["kill", "-9", pid])
        subprocess.run(["ip", "netns", "del", ns])
