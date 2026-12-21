#!/usr/bin/env python3
"""Build/run an isolated native WKWebView harness over the existing pinned SSH hop.

Build and local controls do not contact the filtering lab. Browsing requires an
explicit ready manifest and caller-provided public CA; schedule its inference
load with the root acceptance owner first.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import tempfile


MAC_ROOT = "/Users/m1/builds/pureline-network-protocols-20261128/webkit-lab"


def ssh_python(source: str, *, timeout: int = 60) -> dict:
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "scaleway-mac", "python3", "-"],
        input=source, capture_output=True, text=True, timeout=timeout,
    )
    if result.returncode:
        raise RuntimeError(f"mac_script_failed_{result.returncode}")
    return json.loads(result.stdout)


def transfer(source: pathlib.Path, name: str) -> None:
    subprocess.run(
        ["scp", "-q", "-o", "BatchMode=yes", str(source), f"scaleway-mac:{MAC_ROOT}/{name}"],
        check=True, timeout=30,
    )


def build(tag: str) -> dict:
    source = pathlib.Path(__file__).resolve().parent
    ssh_python(f"""import pathlib,json
r=pathlib.Path({MAC_ROOT!r});r.mkdir(parents=True,exist_ok=True);r.chmod(0o700)
(r/'PurelineWebKitLab.app/Contents/MacOS').mkdir(parents=True,exist_ok=True)
print(json.dumps({{'ready':True}}))
""")
    for name in ["WebKitLab.swift", "Info.plist", "WebAudit.js", "OfflineControls.js", "offline_fixture.py", "check_web_audit.cjs"]:
        transfer(source / name, name)
    return ssh_python(f"""import pathlib,subprocess,json,hashlib,shutil,time
r=pathlib.Path({MAC_ROOT!r});dest=r/'PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab'
cache=pathlib.Path('/Users/m1/caches/DerivedData/PurelineNetworkWebKit20261128/ModuleCache');cache.mkdir(parents=True,exist_ok=True)
snapshot=r/'source-snapshots'/{tag!r};snapshot.mkdir(parents=True,exist_ok=False)
for name in ['WebKitLab.swift','Info.plist','WebAudit.js','OfflineControls.js','offline_fixture.py','check_web_audit.cjs']:shutil.copyfile(r/name,snapshot/name)
disk=subprocess.check_output(['df','-k','/System/Volumes/Data'],text=True).strip()
shutil.copyfile(r/'Info.plist',r/'PurelineWebKitLab.app/Contents/Info.plist')
resources=r/'PurelineWebKitLab.app/Contents/Resources';resources.mkdir(exist_ok=True)
for name in ['WebAudit.js','OfflineControls.js']:shutil.copyfile(r/name,resources/name)
started=time.monotonic()
cmd=['xcrun','swiftc','-swift-version','5','-O','-module-cache-path',str(cache),'-framework','AppKit','-framework','WebKit','-framework','Network','-framework','Security','-framework','CryptoKit',str(r/'WebKitLab.swift'),'-o',str(dest)]
p=subprocess.run(cmd,text=True,capture_output=True,timeout=90)
(r/{('build-' + tag + '.log')!r}).write_text(p.stdout+p.stderr)
sign=None;verify=None
if p.returncode==0:
 s=subprocess.run(['codesign','--force','--sign','-',str(r/'PurelineWebKitLab.app')],text=True,capture_output=True,timeout=15);sign=s.returncode
 if sign==0:verify=subprocess.run(['codesign','--verify','--deep','--strict',str(r/'PurelineWebKitLab.app')],capture_output=True,timeout=15).returncode
