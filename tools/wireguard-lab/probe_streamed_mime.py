#!/usr/bin/env python3
"""Fixed real-upstream MIME prefix recheck through the existing isolated WG peer.

The loopback HTTP origin sends actual socket responses, never flow.response.
Only the existing fixed public corpus image and non-image controls are served.
No route, production key, trust store, firewall or production service changes.
"""
import argparse
import base64
from datetime import datetime, timezone
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import zlib

ROOT = Path('/mnt/development/projects/pureline-integration-20261128')
TOOLS = ROOT / 'tools/wireguard-lab'
LAB = Path('/mnt/development/projects/pureline-acceptance-lab-20261128')
MAC = '/Users/m1/builds/pureline-acceptance-20261128'
ORIGIN_PORT = 18979
ORIGINAL = '7ae9db9990bb424cc1cf68b6af248e7b88e7add27109a6d951eb5b4f881eda98'
REPLACEMENT = 'c3780d9a4324d90a15f89d20ac76a75ea16790044e60ece184d585668190f2cd'
sys.path.insert(0, str(TOOLS))
from lab_host_guard import HostGuard, OwnedUnit, host_snapshot, unit_snapshot, process_start_ticks
from lab_phase import stage_candidate
from probe_embedded_routing import cache_rows, mac_source as health_source


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def fixed_cases():
    manifest = json.loads((LAB / 'fixtures-private.json').read_text())
    row = manifest['rows'][0]
    if row['id'] != 'randomuser-women-03' or row['expected'] != 'block' or row['sha256'] != ORIGINAL or row['replacement_sha256'] != REPLACEMENT:
        raise RuntimeError('fixed-public-oracle-required')
    raw = (Path(manifest['root']) / row['path']).read_bytes()
    if len(raw) != 6322 or hashlib.sha256(raw).hexdigest() != ORIGINAL:
        raise RuntimeError('fixed-public-input-mismatch')
    css = b'.pureline-offline-control { color: rgb(12, 34, 56); padding: 4px; }\n'
    javascript = b'window.purelineFixedNonImageControl = 42;\n'
    return [
        dict(label='headerless', mime=None, encoding=None, body=raw, positive=True),
        dict(label='text-plain', mime='text/plain', encoding=None, body=raw, positive=True),
        dict(label='gzip', mime='application/octet-stream', encoding='gzip', body=gzip.compress(raw, mtime=0), positive=True),
        dict(label='double-gzip', mime='text/plain', encoding='gzip, gzip', body=gzip.compress(gzip.compress(raw, mtime=0), mtime=0), positive=True),
        dict(label='deflate-html', mime='text/html', encoding='deflate', body=zlib.compress(raw), positive=True),
        dict(label='gzip-css', mime=None, encoding='gzip', body=gzip.compress(css, mtime=0), positive=False),
        dict(label='identity-script', mime='application/javascript', encoding=None, body=javascript, positive=False),
    ]


class FixedOrigin(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, cases):
        self.cases = {case['label']: case for case in cases}
        self.rows = []
        self.lock = threading.Lock()
        self.active_handlers = 0
        super().__init__(('127.0.0.1', ORIGIN_PORT), OriginHandler)

    def snapshot(self):
        with self.lock:
            return {'rows': [dict(row) for row in self.rows], 'active_handlers': self.active_handlers}


class OriginHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(22)

    def do_GET(self):
        label = self.path.removeprefix('/pureline-mime-stream/')
        case = self.server.cases.get(label)
        if self.path != '/pureline-mime-stream/' + label or case is None:
            self.send_error(404)
            return
        row = {'label': label, 'started_utc': utc(), 'bytes_written': 0, 'write_sizes': [], 'complete': False}
        with self.server.lock:
            if any(item['label'] == label for item in self.server.rows):
                self.send_error(409)
                return
            self.server.rows.append(row)
            self.server.active_handlers += 1
        try:
            body = case['body']
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Connection', 'close')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Local-Image-Filter', 'allow')
            self.send_header('X-Local-Image-Filter-Reason', 'untrusted-origin-label')
            if case['mime']:
                self.send_header('Content-Type', case['mime'])
            if case['encoding']:
                self.send_header('Content-Encoding', case['encoding'])
            self.end_headers()
            offset = 0
            # Deliberately separated prefix writes. TCP may still coalesce them;
            # these are application write boundaries, not packet-size claims.
            for amount in (1, 1, 2, 7, 31, 128, len(body)):
                chunk = body[offset:offset + amount]
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
                offset += len(chunk)
                with self.server.lock:
                    row['bytes_written'] = offset
                    row['write_sizes'].append(len(chunk))
                if offset < 42:
                    time.sleep(.01)
            with self.server.lock:
                row['complete'] = offset == len(body)
        except (OSError, TimeoutError) as exc:
            with self.server.lock:
                row['failure_class'] = type(exc).__name__
        finally:
            with self.server.lock:
                row['finished_utc'] = utc()
                self.server.active_handlers -= 1


