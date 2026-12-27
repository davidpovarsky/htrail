"""Use the verified bounded admission path with the Modal relay and newest-screen-first order."""
from pathlib import Path
import asyncio
import json
import os
import sys
import time
import urllib.request
PACKAGE=Path(__file__).resolve().parent
sys.path.insert(0,str(PACKAGE))
from downstream.pureline_addon_candidate import PurelineVerifiedFilter
from downstream.relay_pool import WAVE, RelayPool
from downstream.scroll_admission import ScrollAdmission
from downstream.verdict_store import VerdictStore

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

    def create_admission(self,maximum_waiters):
        return ScrollAdmission(self.header_capacity,maximum_waiters=maximum_waiters)

    def create_pool(self,workers,queued):
        # A reader scrolls back within minutes: keep an hour of answers in memory.
        # Behind it, answers stay on disk for all users and survive restarts and releases.
        cache=self.runtime.settings.section("cache")
        path=cache.get("verdict_store") if cache.get("enabled") else None
        manifest=json.loads((PACKAGE/"runtime-manifest.json").read_text())
        return RelayPool("/srv/pureline-poc/modal-client/relay.token",slots=workers+queued,
            expected_app=manifest["gpu_app"],expected_engine=os.environ.get("PURELINE_EXPECTED_ENGINE"),
            timeout=self.inspection_timeout,store=VerdictStore(path) if path else None,result_cache_bytes=64*1024*1024,
            result_cache_entries=1024,result_cache_seconds=3600.0)

    async def inspect(self,content,mime_type,flow):
        # The pool starts its task in this context, so the relay sees the wave too.
        WAVE.set(self.admission.wave(flow.id))
        return await super().inspect(content,mime_type,flow)

    def _prewarm(self,request):
        # Only a page being opened wakes the GPU. The VPN is always on, so
        # reacting to background app traffic would keep a paid GPU running.
        if (request.method.upper()!="GET"
                or request.headers.get("sec-fetch-dest","").lower()!="document"):
            return
        self.admission.waves.page_opened()
        now=time.monotonic()
        if now-self.last_prewarm<PREWARM_INTERVAL_SECONDS:
            return
        self.last_prewarm=now
        self.prewarm_task=asyncio.create_task(asyncio.to_thread(request_prewarm))

    async def requestheaders(self,flow):
        self._prewarm(flow.request)
        await super().requestheaders(flow)


addons=[PurelineModalFilter()]
