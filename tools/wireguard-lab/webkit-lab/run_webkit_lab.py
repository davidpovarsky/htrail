#!/usr/bin/env python3
"""Build/run an isolated native WKWebView harness over the existing pinned SSH hop.

Build and local controls do not contact the filtering lab. Browsing requires an
explicit ready manifest and caller-provided public CA; schedule its inference
load with the root acceptance owner first.
"""
from __future__ import annotations

import argparse
import datetime as dt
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


def build() -> dict:
    source = pathlib.Path(__file__).resolve().parent
    ssh_python(f"""import pathlib,json
r=pathlib.Path({MAC_ROOT!r});r.mkdir(parents=True,exist_ok=True);r.chmod(0o700)
(r/'PurelineWebKitLab.app/Contents/MacOS').mkdir(parents=True,exist_ok=True)
print(json.dumps({{'ready':True}}))
""")
    for name in ["WebKitLab.swift", "Info.plist", "WebAudit.js"]:
        transfer(source / name, name)
    return ssh_python(f"""import pathlib,subprocess,json,hashlib,shutil,time
r=pathlib.Path({MAC_ROOT!r});dest=r/'PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab'
cache=pathlib.Path('/Users/m1/caches/DerivedData/PurelineNetworkWebKit20261128/ModuleCache');cache.mkdir(parents=True,exist_ok=True)
disk=subprocess.check_output(['df','-k','/System/Volumes/Data'],text=True).strip()
shutil.copyfile(r/'Info.plist',r/'PurelineWebKitLab.app/Contents/Info.plist')
resources=r/'PurelineWebKitLab.app/Contents/Resources';resources.mkdir(exist_ok=True)
shutil.copyfile(r/'WebAudit.js',resources/'WebAudit.js')
started=time.monotonic()
cmd=['xcrun','swiftc','-swift-version','5','-O','-module-cache-path',str(cache),'-framework','AppKit','-framework','WebKit','-framework','Network','-framework','Security','-framework','CryptoKit',str(r/'WebKitLab.swift'),'-o',str(dest)]
p=subprocess.run(cmd,text=True,capture_output=True,timeout=90)
(r/'build.log').write_text(p.stdout+p.stderr)
sign=None
if p.returncode==0:
 s=subprocess.run(['codesign','--force','--sign','-',str(r/'PurelineWebKitLab.app')],text=True,capture_output=True,timeout=15);sign=s.returncode
result={{'schema':1,'compile_exit':p.returncode,'ad_hoc_signature_exit':sign,'elapsed_s':time.monotonic()-started,'sdk':subprocess.check_output(['xcrun','--sdk','macosx','--show-sdk-version'],text=True).strip(),'source_sha256':hashlib.sha256((r/'WebKitLab.swift').read_bytes()).hexdigest(),'plist_sha256':hashlib.sha256((r/'Info.plist').read_bytes()).hexdigest(),'audit_script_sha256':hashlib.sha256((r/'WebAudit.js').read_bytes()).hexdigest(),'disk':disk,'error_excerpt':(p.stdout+p.stderr)[-10000:] if p.returncode else None}}
(r/'build-receipt.json').write_text(json.dumps(result,indent=2)+'\\n')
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


def run(mode: str, args: argparse.Namespace) -> dict:
    receipt_name = f"{mode}-{args.tag}.json"
    if mode == "trust":
        extra = ["--trust-plan", f"{MAC_ROOT}/trust-plan.json"]
    elif mode in {"proxy-negative", "stale-navigation"}:
        extra = ["--proxy-port", "18698", "--timeout", "10"]
        check = ssh_python("import socket,json\ns=socket.socket();s.settimeout(1);c=s.connect_ex(('127.0.0.1',18698));s.close();print(json.dumps({'closed':c!=0}))\n")
        if not check["closed"]:
            raise RuntimeError("negative_proxy_port_is_in_use")
    elif mode == "browse":
        if not args.ca or not args.manifest:
            raise ValueError("browse requires --ca and --manifest after acceptance-owner handoff")
        raw = pathlib.Path(args.ca).read_bytes()
        if len(raw) > 16384 or b"PRIVATE KEY" in raw:
            raise ValueError("only a bounded public CA certificate may be transferred")
        transfer(pathlib.Path(args.ca), "filter-public-ca.pem")
        extra = ["--ca", f"{MAC_ROOT}/filter-public-ca.pem", "--manifest", args.manifest,
                 "--proxy-port", str(args.proxy_port), "--tests", args.tests, "--repeats", str(args.repeats), "--timeout", str(args.timeout), "--gallery-timeout", str(args.gallery_timeout)]
    else:
        extra = []
    command = [f"{MAC_ROOT}/PurelineWebKitLab.app/Contents/MacOS/PurelineWebKitLab", "--mode", mode, "--receipt", f"{MAC_ROOT}/{receipt_name}", *extra]
    limit = 60 if mode != "browse" else (args.timeout + args.gallery_timeout + 20) * len(args.tests.split(",")) * args.repeats + 60
    return ssh_python(f"""import subprocess,pathlib,json
r=pathlib.Path({MAC_ROOT!r});receipt=r/{receipt_name!r}
try:
 p=subprocess.run({command!r},capture_output=True,text=True,timeout={limit})
 (r/{('process-' + receipt_name)!r}).write_text(json.dumps({{'exit':p.returncode,'stdout_summary':p.stdout[-300:],'discarded_framework_stderr_bytes':len(p.stderr.encode())}}))
 result={{'exit':p.returncode,'receipt':json.loads(receipt.read_text()) if receipt.exists() else None,'stdout_summary':p.stdout[-300:]}}
except subprocess.TimeoutExpired:
 result={{'exit':124,'receipt':None,'failure':'harness_process_timeout'}}
print(json.dumps(result))
""", timeout=limit + 20)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--action", choices=["build", "controls", "browse"], required=True)
    p.add_argument("--output", type=pathlib.Path, required=True)
    p.add_argument("--tag", default="candidate")
    p.add_argument("--ca")
    p.add_argument("--manifest")
    p.add_argument("--proxy-port", type=int, default=18720)
    p.add_argument("--tests", default="example,neverssl,wikipedia,google_images,google_images_query,commons")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--timeout", type=int, default=50)
    p.add_argument("--gallery-timeout", type=int, default=120)
    args = p.parse_args()
    if not args.tag.isalnum() or len(args.tag) > 40:
        p.error("tag must contain 1–40 alphanumeric characters")
    if args.action == "build":
        result = build()
        passed = result["compile_exit"] == 0 and result["ad_hoc_signature_exit"] == 0
    elif args.action == "controls":
        trust_fixtures()
        rows = {mode: run(mode, args) for mode in ["trust", "offline", "image-audit-control", "gallery-control", "gallery-limit-control", "proxy-negative", "stale-navigation"]}
        passed = all(value["exit"] == 0 and value.get("receipt", {}).get("passed") for value in rows.values())
        result = {"schema": 1, "passed": passed, "controls": rows}
    else:
        result = run("browse", args)
        passed = result["exit"] == 0 and result.get("receipt", {}).get("passed") is True
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    args.output.chmod(0o600)
    print(json.dumps({"action": args.action, "passed": bool(passed), "receipt": str(args.output)}))
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
