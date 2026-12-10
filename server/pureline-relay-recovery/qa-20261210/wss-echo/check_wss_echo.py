#!/usr/bin/env python3
"""One direct WSS echo control and one existing dedicated-WireGuard proxy check."""
import datetime
import hashlib
import json
from pathlib import Path
import ssl
import subprocess
import time
import urllib.request
import uuid
import certifi
import websockets
from websockets.sync.client import connect

BASE = Path("/Users/m1/builds/pureline-network-ce5c921f-20261210/wss-echo-20261210")
LAB = Path("/Users/m1/builds/pureline-wireguard-lab-20261206")
OUTPUT = BASE / "wss-echo-receipt.json"
ENDPOINT = "wss://ws.postman-echo.com/raw"

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def health():
    with urllib.request.urlopen("http://127.0.0.1:18520/__pureline_lab_health", timeout=4) as response:
        return json.load(response)

def diagnostics():
    process = subprocess.run(
        ["/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "pureline-oracle",
         "sudo -n /usr/local/bin/pureline-qa-diag test-transport"],
        capture_output=True, text=True, timeout=8,
    )
    if process.returncode:
        return {"exit": process.returncode, "stderr": process.stderr[:2000]}
    return json.loads(process.stdout)

def probe(name, proxy):
    message = "pureline-qa-" + uuid.uuid4().hex
    payload = message.encode("utf-8")
    context = ssl.create_default_context(cafile=certifi.where())
    if proxy is not None:
        context.load_verify_locations(cafile=str(LAB / "mitmproxy-ca-cert.pem"))
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    result = {
        "name": name, "endpoint": ENDPOINT, "started_utc": now(),
        "message": message, "message_bytes": len(payload),
        "message_sha256": hashlib.sha256(payload).hexdigest(),
        "certificate_verification": "CERT_REQUIRED", "check_hostname": True,
        "proxy": proxy, "keepalive_disabled": True, "automatic_reconnect": False,
        "trust": "certifi_public_roots_plus_scoped_lab_CA" if proxy else "certifi_public_roots",
    }
    started = time.monotonic()
    ws = None
    try:
        with connect(
            ENDPOINT, proxy=proxy, ssl=context, compression=None,
            open_timeout=5, close_timeout=2, ping_interval=None,
            max_size=4096, max_queue=4,
        ) as ws:
            opened = time.monotonic()
            result.update({
                "opened_utc": now(), "open_seconds": round(opened-started, 6),
                "http_status": ws.response.status_code,
                "tls_version": ws.socket.version(),
                "tls_cipher": ws.socket.cipher()[0],
                "peer_certificate_sha256": hashlib.sha256(ws.socket.getpeercert(binary_form=True)).hexdigest(),
            })
            ws.send(message)
            result["sent_utc"] = now()
            reply = ws.recv(timeout=5)
            echoed = time.monotonic()
            data = reply.encode("utf-8") if isinstance(reply, str) else reply
            result.update({
                "received_utc": now(), "reply_bytes": len(data),
                "reply_sha256": hashlib.sha256(data).hexdigest(),
                "exact_echo": reply == message,
                "send_to_echo_seconds": round(echoed-opened, 6),
            })
            ws.close(code=1000, reason="QA complete")
            result.update({"closed_utc": now(), "close_code": ws.close_code, "close_reason": ws.close_reason})
        result["result"] = "PASS" if result.get("http_status") == 101 and result.get("exact_echo") and result.get("close_code") == 1000 else "FAIL"
    except Exception as exc:
        result.update({"result": "FAIL", "exception": type(exc).__name__, "error": str(exc)[:1500]})
        if ws is not None:
            result["close_code"] = ws.close_code
    result["elapsed_seconds"] = round(time.monotonic()-started, 6)
    result["ended_utc"] = now()
    return result

def main():
    assert not OUTPUT.exists(), "Immutable receipt already exists"
    assert websockets.__version__ == "17.4"
    report = {
        "schema": 1, "conversation_id": "conv-ce5c921f71c6439aab62fbabf44d3433",
        "scope": "Public WSS transport only. Not ChatGPT login, pinning, Realtime, physical iPad, or image filtering acceptance.",
        "started_utc": now(), "endpoint": ENDPOINT,
        "endpoint_documentation": "https://learning.postman.com/latest-v-12/docs/reference/developer-resources/echo-api",
        "client_documentation": "https://websockets.readthedocs.io/en/latest/reference/sync/client.html",
        "client_version": websockets.__version__,
        "requirements_sha256": hashlib.sha256((BASE/"requirements.lock").read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "before": health(), "server_before": diagnostics(),
    }
    report["direct"] = probe("direct", None)
    if report["direct"]["result"] == "PASS":
        report["dedicated_proxy"] = probe("dedicated_wireguard_proxy", "http://127.0.0.1:18520")
    else:
        report["dedicated_proxy"] = {"result": "NOT_RUN", "reason": "Direct baseline did not pass; endpoint comparison inconclusive. No alternative endpoints or retries."}
    report.update({"after": health(), "server_after": diagnostics(), "ended_utc": now()})
    data = (json.dumps(report, indent=2)+"\n").encode()
    with OUTPUT.open("xb") as handle:
        handle.write(data)
    print(json.dumps({"path": str(OUTPUT), "sha256": hashlib.sha256(data).hexdigest(), **report}))
if __name__ == "__main__":
    main()