node=shutil.which('node') or '/opt/homebrew/bin/node'
control=subprocess.run([node,str(r/'check_web_audit.cjs')],cwd=r,text=True,capture_output=True,timeout=15)
(r/{('source-controls-' + tag + '.json')!r}).write_text(control.stdout)
parsed=json.loads(control.stdout) if control.returncode==0 else {{}}
bundled={{name:hashlib.sha256((resources/name).read_bytes()).hexdigest() for name in ['WebAudit.js','OfflineControls.js']}}
source_hashes={{name:hashlib.sha256((snapshot/name).read_bytes()).hexdigest() for name in ['WebKitLab.swift','Info.plist','WebAudit.js','OfflineControls.js','offline_fixture.py','check_web_audit.cjs']}}
result={{'schema':1,'compile_exit':p.returncode,'ad_hoc_signature_exit':sign,'signature_verification_exit':verify,'source_controls_exit':control.returncode,'source_controls_count':parsed.get('count'),'source_controls_passed':parsed.get('passed'),'bundled_script_sha256':bundled,'snapshot_source_sha256':source_hashes,'bundled_scripts_match':all(bundled[n]==source_hashes[n] for n in bundled),'elapsed_s':time.monotonic()-started,'sdk':subprocess.check_output(['xcrun','--sdk','macosx','--show-sdk-version'],text=True).strip(),'source_sha256':hashlib.sha256((r/'WebKitLab.swift').read_bytes()).hexdigest(),'plist_sha256':hashlib.sha256((r/'Info.plist').read_bytes()).hexdigest(),'audit_script_sha256':hashlib.sha256((r/'WebAudit.js').read_bytes()).hexdigest(),'disk':disk,'error_excerpt':(p.stdout+p.stderr)[-10000:] if p.returncode else None}}
(r/{('build-' + tag + '-receipt.json')!r}).write_text(json.dumps(result,indent=2)+'\\n')
print(json.dumps(result))
""", timeout=120)


def trust_fixtures() -> None:
    # New in-memory keys only; transfer public test certificates, never key files.
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

    now = dt.datetime.now(dt.timezone.utc)
    keys = [rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2)]
    roots = []
    for index, key in enumerate(keys):
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Pureline WebKit isolated control {index}")])
        root = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=2))
                .not_valid_after(now + dt.timedelta(days=3)).add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
                .sign(key, hashes.SHA256()))
        roots.append(root)
    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    def leaf(start: dt.datetime, end: dt.datetime) -> bytes:
        cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pureline.test")]))
                .issuer_name(roots[0].subject).public_key(leaf_key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(start).not_valid_after(end).add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("pureline.test")]), critical=False)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                .sign(keys[0], hashes.SHA256()))
        return cert.public_bytes(serialization.Encoding.DER)
    public = {
        "trust-root.der": roots[0].public_bytes(serialization.Encoding.DER),
        "trust-other-root.der": roots[1].public_bytes(serialization.Encoding.DER),
        "trust-valid.der": leaf(now - dt.timedelta(hours=1), now + dt.timedelta(days=1)),
        "trust-expired.der": leaf(now - dt.timedelta(days=2), now - dt.timedelta(days=1)),
        "trust-future.der": leaf(now + dt.timedelta(days=1), now + dt.timedelta(days=2)),
    }
    plan = []
    for label, cert, root, host, expected in [
        ("valid", "trust-valid.der", "trust-root.der", "pureline.test", True),
        ("wrong_hostname", "trust-valid.der", "trust-root.der", "wrong.pureline.test", False),
        ("expired", "trust-expired.der", "trust-root.der", "pureline.test", False),
        ("not_yet_valid", "trust-future.der", "trust-root.der", "pureline.test", False),
        ("untrusted_root", "trust-valid.der", "trust-other-root.der", "pureline.test", False),
    ]:
        plan.append({"label": label, "leaf": f"{MAC_ROOT}/{cert}", "anchor": f"{MAC_ROOT}/{root}", "hostname": host, "expected": expected})
    with tempfile.TemporaryDirectory(prefix="pureline-webkit-public-controls-") as temp:
        for name, data in public.items():
            path = pathlib.Path(temp) / name
            path.write_bytes(data)
            transfer(path, name)
        path = pathlib.Path(temp) / "trust-plan.json"
        path.write_text(json.dumps(plan))
        transfer(path, path.name)


def run(mode: str, args: argparse.Namespace, *, health_case: str | None = None) -> dict:
    case_suffix = f"{health_case}-" if health_case else ""
    receipt_name = f"{mode}-{case_suffix}{args.tag}.json"
    if mode == "trust":
        extra = ["--trust-plan", f"{MAC_ROOT}/trust-plan.json"]
    elif mode == "proxy-negative":
        extra = ["--proxy-port", "18698", "--timeout", "10"]
        check = ssh_python("import socket,json\ns=socket.socket();s.settimeout(1);c=s.connect_ex(('127.0.0.1',18698));s.close();print(json.dumps({'closed':c!=0}))\n")
        if not check["closed"]:
            raise RuntimeError("negative_proxy_port_is_in_use")
    elif mode in {"origin-negative", "stale-navigation"}:
        extra = ["--timeout", "10"]
        check = ssh_python("import socket,json\ns=socket.socket();s.settimeout(1);c=s.connect_ex(('127.0.0.1',18699));s.close();print(json.dumps({'closed':c!=0}))\n")
        if not check["closed"]:
            raise RuntimeError("negative_origin_port_is_in_use")
    elif mode == "proxy-health-control":
        extra = ["--proxy-port", "18696", "--timeout", "10"]
    elif mode == "health-control":
        extra = ["--health-case", health_case or "valid", "--timeout", "10"]
    elif mode in {"gallery-version-control", "document-token-control", "navigation-replacement-control"}:
        extra = ["--timeout", "20"]
    elif mode in {"gallery-control", "gallery-limit-control"}:
        extra = ["--timeout", "20", "--gallery-timeout", str(args.gallery_timeout)]
    elif mode == "browse":
        extra = ["--comparison", args.comparison, "--tests", args.tests, "--repeats", str(args.repeats),
                 "--timeout", str(args.timeout), "--gallery-timeout", str(args.gallery_timeout)]
        if args.comparison == "direct":
            if args.ca or args.manifest:
                raise ValueError("direct baseline must use normal system trust without a lab identity")
        else:
            if not args.ca or not args.manifest:
                raise ValueError("WireGuard comparison requires --ca and --manifest after acceptance-owner handoff")
            raw = pathlib.Path(args.ca).read_bytes()
            if len(raw) > 16384 or b"PRIVATE KEY" in raw:
                raise ValueError("only a bounded public CA certificate may be transferred")
            transfer(pathlib.Path(args.ca), "filter-public-ca.pem")
            extra += ["--ca", f"{MAC_ROOT}/filter-public-ca.pem", "--manifest", args.manifest,
                      "--proxy-port", str(args.proxy_port)]
    else:
        extra = []
    command = [f"{MAC_ROOT}/PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab", "--mode", mode, "--receipt", f"{MAC_ROOT}/{receipt_name}", *extra]
    limit = (args.timeout + args.gallery_timeout + 20) * len(args.tests.split(",")) * args.repeats + 60 if mode == "browse" else max(60, args.gallery_timeout + 30) if mode in {"gallery-control", "gallery-limit-control"} else 60
    fixture_needed = mode in {"proxy-health-control", "health-control", "gallery-version-control", "navigation-replacement-control"}
    admitted = bool(getattr(args, 'admission_phase', None) or getattr(args, 'admission_token', None))
    helper = ''
    spawn = 'process=subprocess.Popen(' + repr(command) + ',stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)'
    extra_identity = '{}'
    term = 'os.killpg(process.pid,signal.SIGTERM)'
    kill = 'os.killpg(process.pid,signal.SIGKILL)'
    terminal = "try:os.kill(process.pid,0);result['owned_process_reaped']=False\nexcept ProcessLookupError:result['owned_process_reaped']=True"
    if admitted:
        if mode != 'browse' or args.comparison != 'wireguard_full_cold' or not args.admission_phase or not args.admission_token:
            raise ValueError('explicit admitted browser mode required')
        helper = (pathlib.Path(__file__).resolve().parent.parent / 'mac_transport_control.py').read_text() + '\n'
        spawn = 'process,admission_identity=start_browser(' + repr(command) + ',' + repr(args.admission_phase) + ',' + repr(args.admission_token) + ')'
        extra_identity = "{'identity':admission_identity,'admission_phase':" + repr(args.admission_phase) + ",'admission_token':" + repr(args.admission_token) + '}'
        term = 'signal_owned(admission_identity,signal.SIGTERM,whole_group=True)'
        kill = 'signal_owned(admission_identity,signal.SIGKILL,whole_group=True)'
        terminal = "result['owned_process_reaped']=not matches(admission_identity)"
    return ssh_python(helper + f"""import subprocess,pathlib,json,sys,time,datetime,socket,os,signal
