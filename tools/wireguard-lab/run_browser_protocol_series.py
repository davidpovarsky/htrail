"""Paired ordinary-Chromium AUTO/TCP controls; fixed HTML/JS, no inference."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import statistics
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--runtime',required=True)
    parser.add_argument('--receipts',required=True)
    parser.add_argument('--prefix',required=True)
    args=parser.parse_args()
    if not args.prefix or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in args.prefix):raise ValueError('fresh bounded prefix required')
    out=Path(args.receipts);out.mkdir(parents=True,exist_ok=True)
    result={'schema':1,'prefix':args.prefix,'inference':False,'scope':'Ordinary Chromium, fresh isolated profiles, no force-QUIC flag, no HTTP cache; fixed HTTPS HTML/JS behind actual WG with a private SSH carrier',
            'started_utc':datetime.now(timezone.utc).isoformat(),'runs':[]}
    plan=[('auto-a','auto',False),('tcp-a','tcp',False),('tcp-seeded','tcp',True),('tcp-b','tcp',False),('auto-b','auto',False)]
    for suffix,mode,seed in plan:
        run=args.prefix+'-'+suffix;receipt=out/(run+'.json')
        if receipt.exists():raise ValueError('fresh receipt required')
        command=[sys.executable,str(Path(__file__).with_name('run_browser_protocol_control.py')),
            '--runtime',args.runtime,'--receipt',str(receipt),'--run',run,'--mode',mode,'--fixture']
        if seed:command+=['--seed-alternative']
        completed=subprocess.run(command,capture_output=True,text=True,timeout=90)
        record=json.loads(receipt.read_text())
        counts=record.get('transport_diagnostics',{}).get('counts',{})
        browser=record.get('browser',{})
        item={'run':run,'mode':mode,'seeded_alternative':seed,'runner_exit':completed.returncode,
            'passed':record.get('acceptance_passed',False),'stopped':record.get('isolated_processes_stopped',False),
            'quic_started':sum(v for k,v in counts.items() if k.startswith('quic_started|client|')),
            'quic_refused':sum(v for k,v in counts.items() if '|quic_connection_refused|' in k),
            'quic_tls_failures':{k:v for k,v in counts.items() if k.startswith('tls_failed|client|quic|')},
            'http2_responses':sum(v for k,v in counts.items() if k.startswith('http_response|') and '|h2|' in k),
            'attempts':[{'iteration':a['iteration'],'protocol':a.get('cdp',{}).get('protocol'),'from_disk_cache':a.get('cdp',{}).get('from_disk_cache'),
              'status':a.get('status'),'script_success':bool(a.get('script_responses')) and all(s['status']==200 for s in a.get('script_responses',[])) and a.get('script_errors')==0,
              'alt_svc_cleared':a.get('alt_svc_cleared'),'h3_advertised':a.get('h3_advertised'),
              **a.get('performance',{})} for a in browser.get('attempts',[])]}
        result['runs'].append(item)
        print(json.dumps({k:item[k] for k in ['run','passed','runner_exit','quic_started','quic_refused','http2_responses']}),flush=True)
        (out/(args.prefix+'-summary.json')).write_text(json.dumps(result,indent=2)+'\n')
    result['summary']={}
    for mode in ['auto','tcp']:
        selected=[r for r in result['runs'] if r['mode']==mode and not r['seeded_alternative']]
        attempts=[a for r in selected for a in r['attempts']]
        metrics={}
        for metric in ['first_byte_ms','first_contentful_paint_ms','duration_ms']:
            vals=[a[metric] for a in attempts if isinstance(a.get(metric),(int,float))]
            metrics[metric]={'count':len(vals),'median':statistics.median(vals) if vals else None,'min':min(vals) if vals else None,'max':max(vals) if vals else None}
        result['summary'][mode]={'profiles':len(selected),'navigations':len(attempts),'metrics':metrics,
            'quic_started':sum(r['quic_started'] for r in selected),'quic_refused':sum(r['quic_refused'] for r in selected),
            'quic_tls_failures':sum(sum(r['quic_tls_failures'].values()) for r in selected)}
    result['passed']=all(r['passed'] and r['runner_exit']==0 and r['stopped'] for r in result['runs'])
    result['finished_utc']=datetime.now(timezone.utc).isoformat()
    (out/(args.prefix+'-summary.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'summary':result['summary'],'passed':result['passed']}),flush=True)
    if not result['passed']:raise SystemExit(1)


if __name__=='__main__':main()
