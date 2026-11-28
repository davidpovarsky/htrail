"""Fixed-origin Chromium H3 control over a private SSH carrier and real WG.

Does not alter global routes, certificates, profiles, public ports or production.
All remote/native child processes are recorded and stopped in finally blocks.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import time

from run_protocol_matrix import ready, terminate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime', required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--run', required=True)
    parser.add_argument('--mode', choices=('auto', 'tcp'), default='auto')
    parser.add_argument('--force-h3', action='store_true')
    parser.add_argument('--reuse-test-profile')
    parser.add_argument('--switch-to-tcp', action='store_true')
    parser.add_argument('--seed-alternative', action='store_true')
    parser.add_argument('--fixture', action='store_true')
    args = parser.parse_args()
    if not args.run or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in args.run):
        raise ValueError('bounded run identifier required')
    if args.reuse_test_profile and any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in args.reuse_test_profile):
        raise ValueError('isolated test profile identifier required')
    if args.switch_to_tcp and (args.mode != 'auto' or args.force_h3):
        raise ValueError('fallback switch requires normal browser and initial auto mode')
    runtime = Path(args.runtime)
    repo = Path(__file__).resolve().parents[2]
    tools = repo/'tools/wireguard-lab'
    addons = repo/'deploy/pureline-wireguard-20261128'
    mac = '/Users/m1/builds/pureline-network-protocols-20261128'
    telemetry = runtime/('browser-'+args.run+'-transport.json')
    children = []
    remote_relay = None
    output = {'schema': 1, 'run': args.run, 'mode': args.mode, 'inference': False,
        'scope': 'Actual Chromium QUIC carried over private TCP/SSH to Oracle, then actual WireGuard direct-loopback UDP; not public WAN UDP or iOS NE',
        'seeded_alternative_fixture':args.seed_alternative,
        'synthetic_html_js_fixture':args.fixture,
        'started_utc': datetime.now(timezone.utc).isoformat()}
    def start(command, **kwargs):
        p = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
        children.append(p)
        return p
    def ssh_script(source):
        r = subprocess.run(['ssh', '-o', 'BatchMode=yes', 'scaleway-mac', 'python3 -'],
            input=source, capture_output=True, text=True, timeout=20)
        if r.returncode: raise RuntimeError('isolated remote setup failed')
        return r.stdout
    try:
        command = ['/srv/pureline-poc/.venv/bin/mitmdump', '--mode',
            'wireguard:%s@127.0.0.1:18621' % (runtime/'wireguard.json'),
            '--mode', 'regular@127.0.0.1:18622', '--set', 'confdir='+str(runtime/'ca'),
            '--set', 'flow_detail=0', '--set', 'connection_strategy=lazy', '--set', 'ssl_insecure=false', '-q',
            '-s', str(addons/'network_policy.py'), '-s', str(addons/'transport_diagnostics_v3.py'),
            '--set', 'pureline_http3_mode='+args.mode]
        if args.fixture:command += ['-s',str(tools/'protocol_fixture.py')]
        elif args.seed_alternative:command += ['-s',str(tools/'seed_alternative.py')]
        server_env = dict(os.environ, PURELINE_TRANSPORT_DIAGNOSTICS_PATH=str(telemetry), PYTHONDONTWRITEBYTECODE='1',
            PURELINE_PROTOCOL_SEED_ALTERNATIVE='1' if args.seed_alternative else '0',PURELINE_PROTOCOL_FIXTURE='1' if args.fixture else '0')
        server = start(command, env=server_env)
        ready(18622, server)
        client = start([str(runtime/'protocol-client'), '--config', str(runtime/'client.json'),
            '--listen', '127.0.0.1:18620', '--udp-listen', '127.0.0.1:18643', '--udp-target', 'example.com:443'])
        ready(18620, client)
        relay = start([sys.executable, str(tools/'datagram_relay.py'), 'oracle', '--tcp-port', '18625', '--udp-port', '18643'])
        ready(18625, relay)
        # A raw TLS TCP endpoint at the same mapped port permits browser fallback.
        bridge_code = '''import asyncio
async def bridge(reader,writer):
 other=None
 try:
  upstream,other=await asyncio.open_connection('127.0.0.1',18620)
  other.write(b'CONNECT example.com:443 HTTP/1.1\\r\\nHost: example.com:443\\r\\n\\r\\n');await other.drain()
  response=await upstream.readuntil(b'\\r\\n\\r\\n')
  if not response.startswith(b'HTTP/1.1 200'):return
  async def copy(source,target):
   while data:=await source.read(65536):target.write(data);await target.drain()
  jobs=[asyncio.create_task(copy(reader,other)),asyncio.create_task(copy(upstream,writer))]
  done,pending=await asyncio.wait(jobs,return_when=asyncio.FIRST_COMPLETED)
  for job in pending:job.cancel()
  for job in done:job.result()
 except (OSError,ConnectionError,asyncio.IncompleteReadError):pass
 finally:
  writer.close()
  if other:other.close()
async def main():
 server=await asyncio.start_server(bridge,'127.0.0.1',18644)
 async with server:await server.serve_forever()
asyncio.run(main())
'''
        bridge = start([sys.executable, '-c', bridge_code]);ready(18644, bridge)
        ssh_script('import pathlib,os\np=pathlib.Path('+repr(mac)+');p.mkdir(mode=0o700,exist_ok=True);os.chmod(p,0o700)\n')
        subprocess.run(['scp', '-q', str(runtime/'ca/mitmproxy-ca-cert.pem'), str(tools/'datagram_relay.py'),
            str(tools/'browser_protocol_control.cjs'), 'scaleway-mac:'+mac+'/'], check=True, timeout=20)
        forward = start(['ssh', '-o', 'BatchMode=yes', '-o', 'ExitOnForwardFailure=yes', '-N',
            '-R', '127.0.0.1:18625:127.0.0.1:18625', '-R', '127.0.0.1:18643:127.0.0.1:18644', 'scaleway-mac'])
        time.sleep(.4)
        if forward.poll() is not None:raise RuntimeError('isolated forward failed')
        remote_relay = int(ssh_script('import subprocess\np=subprocess.Popen(["python3",'+repr(mac+'/datagram_relay.py')+',"mac","--tcp-port","18625","--udp-port","18643"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)\nprint(p.pid)\n').strip())
        time.sleep(.3)
        remote = ('NODE_PATH=/Users/m1/builds/pureline-wireguard-lab-20261127/browser-runtime/node_modules '
            'PLAYWRIGHT_BROWSERS_PATH=/Users/m1/builds/pureline-v6-browser-lab-20261127/browsers '
            'PURELINE_PROTOCOL_ROOT='+mac+' PURELINE_PROTOCOL_RUN='+args.run+' PURELINE_FORCE_H3='+('1' if args.force_h3 else '0')+
            (' PURELINE_REUSE_TEST_PROFILE='+args.reuse_test_profile if args.reuse_test_profile else '')+
            (' PURELINE_SWITCH_TO_TCP=1' if args.switch_to_tcp else '')+
            (' PURELINE_PROTOCOL_FIXTURE=1' if args.fixture else '')+
            ' /opt/homebrew/bin/node '+mac+'/browser_protocol_control.cjs')
        if args.switch_to_tcp:
            browser = subprocess.Popen(['ssh', '-o', 'BatchMode=yes', 'scaleway-mac', remote], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            children.append(browser)
            readable,_,_ = select.select([browser.stdout],[],[],35)
            if not readable:raise TimeoutError('browser seed deadline')
            seed = json.loads(browser.stdout.readline());output['seed_event'] = seed
            if seed.get('event') != 'seed_ready':raise RuntimeError('browser did not seed alternative')
            terminate(client);terminate(server)
            if telemetry.exists():output['initial_transport_diagnostics'] = json.loads(telemetry.read_text())
            command[command.index('pureline_http3_mode=auto')] = 'pureline_http3_mode=tcp'
            server = start(command, env=server_env)
            ready(18622,server)
            client = start([str(runtime/'protocol-client'), '--config', str(runtime/'client.json'),
                '--listen','127.0.0.1:18620','--udp-listen','127.0.0.1:18643','--udp-target','example.com:443'])
            ready(18620,client)
            ssh_script('import pathlib\npathlib.Path('+repr(mac+'/continue-'+args.run)+').write_text("ready")\n')
            text,_ = browser.communicate(timeout=40)
            output['browser_exit'] = browser.returncode
            output['browser'] = json.loads(text.splitlines()[-1])
        else:
            browser = subprocess.run(['ssh', '-o', 'BatchMode=yes', 'scaleway-mac', remote], capture_output=True, text=True, timeout=50)
            output['browser_exit'] = browser.returncode
            output['browser'] = json.loads(browser.stdout.splitlines()[-1])
        result = subprocess.run(['curl', '--silent', '--max-time', '2', 'http://127.0.0.1:18620/__pureline_lab_health'], capture_output=True, text=True)
        output['wireguard_health'] = json.loads(result.stdout)
    except Exception as error:
        output['runner_error_class'] = type(error).__name__
        raise
    finally:
        if remote_relay:
            try:ssh_script('import os,signal\ntry:os.kill('+str(remote_relay)+',signal.SIGTERM)\nexcept ProcessLookupError:pass\n')
            except Exception:output['remote_cleanup_error'] = True
        for process in reversed(children):terminate(process)
        if telemetry.exists():output['transport_diagnostics'] = json.loads(telemetry.read_text())
        if output.get('browser') and 'transport_diagnostics' in output:
            counts=output.get('initial_transport_diagnostics',output['transport_diagnostics'])['counts']
            output['quic_failures_with_http2_continuity']=bool(not args.force_h3 and
                any(k.startswith('tls_failed|client|quic|') and v for k,v in counts.items()) and
                output['browser'].get('passed') and all(a.get('cdp',{}).get('protocol') == 'h2' for a in output['browser'].get('attempts',[])))
            refused=sum(v for k,v in output['transport_diagnostics']['counts'].items() if '|quic_connection_refused|' in k)
            output['seeded_quic_refusal_with_http2_continuity']=bool(args.seed_alternative and not args.force_h3 and refused>0 and
                output['browser'].get('passed') and all(a.get('cdp',{}).get('protocol')=='h2' for a in output['browser'].get('attempts',[])))
            output['acceptance_passed']=bool(output['browser'].get('passed') and (not args.seed_alternative or output['seeded_quic_refusal_with_http2_continuity']))
        output['isolated_processes_stopped'] = all(p.poll() is not None for p in children) and not output.get('remote_cleanup_error')
        output['finished_utc'] = datetime.now(timezone.utc).isoformat()
        Path(args.receipt).write_text(json.dumps(output, indent=2)+'\n')
        print(json.dumps({'receipt':args.receipt,'browser':output.get('browser'),'error':output.get('runner_error_class'),'stopped':output['isolated_processes_stopped']}))
    if not output.get('acceptance_passed'):raise SystemExit(1)


if __name__ == '__main__':main()
