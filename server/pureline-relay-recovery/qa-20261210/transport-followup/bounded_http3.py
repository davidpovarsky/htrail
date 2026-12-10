#!/usr/bin/env python3
"""Bounded public HTTP/3 control using the official pinned aioquic client class."""
import argparse
import asyncio
import datetime
import hashlib
import importlib.util
import json
import socket
import ssl
import time
from pathlib import Path
from urllib.parse import urlparse
from aioquic.asyncio.client import connect
from aioquic.h3.connection import H3_ALPN, ErrorCode
from aioquic.h3.events import HeadersReceived, DataReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import HandshakeCompleted, ProtocolNegotiated, ConnectionTerminated

SOURCE = Path(__file__).with_name("http3_client.py")
EXPECTED_SOURCE = "d89b27c072b0f80bcfccd33041a2010a1e9513f63daa154cc0bdedbcd578e69c"
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == EXPECTED_SOURCE
spec = importlib.util.spec_from_file_location("official_http3_client", SOURCE)
official = importlib.util.module_from_spec(spec)
spec.loader.exec_module(official)

async def run(ca):
    url = "https://example.com/"
    host = urlparse(url).hostname
    ipv4 = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_DGRAM)[0][4][0]
    began = time.monotonic()
    report = {"url": url, "ipv4": ipv4, "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "tls_verify": "CERT_REQUIRED", "trust": "scoped_lab_CA" if ca else "public_certifi_roots",
              "source_sha256": EXPECTED_SOURCE, "events": []}
    class Client(official.HttpClient):
        def quic_event_received(self, event):
            if isinstance(event, (HandshakeCompleted, ProtocolNegotiated)):
                report["events"].append({"type": type(event).__name__, "alpn": event.alpn_protocol})
            elif isinstance(event, ConnectionTerminated):
                report["events"].append({"type": type(event).__name__, "code": event.error_code, "reason": event.reason_phrase})
            super().quic_event_received(event)
    config = QuicConfiguration(is_client=True, alpn_protocols=H3_ALPN, server_name=host,
                               idle_timeout=5.0, verify_mode=ssl.CERT_REQUIRED)
    if ca:
        config.load_verify_locations(ca)
    async def request():
        async with connect(ipv4, 443, configuration=config, create_protocol=Client) as client:
            events = await asyncio.wait_for(client.get(url), timeout=6.0)
            headers = {}
            body = bytearray()
            for event in events:
                if isinstance(event, HeadersReceived):
                    headers.update({k.decode(): v.decode() for k, v in event.headers if k in (b":status", b"content-type")})
                elif isinstance(event, DataReceived):
                    body.extend(event.data)
            report.update({"status": headers.get(":status"), "content_type": headers.get("content-type"),
                           "bytes": len(body), "body_sha256": hashlib.sha256(body).hexdigest(),
                           "expected_content": b"Example Domain" in body})
            client.close(error_code=ErrorCode.H3_NO_ERROR)
    try:
        await asyncio.wait_for(request(), timeout=10.0)
        report["result"] = "PASS" if report.get("status") == "200" and report.get("expected_content") and any(
            e.get("type") == "HandshakeCompleted" and e.get("alpn") == "h3" for e in report["events"]) else "FAIL"
    except Exception as exc:
        report.update({"result": "FAIL", "exception": type(exc).__name__, "message": str(exc)})
    report["elapsed_seconds"] = round(time.monotonic() - began, 6)
    report["ended_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    print(json.dumps(report))
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ca")
    args = parser.parse_args()
    asyncio.run(run(args.ca))
