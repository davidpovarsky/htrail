"""LAB ONLY fixed HTTPS HTML/JS for paired protocol timing and Alt-Svc controls.

Upstream TLS certificate discovery remains verified. The explicitly reserved
test paths are served locally and never forwarded. No inference is performed.
"""
import os
from mitmproxy import ctx, http

PREFIX='/.well-known/pureline-lab-protocol/'
HTML=b'<!doctype html><html><head><meta charset="utf-8"><title>Pureline protocol fixture</title><link rel="icon" href="data:,"></head><body><p id="content">Pureline protocol control loading</p><script src="/.well-known/pureline-lab-protocol/script.js"></script></body></html>'
JS=b'window.__pureline_protocol_fixture=true;document.getElementById("content").textContent="Pureline protocol control ready";'


class ProtocolFixture:
    def __init__(self):self.seed_remaining=2

    def running(self):
        telemetry=ctx.master.addons.get('transportdiagnostics')
        if telemetry:telemetry.mark('lab_control',category='fixture_enabled' if os.environ.get('PURELINE_PROTOCOL_FIXTURE')=='1' else 'fixture_disabled')

    def request(self,flow):
        r=flow.request
        if r.path.startswith(PREFIX):
            telemetry=ctx.master.addons.get('transportdiagnostics')
            port='443' if r.port==443 else 'mapped' if r.port==18643 else 'other'
            if telemetry:telemetry.mark('lab_control',category='fixture_port_'+port)
            if telemetry:telemetry.mark('lab_control',category='fixture_host_expected' if r.host=='example.com' else 'fixture_host_via_header' if r.pretty_host=='example.com' else 'fixture_host_other')
        if (os.environ.get('PURELINE_PROTOCOL_FIXTURE')!='1' or r.pretty_host!='example.com' or r.port not in (443,18643)
                or r.scheme!='https' or not r.path.startswith(PREFIX)):
            return
        if r.method!='GET' or len(r.path)>160:
            flow.response=http.Response.make(400,b'Invalid laboratory request',{'Content-Type':'text/plain'})
            return
        is_script=r.path==PREFIX+'script.js'
        flow.metadata['pureline_protocol_fixture']=True
        telemetry=ctx.master.addons.get('transportdiagnostics')
        if telemetry:telemetry.mark('lab_control',category='fixture_js_served' if is_script else 'fixture_html_served')
        flow.response=http.Response.make(200,JS if is_script else HTML,{
            'Content-Type':'application/javascript' if is_script else 'text/html; charset=utf-8',
            'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    def response(self,flow):
        if not flow.metadata.get('pureline_protocol_fixture') or flow.response is None:return
        seed=os.environ.get('PURELINE_PROTOCOL_SEED_ALTERNATIVE')=='1' and self.seed_remaining>0
        if ctx.options.pureline_http3_mode=='auto' or seed:
            flow.response.headers['Alt-Svc']='h3=":443"; ma=60'
        if seed:
            self.seed_remaining-=1
            telemetry=ctx.master.addons.get('transportdiagnostics')
            if telemetry:telemetry.mark('lab_control',transport='tcp',category='seeded_h3_alternative')


addons=[ProtocolFixture()]
