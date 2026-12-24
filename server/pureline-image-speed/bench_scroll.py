"""Private scroll benchmark: a page of images, then a scroll to new images 1.5 s later.

Runs a separate relay and proxy on loopback ports with the production CPU and memory
limits. Never touches the live services. Run as root:
  bench_scroll.py <release dir> <label> [images per screen] [seed]
BENCH_FRAMES=2 adds a playing video: that many video frames are always being judged.
BENCH_MEMORY=1 then restarts the proxy and loads the same page again, with the answer
store on: the relay must not see a single image, and every answer must be the same.
"""
import asyncio
import io
import json
import os
import pathlib
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageEnhance

B = pathlib.Path("/srv/pureline-poc")
R = pathlib.Path(sys.argv[1]).resolve()
LABEL = sys.argv[2]
COUNT = int(sys.argv[3]) if len(sys.argv) > 3 else 60
SEED = int(sys.argv[4]) if len(sys.argv) > 4 else 1
RELAY_CPU = os.environ.get("BENCH_RELAY_CPU", "50%")
FRAMES = int(os.environ.get("BENCH_FRAMES", "0"))
MEMORY = os.environ.get("BENCH_MEMORY") == "1"
SCROLL_AFTER = 1.5


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_images():
    """Unique bytes per image, so no cache can answer: 75% thumbnails, 25% full size."""
    rnd, items = random.Random(SEED), {}
    sources = sorted((B / "official-candidate/fixtures").glob("*.jpg"))
    for i in range(COUNT * 2):
        path = sources[i % len(sources)]
        with Image.open(path) as im:
            im = im.convert("RGB")
        if i % 4:
            im.thumbnail((rnd.randint(300, 480),) * 2)
        im = ImageEnhance.Brightness(im).enhance(rnd.uniform(.97, 1.03))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=rnd.randint(80, 92))
        items[f"/{i}.jpg"] = (out.getvalue(), "blur" if path.name.startswith("woman") else "allow")
    return items


async def port_open(port, limit):
    async with asyncio.timeout(limit):
        for _ in range(limit * 5):
            try:
                _, w = await asyncio.open_connection("127.0.0.1", port)
                w.close()
                return
            except OSError:
                await asyncio.sleep(.2)
    raise TimeoutError(port)


def summary(rows):
    v = sorted(r["done"] for r in rows)
    return {"first": round(v[0], 2), "half": round(statistics.median(v), 2),
            "p90": round(v[int(len(v) * .9)], 2), "all": round(v[-1], 2)}