def client_source(generation, case):
    expected = REPLACEMENT if case['positive'] else hashlib.sha256(case['body']).hexdigest()
    return f'''import pathlib,subprocess,json,hashlib,time,os,signal
root=pathlib.Path({MAC!r})/{generation!r};assert root.is_dir()
label={case['label']!r};body=root/(label+'.body');headers=root/(label+'.headers')
assert not body.exists() and not headers.exists()
command=['/usr/bin/curl','--silent','--show-error','--noproxy','','--proxy','http://127.0.0.1:18720','--header','Accept: */*','--header','Accept-Encoding: gzip, deflate','--max-time','20','--max-filesize','262144','--output',str(body),'--dump-header',str(headers),'--write-out','%{{http_code}} %{{time_starttransfer}}','http://192.0.2.1/pureline-mime-stream/'+label]
start=time.monotonic();p=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
lease=root/(label+'-curl-start.json');assert not lease.exists()
lease.write_text(json.dumps({{'pid':p.pid,'command':command}})+chr(10))
try:stdout,stderr=p.communicate(timeout=23)
except subprocess.TimeoutExpired:
 os.killpg(p.pid,signal.SIGTERM)
 try:stdout,stderr=p.communicate(timeout=3)
 except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);stdout,stderr=p.communicate(timeout=3)
raw=body.read_bytes() if body.exists() else b'';parsed={{}}
for line in (headers.read_text(errors='replace') if headers.exists() else '').splitlines():
 if ':' in line:
  key,value=line.split(':',1)
  if key.lower() in ['content-type','content-encoding','x-local-image-filter','x-local-image-filter-cache','x-local-image-filter-reason']:
   parsed[key.lower()]=value.strip()
status=stdout.strip().split();digest=hashlib.sha256(raw).hexdigest()
positive={case['positive']!r}
passed=p.returncode==0 and len(status)==2 and status[0]=='200' and digest=={expected!r}
if positive:
 passed=passed and digest!={ORIGINAL!r} and parsed.get('content-type','').split(';')[0]=='image/jpeg' and not parsed.get('content-encoding') and parsed.get('x-local-image-filter')=='blur' and parsed.get('x-local-image-filter-reason')=='policy'
else:
 passed=passed and parsed.get('content-encoding')=={case['encoding']!r}
result={{'label':label,'passed':passed,'positive_image':positive,'curl_exit':p.returncode,'http_status':status[0] if status else None,'first_response_byte_seconds':float(status[1]) if len(status)==2 else None,'elapsed_seconds':time.monotonic()-start,'bytes':len(raw),'sha256':digest,'expected_sha256':{expected!r},'headers':parsed,'error_bytes_discarded':len(stderr.encode()),'curl_pid':p.pid,'owned_process_reaped':p.poll() is not None}}
body.unlink(missing_ok=True);headers.unlink(missing_ok=True)
(root/(label+'-curl-end.json')).write_text(json.dumps(result)+chr(10))
print(json.dumps(result))
'''


