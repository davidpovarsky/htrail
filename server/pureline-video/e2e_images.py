"""Browser check for pictures written into the page, with a real proxy and a stand-in classifier.

Red picture = must never be seen, green = must appear in the end. What counts is the pixels
of screenshots taken while the page loads, not the state of the script. Usage:
    python e2e_images.py [chrome|webkit] [path of the browser program] [case=name]
"""
import asyncio
import base64
import io
import json
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mitmproxy.options import Options
from mitmproxy.tools.dump import DumpMaster
from PIL import Image, ImageDraw
from playwright.async_api import async_playwright

from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent / "pureline-video-apps"))
import video_addon

CHANNEL = sys.argv[1] if len(sys.argv) > 1 else "chrome"
PROGRAM = sys.argv[2] if len(sys.argv) > 2 else None


def picture(color, seed=0, size=(200, 150)):
    """Coloured stripes with noise: long as a real thumbnail, and pale once blurred."""
    rng = random.Random(seed)
    image = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(image)
    for x in range(0, size[0], 16):
        draw.rectangle((x, 0, x + 7, size[1]), "white")
    for _ in range(300):
        x, y, d = rng.randrange(size[0]), rng.randrange(size[1]), rng.randrange(40)
        draw.point((x, y), tuple(max(0, c - d) for c in color))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


RED, GREEN = picture((230, 20, 20)), picture((20, 190, 20))
ICON = "data:image/svg+xml," + "%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24'%3E%3Crect width='24' height='24' fill='%2314be14'/%3E%3C/svg%3E"
SIZE = "width=200 height=150"
BLOB = "fetch(%s).then(r=>r.blob()).then(b=>{const i=new Image(200,150);i.src=URL.createObjectURL(b);document.body.append(i)})"
# name: (page, extra headers, green must appear)
CASES = {
    "plain": (f"<img {SIZE} src='{RED}'><img {SIZE} src='{GREEN}'>", {}, True),
    # As Google Images does it: a spacer first, the picture from a script right after.
    "script": (f"<img id=a {SIZE} src='data:image/gif;base64,R0lGODlhAQABAIAAAP///////yH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=='>"
               f"<img id=b {SIZE}><script nonce=x>a.src='{RED}';b.src='{GREEN}'</script>", {
                   "content-security-policy": "script-src 'nonce-x' 'strict-dynamic'; object-src 'none'"}, True),
    "swap": (f"<img id=a {SIZE} src='{GREEN}'><script>setTimeout(()=>a.src='{RED}',1500)</script>", {}, None),
    # Google Images: the first pictures are embedded, then a file replaces each one. The file takes a while.
    "handover": (f"<img id=a {SIZE} src='data:image/gif;base64,R0lGODlhAQABAIAAAP///////yH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=='>"
                 f"<script>setTimeout(()=>a.src='{RED}',300);setTimeout(()=>a.src='/file/green',450)</script>", {}, True),
    # The same with a file that never arrives: nothing may stay visible or loop.
    "handover-missing": (f"<img id=a {SIZE} src='{RED}'><img {SIZE} src='{GREEN}'><script>setTimeout(()=>a.src='/file/none',100)</script>", {}, True),
    "copied-mark": (f"<img data-pureline-picture {SIZE} src='{RED}'><img {SIZE} src='{GREEN}'>", {}, True),
    "blob": (f"<script>{BLOB % repr(RED)};{BLOB % repr(GREEN)}</script>", {}, True),
    "background": (f"<div style='width:200px;height:150px;background-image:url({RED})'></div>"
                   f"<div style='width:200px;height:150px;background-image:url({GREEN})'></div>", {}, True),
    "shadow": (f"<div id=h></div><script>h.attachShadow({{mode:'open'}}).innerHTML=`<img {SIZE} src='{RED}'><img {SIZE} src='{GREEN}'>`</script>", {}, True),
    "picture": (f"<picture><source srcset='{RED}'><img {SIZE} src='{GREEN}'></picture><picture><source srcset='{GREEN}'><img {SIZE}></picture>", {}, True),
    "srcset": (f"<img {SIZE} srcset='{RED} 1x'><img {SIZE} srcset='{GREEN} 1x'>", {}, True),
    # A page that puts its own picture back whenever something changes it.
    "stubborn": (f"<img id=a {SIZE} src='{RED}'><img {SIZE} src='{GREEN}'><script>new MutationObserver(()=>{{if(a.src!=='{RED}')a.src='{RED}'}}).observe(a,{{attributes:true}})</script>", {}, True),
    # Styled spacers and pictures, as on Bing: these once sent the script into an endless loop.
    "styled": (f"<img style='color:red' src='data:image/gif;base64,R0lGODlhAQABAIAAAP///////yH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=='>"
               f"<img style='color:red' {SIZE} src='{RED}'><img style='color:red' {SIZE} src='{GREEN}'>", {}, True),
    "icon": (f"<img src=\"{ICON}\" width=24 height=24>", {}, True),
    "sixty": ("".join(f"<img width=80 height=60 src='{picture((230, 20, 20) if i % 2 else (20, 190, 20), i)}'>" for i in range(60)), {}, True),
}


