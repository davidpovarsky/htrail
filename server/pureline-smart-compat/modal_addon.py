"""Use the previously verified bounded admission path, replacing only the worker command."""
from pathlib import Path
import asyncio
import os
import sys
import time
import urllib.request
PACKAGE=Path(__file__).resolve().parent
sys.path.insert(0,str(PACKAGE))
from downstream.pureline_addon_candidate import PurelineVerifiedFilter

PREWARM_INTERVAL_SECONDS=15.0


def request_prewarm():
    """Wake the GPU through the private local relay. Sends no page information."""
    try:
        token=Path("/srv/pureline-poc/modal-client/relay.token").read_text().strip()
        port=int(os.environ.get("PURELINE_RELAY_PORT","18220"))
        req=urllib.request.Request(f"http://127.0.0.1:{port}/warm",data=b"",headers={"X-Pureline-Token":token})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=2) as r:
            return r.status==202
    except Exception:
        return False


class PurelineModalFilter(PurelineVerifiedFilter):
    name="purelineverifiedfilter"

    def __init__(self):
        super().__init__()
        self.last_prewarm=float("-inf")
        self.prewarm_task=None

    def worker_command(self):
        return ["/srv/pureline-poc/modal-client/.venv/bin/python",str(PACKAGE/"downstream/modal_pipe_worker.py"),str(self.runtime.settings.source_path or "")]

    def _prewarm(self,request):
        # Only a page being opened wakes the GPU. The VPN is always on, so
        # reacting to background app traffic would keep a paid GPU running.
        if (request.method.upper()!="GET"
                or request.headers.get("sec-fetch-dest","").lower()!="document"):
            return
        now=time.monotonic()
        if now-self.last_prewarm<PREWARM_INTERVAL_SECONDS:
            return
        self.last_prewarm=now
        self.prewarm_task=asyncio.create_task(asyncio.to_thread(request_prewarm))

    async def requestheaders(self,flow):
        self._prewarm(flow.request)
        await super().requestheaders(flow)


addons=[PurelineModalFilter()]