r=pathlib.Path({MAC_ROOT!r});receipt=r/{receipt_name!r}
assert not receipt.exists(), 'receipt_tag_already_exists'
sys.path.insert(0,str(r));from offline_fixture import context
started=datetime.datetime.now(datetime.timezone.utc).isoformat()
fixture=None
process=None
with context({fixture_needed!r},{(health_case or 'valid')!r},{(mode == 'proxy-health-control')!r}) as fixture:
 try:
  {spawn}
  start_path=r/{('process-start-' + receipt_name)!r}
  start_path.write_text(json.dumps({{'pid':process.pid,'process_group':os.getpgid(process.pid),'command':{command!r},'started_utc':started,**{extra_identity}}})+'\\n')
  start_path.chmod(0o600)
  stdout,stderr=process.communicate(timeout={limit})
  summary='\\n'.join(line for line in stdout.splitlines() if line.startswith('webkit_lab_complete '))[-300:]
  result={{'exit':process.returncode,'pid':process.pid,'receipt':json.loads(receipt.read_text()) if receipt.exists() else None,'stdout_summary':summary,'discarded_framework_stderr_bytes':len(stderr.encode())}}
 except subprocess.TimeoutExpired:
  {kill};stdout,stderr=process.communicate(timeout=5)
  result={{'exit':124,'pid':process.pid,'receipt':json.loads(receipt.read_text()) if receipt.exists() else None,'failure':'harness_process_timeout','discarded_framework_stderr_bytes':len(stderr.encode())}}
 finally:
  if process is not None and process.poll() is None:
   if os.getpgid(process.pid)!=process.pid:raise RuntimeError('owned_webkit_process_group_changed')
   {term}
   try:process.communicate(timeout=5)
   except subprocess.TimeoutExpired:
    {kill};process.communicate(timeout=5)
