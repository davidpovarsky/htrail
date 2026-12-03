/* Public-page, per-document instrumentation. No URLs, text, headers or cookies leave this script. */
(() => {
  'use strict';
  const MAX_IMAGES = 200;
  const s = {documentToken: String(performance.timeOrigin) + ':' + Math.random().toString(36).slice(2),
    errors: 0, resourceErrors: {img: 0, script: 0, stylesheet: 0, other: 0}, rejectedPromises: 0,
    firstDOMContentMs: null, firstActiveImageMs: null, firstVisibleImageMs: null,
    imageIDs: new WeakMap(), observed: new WeakSet(), nextImageID: 0, gallery: new Map(), galleryCurrent: new Map(),
    paintSupported: false, galleryOverflow: false, galleryLastSignature: null, galleryStableSince: null};
  window.__purelineLab = s;
  const finite = x => typeof x === 'number' && Number.isFinite(x) ? x : null;
  const source = i => (i.currentSrc || ((i.getAttribute('src') || '').trim() ? i.src : '') || '').trim();
  const sourceKind = value => !value ? 'empty' : /^https?:/i.test(value) || !/^[a-z][a-z0-9+.-]*:/i.test(value) ? 'http' : /^data:/i.test(value) ? 'data' : /^blob:/i.test(value) ? 'blob' : 'other';
  const rendered = i => {
    const r = i.getBoundingClientRect(), style = getComputedStyle(i);
    return r.width > 0 && r.height > 0 && style.display !== 'none' && style.visibility !== 'hidden' && style.visibility !== 'collapse' && Number(style.opacity || 1) > 0;
  };
  const visible = i => { const r = i.getBoundingClientRect(); return rendered(i) && r.top < innerHeight && r.bottom > 0 && r.left < innerWidth && r.right > 0; };
  const identifier = i => { if (!s.imageIDs.has(i)) s.imageIDs.set(i, ++s.nextImageID); return s.imageIDs.get(i); };
  const imageState = (i, imageResources) => {
    const selected = source(i), kind = sourceKind(selected), active = !!selected && ['http', 'data', 'blob'].includes(kind);
    const matches = active ? (imageResources.get(i.currentSrc || i.src) || []) : [];
    const last = matches[matches.length - 1], hasSourceSet = !!(i.getAttribute('srcset') || '').trim();
    return {id: identifier(i), hasSrc: !!(i.getAttribute('src') || '').trim(), hasCurrentSrc: !!i.currentSrc,
      hasSrcset: hasSourceSet, hasDeferredSrc: !!(i.getAttribute('data-src') || i.getAttribute('data-original') || '').trim(),
      sourceKind: kind, active, loading: i.loading === 'lazy' ? 'lazy' : 'eager', rendered: rendered(i), visible: visible(i),
      complete: i.complete, loaded: active && i.complete && i.naturalWidth > 0,
      failed: active && i.complete && i.naturalWidth === 0, pending: active && !i.complete,
      naturalWidth: Math.max(0, i.naturalWidth || 0), naturalHeight: Math.max(0, i.naturalHeight || 0),
      requestObserved: matches.length > 0, requestCount: matches.length,
      responseStatus: last && typeof last.responseStatus === 'number' && last.responseStatus >= 0 && last.responseStatus <= 599 ? last.responseStatus : null,
      nextHopProtocol: last && ['h2', 'http/1.1', 'h3'].includes(last.nextHopProtocol) ? last.nextHopProtocol : 'unknown'};
  };
  const check = () => {
    if (s.firstDOMContentMs === null && document.body && document.body.innerText.trim().length > 20) s.firstDOMContentMs = performance.now();
    for (const img of document.images) {
      const loaded = () => {
        if (!source(img) || !img.naturalWidth) return;
        if (s.firstActiveImageMs === null) s.firstActiveImageMs = performance.now();
        if (s.firstVisibleImageMs === null && visible(img)) s.firstVisibleImageMs = performance.now();
      };
      if (img.complete) loaded();
      if (!s.observed.has(img)) { s.observed.add(img); img.addEventListener('load', loaded, {once: true}); }
    }
  };
  let scheduled = false;
  const schedule = () => { if (!scheduled) { scheduled = true; setTimeout(() => { scheduled = false; check(); }, 50); } };
  new MutationObserver(schedule).observe(document, {childList: true, subtree: true, attributes: true, attributeFilter: ['src', 'srcset', 'loading']});
  addEventListener('DOMContentLoaded', schedule); addEventListener('load', schedule); addEventListener('scroll', schedule);
  addEventListener('error', event => {
    s.errors++;
    const t = event.target, tag = t && t.tagName;
    const kind = tag === 'IMG' ? 'img' : tag === 'SCRIPT' ? 'script' : tag === 'LINK' && t.rel === 'stylesheet' ? 'stylesheet' : 'other';
    s.resourceErrors[kind]++;
  }, true);
  addEventListener('unhandledrejection', () => s.rejectedPromises++);
  try { s.paintSupported = PerformanceObserver.supportedEntryTypes.includes('paint'); } catch (_) {}
  performance.setResourceTimingBufferSize(3000);
  s.snapshot = (galleryMode = false, imageScope = 'gallery') => {
    check();
    const resources = performance.getEntriesByType('resource'), types = {}, protocols = {}, status = {}, imageResources = new Map();
    const allowedTypes = new Set(['script', 'css', 'img', 'fetch', 'xmlhttprequest', 'link', 'iframe', 'other']);
    for (const r of resources) {
      if (r.initiatorType === 'img') { if (!imageResources.has(r.name)) imageResources.set(r.name, []); imageResources.get(r.name).push(r); }
      const type = allowedTypes.has(r.initiatorType) ? r.initiatorType : 'other';
      if (!types[type]) types[type] = {count: 0, durationSumMs: 0, maxDurationMs: 0, transferBytes: 0};
      types[type].count++; types[type].durationSumMs += r.duration;
      types[type].maxDurationMs = Math.max(types[type].maxDurationMs, r.duration); types[type].transferBytes += r.transferSize || 0;
      const p = ['h2', 'http/1.1', 'h3'].includes(r.nextHopProtocol) ? r.nextHopProtocol : 'unknown'; protocols[p] = (protocols[p] || 0) + 1;
      if (typeof r.responseStatus === 'number') { const b = r.responseStatus === 0 ? 'unknown' : String(Math.floor(r.responseStatus / 100)) + 'xx'; status[b] = (status[b] || 0) + 1; }
    }
    const images = [...document.images], states = images.map(i => imageState(i, imageResources));
    const active = states.filter(i => i.active), onScreen = active.filter(i => i.visible), displayed = active.filter(i => i.rendered);
    const body = document.body ? document.body.innerText : '', n = performance.getEntriesByType('navigation')[0];
    const captcha = /our systems have detected unusual traffic|not a robot|verify you are human|unusual traffic from your computer/i.test(body)
      || !!document.querySelector('iframe[src*="recaptcha"],#captcha-form,form[action*="sorry"]');
    const consent = /before you continue to google/i.test(body), fcp = performance.getEntriesByName('first-contentful-paint')[0];
    const search = [...document.querySelectorAll('input[name="q"],textarea[name="q"]')].some(i => rendered(i) && !i.disabled);
    const height = Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0), bottom = scrollY + innerHeight >= height - 2;
    const result = {documentToken: s.documentToken, javascriptEvaluated: true, readyState: document.readyState,
      bodyCharacters: body.length, linkCount: document.links.length, searchControlVisible: search,
      inlineScriptCount: [...document.scripts].filter(x => !x.src).length, externalScriptElements: [...document.scripts].filter(x => !!x.src).length,
      stylesheetCount: document.styleSheets.length, captchaDetected: captcha, consentDetected: consent,
      imageCount: states.length, imageAuditLimit: MAX_IMAGES, imageAuditTruncated: states.length > MAX_IMAGES,
      emptySourceImages: states.filter(i => !i.active && i.sourceKind === 'empty').length,
      activeImages: active.length, activeImagesLoaded: active.filter(i => i.loaded).length, activeImagesFailed: active.filter(i => i.failed).length,
      activeImagesPending: active.filter(i => i.pending).length, requestedImagesObserved: active.filter(i => i.requestObserved).length,
      displayedActiveImages: displayed.length, displayedActiveImagesLoaded: displayed.filter(i => i.loaded).length,
      displayedActiveImagesFailed: displayed.filter(i => i.failed).length, displayedActiveImagesPending: displayed.filter(i => i.pending).length,
      visibleActiveImages: onScreen.length, visibleActiveImagesLoaded: onScreen.filter(i => i.loaded).length,
      imageAudit: states.slice(0, MAX_IMAGES), firstDOMContentObservedMs: finite(s.firstDOMContentMs),
      firstActiveImageObservedMs: finite(s.firstActiveImageMs), firstVisibleImageObservedMs: finite(s.firstVisibleImageMs),
      firstContentfulPaintMs: fcp ? finite(fcp.startTime) : null, paintTimingSupported: s.paintSupported,
      errorEvents: s.errors, resourceErrorEvents: {...s.resourceErrors}, unhandledRejections: s.rejectedPromises,
      scrollY, scrollHeight: height, viewportHeight: innerHeight, atDocumentBottom: bottom,
      resourceCount: resources.length, resourceTypes: types, resourceProtocols: protocols, resourceStatusClasses: status,
      navigation: n ? {responseStartMs: finite(n.responseStart), domInteractiveMs: finite(n.domInteractive),
        domContentLoadedMs: finite(n.domContentLoadedEventEnd), loadEventMs: finite(n.loadEventEnd), responseEndMs: finite(n.responseEnd),
        nextHopProtocol: ['h2', 'http/1.1', 'h3'].includes(n.nextHopProtocol) ? n.nextHopProtocol : 'unknown', transferBytes: n.transferSize || 0} : null,
      offlineMarker: window.purelineOfflineMarker === 42};
    if (galleryMode) {
      // A source-free DOM decoration is not a downloaded gallery image. Deferred
      // src/srcset elements remain pending until an actual source is selected.
      const scopeImages = imageScope === 'article' ? document.images : document.querySelectorAll('.gallerybox img');
      const candidates = [...scopeImages].filter(i => rendered(i)
        && (source(i) || (i.getAttribute('srcset') || '').trim() || (i.getAttribute('data-src') || i.getAttribute('data-original') || '').trim()));
      const current = new Set();
      for (const i of candidates) {
        const state = imageState(i, imageResources), selected = source(i);
        const previousKey = s.galleryCurrent.get(state.id), previous = s.gallery.get(previousKey);
        // Keep each requested source version. Virtualized pages may reuse one
        // element for many images; an unresolved retired version cannot disappear.
        const changed = previous && previous.selected !== '' && previous.selected !== selected;
        const version = previous ? previous.versions + (changed ? 1 : 0) : 1;
        const key = String(state.id) + ':' + version;
        if (!s.gallery.has(key) && s.gallery.size >= MAX_IMAGES) { s.galleryOverflow = true; continue; }
        current.add(key); s.galleryCurrent.set(state.id, key);
        s.gallery.set(key, {state, selected, versions: version,
          seenInViewport: state.visible || !!(!changed && previous && previous.seenInViewport)});
      }
      const ledger = [...s.gallery.values()];
      const pending = ledger.filter(x => !x.state.loaded && !x.state.failed).length;
      const failed = ledger.filter(x => x.state.failed).length;
      const detachedUnresolved = [...s.gallery.entries()].filter(([key, x]) => !current.has(key) && !x.state.loaded).length;
      const unvisited = ledger.filter(x => !x.seenInViewport).length;
      const signature = JSON.stringify([height, ledger.map(x => [x.state.id, x.versions, x.state.loaded, x.state.failed, x.seenInViewport]),
        resources.filter(r => ['img', 'script', 'css', 'link'].includes(r.initiatorType)).length]);
      if (!bottom || signature !== s.galleryLastSignature || s.galleryStableSince === null) { s.galleryStableSince = bottom ? performance.now() : null; }
      s.galleryLastSignature = signature;
      const stableMs = s.galleryStableSince === null ? 0 : Math.max(0, performance.now() - s.galleryStableSince);
      const complete = !s.galleryOverflow && ledger.length > 0 && candidates.length > 0 && bottom && pending === 0 && failed === 0 && detachedUnresolved === 0 && unvisited === 0 && stableMs >= 2000;
      result.gallery = {scope: 'Observed source versions of current-document gallery images; no next-page navigation', limit: MAX_IMAGES,
        elementScope: imageScope === 'article' ? 'all rendered article images' : 'gallerybox images',
        countingUnit: 'observed_image_version',
        discovered: ledger.length, currentCandidates: candidates.length, exceededLimit: s.galleryOverflow,
        loaded: ledger.filter(x => x.state.loaded).length, failed, pending, detachedUnresolved, unvisited,
        bottomReached: bottom, stableBottomMs: stableMs, complete,
        stopReason: s.galleryOverflow ? 'image_limit' : complete ? 'complete' : 'in_progress'};
    }
    return result;
  };
})();
