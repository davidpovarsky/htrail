"""Browser check with a local site, a real proxy and a stand-in classifier.

Red picture = must stay hidden, green = may be shown. Usage:
    python e2e_check.py <folder with clip.mp4 and frag.mp4> [browser channel] [case]
"""
import asyncio
import io
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mitmproxy.options import Options
from mitmproxy.tools.dump import DumpMaster
from PIL import Image
from playwright.async_api import async_playwright

sys.path.append(str(Path(__file__).resolve().parent.parent / "pureline-video-apps"))
import video_addon

MEDIA = Path(sys.argv[1]).resolve()
CHANNEL = sys.argv[2] if len(sys.argv) > 2 else "chrome"
ONLY = sys.argv[3] if len(sys.argv) > 3 else None
BLOCKED = (4.0, 7.0)
# The check reads the guard's state; the shipped script does not expose it.
_hook = video_addon.SCRIPT_TEXT.replace(
    "const guards = new Map();", "const guards = window.__guards = new Map();")
video_addon.INJECTED = video_addon.INJECTED.replace(video_addon.SCRIPT_TEXT.encode(), _hook.encode())
video_addon.SCRIPT_HASH = video_addon.csp_hash(_hook)
STATE = """() => { const v=document.querySelector('video'), g=__guards.get(v), s=g.scout;
 const n=Math.max(-1, ...g.cells.keys())+1;
 return [v.currentTime, s&&s.currentTime, s&&s.readyState, s&&s.paused, s&&s.playbackRate, g.marks.length,
   Array.from({length:n},(_,c)=>g.cells.has(c)?g.known(c):'-').join('')].join(' ') }"""
MSE = """<script>const v=document.querySelector('video'),m=new MediaSource();v.src=URL.createObjectURL(m);
m.onsourceopen=async()=>{const s=m.addSourceBuffer('video/mp4; codecs="avc1.4d401e"');
const b=await(await fetch('/frag.mp4')).arrayBuffer();const n=60000;
for(let i=0;i<b.byteLength;i+=n){s.appendBuffer(b.slice(i,i+n));await new Promise(r=>s.onupdateend=r)}
m.endOfStream()}</script>"""
TAG = "<video muted autoplay playsinline width=640 height=360 %s></video>"
CASES = {
    "file": (TAG % "src=/clip.mp4", {}),
    "cross-origin": (TAG % "src=http://media.test/clip.mp4", {}),
    "mse": (TAG % "" + MSE, {}),
    "strict-csp": (TAG % "src=/clip.mp4", {
        "content-security-policy": "default-src 'none'; media-src 'self'"}),
    # The whole-video rule is on for these: once closed, the green end stays hidden too.
    "whole-file": (TAG % "src=/clip.mp4", {}),
    "whole-mse": (TAG % "" + MSE, {}),
}