result['started_utc']=started;result['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
{terminal}
if fixture is not None:
 result['fixture_counts']=fixture.snapshot()
 sock=socket.socket();sock.settimeout(0.5);result['owned_fixture_port_closed']=sock.connect_ex(('127.0.0.1',fixture.port))!=0;sock.close()
 if {mode!r}=='proxy-health-control':
  result['proxy_path_proved']=result['fixture_counts']['proxy_connect']>0 and result['fixture_counts']['proxy_get']>0 and result['fixture_counts']['health']>0
  if not result['proxy_path_proved']:result['exit']=1
 if {mode!r} in ['proxy-negative','stale-navigation'] and result['fixture_counts']['other']!=0:
  result['fixture_direct_fallback_detected']=True
  result['exit']=1
(r/{('process-' + receipt_name)!r}).write_text(json.dumps(result,indent=2)+'\\n')
print(json.dumps(result))
""", timeout=limit + 20)



def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--action", choices=["build", "controls", "browse"], required=True)
    p.add_argument("--output", type=pathlib.Path, required=True)
    p.add_argument("--tag", default="candidate")
    p.add_argument("--ca")
    p.add_argument("--manifest")
    p.add_argument("--admission-phase")
    p.add_argument("--admission-token")
    p.add_argument("--comparison", choices=["direct", "wireguard_no_inference", "wireguard_full_cold", "wireguard_full_warm"])
    p.add_argument("--cache-receipt", type=pathlib.Path)
    p.add_argument("--proxy-port", type=int, default=18720)
    p.add_argument("--tests", default="example,neverssl,google_search,google_images,google_images_query,wikipedia,commons,nature")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--timeout", type=int, default=50)
    p.add_argument("--gallery-timeout", type=int, default=120)
    p.add_argument("--control-modes", default="trust,comparison-controls,offline,image-audit-control,gallery-control,gallery-limit-control,gallery-version-control,document-token-control,navigation-replacement-control,proxy-health-control,proxy-negative,origin-negative,stale-navigation,health-control")
    p.add_argument("--health-cases", default="valid,wrong_nonce,wrong_manifest,not_ready,stale,future,wrong_schema,boolean_schema,number_ready,boolean_timestamp,oversized,http_error")
    args = p.parse_args()
    if not args.tag.isalnum() or len(args.tag) > 40:
        p.error("tag must contain 1–40 alphanumeric characters")
    if args.action == "build":
        result = build(args.tag)
        passed = result["compile_exit"] == 0 and result["ad_hoc_signature_exit"] == 0 and result["signature_verification_exit"] == 0 and result["bundled_scripts_match"] and result["source_controls_count"] == 22 and result["source_controls_passed"]
    elif args.action == "controls":
        modes = args.control_modes.split(",")
        allowed = {"trust", "comparison-controls", "offline", "image-audit-control", "gallery-control", "gallery-limit-control", "gallery-version-control", "document-token-control", "navigation-replacement-control", "proxy-negative", "origin-negative", "stale-navigation", "proxy-health-control", "health-control"}
        if not modes or not set(modes).issubset(allowed) or len(modes) != len(set(modes)):
            p.error("invalid or repeated local control modes")
        if "trust" in modes: trust_fixtures()
        rows = {}
        for mode in modes:
            cases = args.health_cases.split(",") if mode == "health-control" else [None]
            for case in cases:
                name = mode if case is None else mode + "-" + case
                rows[name] = run(mode, args, health_case=case)
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps({"schema": 2, "complete": False, "passed": False, "controls": rows}, indent=2) + "\n")
        passed = all(value["exit"] == 0 and (value.get("receipt") or {}).get("passed") and value.get("owned_process_reaped") and value.get("owned_fixture_port_closed", True) for value in rows.values())
        result = {"schema": 2, "complete": True, "passed": passed, "controls": rows}
    else:
        if args.comparison is None:
            p.error("browse requires an explicit --comparison")
        cache_evidence = None
        if args.comparison in {"wireguard_full_cold", "wireguard_full_warm"}:
            if not args.cache_receipt or "," in args.tests:
                p.error("each full-filter target requires its own --cache-receipt and single test label")
            raw = args.cache_receipt.read_bytes()
            if len(raw) > 32768:
                p.error("cache evidence exceeds its bound")
            proof = json.loads(raw)
            expected_kind = "empty-filter-cache" if args.comparison == "wireguard_full_cold" else "retained-filter-cache"
            if not (type(proof.get("schema")) is int and proof["schema"] == 1 and proof.get("kind") == expected_kind
                    and proof.get("runtime_manifest") == args.manifest and proof.get("target") == args.tests):
                p.error("cache evidence must match comparison, runtime and target")
            if expected_kind == "empty-filter-cache" and not (type(proof.get("sqlite_rows")) is int and proof["sqlite_rows"] == 0 and proof.get("workers_started_fresh") is True):
                p.error("cold comparison requires empty persistent cache and freshly started worker caches")
            cache_evidence = {"path": str(args.cache_receipt), "sha256": hashlib.sha256(raw).hexdigest(), "proof": proof}
        result = run("browse", args)
        result["comparison"] = args.comparison
        result["cache_evidence"] = cache_evidence
        passed = result["exit"] == 0 and (result.get("receipt") or {}).get("passed") is True
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    args.output.chmod(0o600)
    print(json.dumps({"action": args.action, "passed": bool(passed), "receipt": str(args.output)}))
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()

