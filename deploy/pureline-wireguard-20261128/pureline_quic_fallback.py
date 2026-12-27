"""Bounded QUIC-v1 Initial rejection for a deliberately TCP-only filter route.

RFC9000 10.2.3 permits CONNECTION_CLOSE in Initial protection during handshake.
This does not impersonate a successful TLS peer or disable certificate checks.
Only an integrity-checked Initial packet receives a transport CONNECTION_REFUSED;
no stream, request, or origin connection is opened. It is not H3_VERSION_FALLBACK,
which is an application error and would require an established HTTP/3 session.
"""
import hashlib
import importlib.metadata
import os
from pathlib import Path

from aioquic.buffer import Buffer, BufferReadError
from aioquic.quic.crypto import CryptoPair, CryptoError
from aioquic.quic.packet import pull_quic_header, QuicPacketType, QuicFrameType, QuicErrorCode
from aioquic.quic.packet_builder import QuicPacketBuilder, QuicPacketBuilderStop
from mitmproxy import ctx
from mitmproxy.proxy import commands, events, layer
from transport_diagnostics_v3 import family_of

EXPECTED_AIOQUIC = {
    'quic/crypto.py':'ac1426a92a7ffd222de8a9073693bf847f653e4c88f32478026f5afd5d31356e',
    'quic/packet.py':'4aa1ce2e85889088ace7fae451c16325e931dc0da02bcdd4ed4a5b82ea812551',
    'quic/packet_builder.py':'fd2ef308187ef3df4c3fb929d823b58edfb59c1d2cab51c139f05befb221b54f',
}


def verify_fallback_source():
    import aioquic
    root = Path(aioquic.__file__).resolve().parent
    return importlib.metadata.version('aioquic') == '1.2.0' and all(
        hashlib.sha256((root/name).read_bytes()).hexdigest() == digest
        for name,digest in EXPECTED_AIOQUIC.items())


def refuse_initial(datagram):
    # The deployed tunnel MTU is 1280. The larger ceiling allows other ordinary
    # MTUs while bounding parsing/decryption; jumbograms are never forwarded.
    if not 1200 <= len(datagram) <= 4096:
        return None
    try:
        buf = Buffer(data=datagram)
        header = pull_quic_header(buf, host_cid_length=8)
        if (header.version != 1 or header.packet_type != QuicPacketType.INITIAL
                or not 8 <= len(header.destination_cid) <= 20):
            return None
        crypto = CryptoPair()
        crypto.setup_initial(cid=header.destination_cid, is_client=False, version=1)
        # Check AEAD integrity before responding. Initial secrets are public
        # derivations, so this is packet validity, not client authentication.
        crypto.decrypt_packet(datagram[:header.packet_length], buf.tell(), 0)
        builder = QuicPacketBuilder(host_cid=os.urandom(8), peer_cid=header.source_cid,
            version=1, is_client=False, max_datagram_size=1200)
        builder.start_packet(QuicPacketType.INITIAL, crypto)
        frame = builder.start_frame(QuicFrameType.TRANSPORT_CLOSE, capacity=4)
        frame.push_uint_var(QuicErrorCode.CONNECTION_REFUSED)
        frame.push_uint_var(0)  # No triggering frame is asserted.
        frame.push_uint_var(0)  # No user-derived reason phrase.
        packets, _ = builder.flush()
        if len(packets) != 1 or len(packets[0]) > len(datagram):
            return None  # Strictly below RFC9000's 3x amplification ceiling.
        return packets[0]
    except (ValueError, BufferReadError, CryptoError, QuicPacketBuilderStop):
        return None


class RefuseQuicLayer(layer.Layer):
    def __init__(self, context):
        super().__init__(context)
        self.responded = False

    def _handle_event(self, event):
        if isinstance(event, events.DataReceived) and event.connection == self.context.client and not self.responded:
            self.responded = True
            try:
                packet = refuse_initial(event.data)
                category = "quic_connection_refused" if packet else "invalid_quic_initial_denied"
            except Exception:
                packet = None
                category = "quic_refusal_failed_denied"
            if packet:
                yield commands.SendData(self.context.client, packet)
            yield commands.CloseConnection(self.context.client)
            # A diagnostics outage must never strand the client waiting for a reply.
            try:
                telemetry = ctx.master.addons.get("transportdiagnostics")
                if telemetry is not None:
                    telemetry.mark("policy_decision", transport="quic", stage="handshake",
                                   category=category, family=family_of(self.context.client))
            except Exception:
                pass
