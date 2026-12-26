/* Pureline embedded image guard. Runs right after the video guard, in the same script tag.
 *
 * Google Images and others write the first pictures into the page itself (data:) or build
 * them in the browser (blob:). Those never pass the proxy as image files, so they were
 * shown until the page replaced them with a real, filtered file. The style tag greys them
 * out from the first paint; this script shows each one only after the server allowed it.
 */
(() => {
  "use strict";
  if (window.__purelineImageGuard) return;
  Object.defineProperty(window, "__purelineImageGuard", { value: true });

  const ENDPOINT = "/.well-known/pureline/picture";
  const CLEAR = "data-pureline-picture";     // on <img>: allowed
  const HIDE = "data-pureline-background";   // on any element: background not allowed yet
  const WAIT = "data-pureline-waiting";      // on <img>: a file replaces a hidden picture
  const SHORT = 1000;         // characters: spacers and small icons, no room for a photo
  const ICON = 48;            // pixels
  const EDGE = 960;
  const MAX_BYTES = 400000;   // the server's limit for one picture
  const PARALLEL = 6;
  const RETRY = [700, 2500, 8000];
  const REMEMBER = 400;

  // Taken before the page's own scripts can replace them.
  const nativeFetch = window.fetch.bind(window);
  const createElement = Document.prototype.createElement;
  const toBlob = HTMLCanvasElement.prototype.toBlob;
  const toDataURL = HTMLCanvasElement.prototype.toDataURL;

  const embedded = (url) => /^\s*(data|blob):/i.test(url || "");
  const verdicts = new Map();   // address -> promise of { allow, cover }
  const covers = new Set();     // our own blurred stand-ins
  const handled = new WeakMap();
  const hidden = new WeakSet();     // holds an embedded picture that was not allowed (yet)
  const replaced = new WeakMap();   // how often: a page may keep putting its picture back
  const backgrounds = new WeakMap();   // apart from handled: an <img> can have both
  const waiting = [];
  let running = 0;

  const delay = (ms) => new Promise((r) => setTimeout(r, ms));
  function near(element) {
    const r = element.getBoundingClientRect();
    return r.width > 0 && r.bottom > 0 && r.top < innerHeight ? 0 : 1;
  }
  function pump() {
    while (running < PARALLEL && waiting.length) {
      waiting.sort((a, b) => near(a.element) - near(b.element));   // what is on screen first
      const job = waiting.shift();
      running++;
      job.run().finally(() => { running--; pump(); });
    }
  }
  function canvas(w, h) {
    const c = createElement.call(document, "canvas");
    c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h));
    return c;
  }
  function copy(image, w, h) {
    const c = canvas(w, h), x = c.getContext("2d");
    x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height);   // JPEG has no transparency
    x.drawImage(image, 0, 0, c.width, c.height);
    return c;
  }
  const jpeg = (c, quality) => new Promise((ok) => toBlob.call(c, ok, "image/jpeg", quality));

  /* Same shape as the picture, so the page's layout does not move. */
  function cover(source, w, h) {
    const tiny = copy(source, 6, Math.max(2, Math.min(12, 6 * h / w)));
    const c = canvas(w, h), x = c.getContext("2d");
    x.imageSmoothingQuality = "high";
    x.drawImage(tiny, 0, 0, c.width, c.height);
    const url = toDataURL.call(c, "image/jpeg", .6);
    covers.add(url);
    return url;
  }
  async function ask(picture) {
    let body = await jpeg(picture, .9);
    if (body && body.size > MAX_BYTES) body = await jpeg(picture, .5);
    if (!body) return "";
    for (let i = 0; ; i++) {
      try {
        const reply = await nativeFetch(ENDPOINT, {
          method: "POST", body, credentials: "omit", cache: "no-store",
          headers: { "content-type": "image/jpeg" },
        });
        if (reply.ok) return (await reply.json()).action;
      } catch (_) { /* no answer is never an approval */ }
      if (i >= RETRY.length) return "";
      await delay(RETRY[i]);
    }
  }
  /* One question per address, however many elements show it. */
  function judge(url, image, element) {
    let answer = verdicts.get(url);
    if (answer) return answer;
    // An SVG may state no size; then its place on the page decides.
    const box = element.getBoundingClientRect();
    const w = image.naturalWidth || box.width || 300, h = image.naturalHeight || box.height || 150;
    if (Math.max(w, h, /^\s*data:image\/svg/i.test(url) ? Math.max(box.width, box.height) : 0) <= ICON) {
      answer = Promise.resolve({ allow: true });
    } else {
      const scale = Math.min(1, EDGE / Math.max(w, h));
      let picture;
      try { picture = copy(image, w * scale, h * scale); }   // now: the page may change it next
      catch (_) { return Promise.resolve({ allow: false }); }
      answer = new Promise((resolve) => {
        waiting.push({ element, run: async () => {
          let action = "";
          try { action = await ask(picture); } catch (_) { /* unreadable: stays hidden */ }
          if (action === "allow") resolve({ allow: true });
          else if (action === "blur" || action === "replace") resolve({ allow: false, cover: cover(picture, w * scale, h * scale) });
          else { verdicts.delete(url); resolve({ allow: false }); }   // ask again next time
        } });
      });
      pump();
    }
    verdicts.set(url, answer);
    if (verdicts.size > REMEMBER) verdicts.delete(verdicts.keys().next().value);
    return answer;
  }

  const chosen = (image) => image.hasAttribute("srcset") || (image.parentNode && image.parentNode.localName === "picture");
  // currentSrc still names the old picture right after src was changed. Trusting it set the
  // same cover again and again without end, and Safari's engine closed the page.
  const shown = (image) => (chosen(image) && image.currentSrc) || image.src;
  // Writing an attribute wakes the observer even when nothing changes: an endless loop.
  const allow = (image) => { hidden.delete(image); if (!image.hasAttribute(CLEAR)) image.setAttribute(CLEAR, ""); };
  const release = (image) => { hidden.delete(image); if (image.hasAttribute(WAIT)) image.removeAttribute(WAIT); };
  /* Google Images swaps its first pictures for files. The style only hides embedded ones, but
     the browser keeps painting the old picture until the filtered file is there. */
  function handOver(image, url) {
    if (!hidden.has(image)) return;
    if (!image.hasAttribute(WAIT)) image.setAttribute(WAIT, "");
    if (!url || !image.complete) return;   // the load or error event comes back here
    const show = () => { if (shown(image) === url && image.complete) release(image); };
    image.decode().then(show, show);
  }
  function checkImage(image) {
    const url = shown(image);
    if (!embedded(url)) {
      handled.delete(image);
      // The attribute must never outlive the picture it was given for.
      if (image.hasAttribute(CLEAR)) image.removeAttribute(CLEAR);
      handOver(image, url);
      return;
    }
    if (image.hasAttribute(WAIT)) image.removeAttribute(WAIT);   // the style hides it again
    if (handled.get(image) === url && image.hasAttribute(CLEAR)) return;
    if (covers.has(url) || (/^\s*data:/i.test(url) && url.length < SHORT)) {
      const first = !handled.has(image) && image.complete;
      handled.set(image, url);
      const show = () => { if (shown(image) === url) allow(image); };
      // Until the new picture is ready the browser keeps painting the old, blocked one.
      if (first) show();
      else image.decode().then(show, show);
      return;
    }
    if (image.hasAttribute(CLEAR)) image.removeAttribute(CLEAR);
    hidden.add(image);
    if (!image.complete || !(image.naturalWidth || /^\s*data:image\/svg/i.test(url))) return;   // the load event comes back here
    handled.set(image, url);
    judge(url, image, image).then((answer) => {
      if (shown(image) !== url) return;
      if (answer.allow) allow(image);
      else if (answer.cover && !(image.parentNode && image.parentNode.localName === "picture")
          && (replaced.get(image) || 0) < 3) {
        replaced.set(image, (replaced.get(image) || 0) + 1);
        // Really replace it: a long press or a saved copy ignores page styles.
        image.removeAttribute("srcset");
        image.src = answer.cover;
      } else if (!answer.cover) handled.delete(image);   // no answer: ask again next time
    });
  }

  const ADDRESS = /url\(\s*(["']?)((?:data|blob):[^"')]+)\1\s*\)/gi;
  function checkBackground(element) {
    const value = element.style && element.style.backgroundImage;
    const urls = value && /url\(\s*["']?(data|blob):/i.test(value)
      ? [...value.matchAll(ADDRESS)].map((m) => m[2]).filter((u) => /^blob:/i.test(u) || u.length >= SHORT) : [];
    if (!urls.length) {
      if (backgrounds.has(element)) { backgrounds.delete(element); element.removeAttribute(HIDE); }
      return;
    }
    if (backgrounds.get(element) === value) return;
    backgrounds.set(element, value);
    element.setAttribute(HIDE, "");
    Promise.all(urls.map((url) => new Promise((resolve) => {
      const image = createElement.call(document, "img");
      image.onload = () => judge(url, image, element).then((a) => resolve(a.allow));
      image.onerror = () => resolve(false);
      image.src = url;
    }))).then((allowed) => {
      if (backgrounds.get(element) === value && allowed.every(Boolean)) element.removeAttribute(HIDE);
    });
  }

  function check(element) {
    if (element.localName === "img") checkImage(element);
    if (element.hasAttribute("style")) checkBackground(element);
  }
  function scan(node) {
    if (node.nodeType === 1) check(node);
    if (node.querySelectorAll) for (const e of node.querySelectorAll("img,[style*='url(']")) check(e);
  }
  function watch(root) {
    // Observer callbacks run before the next paint, so a changed picture is hidden in time.
    new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === "attributes") check(r.target);
        else for (const n of r.addedNodes) scan(n);
      }
    }).observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["src", "srcset", "style", CLEAR, WAIT] });
    for (const event of ["load", "error"])
      root.addEventListener(event, (e) => { if (e.target.localName === "img") checkImage(e.target); }, true);
    scan(root);
  }
  // The video guard already puts the shared style into shadow roots.
  const attachShadow = Element.prototype.attachShadow;
  Element.prototype.attachShadow = function (init) {
    const root = attachShadow.call(this, init);
    if (this.localName !== "pureline-cover") watch(root);
    return root;
  };
  watch(document);
})();
