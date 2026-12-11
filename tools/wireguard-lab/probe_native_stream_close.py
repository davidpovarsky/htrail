"""One approved loopback native UDP ordering probe; no proxy or model runtime."""
import asyncio
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import socket

import mitmproxy_rs

OUTPUT = Path('/tmp/pureline-native-close-probe-20261129-01/receipt.json')
SOURCE = Path('/tmp/pureline-native-close-source-20261129-01')
PINS = {'stream.rs': 'b68696682de1fa925fc0ad1e17c1af8bce7786dcbdaf84419a2ca9b5ca1ad13a',
        'server-base.rs': 'e74ad030b559859f956f9c517c33038b3f040195fc31fb1119160c003539343a',
        'util.rs': 'a6d09f172a29ea49a807e513bc2084dd331dcaaa4eb9fe5fd6d5e3f566685f8b'}


def category(error):
    name = type(error).__name__
    return name if name in {'OSError', 'RuntimeError', 'TimeoutError', 'AssertionError'} else 'other'


async def probe(report):
    loop = asyncio.get_running_loop()
    began, deadline = loop.time(), loop.time() + 5.0
    server, stream, client = None, None, None
    received = loop.create_future()

    async def bound(awaitable):
        return await asyncio.wait_for(awaitable, timeout=max(.001, deadline - loop.time()))

    async def handler(value):
        report['native_callbacks'] += 1
        if not received.done():
            received.set_result(value)

    try:
        server = await bound(mitmproxy_rs.udp.start_udp_server('127.0.0.1', 0, handler))
        report['servers_created'] += 1
        address = server.getsockname()
        assert address[0] == '127.0.0.1' and 0 < address[1] <= 65535
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.setblocking(False)
        assert await bound(loop.sock_sendto(client, b'x', address)) == 1
        report['public_datagrams_sent'] += 1
        stream = await bound(received)
        report['before_stream_wait_is_closing'] = stream.is_closing()
        await bound(stream.wait_closed())
        report['after_stream_wait_is_closing'] = stream.is_closing()
        server.close()
        await bound(server.wait_closed())
        report['actual_server_join_completed'] = True
        report['before_stream_close_is_closing'] = stream.is_closing()
        try:
            stream.close()
        except Exception as error:
            report['stream_close_exception'] = {'type': category(error), 'stage': 'after-server-join'}
        else:
            report['stream_close_exception'] = None
        report['after_stream_close_is_closing'] = stream.is_closing()
        stream.close()
        report['second_stream_close_completed'] = True
        report['mechanism_observed'] = (report['before_stream_wait_is_closing'] is False and
            report['after_stream_wait_is_closing'] is False and report['before_stream_close_is_closing'] is True and
            report['after_stream_close_is_closing'] is True and
            report['stream_close_exception'] == {'type': 'OSError', 'stage': 'after-server-join'})
    except BaseException as error:
        report['failure_type'] = category(error)
    finally:
        if client is not None:
            client.close()
            report['client_socket_closed'] = True
        if server is not None:
            try:
                server.close()
                await bound(server.wait_closed())
                report['cleanup_server_join_completed'] = True
            except BaseException as error:
                report['cleanup_failure_type'] = category(error)
        report['elapsed_ms'] = round((loop.time() - began) * 1000, 3)
        report['passed'] = (report.get('mechanism_observed') is True and
            report.get('client_socket_closed') is True and report.get('cleanup_server_join_completed') is True and
            report['native_callbacks'] == report['public_datagrams_sent'] == report['servers_created'] == 1 and
            report['elapsed_ms'] < 5000 and 'failure_type' not in report and 'cleanup_failure_type' not in report)


def main():
    assert not OUTPUT.exists()
    version = importlib.metadata.version('mitmproxy_rs')
    assert version == '0.12.15'
    for name, digest in PINS.items():
        assert hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() == digest
    report = {'schema': 1, 'started_utc': datetime.now(timezone.utc).isoformat(),
        'harness_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'native_version': version, 'pinned_source_sha256': PINS,
        'native_binary_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path(mitmproxy_rs.__file__).parent.glob('*.so')},
        'servers_created': 0, 'public_datagrams_sent': 0, 'native_callbacks': 0,
        'model_imports': 0, 'model_sessions': 0, 'model_forwards': 0,
        'interpretation': 'An exact native API ordering mechanism; not a relabelling of the earlier three untyped failures.'}
    asyncio.run(probe(report))
    report['finished_utc'] = datetime.now(timezone.utc).isoformat()
    OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(json.dumps(report, sort_keys=True))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
