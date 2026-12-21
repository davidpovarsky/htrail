"""Packet-validity and no-bypass controls for fast QUIC refusal."""
import unittest
from types import SimpleNamespace as NS
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.connection import QuicConnection
from aioquic.quic.packet import QuicErrorCode
from aioquic.quic.events import ConnectionTerminated
from mitmproxy import ctx
from mitmproxy.proxy import commands, events
from mitmproxy.proxy.context import Context
from mitmproxy import connection, options
from mitmproxy.proxy.mode_specs import ProxyMode

from pureline_quic_fallback import refuse_initial, RefuseQuicLayer, verify_fallback_source


def client_packet():
    client = QuicConnection(configuration=QuicConfiguration(is_client=True,alpn_protocols=['h3'],server_name='example.com'))
    client.connect(('127.0.0.1',443),now=1)
    return client, client.datagrams_to_send(now=1)[0][0]


class RefusalTests(unittest.TestCase):
    def test_reviewed_crypto_and_packet_source_pin(self):
        self.assertTrue(verify_fallback_source())

    def test_client_accepts_immediate_transport_refused_with_no_handshake(self):
        client,packet = client_packet()
        response = refuse_initial(packet)
        self.assertIsNotNone(response)
        self.assertLessEqual(len(response),len(packet))
        client.receive_datagram(response,('127.0.0.1',443),now=1.1)
        client.handle_timer(now=5)
        events_seen=[]
        while event:=client.next_event(): events_seen.append(event)
        terminated=[e for e in events_seen if isinstance(e,ConnectionTerminated)]
        self.assertEqual(len(terminated),1)
        self.assertEqual(terminated[0].error_code,QuicErrorCode.CONNECTION_REFUSED)
        self.assertEqual(terminated[0].reason_phrase,'')

    def test_invalid_or_truncated_initial_gets_no_reflection(self):
        _,packet=client_packet()
        for invalid in (b'',b'not quic',packet[:1199],packet+b'X'*4096):
            with self.subTest(size=len(invalid)):self.assertIsNone(refuse_initial(invalid))
        changed=bytearray(packet);changed[100]^=1
        self.assertIsNone(refuse_initial(bytes(changed)))

    def test_unsupported_version_or_short_header_gets_no_response(self):
        _,packet=client_packet()
        changed=bytearray(packet);changed[1:5]=(0xdeadbeef).to_bytes(4,'big')
        self.assertIsNone(refuse_initial(bytes(changed)))
        self.assertIsNone(refuse_initial(b'\x40'+b'X'*1199))

    def test_layer_replies_once_and_never_opens_an_origin(self):
        _,packet=client_packet()
        old=getattr(ctx,'master',None);ctx.master=NS(addons=NS(get=lambda name:None))
        try:
            client=connection.Client(peername=('10.0.0.1',1234),sockname=('93.184.215.14',443),transport_protocol='udp',proxy_mode=ProxyMode.parse('wireguard'))
            layer=RefuseQuicLayer(Context(client,options.Options()))
            output=list(layer.handle_event(events.Start()))+list(layer.handle_event(events.DataReceived(client,packet)))
            self.assertEqual(len([c for c in output if isinstance(c,commands.SendData)]),1)
            self.assertEqual(len([c for c in output if isinstance(c,commands.CloseConnection)]),1)
            self.assertFalse(any(isinstance(c,commands.OpenConnection) for c in output))
            self.assertEqual(list(layer.handle_event(events.DataReceived(client,packet))),[])
        finally:ctx.master=old


if __name__=='__main__':unittest.main(verbosity=2)
