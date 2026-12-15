#!/usr/bin/env python3
"""Actual pinned HTTP state machines with synthetic verdicts; no sockets/models."""
import asyncio
from datetime import datetime, timezone
import gzip
from io import BytesIO
import json
import time
from types import SimpleNamespace
import unittest
from PIL import Image
from mitmproxy import http, options
from mitmproxy.proxy.context import Context
from mitmproxy.proxy.layers import http as transport
from mitmproxy.proxy import events
from mitmproxy.test import tflow, taddons
from mitmproxy.utils import asyncio_utils
from downstream.http_body_bounds import install_http_body_bounds
from downstream.pureline_addon_candidate import PurelineVerifiedFilter
from downstream.fair_admission import FairAdmission, BODYLESS_KEY, TERMINAL_KEY
from downstream.service_budget import ServicePolicy
from downstream.mime_prefix import PREFIX_SLOTS
from local_image_filter.domain.models import FilterAction
from local_image_filter.proxy.filters import ResponseEligibility

ORIGINAL=b'\xff\xd8\xffowned-uninspected-public-synthetic-control'
output=BytesIO();Image.new('RGB',(2,2),(100,100,100)).save(output,'PNG');SAFE=output.getvalue()


class PrefixHookControls(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.context=taddons.context();self.context.__enter__()
        self.eager=asyncio_utils.set_eager_task_factory();self.eager.__enter__()
        self.addon=PurelineVerifiedFilter();self.addon.bounds=install_http_body_bounds()
        self.addon.bounds.cancel_flow=self.addon._cancel_flow
        self.addon.bounds.replace_flow=self.addon._replace
        self.addon.pool=SimpleNamespace(closed=False)
        self.addon.header_timeout=18;self.addon.service_policy=ServicePolicy(100,120)
        self.addon.admission=FairAdmission(10)
        settings={'max_body_bytes':4194304,'fail_action':'replace','allowed_content_types':['image/jpeg','image/png','image/svg+xml'],'ignore_hosts':[]}
        self.addon.runtime=SimpleNamespace(settings=SimpleNamespace(section=lambda name:settings))
        self.addon.eligibility=ResponseEligibility(settings);self.addon.semaphore=asyncio.Semaphore(1)
        self.calls=[];self.sent=[];self.sent_headers=[];self.inspected=False
        async def inspect(body,mime,flow):
            self.assertNotIn(ORIGINAL,self.sent)
            self.inspected=True;self.calls.append((body,mime))
            return SimpleNamespace(decision=SimpleNamespace(action=FilterAction.BLUR),cache_hit=False,
                replacement_bytes=SAFE,replacement_mime_type='image/png',response={})
        self.addon.inspect=inspect

    async def asyncTearDown(self):
        try:
            await self.addon.embedded.close()
            self.assertFalse(self.addon.reserved_images)
            self.assertFalse(self.addon.admission.active)
            self.assertFalse(self.addon.bounds.prefix_streams)
        finally:
            await self.context.master.done()
            self.eager.__exit__(None,None,None);self.context.__exit__(None,None,None)

    async def flow_stream(self, *, accept='*/*', destination=None):
        headers={'accept':accept}
        if destination is not None:headers['sec-fetch-dest']=destination
        flow=tflow.tflow(req=http.Request.make('GET','http://public-fixture.invalid/opaque',headers=headers))
        flow.metadata[BODYLESS_KEY]=True
        await self.addon.requestheaders(flow)
        opts=options.Options();opts.add_option('body_size_limit',str|None,None,'owned fixture')
        opts.add_option('stream_large_bodies',str|None,None,'production default')
        opts.add_option('validate_inbound_headers',bool,True,'production validation enabled')
        opts.add_option('store_streamed_bodies',bool,False,'production bounded streaming')
        context=Context(flow.client_conn,opts);context.server=flow.server_conn
        stream=transport.HttpStream(context,1);stream.flow=flow
        stream.client_state=stream.state_done;stream.server_state=stream.state_wait_for_response_headers
        return flow,stream

    async def drive(self,generator):
        for command in generator:
            if isinstance(command,transport.HttpResponseHeadersHook):self.addon.responseheaders(command.flow)
            elif isinstance(command,transport.HttpResponseHook):await self.addon.response(command.flow)
            elif isinstance(command,transport.HttpErrorHook):self.addon.error(command.flow)
            elif isinstance(command,transport.SendHttp) and command.connection is not None:
                if isinstance(command.event,transport.ResponseHeaders):self.sent_headers.append(dict(command.event.response.headers))
                if isinstance(command.event,transport.ResponseData):self.sent.append(command.event.data)

    async def transfer(self,body,*,mime='text/plain',encoding='',accept='*/*',destination=None,chunk=1):
        flow,stream=await self.flow_stream(accept=accept,destination=destination)
        response=http.Response.make(200,b'',{'content-type':mime,'content-length':str(len(body))})
        response.raw_content=None
        if encoding:response.headers['content-encoding']=encoding
        await self.drive(stream.server_state(transport.ResponseHeaders(1,response,False)))
        self.assertFalse(self.sent_headers);self.assertFalse(self.sent)
        for start in range(0,len(body),chunk):
            await self.drive(stream.server_state(transport.ResponseData(1,body[start:start+chunk])))
            if not flow.live or flow.metadata.get(TERMINAL_KEY):break
        if flow.live and not flow.metadata.get(TERMINAL_KEY):
            await self.drive(stream.server_state(transport.ResponseEndOfMessage(1)))
        return flow,stream

    async def test_actual_byte_split_headerless_image_withholds_headers_and_original(self):
        flow,stream=await self.transfer(ORIGINAL)
        self.assertEqual(b''.join(self.sent),SAFE)
        self.assertEqual(self.calls,[(ORIGINAL,'image/jpeg')])
        self.assertEqual(flow.response.headers['x-local-image-filter'],'blur')
        self.assertFalse(stream.response_body_buf)

    async def test_empty_destination_cannot_exempt_misdeclared_raster(self):
        await self.transfer(ORIGINAL,destination='empty',accept='*/*',mime='application/javascript',chunk=7)
        self.assertEqual(b''.join(self.sent),SAFE);self.assertEqual(len(self.calls),1)

    async def test_critical_destination_wrong_mime_is_inspected(self):
        await self.transfer(ORIGINAL,destination='script',accept='application/javascript',mime='text/css',chunk=65536)
        self.assertEqual(b''.join(self.sent),SAFE);self.assertEqual(len(self.calls),1)

    async def test_gzip_misdeclared_image_uses_decoded_bounded_inspection(self):
        await self.transfer(gzip.compress(ORIGINAL),encoding='gzip',chunk=1)
        self.assertEqual(b''.join(self.sent),SAFE);self.assertEqual(self.calls,[(ORIGINAL,'image/jpeg')])

    async def test_brotli_misdeclared_image_and_exact_encoded_nonimage(self):
        import brotli
        await self.transfer(brotli.compress(ORIGINAL),encoding='br',chunk=1)
        self.assertEqual(b''.join(self.sent),SAFE);self.assertEqual(len(self.calls),1)
        self.sent.clear();self.sent_headers.clear();self.calls.clear()
        encoded=brotli.compress(b'window.pureline=true;')
        await self.transfer(encoded,encoding='br',mime='application/javascript',accept='application/javascript',chunk=1)
        self.assertEqual(b''.join(self.sent),encoded);self.assertFalse(self.calls)

    async def test_normal_css_stream_keeps_exact_bytes(self):
        raw=b'body{color:#123456}'+b' '*(200000)
        await self.transfer(raw,mime='text/css',accept='text/css',destination='style',chunk=65536)
        self.assertEqual(b''.join(self.sent),raw);self.assertFalse(self.calls)

    async def test_normal_gzip_javascript_preserves_wire_representation(self):
        raw=gzip.compress(b'window.x=1;'+b' '*(200000))
        await self.transfer(raw,mime='application/javascript',accept='application/javascript',encoding='gzip',chunk=17)
        self.assertEqual(b''.join(self.sent),raw);self.assertFalse(self.calls)
        self.assertEqual(self.sent_headers[0]['content-encoding'],'gzip')

    async def test_undecidable_prolog_safe_replacement_not_original(self):
        raw=gzip.compress(b' '*10000+b'<svg/>')
        flow,_=await self.transfer(raw,encoding='gzip',chunk=7)
        self.assertEqual(flow.metadata[TERMINAL_KEY],'mime-prefix-undecidable')
        self.assertNotEqual(b''.join(self.sent),raw)
        self.assertTrue(b''.join(self.sent).startswith(b'\x89PNG'));self.assertFalse(self.calls)

    async def test_ready_event_after_prefix_deadline_is_rejected(self):
        flow,stream=await self.flow_stream(accept='application/javascript')
        response=http.Response.make(200,b'',{'content-type':'text/plain'});response.raw_content=None
        await self.drive(stream.server_state(transport.ResponseHeaders(1,response,False)))
        stream._pureline_prefix_deadline=time.monotonic()-1
        await self.drive(stream.server_state(transport.ResponseData(1,ORIGINAL)))
        self.assertEqual(flow.metadata[TERMINAL_KEY],'mime-prefix-timeout');self.assertFalse(self.calls)
        self.assertTrue(b''.join(self.sent).startswith(b'\x89PNG'))

    async def test_prefix_capacity_is_bounded_and_wakeups_reap_all(self):
        streams=[]
        for i in range(PREFIX_SLOTS+1):
            flow,stream=await self.flow_stream(accept='application/javascript')
            response=http.Response.make(200,b'',{'content-type':'text/plain'});response.raw_content=None
            await self.drive(stream.server_state(transport.ResponseHeaders(1,response,False)))
            streams.append((flow,stream))
        self.assertEqual(len(self.addon.bounds.prefix_streams),PREFIX_SLOTS)
        self.assertEqual(streams[-1][0].metadata[TERMINAL_KEY],'mime-prefix-capacity')
        for flow,stream in streams[:-1]:
            await self.drive(stream._handle_event(events.Wakeup(stream._pureline_prefix_wakeup)))
            self.assertEqual(flow.metadata[TERMINAL_KEY],'mime-prefix-timeout')
        self.assertFalse(self.addon.bounds.prefix_streams);self.assertFalse(self.calls)

    async def test_synthetic_misdeclared_and_compressed_body_uses_same_gate(self):
        for encoding,body in [('',ORIGINAL),('gzip',gzip.compress(ORIGINAL))]:
            flow,stream=await self.flow_stream()
            flow.response=http.Response.make(200,b'',{'content-type':'text/plain'})
            flow.response.raw_content=body
            flow.response.headers['content-length']=str(len(body))
            if encoding:flow.response.headers['content-encoding']=encoding
            self.addon.responseheaders(flow);await self.addon.response(flow)
            self.assertEqual(flow.response.raw_content,SAFE)
        self.assertEqual(len(self.calls),2)

    async def test_invalid_framing_is_rejected_before_any_prefix_owner(self):
        flow,stream=await self.flow_stream()
        response=http.Response.make(200,b'',{'content-type':'text/plain'})
        response.raw_content=None;response.headers['content-length']='invalid'
        await self.drive(stream.server_state(transport.ResponseHeaders(1,response,False)))
        self.assertFalse(flow.live);self.assertFalse(self.addon.bounds.prefix_streams)
        self.assertFalse(self.sent);self.assertFalse(self.sent_headers);self.assertFalse(self.calls)

    async def test_client_cancellation_releases_partial_prefix_and_admission(self):
        flow,stream=await self.flow_stream()
        response=http.Response.make(200,b'',{'content-type':'text/plain'});response.raw_content=None
        await self.drive(stream.server_state(transport.ResponseHeaders(1,response,False)))
        await self.drive(stream.server_state(transport.ResponseData(1,b'\xfe')))
        self.assertEqual(len(self.addon.bounds.prefix_streams),1)
        self.assertFalse(self.sent_headers)
        await self.drive(stream.handle_event(transport.RequestProtocolError(1,'owned-cancel',transport.ErrorCode.CANCEL)))
        self.assertFalse(self.addon.bounds.prefix_streams);self.assertFalse(self.calls)

    async def test_utf16be_svg_fragment_is_not_released_as_text(self):
        raw=b'\xfe\xff'+'<svg/>'.encode('utf-16-be')
        await self.transfer(raw,mime='text/plain',chunk=1)
        self.assertEqual(b''.join(self.sent),SAFE)
        self.assertEqual(self.calls,[(raw,'image/svg+xml')])


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(PrefixHookControls))
    print(json.dumps({'passed':result.wasSuccessful(),'methods':result.testsRun,'failures':len(result.failures),
        'errors':len(result.errors),'real_model_calls':0,'network_requests':0,'pinned_eager_task_factory':True,
        'finished_utc':datetime.now(timezone.utc).isoformat()}))
    raise SystemExit(not result.wasSuccessful())
