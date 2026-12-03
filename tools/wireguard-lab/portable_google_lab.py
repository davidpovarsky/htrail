#!/usr/bin/env python3
"""Owned Google Cloud lab: unchanged product runtime, real loopback WireGuard.

Only fixed public browser targets and frozen public fixtures may use this
loopback listener. It neither exposes a public proxy nor changes production.
"""
from __future__ import annotations
import argparse, asyncio, fcntl, hashlib, importlib, json, logging, os
from pathlib import Path
import signal, subprocess, sys, time, tomllib

def save(path, data):
    temp = path.with_suffix(path.suffix + ".pending")
    temp.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
    temp.replace(path)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def identity(pid):
    p = Path("/proc") / str(pid) / "stat"
    if not p.exists(): return None
    s = p.read_text()
    return s[s.rfind(")")+2:].split()[19]

async def serve(args):
    root, runtime, output = args.repo.resolve(strict=True), args.runtime.resolve(strict=True), args.output.resolve(strict=True)
    private = output / "private"
    private.mkdir(mode=0o700, exist_ok=False)
    lock = (output / "owner.lock").open("x")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    base = runtime / "portable-smoke-20261201-01/config.toml"
    original = base.read_text()
    config = original.replace("[diagnostics]\nenabled = false", "[diagnostics]\nenabled = true")
    config = config.replace(str(runtime / "portable-smoke-20261201-01/disabled-diagnostics"), str(output / "diagnostics"))
    config = config.replace(str(runtime / "portable-smoke-20261201-01/unused.sqlite3"), str(output / "unused.sqlite3"))
    before, after = tomllib.loads(original), tomllib.loads(config)
    expected = json.loads(json.dumps(before))
    expected["diagnostics"].update(enabled=True, directory=str(output / "diagnostics"))
    expected["cache"]["sqlite_path"] = str(output / "unused.sqlite3")
    if after != expected: raise RuntimeError("unreviewed-config-change")
    (output / "config.toml").write_text(config)
    package = root / "tools/filter-quality"
    transport = root / "deploy/pureline-wireguard-20261128"
    files = {str(p.relative_to(root)): digest(p) for d in [package/"downstream", transport] for p in sorted(d.glob("*.py"))}
    files["tools/filter-quality/runtime-contract.json"] = digest(package/"runtime-contract.json")
    files["tools/filter-quality/runtime_contract.py"] = digest(package/"runtime_contract.py")
    manifest = hashlib.sha256(json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    save(output/"manifest.json", {"source":args.source,"files":files,"identity":manifest,
        "config_sha256":digest(output/"config.toml"),"harness_sha256":digest(Path(__file__)),
        "scope":"real WireGuard over Google loopback UDP; Mac browser via scoped SSH forwarding; not physical iPad"})
    os.environ.update(PURELINE_RUNTIME_ROOT=str(runtime),
        PURELINE_CLASSIFIER_SOURCE=str(args.classifier_source.resolve(strict=True)),
        LOCAL_IMAGE_FILTER_CONFIG=str(output/"config.toml"),PURELINE_RUNTIME_MANIFEST_ID=manifest,
        PURELINE_HTTP3_MODE="tcp",PURELINE_TRANSPORT_DIAGNOSTICS_PATH=str(output/"transport.json"),
        PURELINE_TRANSPORT_LIFECYCLE_PATH=str(output/"transport-lifecycle.json"))
    native_site = str(args.native_site.resolve(strict=True))
    sys.path[:0] = [native_site,str(package),str(transport)]
    os.environ["PYTHONPATH"] = native_site
    from downstream.pureline_addon_candidate import PurelineVerifiedFilter
    from pureline_health import PurelineHealth, pool_ready
    from network_policy import PurelineNetworkPolicy
    from wireguard_lifecycle import PurelineWireGuardLifecycle
    from transport_diagnostics_v3 import TransportDiagnostics
    from mitmproxy import options
    from mitmproxy.tools.dump import DumpMaster
    import mitmproxy_rs
    # The native WireGuard startup's INFO event contains a secret configuration.
    # Suppress that one logger, not failure/category diagnostics.
    logging.getLogger("mitmproxy.proxy.mode_servers").setLevel(logging.WARNING)
    seen_pids = {}
    failure_rows, retained = [], {}
    observed_rows = []
    retained_bytes = 0
    class PublicInputProbe:
        def response(self, flow):
            nonlocal retained_bytes
            body = flow.response.raw_content if flow.response is not None else None
            if isinstance(body, bytes) and 0 < len(body) <= 4194304 and len(retained) < 16 and retained_bytes+len(body) <= 16777216:
                retained[flow.id] = (body, flow.response.headers.get("content-type","").split(";")[0].lower(),
                                    flow.response.headers.get("content-encoding","").lower())
                retained_bytes += len(body)
        def error(self, flow):
            nonlocal retained_bytes
            old=retained.pop(flow.id,None)
            if old: retained_bytes-=len(old[0])
    class PublicResultProbe:
        def response(self, flow):
            nonlocal retained_bytes
            original = retained.pop(flow.id,None)
            if original: retained_bytes -= len(original[0])
            reason = flow.response.headers.get("x-local-image-filter-reason") if flow.response else None
            if original and flow.response is not None:
                body, mime, encoding = original
                source_hash = hashlib.sha256(body).hexdigest()
                if source_hash in args.observe_input_sha256 and len(observed_rows) < 32:
                    response = flow.response
                    observed_rows.append({
                        "input_sha256": source_hash, "input_bytes": len(body), "input_mime": mime,
                        "input_encoding": encoding, "at": time.time(),
                        "output_sha256": hashlib.sha256(response.raw_content or b"").hexdigest(),
                        "output_bytes": len(response.raw_content or b""),
                        "output_mime": response.headers.get("content-type"),
                        "output_encoding": response.headers.get("content-encoding"),
                        "action": response.headers.get("x-local-image-filter"), "reason": reason,
                        "presentation": response.headers.get("x-local-image-filter-presentation"),
                    })
                    save(output/"observed-inputs.json", observed_rows)
            if reason in {"worker-failure","inspection-timeout","decode-failure","model-failure","inspection-queue-full"}:
                row = {"reason":reason, "category":flow.metadata.get("pureline_worker_failure_category"),
                       "phase":flow.metadata.get("pureline_terminal_phase"),
                       "elapsed_ms":flow.metadata.get("pureline_inspection_ms"),
                       "at":time.time(), "saved_public_input":False}
                if original:
                    body,mime,encoding=original
                    row.update(input_sha256=hashlib.sha256(body).hexdigest(),input_bytes=len(body))
                    if len(failure_rows)<8 and mime.startswith(("image/","application/octet-stream")) and encoding in {"","gzip","deflate","br"}:
                        fixture=output/"failed-public-inputs"
                        fixture.mkdir(exist_ok=True)
                        path=fixture/(row["input_sha256"]+".bin")
                        if not path.exists(): path.write_bytes(body)
                        row.update(saved_public_input=True,mime=mime,encoding=encoding)
                failure_rows.append(row)
                save(output/"failures.json",failure_rows)
    opts=options.Options(listen_host="127.0.0.1",listen_port=args.wg_port,
        mode=["wireguard:"+str(private/"wireguard.json")+"@127.0.0.1:"+str(args.wg_port)],
        confdir=str(private/"mitm"),ssl_insecure=False)
    master=DumpMaster(opts,with_termlog=False,with_dumper=False)
    addon=PurelineVerifiedFilter()
    master.addons.add(PublicInputProbe(), addon, PurelineNetworkPolicy(),
                      PurelineHealth(), TransportDiagnostics(), PublicResultProbe(), PurelineWireGuardLifecycle())
    opts.update(pureline_http3_mode="tcp",connection_strategy="lazy")
    task=asyncio.create_task(master.run())
    proxy=None
    started=time.monotonic()
    reason="duration"
    try:
        deadline=time.monotonic()+60
        while not pool_ready(addon):
            if task.done(): await task; raise RuntimeError("proxy-stopped-before-ready")
            if time.monotonic()>deadline: raise RuntimeError("worker-readiness-deadline")
            await asyncio.sleep(.1)
        keys=json.loads((private/"wireguard.json").read_text())
        client={"private_key":keys["client_key"],"public_key":mitmproxy_rs.wireguard.pubkey(keys["server_key"]),
                "endpoint":"127.0.0.1:"+str(args.wg_port),"address":"10.0.0.1","dns":"10.0.0.53","mtu":1380}
        clientpath=private/"client.json"
        clientpath.write_text(json.dumps(client))
        clientpath.chmod(0o600)
        del keys,client
        (output/"public-ca.pem").write_bytes((private/"mitm/mitmproxy-ca-cert.pem").read_bytes())
        with (private/"client.log").open("wb") as log:
            proxy=await asyncio.create_subprocess_exec(str(args.proxy),"-config",str(clientpath),"-listen",
                "127.0.0.1:"+str(args.proxy_port),stdout=log,stderr=log,start_new_session=True)
        save(output/"ready.json",{"ready":True,"source":args.source,"runtime_manifest":manifest,
             "proxy_port":args.proxy_port,"wg_port":args.wg_port,"pid":os.getpid(),"start_ticks":identity(os.getpid()),
             "proxy_pid":proxy.pid,"public_ca_sha256":digest(output/"public-ca.pem"),"at":time.time()})
        while time.monotonic()-started<args.seconds and not (output/"stop.request").exists():
            if task.done(): await task;raise RuntimeError("proxy-stopped")
            if proxy.returncode is not None:raise RuntimeError("wireguard-client-stopped")
            for worker in addon.pool.workers:
                if worker.process:
                    seen_pids[worker.process.pid]=identity(worker.process.pid)
            save(output/"live.json",{"at":time.time(),"ready":pool_ready(addon),
                "counts":dict(addon._counts),"pool":dict(addon.pool.metrics),
                "header_reserved":len(addon.reserved_images),"active_inspections":len(addon.active_inspections),
                "failure_count":len(failure_rows),"public_probe_retained_bytes":retained_bytes})
            await asyncio.sleep(1)
        if (output/"stop.request").exists(): reason="requested"
    finally:
        if proxy and proxy.returncode is None:
            proxy.terminate()
            try: await asyncio.wait_for(proxy.wait(),5)
            except asyncio.TimeoutError:proxy.kill();await proxy.wait()
        master.shutdown()
        try: await asyncio.wait_for(task,15)
        except asyncio.TimeoutError:
            reason="shutdown-timeout"
            if addon.pool: await addon.pool.close()
            task.cancel();await asyncio.gather(task,return_exceptions=True)
        terminal={"source":args.source,"runtime_manifest":manifest,"stop_reason":reason,
            "elapsed_seconds":time.monotonic()-started,
            "pool_closed":bool(addon.pool and addon.pool.closed),
            "counts":dict(addon._counts),"pool":dict(addon.pool.metrics) if addon.pool else {},
            "worker_pids":seen_pids,
            "survivors":[pid for pid,start in seen_pids.items() if start is not None and identity(pid)==start],
            "proxy_returncode":proxy.returncode if proxy else None,"failure_count":len(failure_rows)}
        save(output/"terminal.json",terminal)
        lock.close()

def main():
    p=argparse.ArgumentParser()
    for name in ("repo","runtime","output","proxy"): p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--source",required=True)
    p.add_argument("--classifier-source",type=Path,required=True)
    p.add_argument("--native-site",type=Path,required=True)
    p.add_argument("--observe-input-sha256",action="append",default=[])
    p.add_argument("--seconds",type=int,default=900)
    p.add_argument("--wg-port",type=int,default=18961)
    p.add_argument("--proxy-port",type=int,default=18960)
    a=p.parse_args()
    if not 1<=a.seconds<=3900 or not 1024<a.wg_port<65536 or not 1024<a.proxy_port<65536:
        raise SystemExit("invalid-lab-limits")
    if len(a.observe_input_sha256)>8 or any(len(x)!=64 or any(c not in "0123456789abcdef" for c in x) for x in a.observe_input_sha256):
        raise SystemExit("invalid-public-observer-digests")
    asyncio.run(serve(a))
if __name__=="__main__":main()