async def main():
    items = make_images()
    relay, proxy = free_port(), free_port()
    units = [f"pureline-bench-relay-{relay}", f"pureline-bench-proxy-{proxy}"]
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="pureline-bench-", dir=B / "modal-client"))
    subprocess.check_call(["chown", "chatgpt-agent:chatgpt-agent", str(tmp)])
    conf = tmp / "proxy.toml"
    conf.write_text((R / "production.toml").read_text().replace("enabled = true", "enabled = false"))
    if MEMORY:  # a store of its own, never the live one
        text = (R / "production.toml").read_text().replace(str(B / "cache/verdicts"), str(tmp / "verdicts"))
        assert str(tmp / "verdicts") in text
        conf.write_text(text)
    os.chmod(conf, 0o644)
    env = {"MODAL_CONFIG_PATH": "/home/chatgpt-agent/.modal.toml", "PURELINE_RELAY_PORT": str(relay),
           "PYTHONDONTWRITEBYTECODE": "1"}

    def start(unit, cpu, memory, args):
        cmd = ["systemd-run", "--quiet", "--collect", f"--unit={unit}", "--uid=chatgpt-agent",
               "--gid=chatgpt-agent", "-p", f"CPUQuota={cpu}", "-p", f"MemoryMax={memory}",
               "-p", "RuntimeMaxSec=300"]
        cmd += [f"--setenv={k}={v}" for k, v in env.items()]
        subprocess.check_call(cmd + [str(a) for a in args])

    async def origin(reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            body, _ = items[head.split(b" ")[1].decode()]
            await asyncio.sleep(.06)  # a typical image CDN round trip
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n"
                         b"Connection: close\r\n\r\n" % len(body) + body)
            await writer.drain()
        except (OSError, KeyError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(origin, "127.0.0.1", 0, backlog=512)
    oport = server.sockets[0].getsockname()[1]

    async def fetch(name, zero):
        reader, writer = await asyncio.open_connection("127.0.0.1", proxy)
        writer.write((f"GET http://127.0.0.1:{oport}{name} HTTP/1.1\r\nHost: 127.0.0.1:{oport}\r\n"
                      "Accept: image/*\r\nSec-Fetch-Dest: image\r\nConnection: close\r\n\r\n").encode())
        await writer.drain()
        data = await asyncio.wait_for(reader.read(), 90)
        writer.close()
        done = time.monotonic() - zero
        head, body = data.split(b"\r\n\r\n", 1)
        headers = {k.lower(): v.strip() for k, _, v in
                   (line.partition(":") for line in head.decode("latin1").split("\r\n")[1:])}
        return {"done": done, "action": headers.get("x-local-image-filter"),
                "reason": headers.get("x-local-image-filter-reason"), "expected": items[name][1],
                "bytes": len(body), "same": body == items[name][0], "body": hash(body)}

    frames = []

    async def play(slot):
        """One frame after another, each unique, like the page script sends them."""
        path = sorted((B / "official-candidate/fixtures").glob("*.jpg"))[slot]
        with Image.open(path) as im:
            im = im.convert("RGB")
        im.thumbnail((960, 960))
        n = 0
        while True:
            n += 1
            out = io.BytesIO()
            im.save(out, "JPEG", quality=80, comment=b"%d-%d" % (slot, n))
            sent = time.monotonic()
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy)
            writer.write((f"POST http://127.0.0.1:{oport}/.well-known/pureline/frame HTTP/1.1\r\n"
                          f"Host: 127.0.0.1:{oport}\r\nContent-Type: image/jpeg\r\n"
                          f"Content-Length: {out.tell()}\r\nConnection: close\r\n\r\n").encode() + out.getvalue())
            data = await asyncio.wait_for(reader.read(), 60)
            writer.close()
            frames.append((time.monotonic() - sent, data.split(b" ", 2)[1].decode()))

    async def picture():
        """A picture written into a page, as image_guard.js sends it."""
        body = items["/1.jpg"][0]
        reader, writer = await asyncio.open_connection("127.0.0.1", proxy)
        writer.write((f"POST http://127.0.0.1:{oport}/.well-known/pureline/picture HTTP/1.1\r\n"
                      f"Host: 127.0.0.1:{oport}\r\nContent-Type: image/jpeg\r\n"
                      f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n").encode() + body)
        data = await asyncio.wait_for(reader.read(), 60)
        writer.close()
        return json.loads(data.split(b"\r\n\r\n", 1)[1])["action"]

    try:
        start(units[0], RELAY_CPU, "512M",
              [B / "modal-client/.venv/bin/python", "-B", R / "modal_relay.py"])
        await port_open(relay, 125)
        start_proxy = lambda: start(units[1], "150%", "2G",
              [B / ".venv/bin/mitmdump", "--mode", f"regular@127.0.0.1:{proxy}",
               "--set", f"confdir={tmp}/certs", "--set", f"local_image_filter_config={conf}",
               "--set", "flow_detail=0", "--set", "connection_strategy=lazy", "-q",
               "-s", R / "modal_addon.py", *(["-s", R / "video_addon.py"] if FRAMES or MEMORY else [])])
        start_proxy()
        await port_open(proxy, 40)
        await asyncio.sleep(4)  # the proxy opens its port before the workers are ready
        names = list(items)
        playing = [asyncio.create_task(play(n)) for n in range(FRAMES)]
        zero = time.monotonic()
        first = [asyncio.create_task(fetch(n, zero)) for n in names[:COUNT]]
        await asyncio.sleep(SCROLL_AFTER)
        second_zero = time.monotonic()
        second = [asyncio.create_task(fetch(n, second_zero)) for n in names[COUNT:]]
        a, b = await asyncio.gather(*first), await asyncio.gather(*second)
        for task in playing:
            task.cancel()
        wall = max(max(r["done"] for r in a), SCROLL_AFTER + max(r["done"] for r in b))
        blurred = [r["bytes"] for r in a + b if r["action"] == "blur"] or [0]
        print(json.dumps({
            "label": LABEL, "images": len(items), "wall_s": round(wall, 2),
            "per_second": round(len(items) / wall, 1),
            "first_screen_s": summary(a), "after_scroll_s": summary(b),
            "top_12_first_screen_s": round(max(r["done"] for r in a[:12]), 2),
            "top_12_after_scroll_s": round(max(r["done"] for r in b[:12]), 2),
            "blur_kb_median": round(statistics.median(blurred) / 1024),
            "unexpected": [(i, r["action"], r["reason"]) for i, r in enumerate(a + b)
                           if r["action"] != r["expected"]],
            "frames": {"count": len(frames), "failed": sum(s != "200" for _, s in frames),
                       "median_s": round(statistics.median([t for t, _ in frames] or [0]), 2)},
            "original_leaked": sum(r["action"] != "allow" and r["same"] for r in a + b),
        }))
        if MEMORY:
            judged = lambda: subprocess.run(["journalctl", "-u", units[0], "--no-pager", "-o", "cat"],
                                            capture_output=True, text=True).stdout.count('"image_result"')
            embedded = [await picture()]
            subprocess.check_call(["systemctl", "stop", units[1]])
            before = judged()
            start_proxy()
            await port_open(proxy, 40)
            await asyncio.sleep(4)
            zero = time.monotonic()
            again = await asyncio.gather(*(fetch(n, zero) for n in names[:COUNT]))
            embedded.append(await picture())
            print(json.dumps({"after_restart_s": summary(again), "judged_again": judged() - before, "embedded": embedded,
                              "different": sum((x["action"], x["body"]) != (y["action"], y["body"]) for x, y in zip(a, again)),
                              "store_kb": sum(f.stat().st_size for f in (tmp / "verdicts").iterdir()) // 1024}))
        print(subprocess.run(["systemctl", "show", *units, "-p", "MemoryPeak", "-p", "CPUUsageNSec"],
                             capture_output=True, text=True).stdout.split())
    finally:
        log = subprocess.run(["journalctl", "-u", units[0], "--no-pager", "-o", "cat"],
                             capture_output=True, text=True).stdout
        pathlib.Path(f"/tmp/bench-{LABEL}.log").write_text(log)
        for unit in units:
            subprocess.run(["systemctl", "stop", unit], capture_output=True)
        subprocess.run(["rm", "-rf", str(tmp)])
        server.close()


asyncio.run(main())