class Site(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        name = self.path.strip("/")
        headers = {}
        if name in CASES:
            html, headers = CASES[name]
            body = ("<!doctype html><html><head><title>t</title></head>"
                    f"<body style='margin:0'>{html}").encode()
            kind = "text/html"
        elif name in ("clip.mp4", "frag.mp4"):
            body, kind = (MEDIA / name).read_bytes(), "video/mp4"
        else:
            body, kind = b"", "text/plain"
        status = 200
        if (wanted := self.headers.get("range")) and kind == "video/mp4":
            a, b = wanted.split("=")[1].split("-")
            a, b = int(a), int(b or len(body) - 1)
            headers = {"content-range": f"bytes {a}-{b}/{len(body)}"}
            body, status = body[a:b + 1], 206
        self.send_response(status)
        for key, value in {"content-type": kind, "content-length": str(len(body)),
                           "accept-ranges": "bytes", **headers}.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass


async def classify(body):
    await asyncio.sleep(0.5)  # measured round trip of the real service
    image = Image.open(io.BytesIO(body)).convert("RGB")
    red, green, _ = image.getpixel((image.width // 2, image.height - 10))
    return "blur" if red > green else "allow"


class Rule:
    enabled = False

    def current(self):
        return {"enabled": self.enabled, "share": .2, "at_least": 2}


class ToSite:
    def __init__(self, port):
        self.port = port

    def requestheaders(self, flow):
        flow.request.host, flow.request.port = "127.0.0.1", self.port
        flow.request.stream = True      # as the live image add-on does

    def responseheaders(self, flow):
        flow.response.stream = True


SAMPLER = """() => { window.log=[]; const v=document.querySelector('video');
 const c=document.createElement('canvas').getContext('2d',{willReadFrequently:true});
 const red=()=>{ try { c.drawImage(v,0,0,64,36); const d=c.getImageData(32,34,1,1).data; return d[0]>d[1] }
   catch (_) { return null } };
 const f=(n,m)=>{ log.push([performance.now(), m.mediaTime, v.hasAttribute('data-pureline-clear'), red()]);
   v.requestVideoFrameCallback(f)};
 v.requestVideoFrameCallback(f); v.currentTime=0; v.play() }"""


async def check_recovery(browser):
    """Exercise both recovery paths with real guard state and short, controlled timers."""
    page = await browser.new_page()
    try:
        # Drive one Guard directly to avoid depending on media decoder timing.
        guard = video_addon.INJECTED.decode().replace("const REQUEST_MS = 25000", "const REQUEST_MS = 2200")
        guard = guard.replace("await delay(5000)", "await delay(600)")
        guard = guard.replace("watch(document);", "window.Guard = Guard;")
        await page.set_content("""<script>
          let calls = 0, aborted = false, phase = "scout";
          window.fetch = async (_, {signal}) => {
            calls++;
            if (phase === "scout" && calls <= 4) return new Response("", {status:503});
            if (phase === "live" && calls === 2) return new Promise((resolve,reject) => {
              signal.addEventListener("abort", () => {aborted=true; reject(new Error("aborted"))});
            });
            return new Response(JSON.stringify({action:"allow"}));
          };
        </script>""" + guard)
        await page.evaluate("""() => {
          window.v = document.createElement('video');
          v.muted = v.playsInline = true;
          document.body.append(v);
          const g = window.guard = new Guard(v);
          // Both retry checks fall in the unsampled tail of this one-group loop.
          v.loop = true;
          Object.defineProperties(v, {duration:{value:0.8}, currentTime:{value:0.78}});
          g.key = ""; g.token = {}; g.bad = new Set(); g.good = new Set();
          const scout = document.createElement('canvas');
          scout.videoWidth = scout.width; scout.videoHeight = scout.height;
          g.scout = scout;
          g.see(0, g.token);
        }""")
        await page.wait_for_function("calls === 4", timeout=5000)
        assert await page.evaluate("guard.known(0) === 0")
        await page.wait_for_function("guard.known(0) === 1", timeout=5000)
        assert await page.evaluate("calls === 5")
        await page.evaluate("""() => {
          const g=guard;
          g.scout=null; phase="live"; calls=0;
          window.c=document.createElement('canvas');
          c.videoWidth=c.width; c.videoHeight=c.height; c.readyState=2;
          g.video=c;
          window.verdict=()=>g.verdict();
          verdict();
        }""")
        await page.wait_for_function("verdict() === 1", timeout=3000)
        await page.wait_for_function("verdict() === 0 && calls === 2 && !aborted", timeout=3000)
        await page.wait_for_function("verdict() === 1 && aborted && calls === 3", timeout=5000)
        await page.evaluate("""() => {
          HTMLCanvasElement.prototype.toBlob = () => {throw new Error("unreadable")};
          guard.live = null;
          verdict();
        }""")
        await page.wait_for_function("!guard.liveBusy && guard.live?.verdict === 0", timeout=2000)
    finally:
        await page.close()


async def main():
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    master = DumpMaster(Options(listen_host="127.0.0.1", listen_port=0),
                        with_termlog=False, with_dumper=False)
    guard = video_addon.PurelineVideo(classify)
    guard.limit = Rule()
    master.addons.add(ToSite(site.server_port), guard)
    started = asyncio.Event()

    class Started:
        def running(self):
            started.set()

    master.addons.add(Started())
    proxy = asyncio.create_task(master.run())
    await started.wait()
    port = master.addons.get("proxyserver").listen_addrs()[0][1]
    failed = False
    async with async_playwright() as p:
        engine, options = (p.webkit, {}) if CHANNEL == "webkit" else (p.chromium, {"channel": CHANNEL})
        browser = await engine.launch(
            proxy={"server": f"http://127.0.0.1:{port}", "bypass": "<-loopback>"}, **options)

        async def case(name):
            guard.limit.enabled = name.startswith("whole")
            page = await browser.new_page(viewport={"width": 700, "height": 420})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            await page.goto(f"http://site.test/{name}", wait_until="commit")
            await page.wait_for_selector("video", state="attached")
            await page.evaluate(SAMPLER)
            await page.wait_for_timeout(700)
            await page.screenshot(path=str(MEDIA / f"{name}-start.png"))
            await page.wait_for_timeout(4800)
            await page.screenshot(path=str(MEDIA / f"{name}-blocked.png"))
            states = []
            for _ in range(5):
                states.append(await page.evaluate(STATE))
                await page.wait_for_timeout(1300)
            log = await page.evaluate("log")
            closed = await page.evaluate("[...__guards.values()].some(g => g.closed)")
            await page.close()
            # The displayed colour decides; the clock only where pixels are unreadable,
            # since reordered frames can shift a picture by a frame or two.
            rows = [(w, t, clear, red if red is not None else BLOCKED[0] <= t < BLOCKED[1])
                    for w, t, clear, red in log]
            leaks = [round(t, 2) for _, t, clear, red in rows if clear and red]
            safe = [clear for _, _, clear, red in rows if not red]
            first = next((round(w - log[0][0]) for w, _, clear, _ in rows if clear), None)
            return name, {
                "frames": len(log), "blocked_frames": sum(r[3] for r in rows), "leaked_count": len(leaks), "leaked": leaks[:5],
                "closed": closed, "end_frames": sum(t >= 7.5 for _, t, _, _ in rows),
                "end_shown": sum(bool(clear) for _, t, clear, _ in rows if t >= 7.5),
                "allowed_part_shown": round(sum(safe) / max(1, len(safe)), 2),
                "first_shown_ms": first, "errors": errors[:3],
                **({"states": states} if ONLY else {})}

        # One at a time: a browser throttles pages that are not in front.
        for name in [n for n in CASES if ONLY in (None, n)]:
            name, result = await case(name)
            if name.startswith("whole"):
                bad = not result["closed"] or result["end_shown"] or not result["end_frames"]
            else:
                bad = result["closed"] or result["allowed_part_shown"] < .5
            failed |= bool(result["leaked_count"] or bad)
            print(name, json.dumps(result), flush=True)
        if ONLY in (None, "recovery"):
            await check_recovery(browser)
            print("recovery ok", flush=True)
        await browser.close()
    print("addon", guard.counts)
    master.shutdown()
    await proxy
    return failed


sys.exit(asyncio.run(main()))
