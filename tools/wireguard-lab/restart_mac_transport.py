"""Restart only this acceptance run's owned Mac WireGuard proxy and relay."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

parser=argparse.ArgumentParser()
parser.add_argument('--root',required=True)
parser.add_argument('--phase',required=True)
args=parser.parse_args()
root=Path(args.root).resolve()
if root != Path('/Users/m1/builds/pureline-acceptance-20261128'):
    raise SystemExit('Unexpected isolated root')
current=root/'logs/transport-current.json'
previous=current if current.exists() else root/'logs/transport-start.json'
if previous.exists():
    for label,pid in json.loads(previous.read_text())['processes'].items():
        command=subprocess.run(['ps','-p',str(pid),'-o','command='],capture_output=True,text=True).stdout.strip()
        if not command:
            continue
        expected=root/('pureline-wg-proxy' if label=='proxy' else 'datagram_relay.py')
        if str(expected) not in command:
            raise SystemExit('Owned process identity changed; no signal sent')
        os.kill(pid,signal.SIGTERM)
        for _ in range(50):
            state=subprocess.run(['ps','-p',str(pid),'-o','stat='],capture_output=True,text=True).stdout.strip()
            if not state or state.startswith('Z'):
                break
            time.sleep(.1)
        else:
            raise SystemExit('Owned transport did not stop')
processes={}
for label,cmd in [
    ('relay',[sys.executable,str(root/'datagram_relay.py'),'mac','--tcp-port','18723','--udp-port','18721']),
    ('proxy',[str(root/'pureline-wg-proxy'),'--config',str(root/'client.secret.json'),'--listen','127.0.0.1:18720'])
]:
    with (root/'logs'/(label+'.log')).open('ab') as log:
        process=subprocess.Popen(cmd,cwd=root,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    processes[label]=process.pid
row={'phase':args.phase,'processes':processes,'started_at':datetime.now(timezone.utc).isoformat(),
     'route':'real encrypted WireGuard, framed datagrams over pinned SSH carrier'}
current.write_text(json.dumps(row)+'\n')
(root/'logs'/('transport-'+args.phase+'.json')).write_text(json.dumps(row)+'\n')
print(json.dumps(row))
