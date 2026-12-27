/* Pureline video guard. Injected as the first script of an HTML document.
 *
 * Every <video> starts blurred (the style tag injected before this script does
 * that, so a crash here leaves videos blurred, never open). A hidden muted
 * "scout" copy reads the same media a few seconds ahead; its frames are
 * classified by the filter server, and a moment is shown only once it was
 * allowed. Where no scout is possible the visible frames are checked instead.
 */
(() => {
  "use strict";
  if (window.__purelineVideoGuard) return;
  Object.defineProperty(window, "__purelineVideoGuard", { value: true });

  const ENDPOINT = "/.well-known/pureline/frame";
  const STEP = 0.25;          // seconds of media per timeline cell
  const AHEAD = 20;           // how far the scout may run ahead
  const MAX_GAP = 1.0;        // always classify at least once per media second
  const MOTION_GAP = 0.5;     // and this often while the picture keeps changing
  const MOVED = 10;           // mean thumbnail difference that counts as change
  const CUT = 24;             // difference treated as a different picture
  const PAD = 2;              // cells also hidden on each side of a blocked cell
  const GAP = 1.0;            // longest stretch the scout may drop pictures in
  const SPEED = 2;            // above 2, Safari shows only the key frames of a file
  const FRAME_EDGE = 960;    // 640 missed a small figure that 960 caught
  const PARALLEL = 2;
  const KEPT = 8;            // failed pictures one player keeps for another try
  const REQUEST_MS = 25000;  // server allows 20 seconds, plus transport
  const REFRESH_MS = 700;
  const CLEAR = 1, BLOCK = 2;

  const nativeFetch = window.fetch.bind(window);
  const createElement = Document.prototype.createElement;
  const createObjectURL = URL.createObjectURL;
  const revokeObjectURL = URL.revokeObjectURL;
  const scouts = new WeakSet();
  const guards = new Map();
  const sourcesByUrl = new Map();
  const mirrors = new WeakMap();

  /* ---------- classification ---------- */
  let running = 0;
  const waiting = [];
  let rule = null;            // the customer's whole-video rule, sent with each verdict; null: off
  function pump() {
    while (running < PARALLEL && waiting.length) {
      // Visible, soonest-needed frames first.
      waiting.sort((a, b) => a.rank() - b.rank());
      const job = waiting.shift();
      running++;
      job.send().then(job.resolve, () => job.resolve(0)).finally(() => { running--; pump(); });
    }
  }
  function classify(canvas, rank) {
    return new Promise((resolve) => {
      new Promise((ok) => canvas.toBlob(ok, "image/jpeg", 0.82)).then((blob) => {
        if (!blob) { resolve(0); return; }
        waiting.push({
          rank, resolve,
          send: async () => {
            // A lost response (even after headers) must not hold a page slot forever.
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), REQUEST_MS);
            try {
              const reply = await nativeFetch(ENDPOINT, {
                method: "POST", body: blob, credentials: "omit", cache: "no-store",
                headers: { "content-type": "image/jpeg" }, signal: controller.signal,
              });
              if (!reply.ok) return 0;
              const { action, whole_video } = await reply.json();
              rule = whole_video || null;
              return action === "allow" ? CLEAR : action === "blur" || action === "replace" ? BLOCK : 0;
            } finally { clearTimeout(timer); }
          },
        });
        pump();
      }, () => resolve(0));   // unreadable canvas
    });
  }

  function makeCanvas(w, h) {
    const c = createElement.call(document, "canvas");
    c.width = w; c.height = h;
    return c;
  }
  const thumbContext = () => makeCanvas(24, 24).getContext("2d", { willReadFrequently: true });
  let shared = thumbContext();
  function thumb(video) {
    let d;
    try {
      shared.drawImage(video, 0, 0, 24, 24);
      d = shared.getImageData(0, 0, 24, 24).data;
    } catch (error) {
      // One unreadable video taints a canvas for good; do not spoil the others.
      shared = thumbContext();
      throw error;
    }
    const out = new Uint8Array(24 * 24 * 3);
    for (let i = 0, j = 0; i < d.length; i += 4) { out[j++] = d[i]; out[j++] = d[i + 1]; out[j++] = d[i + 2]; }
    return out;
  }
  function difference(a, b) {
    let sum = 0;
    for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
    return sum / a.length;
  }
  function snapshot(video) {
    const scale = Math.min(1, FRAME_EDGE / Math.max(video.videoWidth, video.videoHeight));
    const c = makeCanvas(Math.max(1, Math.round(video.videoWidth * scale)), Math.max(1, Math.round(video.videoHeight * scale)));
    c.getContext("2d").drawImage(video, 0, 0, c.width, c.height);
    return c;
  }

  /* ---------- Media Source mirroring (YouTube, X, Facebook, most players) ---------- */
  class Mirror {
    constructor(source) {
      this.source = source; this.buffers = []; this.dead = false; this.video = null;
    }
    attach(video) {
      if (this.video || this.dead) return;
      this.video = video;
      const Kind = window.ManagedMediaSource && this.source instanceof window.ManagedMediaSource
        ? window.ManagedMediaSource : window.MediaSource;
      this.media = new Kind();
      this.media.addEventListener("sourceopen", () => {
        revokeObjectURL.call(URL, this.url);
        try {
          this.opened = true;   // readyState can say open before this event runs
          for (const b of this.buffers) this.open(b);
        } catch (error) { this.why = `open ${error.name}: ${error.message}`; this.kill(); }
      }, { once: true });
      video.disableRemotePlayback = true;
      this.url = createObjectURL.call(URL, this.media);
      video.src = this.url;
    }
    add(mime) {
      const b = { mime, queue: [], bytes: 0, target: null };
      this.buffers.push(b);
      if (this.opened && !this.dead) {
        try { this.open(b); } catch (error) { this.why = `add ${error.name}`; this.kill(); }
      }
      return b;
    }
    open(b) {
      b.target = native.addSourceBuffer.call(this.media, b.mime);
      b.target.addEventListener("updateend", () => this.drain(b));
      this.drain(b);
    }
    push(b, op) {
      if (this.dead) return;
      b.queue.push(op);
      if (op.data) b.bytes += op.data.byteLength;
      if (b.bytes > 64 * 1024 * 1024) { this.why = "unused"; this.kill(); }   // never attached: do not hoard
      this.drain(b);
    }
    kill() { this.dead = true; for (const b of this.buffers) b.queue.length = 0; }
    drain(b) {
      const t = b.target;
      while (t && !t.updating && b.queue.length && !this.dead) {
        const op = b.queue[0];
        try {
          if (op.data) native.appendBuffer.call(t, op.data);
          else if (op.remove) native.remove.call(t, op.remove[0], op.remove[1]);
          else if (op.abort) native.abort.call(t);
          else if (op.type) native.changeType.call(t, op.type);
          else if (op.set) t[op.set[0]] = op.set[1];
          b.queue.shift();
          if (op.data) b.bytes -= op.data.byteLength;
        } catch (error) {
          if (error.name === "QuotaExceededError" && !op.retried && t.buffered.length) {
            op.retried = true;
            const end = Math.max(0, (this.video ? this.video.currentTime : 0) - 2);
            if (end > t.buffered.start(0)) { native.remove.call(t, t.buffered.start(0), end); return; }
          }
          this.why = `${error.name}: ${error.message} ${Object.keys(op)} ${op.set || ""}`;
          this.kill();
        }
      }
    }
  }

  const native = {};
  function hookMediaSource(name) {
    const Kind = window[name];
    if (!Kind || !Kind.prototype || !Object.prototype.hasOwnProperty.call(Kind.prototype, "addSourceBuffer")) return;
    const add = Kind.prototype.addSourceBuffer;
    native.addSourceBuffer = native.addSourceBuffer || add;
    Kind.prototype.addSourceBuffer = function (mime) {
      const buffer = add.call(this, mime);
      if (/^video\//i.test(mime)) {
        let mirror = mirrors.get(this);
        if (!mirror) mirrors.set(this, mirror = new Mirror(this));
        mirrors.set(buffer, { mirror, part: mirror.add(mime) });
      }
      return buffer;
    };
  }
  function hookSourceBuffer() {
    if (!window.SourceBuffer) return;
    const proto = SourceBuffer.prototype;
    for (const name of ["appendBuffer", "remove", "abort", "changeType"]) native[name] = proto[name];
    const forward = (buffer, op) => { const m = mirrors.get(buffer); if (m) m.mirror.push(m.part, op); };
    proto.appendBuffer = function (data) {
      const m = mirrors.get(this);
      let copy = null;
      // Players may reuse or transfer the buffer, so copy before the real call.
      if (m && !m.mirror.dead) copy = ArrayBuffer.isView(data)
        ? data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) : data.slice(0);
      native.appendBuffer.call(this, data);
      if (copy) forward(this, { data: copy });
    };
    proto.remove = function (a, b) { native.remove.call(this, a, b); };  // the scout trims itself
    proto.abort = function () { native.abort.call(this); forward(this, { abort: true }); };
    if (native.changeType) proto.changeType = function (type) { native.changeType.call(this, type); forward(this, { type }); };
    for (const name of ["timestampOffset", "appendWindowStart", "appendWindowEnd", "mode"]) {
      const d = Object.getOwnPropertyDescriptor(proto, name);
      if (!d || !d.set) continue;
      Object.defineProperty(proto, name, {
        ...d, set(value) { d.set.call(this, value); forward(this, { set: [name, value] }); },
      });
    }
  }
  hookMediaSource("MediaSource");
  hookMediaSource("ManagedMediaSource");
  hookSourceBuffer();
  URL.createObjectURL = function (object) {
    const url = createObjectURL.call(URL, object);
    if (mirrorable(object)) {
      sourcesByUrl.set(url, object);
      if (!mirrors.has(object)) mirrors.set(object, new Mirror(object));  // before any track exists
    }
    return url;
  };
  function mirrorable(object) {
    return !!object && ((window.MediaSource && object instanceof MediaSource)
      || (window.ManagedMediaSource && object instanceof window.ManagedMediaSource));
  }

  /* ---------- the animated cover ---------- */
  let layer = null;
  function coverLayer() {
    const parent = document.fullscreenElement && document.fullscreenElement.tagName !== "VIDEO"
      ? document.fullscreenElement : document.documentElement;
    if (!layer) {
      const host = createElement.call(document, "pureline-cover");
      const root = host.attachShadow({ mode: "closed" });
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(`
        :host{all:initial;position:fixed;inset:0;z-index:2147483647;pointer-events:none;contain:strict}
        .c{position:absolute;overflow:hidden;opacity:0;transition:opacity .28s ease;will-change:opacity}
        .c.on{opacity:1}
        .c::before{content:"";position:absolute;inset:-40%;
          background:radial-gradient(38% 46% at 32% 38%,rgba(150,190,255,.34),transparent 70%),
                     radial-gradient(42% 50% at 70% 62%,rgba(190,160,255,.28),transparent 70%);
          animation:drift 6s ease-in-out infinite alternate}
        .c::after{content:"";position:absolute;inset:0;
          background:linear-gradient(105deg,transparent 35%,rgba(255,255,255,.2) 50%,transparent 65%);
          transform:translateX(-100%);animation:sweep 1.9s cubic-bezier(.4,0,.2,1) infinite}
        .c.still::before,.c.still::after{display:none}
        p{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);margin:0;padding:8px 16px;
          border-radius:999px;font:500 14px -apple-system,system-ui,sans-serif;color:#fff;white-space:nowrap;
          background:rgba(20,24,34,.46);direction:rtl}
        .small p{display:none}
        video{position:absolute;left:0;bottom:0;width:2px;height:2px;opacity:.01}
        @keyframes drift{from{transform:translate(-5%,-4%) scale(1)}to{transform:translate(6%,5%) scale(1.12)}}
        @keyframes sweep{to{transform:translateX(100%)}}
        @media (prefers-reduced-motion:reduce){.c::before,.c::after{animation:none}}`);
      root.adoptedStyleSheets = [sheet];
      layer = { host, root };
    }
    if (layer.host.parentNode !== parent) parent.appendChild(layer.host);
    return layer.root;
  }

  /* ---------- one guard per visible video ---------- */
  class Guard {
    constructor(video) {
      this.video = video; this.cells = new Map(); this.key = null; this.scout = null;
      this.live = null; this.liveBusy = false; this.liveClearSince = 0;
      this.shown = null; this.cover = null; this.from = 0; this.group = null; this.marks = [];
      this.failed = []; this.retrying = false;
    }
    reset(key) {
      this.key = key; this.cells.clear(); this.marks = []; this.live = null; this.group = null; this.from = 0;
      this.token = {}; this.closed = false; this.bad = new Set(); this.good = new Set();
      this.failed = []; this.retrying = false;
      this.dropScout();
      const src = this.video.currentSrc || this.video.src;
      const object = mirrorable(this.video.srcObject) ? this.video.srcObject : sourcesByUrl.get(src);
      if (!this.video.requestVideoFrameCallback) return;
      const scout = createElement.call(document, "video");
      scouts.add(scout);
      scout.muted = true; scout.playsInline = true; scout.preload = "auto";
      if (object) {
        let mirror = mirrors.get(object);
        if (!mirror) mirrors.set(object, mirror = new Mirror(object));
        if ( mirror.dead || mirror.video) return;
        this.scout = scout; mirror.attach(scout); this.mirror = mirror;
      } else if (/^https?:/.test(src)) {
        // The proxy answers media with a CORS header, so this copy is readable.
        scout.crossOrigin = "anonymous"; scout.src = src;
        this.scout = scout; this.mirror = null;
      } else return;
      // Browsers starve a video that is not on the page, so give it two pixels.
      coverLayer().appendChild(scout);
      this.run(this.token).catch(() => {});
    }
    cell(t) { return Math.floor(t / STEP + 1e-6); }
    /* Whole-video rule: count each second once, whatever pictures were judged in it. */
    count(t, verdict) {
      if (!verdict || this.closed) return;
      (verdict === BLOCK ? this.bad : this.good).add(Math.floor(t / MAX_GAP));
      const bad = this.bad.size;
      if (!rule || bad < rule.at_least || bad < rule.share * (bad + this.good.size)) return;
      this.closed = true;
      this.token = {};          // nothing more to judge
      this.dropScout();
      if (this.mirror) this.mirror.kill();
    }
    /* A cell holds every group of similar pictures seen inside it. */
    known(cell) {
      const groups = this.cells.get(cell);
      if (!groups) return 0;
      let verdict = CLEAR;
      for (const g of groups) { if (g.verdict === BLOCK) return BLOCK; if (!g.verdict) verdict = 0; }
      return verdict;
    }
    at(cell) {
      const verdict = this.known(cell);
      for (let i = cell - PAD; i <= cell + PAD; i++) if (i !== cell && this.known(i) === BLOCK) return BLOCK;
      return verdict;
    }
    async seek(t) {
      const s = this.scout;
      return new Promise((resolve) => {
        const done = () => { clearTimeout(timer); s.removeEventListener("seeked", done); resolve(); };
        const timer = setTimeout(done, 3000);
        s.addEventListener("seeked", done);
        s.currentTime = t;
      });
    }
    /* Keep the scout playing fast just ahead of the viewer. Playing decodes each
     * picture once; jumping from sample to sample was slower than real time. */
    async run(token) {
      const s = this.scout;
      const each = (_, meta) => {
        if (this.token !== token) return;
        s.requestVideoFrameCallback(each);
        this.see(meta.mediaTime, token);
      };
      s.requestVideoFrameCallback(each);
      while (this.token === token) {
        const now = this.video.currentTime;
        let next = this.cell(now);
        const limit = this.cell(now + AHEAD);
        while (next < limit && this.cells.has(next)) next++;
        const t = next * STEP;
        const done = next >= limit || (isFinite(this.video.duration) && t >= this.video.duration - 0.05);
        if (done || !this.visible() || waiting.length > 3 || !s.readyState) {
          if (!s.paused) s.pause();
          await delay(80); continue;
        }
        const lead = s.currentTime - t;
        if (lead < -1.5 || lead > STEP * 3) { this.group = null; await this.seek(t); this.from = next; }
        if (s.paused) { s.playbackRate = SPEED; s.play().catch(() => {}); }
        await delay(80);
      }
    }
    /* One picture from the scout: join the current group or start a new one. */
    see(t, token) {
      let mark;
      try { mark = thumb(this.scout); } catch (_) { this.token = {}; this.scout.pause(); return; }
      const cell = this.cell(t);
      const g = this.group;
      const moved = g ? difference(mark, g.mark) : Infinity;
      const age = g ? t - g.start : Infinity;
      const fresh = !g || t < g.last || t - g.last > GAP || moved >= CUT || age >= MAX_GAP
        || (moved >= MOVED && age >= MOTION_GAP);
      if (fresh) {
        this.group = { mark, start: t, last: t, verdict: 0 };
        this.judge(this.group, token);
      }
      const group = this.group;
      // Fast playback drops pictures. The skipped cells get the verdict of both
      // sides; what the viewer then sees is still compared in verdict().
      let from = cell;
      if (g && t >= g.last && t - g.last <= GAP) from = this.cell(g.last);
      else if (!g && this.from <= cell && (cell - this.from) * STEP <= GAP) from = this.from;
      for (let c = from; c <= cell; c++) {
        let groups = this.cells.get(c);
        if (!groups) this.cells.set(c, groups = new Set());
        groups.add(group);
        if (fresh && g && c < cell && from !== cell) groups.add(g);
      }
      group.last = t;
      this.marks.push({ cell, mark });
      if (this.marks.length > 3000) this.marks.splice(0, 500);
    }
    judge(group, token) {
      const frame = snapshot(this.scout);
      // Soonest needed first; what the viewer already passed can wait.
      const rank = () => {
        const wait = group.start - this.video.currentTime;
        return (group.last < this.video.currentTime + 0.4 ? 500 - wait : wait) + (this.visible() ? 0 : 1000);
      };
      // A loop comes back to each of its pictures.
      const needed = () => this.video.loop || this.cells.get(this.cell(this.video.currentTime))?.has(group);
      const ask = (left) => classify(frame, rank).then(async (verdict) => {
        if (this.token !== token) return;
        if (verdict) { group.verdict = verdict; this.count(group.start, verdict); return; }
        if (left) {
          await delay(400);
          if (this.token === token) ask(left - 1);
        } else if (needed() && this.failed.length < KEPT) {
          this.failed.push(() => { if (needed()) return ask(0); });
          this.retry(token);
        }
      });
      ask(3);
    }
    /* A looping clip can stay on the same failed pictures forever. They are asked
     * again one after the other; a later picture never answers for them. */
    async retry(token) {
      if (this.retrying) return;
      this.retrying = true;
      while (this.failed.length) {
        await delay(5000);
        while (this.token === token && !this.visible()) await delay(250);
        if (this.token !== token) return;   // a reset has started a list of its own
        await this.failed.shift()();
      }
      this.retrying = false;
    }
    visible() {
      if (document.hidden || !this.video.isConnected) return false;
      const r = this.video.getBoundingClientRect();
      return r.width > 1 && r.height > 1 && r.bottom > -200 && r.top < innerHeight + 200;
    }
    /* Used when there is no scout, and for pictures the scout did not see. */
    checkLive(picture) {
      if (this.liveBusy || !this.video.videoWidth) return;
      this.liveBusy = true;
      const token = this.token, t = this.video.currentTime;
      let frame;
      try { frame = snapshot(this.video); } catch (_) { this.liveBusy = false; return; }
      classify(frame, () => 0).then((verdict) => {
        this.liveBusy = false;
        if (this.token !== token) return;
        this.live = { mark: picture, verdict, at: performance.now() };
        this.count(t, verdict);
      });
    }
    verdict() {
      if (this.closed) return BLOCK;
      const video = this.video;
      if (!video.videoWidth || video.readyState < 2) return 0;
      let picture = null;
      if (this.unreadable !== this.key) {
        try { picture = thumb(video); } catch (_) { this.unreadable = this.key; }
      }
      if (this.scout && !(this.mirror && this.mirror.dead)) {
        let cell = this.cell(video.currentTime);
        // The last pictures of a file end slightly before its stated length.
        if (video.duration - video.currentTime < 0.6) while (cell > 0 && !this.cells.has(cell)) cell--;
        const known = this.at(cell);
        if (known !== CLEAR) return known;
        // Open a moment only when the next one is known too. The picture on
        // screen can be slightly newer than currentTime, so a cut would leak.
        const next = this.at(cell + 1);
        if (next !== CLEAR && !((cell + 2) * STEP >= video.duration - 0.1)) return next;
        if (!picture) return CLEAR;
        // The picture shown must be one the scout saw around this moment.
        for (let i = this.marks.length - 1; i >= 0; i--) {
          const m = this.marks[i];
          if (Math.abs(m.cell - cell) <= 4 && difference(picture, m.mark) < CUT) return CLEAR;
        }
      }
      if (!picture) return 0;
      const live = this.live, now = performance.now();
      const far = !live || difference(picture, live.mark) > CUT;
      if (far || now - live.at > REFRESH_MS) this.checkLive(picture);
      if (!live || (live.verdict !== BLOCK && far)) return 0;
      if (live.verdict === BLOCK) { this.liveClearSince = now; return BLOCK; }
      // Give a refresh one interval to arrive. A stalled one cannot extend an allow indefinitely.
      if (now - live.at > 2 * REFRESH_MS) return 0;
      return now - this.liveClearSince < 1200 ? BLOCK : live.verdict;
    }
    update() {
      const video = this.video;
      const key = video.srcObject || video.currentSrc || video.src;
      if (key !== this.key) this.reset(key);
      const verdict = key ? this.verdict() : 0;
      const box = video.getBoundingClientRect();
      if (verdict !== this.shown) {
        this.shown = verdict;
        if (verdict === CLEAR) video.setAttribute("data-pureline-clear", "");
        else video.removeAttribute("data-pureline-clear");
      }
      if (verdict !== CLEAR) {
        const radius = Math.max(32, Math.min(box.width, box.height) * 0.25);
        if (radius !== this.radius) video.style.setProperty("--pureline-blur", (this.radius = radius) + "px");
        // Native full screen and picture in picture ignore page styles.
        if (video.webkitDisplayingFullscreen && video.webkitExitFullscreen) video.webkitExitFullscreen();
        if (document.pictureInPictureElement === video) document.exitPictureInPicture().catch(() => {});
        if (video.webkitPresentationMode === "picture-in-picture") video.webkitSetPresentationMode("inline");
      }
      this.paint(verdict, box, key);
    }
    paint(verdict, box, key) {
      const show = verdict !== CLEAR && key && this.visible() && box.width >= 40 && box.height >= 40
        && this.video.checkVisibility?.({ opacityProperty: true, visibilityProperty: true }) !== false;
      if (!show) { if (this.cover) this.cover.classList.remove("on"); return; }
      const root = coverLayer();
      if (!this.cover) {
        this.cover = createElement.call(document, "div");
        this.label = createElement.call(document, "p");
        this.cover.appendChild(this.label);
        root.appendChild(this.cover);
        this.cover.getBoundingClientRect();
      }
      const text = this.closed ? "הסרטון מוסתר" : verdict === BLOCK ? "הקטע מוסתר" : "בודק את הסרטון";
      if (this.label.textContent !== text) this.label.textContent = text;
      this.cover.className = "c on" + (verdict === BLOCK ? " still" : "") + (box.width < 220 || box.height < 120 ? " small" : "");
      const s = this.cover.style;
      s.left = box.left + "px"; s.top = box.top + "px"; s.width = box.width + "px"; s.height = box.height + "px";
    }
    dispose() {
      this.token = null; this.failed = [];
      if (this.cover) this.cover.remove();
      this.dropScout();
    }
    dropScout() {
      if (!this.scout) return;
      this.scout.remove(); this.scout.removeAttribute("src"); this.scout.load(); this.scout = null;
    }
  }
  const delay = (ms) => new Promise((r) => setTimeout(r, ms));

  /* ---------- finding videos, also inside shadow roots ---------- */
  function adopt(video) {
    if (scouts.has(video) || guards.has(video)) return;
    video.disablePictureInPicture = true;
    guards.set(video, new Guard(video));
    const frame = () => {
      const guard = guards.get(video);
      if (!guard) return;
      guard.update();
      video.requestVideoFrameCallback(frame);
    };
    if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(frame);
  }
  function scan(root) {
    if (root.nodeName === "VIDEO") adopt(root);
    if (root.querySelectorAll) for (const v of root.querySelectorAll("video")) adopt(v);
  }
  function watch(root) {
    new MutationObserver((records) => {
      for (const r of records) for (const n of r.addedNodes) scan(n);
    }).observe(root, { childList: true, subtree: true });
    scan(root);
  }
  const attachShadow = Element.prototype.attachShadow;
  Element.prototype.attachShadow = function (init) {
    const root = attachShadow.call(this, init);
    if (this.localName !== "pureline-cover") {
      // Page-level styles do not reach in here, so blur inside as well.
      try {
        const sheet = new CSSStyleSheet();
        sheet.replaceSync(document.getElementById("pureline-video-style").textContent);
        shadowSheets.set(root, sheet);
        root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
      } catch (_) { /* the page style still covers light DOM */ }
      watch(root);
    }
    return root;
  };
  const shadowSheets = new WeakMap();
  const adopted = Object.getOwnPropertyDescriptor(ShadowRoot.prototype, "adoptedStyleSheets")
    || Object.getOwnPropertyDescriptor(DocumentFragment.prototype, "adoptedStyleSheets");
  if (adopted && adopted.set) Object.defineProperty(ShadowRoot.prototype, "adoptedStyleSheets", {
    ...adopted, set(list) {
      const own = shadowSheets.get(this);
      adopted.set.call(this, own && ![...list].includes(own) ? [...list, own] : list);
    },
  });
  watch(document);

  function tick() {
    for (const [video, guard] of guards) {
      // Players move their video around the page; only a real removal ends a guard.
      if (video.isConnected) guard.gone = 0;
      else if (!(guard.gone = guard.gone || performance.now()) || performance.now() - guard.gone > 5000) {
        guard.dispose(); guards.delete(video); continue;
      }
      guard.update();
    }
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
})();
