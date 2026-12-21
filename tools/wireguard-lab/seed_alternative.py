"""LAB ONLY: two fixed public-origin responses simulate a cached H3 alternative.

The production policy always clears Alt-Svc in TCP mode. This explicit test
fixture overrides only two responses so a normal browser actually tries QUIC,
without --origin-to-force-quic-on or a modification to certificate validation.
"""
import os
from mitmproxy import ctx


class SeedAlternative:
    def __init__(self):self.remaining=2

    def response(self,flow):
        if (os.environ.get('PURELINE_PROTOCOL_SEED_ALTERNATIVE') != '1'
                or flow.request.pretty_host != 'example.com' or flow.request.scheme != 'https'
                or flow.request.port not in (443,18643) or flow.response is None or self.remaining <= 0):
            return
        self.remaining -= 1
        flow.response.headers['Alt-Svc']='h3=":443"; ma=60'
        telemetry=ctx.master.addons.get('transportdiagnostics')
        if telemetry:telemetry.mark('lab_control',transport='tcp',category='seeded_h3_alternative')


addons=[SeedAlternative()]