def run(output, source):
    if os.geteuid() != 0 or not re.fullmatch('[a-f0-9]{40}', source):
        raise RuntimeError('root-and-exact-source-required')
    if output.parent != ROOT.parent or not re.fullmatch('pureline-mime-stream-20261130-[0-9]{2}', output.name):
        raise RuntimeError('fresh-fixed-output-required')
    git = ['runuser', '-u', 'ubuntu', '--', 'git', '-C', str(ROOT)]
    if subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip() != source or subprocess.check_output(git + ['status', '--porcelain'], text=True).strip():
        raise RuntimeError('source-mismatch-or-dirty')
    current = LAB / 'phase-current.json'
    if current.exists() and unit_snapshot(json.loads(current.read_text())['unit']).get('ActiveState') == 'active':
        raise RuntimeError('another-owned-phase-active')
    cases = fixed_cases()
    for case in cases:
        compile(client_source('mime-stream-30-00', case), '<generated-mac-client>', 'exec')
    output.mkdir(mode=0o700)
    identity = stage_candidate(output / 'source-runtime', stream_origin=True)
    generation = 'mime-stream-30-' + output.name.rsplit('-', 1)[1]
    phase_path = LAB / 'phases' / generation
    name = 'pureline-acceptance-' + generation + '.service'
    if phase_path.exists() or unit_snapshot(name).get('LoadState') not in {'not-found', None}:
        raise RuntimeError('phase-identity-already-used')
    result = {'schema': 1, 'source': source, 'runtime_manifest': identity, 'passed': False, 'started_utc': utc(),
              'scope': 'real loopback upstream HTTP over isolated encrypted WireGuard carried by pinned SSH/TCP',
              'cases': [{k:v for k,v in case.items() if k != 'body'} | {'encoded_bytes': len(case['body']), 'encoded_sha256': hashlib.sha256(case['body']).hexdigest()} for case in cases],
              'checks': [], 'collection_complete': False, 'failure': None}
    save(output / 'receipt.json', result)
    origin = None
    origin_thread = None
    phase = None
    lease = None
    child = None
    guard = HostGuard()
    ledger = (output / 'resources.jsonl').open('x')
    command_index = 0
    client_attempted = False
    interrupted = False

    def sampled(command, *, stdin=None, limit=40, cleanup=False):
        nonlocal child, command_index
        path = output / ('command-' + str(command_index) + '.json')
        command_index += 1
        child = subprocess.Popen(command, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        if stdin is not None:
            child.stdin.write(stdin); child.stdin.close(); child.stdin = None
        started = time.monotonic()
        while child.poll() is None:
            sample = host_snapshot()
            ledger.write(json.dumps({'utc': utc(), 'host': sample, 'unit': unit_snapshot(lease.name) if lease else None}) + '\n')
            ledger.flush()
            failure = None if cleanup else guard.evaluate(sample)
            if failure or time.monotonic() - started > limit:
                raise RuntimeError(failure or 'owned-command-deadline')
            time.sleep(.5)
        stdout, stderr = child.communicate()
        save(path, {'exit': child.returncode, 'stdout': stdout, 'stderr': stderr})
        if child.returncode:
            raise RuntimeError('owned-command-failed')
        return stdout

    def ssh(code):
        return json.loads(sampled(['runuser', '-u', 'ubuntu', '--', 'ssh', '-o', 'BatchMode=yes', 'scaleway-mac', 'python3', '-'], stdin=code))

    def cleanup_remote():
        if not client_attempted:
            return {'all_owned_curls_reaped': True, 'not_started': True}
        code = f'''import pathlib,json,subprocess,os,signal,time
root=pathlib.Path({MAC!r})/{generation!r};rows=[];deadline=time.monotonic()+10
for label in {[case['label'] for case in cases]!r}:
 lease=root/(label+'-curl-start.json')
 if not lease.exists():continue
 value=json.loads(lease.read_text());pid=value['pid'];command=value['command']
 assert command[0]=='/usr/bin/curl' and str(root/(label+'.body')) in command
 row={{'label':label,'pid':pid,'owned_process_reaped':True,'signal_sent':False}}
 observed=subprocess.run(['/bin/ps','-p',str(pid),'-o','command='],capture_output=True,text=True)
 if observed.returncode==0 and observed.stdout.strip() and command[0] in observed.stdout and str(root/(label+'.body')) in observed.stdout:
  assert os.getpgid(pid)==pid
  os.killpg(pid,signal.SIGTERM);row['signal_sent']=True
  while time.monotonic()<deadline:
   try:os.kill(pid,0)
   except ProcessLookupError:break
   time.sleep(.1)
  else:
   os.killpg(pid,signal.SIGKILL)
  try:os.kill(pid,0);row['owned_process_reaped']=False
  except ProcessLookupError:pass
 rows.append(row)
print(json.dumps({{'rows':rows,'all_owned_curls_reaped':all(row['owned_process_reaped'] for row in rows)}}))
'''
        raw = sampled(['runuser', '-u', 'ubuntu', '--', 'ssh', '-o', 'BatchMode=yes', 'scaleway-mac', 'python3', '-'],
                      stdin=code, limit=15, cleanup=True)
        return json.loads(raw)

    def interrupted_run(signum, frame):
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise RuntimeError('owned-run-interrupted')

    previous_handlers = {sig: signal.signal(sig, interrupted_run) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        origin = FixedOrigin(cases)
        origin_thread = threading.Thread(target=origin.serve_forever, kwargs={'poll_interval': .1}, daemon=True)
        origin_thread.start()
        sampled(['/usr/bin/python3', str(TOOLS / 'lab_phase.py'), 'candidate', generation,
                 '--expected-source', source, '--expected-manifest', identity, '--cpu-weight', '1000', '--stream-fixture-origin'])
        phase = json.loads((phase_path / 'start.json').read_text())
        lease = OwnedUnit.capture(phase, identity, source)
        result['phase'] = phase
        sampled(['runuser', '-u', 'ubuntu', '--', 'ssh', '-o', 'BatchMode=yes', 'scaleway-mac',
                 'python3', MAC + '/restart_mac_transport.py', '--root', MAC, '--phase', generation])
        ca = (LAB / 'ca/mitmproxy-ca-cert.pem').read_bytes()
        if b'PRIVATE KEY' in ca or len(ca) > 16384:
            raise RuntimeError('bounded-public-ca-required')
        ssh('import pathlib,base64,json\np=pathlib.Path(' + repr(MAC + '/' + generation) + ');p.mkdir()\n(p/"public-ca.pem").write_bytes(base64.b64decode(' + repr(base64.b64encode(ca).decode()) + '))\nprint(json.dumps({"public_ca_written":True}))\n')
        for _ in range(12):
            health = ssh(health_source('health', generation, identity, '', ''))
            if health.get('verified'):
                break
        else:
            raise RuntimeError('manifest-bound-readiness-failed')
        result['health'] = health
        result['cache_rows_before'] = cache_rows(phase)
        if result['cache_rows_before'] != 0:
            raise RuntimeError('fresh-filter-cache-not-empty')
        for case in cases:
            client_attempted = True
            check = ssh(client_source(generation, case))
            result['checks'].append(check)
            save(output / 'receipt.json', result)
            if not check.get('passed'):
                raise RuntimeError('fixed-stream-case-failed')
        result['collection_complete'] = len(result['checks']) == len(cases)
        result['passed'] = result['collection_complete']
    except Exception as exc:
        result['failure'] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL); child.wait(timeout=5)
        if lease is None:
            state = unit_snapshot(name)
            pid = int(state.get('MainPID', '0'))
            if pid > 0 and state.get('ActiveState') == 'active':
                argv = (Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0')
                if str(phase_path / 'runtime/downstream/pureline_addon_candidate.py').encode() not in argv:
                    raise RuntimeError('startup-unit-ownership-mismatch')
                lease = OwnedUnit(name, pid, process_start_ticks(pid))
        try:
            if lease is not None:
                result['shutdown'] = lease.stop()
                shutil.copytree(phase_path / 'diagnostics', output / 'diagnostics')
                native = json.loads((output / 'diagnostics/transport-lifecycle.json').read_text())
                result['native_shutdown'] = native
                result['cleanup_passed'] = bool(native.get('success') is True and native.get('native_server_joins_completed', 0) >= 1
                    and native.get('native_server_joins_completed') == native.get('native_server_joins_requested')
                    and native.get('close_errors') == 0 and native.get('pending_tasks') == 0 and native.get('connections_end') == 0)
            result['remote_cleanup'] = cleanup_remote()
        finally:
            if origin is not None:
                if origin_thread is not None and origin_thread.is_alive():
                    origin.shutdown()
                origin.server_close()
                if origin_thread is not None:
                    origin_thread.join(timeout=3)
                result['origin'] = origin.snapshot()
                result['origin_thread_stopped'] = origin_thread is None or not origin_thread.is_alive()
                sock = socket.socket(); sock.settimeout(.5)
                result['origin_listener_closed'] = sock.connect_ex(('127.0.0.1', ORIGIN_PORT)) != 0
                sock.close()
                observed = result['origin']
                result['origin_complete'] = (observed['active_handlers'] == 0 and len(observed['rows']) == len(cases)
                    and all(row.get('complete') is True for row in observed['rows']))
            result['host_guard_failure'] = guard.reason
            result['finished_utc'] = utc()
            result['passed'] = bool(result['passed'] and result.get('cleanup_passed') and result.get('origin_complete')
                and result.get('origin_thread_stopped') and result.get('origin_listener_closed')
                and result.get('remote_cleanup', {}).get('all_owned_curls_reaped') and not guard.reason)
            save(output / 'receipt.json', result)
            ledger.close()
            for sig, handler in previous_handlers.items():
                signal.signal(sig, handler)
    return result['passed']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.output, args.source) else 1)
