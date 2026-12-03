"""Single isolated HTTP/3 request; no response content or headers are persisted."""
import argparse
import asyncio
import hashlib
import json
import logging
import ssl
import time

from aioquic.asyncio import connect, QuicConnectionProtocol
from aioquic.h3.connection import H3Connection
from aioquic.h3.events import HeadersReceived, DataReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import ConnectionTerminated, HandshakeCompleted


class Client(QuicConnectionProtocol):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.http = H3Connection(self._quic)
        self.result = None
        self.started = time.monotonic()
        self.handshake_ms = None
        self.first_byte_ms = None
        self.status = 0
        self.count = 0
        self.hash = hashlib.sha256()
        self.close_code = None

    async def get(self, authority, path):
        self.result = asyncio.get_running_loop().create_future()
        stream = self._quic.get_next_available_stream_id()
        self.http.send_headers(stream_id=stream, headers=[(b":method", b"GET"), (b":scheme", b"https"),
            (b":authority", authority.encode("ascii")), (b":path", path.encode("ascii")),
            (b"user-agent", b"Pureline isolated protocol acceptance")], end_stream=True)
        self.transmit()
        await self.result
        return {"status": self.status, "bytes": self.count, "sha256": self.hash.hexdigest(),
                "handshake_ms": self.handshake_ms, "first_byte_ms": self.first_byte_ms,
                "negotiated_alpn": "h3", "quic_version": int(self._quic._version), "close_code": self.close_code}

    def quic_event_received(self, event):
        if isinstance(event, HandshakeCompleted):
            self.handshake_ms = round((time.monotonic() - self.started) * 1000, 2)
        if isinstance(event, ConnectionTerminated):
            self.close_code = event.error_code
            if self.result is not None and not self.result.done():
                self.result.set_exception(ConnectionError("QUIC terminated"))
        for item in self.http.handle_event(event):
            if isinstance(item, HeadersReceived):
                if self.first_byte_ms is None:
                    self.first_byte_ms = round((time.monotonic() - self.started) * 1000, 2)
                for key, value in item.headers:
                    if key == b":status":
                        self.status = int(value)
                if item.stream_ended and self.result is not None and not self.result.done():
                    self.result.set_result(None)
            elif isinstance(item, DataReceived):
                self.count += len(item.data)
                self.hash.update(item.data)
                if self.count > 8 * 1024 * 1024:
                    if self.result is not None and not self.result.done():
                        self.result.set_exception(ValueError("test response bound"))
                    self.close()
                elif item.stream_ended and self.result is not None and not self.result.done():
                    self.result.set_result(None)


async def fetch(args):
    cfg = QuicConfiguration(is_client=True, alpn_protocols=["h3"], server_name=args.server_name,
                            verify_mode=ssl.CERT_REQUIRED, idle_timeout=args.timeout)
    cfg.load_verify_locations(cafile=args.ca)
    created = []
    def factory(*positional, **keywords):
        client = Client(*positional, **keywords)
        created.append(client)
        return client
    try:
        async with connect(args.host, args.port, configuration=cfg, create_protocol=factory) as client:
            return await client.get(args.server_name, args.path)
    except Exception as error:
        if created:
            error.quic_close_code = created[0].close_code
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18643)
    parser.add_argument("--server-name", required=True)
    parser.add_argument("--path", default="/")
    parser.add_argument("--ca", required=True)
    parser.add_argument("--timeout", type=float, default=12)
    args = parser.parse_args()
    # aioquic warning text may contain a hostname. Retain only enum/status results.
    logging.disable(logging.CRITICAL)
    start = time.monotonic()
    try:
        result = asyncio.run(asyncio.wait_for(fetch(args), args.timeout + 1))
        result["ok"] = 200 <= result["status"] < 400
    except Exception as error:
        result = {"ok": False, "error_class": type(error).__name__, "close_code": getattr(error,"quic_close_code",None)}
    result["total_ms"] = round((time.monotonic() - start) * 1000, 2)
    result["certificate_verification"] = "required"
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
