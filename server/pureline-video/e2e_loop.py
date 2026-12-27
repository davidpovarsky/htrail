"""Chromium regression for failed scout groups. Run with python e2e_loop.py."""
from pathlib import Path

from playwright.sync_api import sync_playwright

# As in e2e_check.check_recovery, drive the scout directly to control picture times.
GUARD = Path(__file__).with_name("video_guard.js").read_text().replace(
    "watch(document);", "window.Guard = Guard;")

SETUP = """([duration, count]) => {
  const v = window.viewer = document.createElement("video");
  v.loop = true;
  document.body.append(v);
  document.body.style.height = "3000px";
  Object.defineProperties(v, {duration:{value:duration}, currentTime:{value:duration - .02, writable:true}});
  const g = window.guard = new Guard(v);
  g.reset("");
  const s = g.scout = document.createElement("canvas");
  s.videoWidth = s.width = s.videoHeight = s.height = 32;
  s.load = () => {};
  const ctx = s.getContext("2d");
  window.framesSent = [];
  window.draw = i => {
    ctx.fillStyle = ["red", "green", "blue", "yellow", "purple"][i];
    ctx.fillRect(0, 0, 32, 32);
  };
  for (let i = 0; i < count; i++) {
    draw(i);
    framesSent.push(s.toDataURL("image/jpeg", .82).split(",")[1]);
    g.see(i * .25, g.token);
  }
  ctx.clearRect(0, 0, 32, 32);
  window.states = () => framesSent.map((_, i) => g.known(i));
}"""

SERVICE = """() => {
  const timer = window.setTimeout;
  window.setTimeout = (fn, ms, ...args) => timer(fn, ms === 5000 ? 180 : ms === 400 ? 20 : ms, ...args);
  window.calls = [];
  window.available = false;
  window.active = window.peak = 0;
  window.fetch = async (_, {body}) => {
    const bytes = new Uint8Array(await body.arrayBuffer());
    const i = framesSent.indexOf(btoa(String.fromCharCode(...bytes)));
    calls.push(i);
    if (calls.filter(n => n === i).length > 4) {
      peak = Math.max(peak, ++active);
      await new Promise(resolve => timer(resolve, window.slow ? 300 : 40));
      active--;
    }
    return new Response(JSON.stringify(available ? {action:"allow"} : {}));
  };
}"""


def check(browser, duration, count, mode="recover"):
    page = browser.new_page()
    try:
        page.evaluate(SERVICE)
        if mode == "slow":
            page.evaluate("window.slow = true")
        page.add_script_tag(content=GUARD)
        page.evaluate(SETUP, [duration, count])
        page.wait_for_function("calls.length === 4 * framesSent.length")
        assert page.evaluate("states().every(x => x === 0)")
        if mode in ("reset", "dispose", "scroll"):
            page.evaluate({"reset": "viewer.src = 'data:video/mp4,'; guard.update()",
                           "dispose": "guard.dispose()", "scroll": "scrollTo(0, 1500)"}[mode])
            page.wait_for_timeout(450)
            assert page.evaluate("calls.length") == count * 4
            if mode != "scroll":
                return
            page.evaluate("scrollTo(0, 0)")
        # Keep failing through the first delayed attempt. Its group must go to the back.
        page.wait_for_function("calls.length > 4 * framesSent.length && !active", timeout=1500)
        assert page.evaluate("states().every(x => x === 0)")
        page.evaluate("available = true")
        page.wait_for_function("states().every(x => x === 1)", timeout=3500)
        states, retries, peak = page.evaluate("[states(), calls.slice(4 * framesSent.length), peak]")
        assert states == [1] * count, (duration, count, mode, states, retries)
        assert sorted(retries) == sorted([*range(count), retries[0]]), retries
        assert len(set(retries[:count])) == count and retries[-1] == retries[0], retries
        assert peak == 1, peak
    finally:
        page.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for duration in (.8, 3, 8):
            for count in (2, 3):
                check(browser, duration, count)
        check(browser, 3, 2, "slow")
        for mode in ("scroll", "reset", "dispose"):
            check(browser, 3, 3, mode)
        browser.close()
    print("loop recovery ok")
