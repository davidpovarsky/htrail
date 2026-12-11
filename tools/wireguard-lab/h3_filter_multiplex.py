"""Real H3 multiplex/reset controls against a separately warmed filter lab.

Reads public frozen fixture metadata, never a WireGuard secret. Requires exact
runtime readiness over the same loopback WG adapter before sending any images.
No response body or headers other than fixed filter metrics are persisted.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import hashlib
import json
import logging
from pathlib import Path
import secrets
import ssl
import time
import urllib.request

from aioquic.asyncio import connect,QuicConnectionProtocol
from aioquic.h3.connection import H3Connection
from aioquic.h3.events import HeadersReceived,DataReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import ConnectionTerminated,HandshakeCompleted,StreamReset

PREFIX='/pureline-acceptance-20261128/'


class Client(QuicConnectionProtocol):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.http=H3Connection(self._quic)
        self.requests={}
        self.handshakes=0
        self.close_code=None

    def start_image(self,fixture,serial):
        stream=self._quic.get_next_available_stream_id()
        future=asyncio.get_running_loop().create_future()
        item={'stream':stream,'fixture_index':fixture['index'],'expected_action':fixture['action'],
            'expected_sha256':fixture.get('replacement_sha256') or fixture['sha256'],
            'source_sha256':fixture['sha256'],'started':time.monotonic(),'future':future,
            'hash':hashlib.sha256(),'bytes':0,'status':None,'cancelled':False,'filter_metrics':{}}
        self.requests[stream]=item
        path=PREFIX+'image-'+str(fixture['index'])+'.jpg?protocol-control='+str(serial)
        self.http.send_headers(stream_id=stream,headers=[(b':method',b'GET'),(b':scheme',b'https'),
            (b':authority',b'pureline.test'),(b':path',path.encode('ascii')),(b'accept',b'image/*')],end_stream=True)
        self.transmit()
        return item

    def cancel_image(self,item):
        if item['future'].done():return False
        item['cancelled']=True
        item['cancel_ms']=round((time.monotonic()-item['started'])*1000,3)
        item['stop_sending_sent']=item['reset_sent']=False
        try:
            self._quic.stop_stream(item['stream'],0x10c)
            item['stop_sending_sent']=True
        except ValueError:pass
        try:
            self._quic.reset_stream(item['stream'],0x10c)
            item['reset_sent']=True
        except ValueError:pass
        self.transmit()
        item['future'].cancel()
        return True

    def finish(self,item):
        if item['future'].done():return
        item['total_ms']=round((time.monotonic()-item['started'])*1000,3)
        item['sha256']=item['hash'].hexdigest()
        item['matches_frozen_result']=item['sha256']==item['expected_sha256']
        item['blocked_original_exposed']=item['expected_action'] in ('blur','block') and item['sha256']==item['source_sha256']
        item['inspection_observed']='x-pureline-inspection-ms' in item['filter_metrics']
        item['future'].set_result(None)

    def quic_event_received(self,event):
        if isinstance(event,HandshakeCompleted):self.handshakes+=1
        if isinstance(event,ConnectionTerminated):
            self.close_code=event.error_code
            for item in self.requests.values():
                if not item['future'].done():item['future'].set_exception(ConnectionError('QUIC terminated'))
        if isinstance(event,StreamReset):
            item=self.requests.get(event.stream_id)
            if item and not item['future'].done():item['future'].set_exception(ConnectionError('stream reset'))
        for part in self.http.handle_event(event):
            if not isinstance(part,(HeadersReceived,DataReceived)):continue
            item=self.requests.get(part.stream_id)
            if not item or item['cancelled']:continue
            if isinstance(part,HeadersReceived):
                item['first_byte_ms']=round((time.monotonic()-item['started'])*1000,3)
                for key,value in part.headers:
                    if key==b':status':item['status']=int(value)
                    elif key in (b'x-pureline-inspection-ms',b'x-pureline-queue-ms',b'x-pureline-worker-ms',b'x-pureline-body-ms',b'x-pureline-cache'):
                        if len(value)<=32:item['filter_metrics'][key.decode('ascii')]=value.decode('ascii',errors='replace')
            else:
                item['bytes']+=len(part.data)
                if item['bytes']>8*1024*1024:
                    if not item['future'].done():item['future'].set_exception(ValueError('bounded test image exceeded'))
                    self.close();continue
                item['hash'].update(part.data)
            if part.stream_ended:self.finish(item)


def safe(item):
    value={k:v for k,v in item.items() if k not in ('future','hash','started')}
    future=item['future']
    value['future_state']=('cancel_requested' if item['cancelled'] else
        'shutdown_cancelled' if future.cancelled() else
        'error' if future.done() and future.exception() is not None else
        'completed' if future.done() else 'pending')
    if 'sha256' not in value:
        value['partial_sha256']=item['hash'].hexdigest()
        value['elapsed_at_snapshot_ms']=round((time.monotonic()-item['started'])*1000,3)
        value['inspection_headers_received']='x-pureline-inspection-ms' in item['filter_metrics']
    return value


def protocol_snapshot(client,batch,reused=None):
    """Retain bounded partial evidence even when the deadline or shutdown fires.

    Only numeric flow-control state is recorded, never packet buffers, TLS
    secrets, raw headers, request URLs, or response content. A partial digest
    does not establish full output correctness or absence of partial leakage.
    """
    if client is None:return {}
    quic=client._quic
    flow_control={}
    for name in ('_remote_max_data','_remote_max_data_used'):
        value=getattr(quic,name,None)
        if isinstance(value,int):flow_control[name.lstrip('_')]=value
    local=getattr(quic,'_local_max_data',None)
    if local is not None:
        flow_control['local_max_data']={name:value for name in ('value','used','sent')
            if isinstance(value:=getattr(local,name,None),int)}
    streams=getattr(quic,'_streams',{})
    results=[]
    for item in batch:
        row=safe(item)
        stream=streams.get(item['stream'])
        if stream is not None:
            row['flow_control']={name:value for name in ('max_stream_data_local','max_stream_data_local_sent','max_stream_data_remote')
                if isinstance(value:=getattr(stream,name,None),int)}
            receiver=getattr(stream,'receiver',None)
            row['receive_state']={name:value for name in ('highest_offset','is_finished','_final_size','_buffer_start')
                if isinstance(value:=getattr(receiver,name,None),(int,bool))}
        results.append(row)
    return {'requested':len(batch),'cancelled':sum(i['cancelled'] for i in batch),
        'completed':sum('sha256' in i for i in batch),'pending_at_snapshot':sum(not i['future'].done() for i in batch),
        'incomplete_non_cancelled':sum('sha256' not in i and not i['cancelled'] for i in batch),
        'handshakes':client.handshakes,'quic_version':getattr(quic,'_version',None),'close_code':client.close_code,
        'flow_control':flow_control,'requests':results,
        'connection_reuse':safe(reused) if reused is not None else None}


async def retain_on_failure(awaitable,trace):
    try:
        return await awaitable
    except (asyncio.CancelledError,Exception):
        trace['failure_snapshot']=protocol_snapshot(trace.get('client'),trace.get('batch',[]),trace.get('reused'))
        raise


def selected_rows(rows,count):
    blocked=[r for r in rows if r['action'] in ('blur','block')]
    allowed=[r for r in rows if r['action']=='allow']
    mixed=[]
    while blocked or allowed:
        if blocked:mixed.append(blocked.pop(0))
        if allowed:mixed.append(allowed.pop(0))
    if len(mixed)<count:raise ValueError('not enough unique frozen fixtures')
    return mixed[:count]


def readiness(args):
    nonce=secrets.token_hex(16)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({'http':args.proxy}))
    with opener.open('http://192.0.2.2/.well-known/pureline/health?nonce='+nonce,timeout=8) as response:
        value=json.loads(response.read(513))
    if (value.get('schema')!=1 or not value.get('ready') or value.get('nonce')!=nonce
        or value.get('runtime_manifest')!=args.runtime_manifest or abs(time.time()-value.get('timestamp',0))>15):
        raise RuntimeError('exact filter runtime is not ready')
    return {'verified':True,'runtime_manifest':value['runtime_manifest'],'coverage':value.get('coverage')}


async def run(args,rows,trace):
    configuration=QuicConfiguration(is_client=True,alpn_protocols=['h3'],server_name='pureline.test',
        verify_mode=ssl.CERT_REQUIRED,idle_timeout=args.timeout,max_data=16*1024*1024,max_stream_data=4*1024*1024)
    configuration.load_verify_locations(cafile=args.ca)
    def factory(*a,**kw):
        client=Client(*a,**kw)
        trace['client']=client
        return client
    async with connect('127.0.0.1',args.port,configuration=configuration,create_protocol=factory) as client:
        batch=[client.start_image(row,index) for index,row in enumerate(rows)]
        trace['batch']=batch
        if args.cancel:
            await asyncio.sleep(args.cancel_after_ms/1000)
            # Cancel a mixture of early and late streams; surviving streams
            # remain on the same authenticated H3 connection.
            indexes=list(range(args.cancel//2))+list(range(len(batch)-(args.cancel-args.cancel//2),len(batch)))
            for index in indexes:client.cancel_image(batch[index])
        results=await retain_on_failure(asyncio.gather(*(item['future'] for item in batch),return_exceptions=True),trace)
        for item,result in zip(batch,results):
            if isinstance(result,BaseException) and not item['cancelled']:item['error_class']=type(result).__name__
        # Reuse the surviving H3 connection after the reset burst.
        reused=client.start_image(rows[-1],len(rows)+1)
        trace['reused']=reused
        await retain_on_failure(reused['future'],trace)
        survivors=[i for i in batch if not i['cancelled']]+[reused]
        passed=all(i.get('status')==200 and i.get('matches_frozen_result') and i.get('inspection_observed') and not i.get('blocked_original_exposed') for i in survivors)
        cancelled=sum(i['cancelled'] for i in batch)
        if args.cancel:passed=passed and cancelled>0 and all(i.get('stop_sending_sent') for i in batch if i['cancelled'])
        return {'passed':passed,**protocol_snapshot(client,batch,reused)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--fixtures',required=True)
    parser.add_argument('--ca',required=True)
    parser.add_argument('--proxy',default='http://127.0.0.1:18820')
    parser.add_argument('--port',type=int,default=18843)
    parser.add_argument('--runtime-manifest',required=True)
    parser.add_argument('--receipt',required=True)
    parser.add_argument('--count',type=int,default=50)
    parser.add_argument('--cancel',type=int,default=0)
    parser.add_argument('--cancel-after-ms',type=float,default=10)
    parser.add_argument('--timeout',type=float,default=60)
    args=parser.parse_args()
    if not 1<=args.count<=100 or not 0<=args.cancel<args.count:raise ValueError('bounded stream counts required')
    logging.disable(logging.CRITICAL)
    raw=Path(args.fixtures).read_bytes()
    rows=selected_rows(json.loads(raw)['rows'],args.count)
    result={'schema':1,'started_utc':datetime.now(timezone.utc).isoformat(),'scope':'Frozen public fixture outputs over actual filtered WireGuard HTTP/3; protocol regression, not independent accuracy proof',
        'fixture_manifest_sha256':hashlib.sha256(raw).hexdigest(),'certificate_verification':'required'}
    trace={}
    try:
        result['readiness']=readiness(args)
        result.update(asyncio.run(asyncio.wait_for(run(args,rows,trace),args.timeout+2)))
    except Exception as error:
        result.update(passed=False,error_class=type(error).__name__)
        result.update(trace.get('failure_snapshot') or protocol_snapshot(trace.get('client'),trace.get('batch',[]),trace.get('reused')))
    result['finished_utc']=datetime.now(timezone.utc).isoformat()
    Path(args.receipt).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result.get(k) for k in ['passed','requested','cancelled','completed','handshakes','error_class']}))
    if not result.get('passed'):raise SystemExit(1)


if __name__=='__main__':main()
