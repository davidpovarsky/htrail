"""Through a real proxy: which requests reach the service, and an unrecognised video."""
import asyncio

import pytest
from aiohttp import ClientSession, web
from mitmproxy.options import Options
from mitmproxy.test import tflow, tutils
from mitmproxy.tools.dump import DumpMaster

import gateway
import media_route
from test_cleaner import classify, look, make


def flow(path, **headers):
    return tflow.tflow(req=tutils.treq(path=path.encode(), headers=tutils.http.Headers(**headers)))


@pytest.mark.parametrize("path,headers,wanted", [
    ("/a/seg-1.ts?x=1", {}, True), ("/v/list.m3u8", {}, True), ("/x", {"user_agent": "AppleCoreMedia/1.0"}, True),
    ("/tos/abc/?mime_type=video_mp4&x", {}, True), ("/app.js", {}, False), ("/p.jpg", {"user_agent": "AppleCoreMedia"}, False),
    ("/a.mp4", {"sec_fetch_dest": "empty"}, False), ("/api", {}, False)])
def test_choice(path, headers, wanted):
    f = flow(path, **headers)
    route = media_route.MediaRoute(1, "t")
    route.requestheaders(f)
    assert bool(f.metadata.get("pureline_media")) is wanted and f.request.host != "127.0.0.1"
    route.request(f)
    assert (f.request.host == "127.0.0.1") is wanted
    assert ("x-pureline-token" in f.request.headers) is wanted


def test_youtube_app_but_not_its_page():
    for host, headers, wanted in (("r1.googlevideo.com", {}, True), ("r1.googlevideo.com", {"sec_fetch_dest": "empty"}, False),
                                  ("example.com", {}, False)):
        f = flow("/videoplayback?sabr=1", host=host, **headers)
        f.request.method, f.request.host = "POST", host
        assert media_route.MediaRoute(1, "t").wants(f.request) is wanted


def test_outside_headers_are_dropped():
    f = flow("/api", x_pureline_origin="http://10.0.0.1", x_pureline_token="t")
    media_route.MediaRoute(1, "t").requestheaders(f)
    assert "x-pureline-origin" not in f.request.headers


def test_through_a_proxy(tmp_path):
    data = make("start", tmp_path)

    async def main():
        gateway.ALLOW_PRIVATE = True
        seen = []

        async def origin(request):
            seen.append(request.path)
            assert "X-Pureline-Token" not in request.headers
            return web.Response(body=data, content_type="video/mp4")
        app = web.Application()
        app.router.add_get("/{p:.*}", origin)
        ports, runners = [], []
        for a in (app, gateway.application(classify, "t")):
            runner = web.AppRunner(a)
            await runner.setup()
            s = web.TCPSite(runner, "127.0.0.1", 0)
            await s.start()
            runners.append(runner)
            ports.append(s._server.sockets[0].getsockname()[1])
        master = DumpMaster(Options(listen_host="127.0.0.1", listen_port=0), with_termlog=False, with_dumper=False)
        route, ready = media_route.MediaRoute(ports[1], "t"), asyncio.Event()

        class Ready:
            def running(self):
                ready.set()
        master.addons.add(route, Ready())
        task = asyncio.create_task(master.run())
        await ready.wait()
        proxy = "http://127.0.0.1:%d" % master.addons.get("proxyserver").listen_addrs()[0][1]
        out = []
        async with ClientSession() as client:
            for path in ("/a.mp4", "/no-name"):
                async with client.get(f"http://127.0.0.1:{ports[0]}{path}", proxy=proxy) as r:
                    out.append(await r.read())
        master.shutdown()
        await task
        for r in runners:
            await r.cleanup()
        return out, seen
    out, seen = asyncio.run(main())
    assert seen == ["/a.mp4", "/no-name", "/no-name"]
    for body in out:
        red, green, count = look(body)
        assert len(body) == len(data) and not red and green and count == 250