ONLY = [a[5:] for a in sys.argv if a.startswith("case=")]
CASES = {n: c for n, c in CASES.items() if not ONLY or n in ONLY}


class Site(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/file/"):
            time.sleep(1.5)
            body = base64.b64decode(GREEN.split(",")[1]) if self.path.endswith("green") else b""
            self.send_response(200 if body else 404)
            self.send_header("content-type", "image/jpeg"); self.send_header("content-length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
            return
        html, headers, _ = CASES.get(self.path.strip("/"), ("", {}, None))
        body = f"<!doctype html><html><head><title>t</title></head><body style='margin:0;background:#fff'>{html}".encode()
        self.send_response(200)
        for key, value in {"content-type": "text/html", "content-length": str(len(body)), **headers}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)


async def classify(body):
    await asyncio.sleep(0.3)
    r, g, _ = Image.open(io.BytesIO(body)).convert("RGB").resize((1, 1)).getpixel((0, 0))
    return "blur" if r > g else "allow"


class ToSite:
    def __init__(self, port):
        self.port = port

    def requestheaders(self, flow):
        flow.request.host, flow.request.port = "127.0.0.1", self.port
        flow.request.stream = True      # as the live image add-on does

    def responseheaders(self, flow):
        flow.response.stream = True


def sharp(shot, channel):
    """Share of the page in the full, unblurred colour. The blur also desaturates."""
    image = Image.open(io.BytesIO(shot)).convert("RGB")
    image.thumbnail((350, 350), Image.NEAREST)
    hits = sum(1 for p in image.getdata() if p[channel] > 160 and max(p[:channel] + p[channel + 1:]) < 60)
    return hits / (image.width * image.height)


async def main():
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    master = DumpMaster(Options(listen_host="127.0.0.1", listen_port=0), with_termlog=False, with_dumper=False)
    guard = video_addon.PurelineVideo(classify)
    use_guard = "--without" not in sys.argv     # proves that the check itself sees a leak
    master.addons.add(ToSite(site.server_port), *([guard] if use_guard else []))
    proxy = asyncio.create_task(master.run())
    while not (server := master.addons.get("proxyserver")).listen_addrs():
        await asyncio.sleep(.05)
    port = server.listen_addrs()[0][1]
    failed = False
    async with async_playwright() as p:
        engine, options = (p.webkit, {}) if CHANNEL == "webkit" else (p.chromium, {"channel": CHANNEL})
        if PROGRAM and not PROGRAM.startswith(("--", "case=")):
            options = {"executable_path": PROGRAM}
        browser = await engine.launch(proxy={"server": f"http://127.0.0.1:{port}", "bypass": "<-loopback>"}, **options)
        for name, (_, _, wanted) in CASES.items():
            page = await browser.new_page(viewport={"width": 700, "height": 500})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text[:150]) if m.type == "error" else None)
            await page.goto(f"http://site.test/{name}", wait_until="commit")
            red, green, start, shots = 0, [], asyncio.get_running_loop().time(), 0
            while (now := asyncio.get_running_loop().time() - start) < (3.5 if name in ("swap", "sixty", "handover") else 2):
                try:
                    shot = await page.screenshot()
                except Exception:   # Chrome refuses during the navigation itself
                    await asyncio.sleep(.03)
                    continue
                shots += 1
                red = max(red, sharp(shot, 0))
                green.append((round(now, 2), sharp(shot, 1)))
            first = next((t for t, share in green if share > .001), None)
            bad = red > .0005 or (wanted and green[-1][1] < .001) or (name == "swap" and first is None)
            failed |= bad
            print("FAIL" if bad else "ok  ", name, json.dumps({
                "shots": shots, "red_seen": round(red, 4), "green_at_end": round(green[-1][1], 4),
                "green_first_s": first, "errors": errors[:2]}), flush=True)
            await page.close()
        await browser.close()
    print("addon", guard.counts)
    master.shutdown()
    await proxy
    return failed


sys.exit(asyncio.run(main()))
