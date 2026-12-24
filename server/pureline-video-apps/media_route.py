"""Send media requests through the video service (gateway.py). Load before modal_addon.py.

Native apps never run the page script, so their video is judged in the file itself.
Requests are recognised by address or player; a video that was not recognised makes its
host known and is asked for again, so it is never delivered unjudged the first time.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from mitmproxy import http

PORT = int(os.environ.get("PURELINE_VIDEO_PORT", "18240"))
TOKEN_FILE = os.environ.get("PURELINE_TOKEN_FILE", "/srv/pureline-poc/modal-client/relay.token")
NAMES = re.compile(r"\.(?:mp4|m4v|mov|m4s|m4f|cmfv|mp4v|ts|m2ts|mts|m3u8|mpd)(?:$|[/;?])", re.I)
MARKS = re.compile(r"(?:mime(?:_?type)?=video|video_mp4|video%2Fmp4)", re.I)
OTHER = re.compile(r"\.(?:jpe?g|png|gif|webp|avif|heic|svg|ico|js|css|json|html?|woff2?|ttf|m4a|mp3|aac|vtt|srt)$", re.I)
VIDEO = ("video/", "application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl", "audio/x-mpegurl",
         "application/dash+xml", "application/vnd.yt-ump")
KNOWN_SECONDS = 6 * 3600
KNOWN_HOSTS = 500


class MediaRoute:
    def __init__(self, port=PORT, token=None):
        self.port, self.token = port, token
        self.hosts = {}

    def running(self):
        if self.token is None:
            self.token = Path(TOKEN_FILE).read_text().strip()

    def known(self, host):
        return self.hosts.get(host, 0) > time.monotonic()

    def wants(self, request):
        path = request.path.split("?", 1)[0]
        if request.method == "POST":
            # The YouTube app. Pages send the same, but with this header, and have the guard.
            return bool(request.pretty_host.endswith(".googlevideo.com") and "sec-fetch-dest" not in request.headers
                        and path in ("/videoplayback", "/initplayback"))
        if request.method != "GET" or request.path.startswith("/.well-known/pureline/") or OTHER.search(path):
            return False
        # A page's own scripts and documents: the page guard covers their video.
        if request.headers.get("sec-fetch-dest", "").lower() not in ("", "video"):
            return False
        return bool("applecoremedia" in request.headers.get("user-agent", "").lower() or NAMES.search(path)
                    or MARKS.search(request.path) or self.known(request.pretty_host))

    def requestheaders(self, flow):
        request = flow.request
        for name in ("x-pureline-origin", "x-pureline-token"):
            request.headers.pop(name, None)  # never accepted from outside
        if flow.response is not None or self.token is None or not self.wants(request):
            return
        flow.metadata["pureline_media"] = True  # before the image filter takes a place for it

    def request(self, flow):
        # The other addons have seen the real address by now.
        request = flow.request
        if not flow.metadata.get("pureline_media") or flow.response is not None:
            return
        host = request.pretty_host
        host = f"[{host}]" if ":" in host else host
        plain = {"http": 80, "https": 443}.get(request.scheme) == request.port
        origin = f"{request.scheme}://{host}" + ("" if plain else f":{request.port}")
        request.scheme, request.host, request.port = "http", "127.0.0.1", self.port
        request.headers["x-pureline-origin"] = origin
        request.headers["x-pureline-token"] = self.token

    def responseheaders(self, flow):
        request, response = flow.request, flow.response
        if flow.metadata.get("pureline_media") or response is None or response.status_code not in (200, 206):
            return
        if not response.headers.get("content-type", "").lower().startswith(VIDEO):
            return
        host = request.pretty_host
        if self.known(host):
            return
        self.hosts = {h: t for h, t in self.hosts.items() if t > time.monotonic()}
        if len(self.hosts) < KNOWN_HOSTS:
            self.hosts[host] = time.monotonic() + KNOWN_SECONDS
        if self.wants(request):
            flow.response = http.Response.make(307, b"", {"location": request.pretty_url, "cache-control": "no-store",
                                                                 # Untyped answers are taken for images.
                                                                 "content-type": "text/plain"})
            # The first answer is still arriving and must not follow the redirect.
            flow.response.stream = lambda data: b""


addons = [MediaRoute()]
