"""Staging check: a real sleeping GPU, four images at once, through a private relay port."""
import concurrent.futures, json, os, pathlib, sys, time, urllib.request
B = pathlib.Path("/srv/pureline-poc")
port, idle = int(sys.argv[1]), float(sys.argv[2])
token = (B / "modal-client/relay.token").read_text().strip()
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def post(path, data=b"", mime=None):
    headers = {"X-Pureline-Token": token, **({"X-Image-Mime": mime} if mime else {})}
    with opener.open(urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers), timeout=60) as r:
        return json.load(r)
names = ["nature.jpg", "man_portrait_1.jpg", "woman_portrait_1.jpg", "woman_portrait_2.jpg"]
def one(name):
    t = time.monotonic()
    try:
        action = post("/filter", (B / "official-candidate/fixtures" / name).read_bytes(), "image/jpeg")["outcome"]["decision"]["action"]
    except Exception as e:
        action = type(e).__name__
    return name, action, round(time.monotonic() - t, 1)
time.sleep(idle)
if len(sys.argv) > 3:
    print("prewarm", post("/warm")); time.sleep(float(sys.argv[3]))
with concurrent.futures.ThreadPoolExecutor(4) as ex:
    rows = list(ex.map(one, names))
print(json.dumps(rows))
sys.exit(0 if [r[1] for r in rows] == ["allow", "allow", "blur", "blur"] else 1)
