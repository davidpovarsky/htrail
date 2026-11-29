#!/usr/bin/env node
/* Deterministic instrumentation controls, not a substitute for native WebKit/network acceptance. */
'use strict';
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const script = fs.readFileSync(require('node:path').join(__dirname, 'WebAudit.js'), 'utf8');
function fixture() {
  let now = 100, resources = [];
  const listeners = {};
  const document = {images: [], body: {innerText: 'A fixed public-free browser instrumentation control', scrollHeight: 800},
    documentElement: {scrollHeight: 800}, links: [], scripts: [], styleSheets: [{}], readyState: 'complete',
    querySelector: () => null, querySelectorAll: selector => selector === '.gallerybox img' ? document.images.filter(i => i.gallery) : []};
  const context = {document, innerHeight: 800, innerWidth: 1200, scrollY: 0, console,
    setTimeout: () => 1, MutationObserver: class { observe() {} },
    addEventListener: (type, fn) => { listeners[type] = fn; }, getComputedStyle: i => i.style,
    PerformanceObserver: {supportedEntryTypes: []},
    performance: {timeOrigin: 123456, now: () => now, setResourceTimingBufferSize() {},
      getEntriesByName: () => [], getEntriesByType: type => type === 'resource' ? resources : []}};
  context.window = context;
  vm.createContext(context); vm.runInContext(script, context);
  return {context, document, listeners, snap: (gallery, scope) => JSON.parse(JSON.stringify(context.__purelineLab.snapshot(gallery, scope))),
    now: value => { now = value; }, resources: value => { resources = value; }};
}
function image({src = '', loaded = false, pending = false, top = 0, gallery = false, hidden = false, srcset = ''} = {}) {
  const attrs = {src, srcset};
  return {gallery, src, currentSrc: src, loading: 'lazy', complete: !pending, naturalWidth: loaded ? 32 : 0, naturalHeight: loaded ? 32 : 0,
    style: {display: hidden ? 'none' : 'inline', visibility: 'visible', opacity: '1'},
    getAttribute: key => attrs[key] || '', setSource(value) { attrs.src = value; this.src = value; this.currentSrc = value; },
    getBoundingClientRect: () => ({top, bottom: top + 32, left: 0, right: 32, width: hidden ? 0 : 32, height: hidden ? 0 : 32}),
    addEventListener() {}};
}
const rows = [];
function test(name, fn) { fn(); rows.push({name, passed: true}); }
test('six-empty-dom-elements-are-not-download-failures', () => {
  const f = fixture(); f.document.images = [...Array.from({length: 6}, () => image()), image({src: 'data:image/png,1', loaded: true}), image({src: 'data:image/png,2', loaded: true})];
  const r = f.snap(false); assert.equal(r.imageCount, 8); assert.equal(r.emptySourceImages, 6); assert.equal(r.activeImages, 2); assert.equal(r.activeImagesFailed, 0);
});
test('actual-requested-404-is-retained-without-url', () => {
  const f = fixture(), url = 'https://public-fixture.invalid/logo.png'; f.document.images = [image({src: url})];
  f.resources([{name: url, initiatorType: 'img', responseStatus: 404, duration: 22, nextHopProtocol: 'h2'}]);
  const r = f.snap(false); assert.equal(r.activeImagesFailed, 1); assert.equal(r.requestedImagesObserved, 1); assert.equal(r.imageAudit[0].responseStatus, 404); assert(!JSON.stringify(r).includes(url));
});
test('unselected-srcset-is-deferred-not-failed', () => {
  const f = fixture(); f.document.images = [image({srcset: 'https://public-fixture.invalid/a 1x'})]; const r = f.snap(false);
  assert.equal(r.activeImages, 0); assert.equal(r.activeImagesFailed, 0); assert.equal(r.imageAudit[0].hasSrcset, true);
});
test('hidden-requested-image-is-counted-separately-from-displayed-image', () => {
  const f = fixture(); f.document.images = [image({src: 'https://public-fixture.invalid/h', hidden: true})]; const r = f.snap(false);
  assert.equal(r.activeImagesFailed, 1); assert.equal(r.displayedActiveImagesFailed, 0);
});
test('loaded-images-never-visited-prevent-full-gallery-claim', () => {
  const f = fixture(); f.document.images = [image({src: 'data:image/png,1', loaded: true, gallery: true, top: -100})];
  f.snap(true); f.now(5000); const g = f.snap(true).gallery; assert.equal(g.loaded, 1); assert.equal(g.unvisited, 1); assert.equal(g.complete, false);
});
test('bottom-plus-all-loaded-and-two-seconds-quiescence-is-complete', () => {
  const f = fixture(); f.document.images = [image({src: 'data:image/png,1', loaded: true, gallery: true})];
  assert.equal(f.snap(true).gallery.complete, false); f.now(2099); assert.equal(f.snap(true).gallery.complete, false); f.now(2100); assert.equal(f.snap(true).gallery.complete, true);
});
test('entering-bottom-with-unchanged-image-ledger-starts-the-quiet-timer', () => {
  const f = fixture(); f.document.body.scrollHeight = f.document.documentElement.scrollHeight = 900;
  f.document.images = [image({src: 'data:image/png,1', loaded: true, gallery: true})];
  assert.equal(f.snap(true).gallery.bottomReached, false);
  f.now(1000); f.context.scrollY = 100;
  assert.equal(f.snap(true).gallery.complete, false);
  f.now(2999); assert.equal(f.snap(true).gallery.complete, false);
  f.now(3000); assert.equal(f.snap(true).gallery.complete, true);
});
test('failed-gallery-image-never-passes', () => {
  const f = fixture(); f.document.images = [image({src: 'data:image/png,bad', gallery: true})]; f.snap(true); f.now(9000);
  const g = f.snap(true).gallery; assert.equal(g.failed, 1); assert.equal(g.complete, false);
});
test('pending-lazy-image-load-resets-stability-timer', () => {
  const f = fixture(), i = image({src: 'data:image/png,1', pending: true, gallery: true}); f.document.images = [i]; f.snap(true); f.now(3000);
  assert.equal(f.snap(true).gallery.pending, 1); i.complete = true; i.naturalWidth = i.naturalHeight = 32;
  assert.equal(f.snap(true).gallery.complete, false); f.now(5000); assert.equal(f.snap(true).gallery.complete, true);
});
test('201-images-stop-at-limit-and-never-claim-completion', () => {
  const f = fixture(); f.document.images = Array.from({length: 201}, () => image({src: 'data:image/png,1', loaded: true, gallery: true}));
  const r = f.snap(true); assert.equal(r.gallery.discovered, 200); assert.equal(r.gallery.exceededLimit, true); assert.equal(r.gallery.stopReason, 'image_limit'); assert.equal(r.gallery.complete, false); assert.equal(r.imageAudit.length, 200);
});
test('detached-unresolved-image-remains-an-explicit-failure', () => {
  const f = fixture(); f.document.images = [image({src: 'data:image/png,1', pending: true, gallery: true})]; f.snap(true); f.document.images = []; f.now(5000);
  const g = f.snap(true).gallery; assert.equal(g.detachedUnresolved, 1); assert.equal(g.complete, false);
});
test('source-change-and-critical-resource-activity-reset-quiescence', () => {
  const f = fixture(), i = image({src: 'data:image/png,1', loaded: true, gallery: true}); f.document.images = [i]; f.snap(true); f.now(2500);
  i.setSource('data:image/png,2'); assert.equal(f.snap(true).gallery.complete, false); f.now(4500); assert.equal(f.snap(true).gallery.complete, true);
  f.resources([{name: 'not-exported', initiatorType: 'css', duration: 1}]); assert.equal(f.snap(true).gallery.complete, false);
});
test('captcha-is-explicit-and-private-dom-text-is-not-exported', () => {
  const f = fixture(); f.document.body.innerText = 'Verify you are human. PRIVATE_SENTINEL_TEXT'; const r = f.snap(false);
  assert.equal(r.captchaDetected, true); assert(!JSON.stringify(r).includes('PRIVATE_SENTINEL_TEXT'));
});
test('javascript-and-stylesheet-errors-are-distinct-from-empty-images', () => {
  const f = fixture(); f.listeners.error({target: {tagName: 'SCRIPT'}}); f.listeners.error({target: {tagName: 'LINK', rel: 'stylesheet'}});
  const r = f.snap(false); assert.equal(r.resourceErrorEvents.script, 1); assert.equal(r.resourceErrorEvents.stylesheet, 1); assert.equal(r.activeImagesFailed, 0);
});
test('source-free-rendered-gallery-decorations-are-not-pending-downloads', () => {
  const f = fixture(); f.document.images = [image({src: 'data:image/png,1', loaded: true, gallery: true}), image({gallery: true})];
  f.snap(true); f.now(2200); const g = f.snap(true).gallery; assert.equal(g.discovered, 1); assert.equal(g.currentCandidates, 1); assert.equal(g.complete, true);
});
test('one-virtualized-element-cannot-escape-the-200-image-version-limit', () => {
  const f = fixture(), i = image({src: 'data:image/png,0', loaded: true, gallery: true}); f.document.images = [i];
  for (let n = 0; n <= 200; n++) { i.setSource('data:image/png,' + n); f.snap(true); }
  const g = f.snap(true).gallery; assert.equal(g.discovered, 200); assert.equal(g.exceededLimit, true); assert.equal(g.complete, false);
});
test('replacing-a-pending-source-retains-unresolved-retired-image', () => {
  const f = fixture(), i = image({src: 'data:image/png,old', pending: true, gallery: true}); f.document.images = [i]; f.snap(true);
  i.setSource('data:image/png,new'); i.complete = true; i.naturalWidth = i.naturalHeight = 32; f.now(4000);
  const g = f.snap(true).gallery; assert.equal(g.discovered, 2); assert.equal(g.pending, 1); assert.equal(g.detachedUnresolved, 1); assert.equal(g.complete, false);
});
test('new-image-version-must-enter-a-viewport-itself', () => {
  const f = fixture(), i = image({src: 'data:image/png,old', loaded: true, gallery: true}); f.document.images = [i]; f.snap(true);
  i.setSource('data:image/png,new'); i.getBoundingClientRect = () => ({top: -100, bottom: -68, left: 0, right: 32, width: 32, height: 32});
  f.snap(true); f.now(4000); const g = f.snap(true).gallery; assert.equal(g.unvisited, 1); assert.equal(g.complete, false);
});
test('deferred-first-source-is-one-image-and-normalized-uri-is-stable', () => {
  const f = fixture(), i = image({srcset: 'https://public-fixture.invalid/one 1x', gallery: true}); f.document.images = [i];
  assert.equal(f.snap(true).gallery.pending, 1); i.setSource('https://public-fixture.invalid/one'); i.complete = true; i.naturalWidth = i.naturalHeight = 32;
  f.snap(true); f.now(2200); assert.equal(f.snap(true).gallery.discovered, 1); assert.equal(f.snap(true).gallery.complete, true);
  const g = fixture(), relative = image({src: 'one.png', loaded: true, gallery: true}); relative.currentSrc = ''; relative.src = 'https://public-fixture.invalid/one.png'; g.document.images = [relative];
  g.snap(true); relative.currentSrc = relative.src; assert.equal(g.snap(true).gallery.discovered, 1);
});
test('removing-entire-gallery-cannot-be-called-current-gallery-completion', () => {
  const f = fixture(); f.document.images = [image({src: 'data:image/png,1', loaded: true, gallery: true})]; f.snap(true); f.document.images = []; f.now(5000);
  assert.equal(f.snap(true).gallery.complete, false);
});
test('article-scope-includes-rendered-images-outside-gallerybox-elements', () => {
  const f = fixture(); f.document.images = [image({src: 'data:image/png,1', loaded: true}), image({src: 'data:image/png,2', loaded: true})];
  f.snap(true, 'article'); f.now(2200); const g = f.snap(true, 'article').gallery;
  assert.equal(g.discovered, 2); assert.equal(g.elementScope, 'all rendered article images'); assert.equal(g.complete, true);
});
test('article-lazy-image-must-be-scrolled-to-and-decoded-before-completion', () => {
  const f = fixture(), i = image({src: 'https://public-fixture.invalid/lazy', pending: true, top: 1800});
  f.document.body.scrollHeight = f.document.documentElement.scrollHeight = 2000;
  f.document.images = [image({src: 'data:image/png,1', loaded: true}), i];
  let g = f.snap(true, 'article').gallery; assert.equal(g.pending, 1); assert.equal(g.unvisited, 1); assert.equal(g.complete, false);
  f.context.scrollY = 1200; f.now(4000); i.getBoundingClientRect = () => ({top: 600, bottom: 632, left: 0, right: 32, width: 32, height: 32});
  g = f.snap(true, 'article').gallery; assert.equal(g.unvisited, 0); assert.equal(g.pending, 1); assert.equal(g.complete, false);
  i.complete = true; i.naturalWidth = i.naturalHeight = 32;
  f.snap(true, 'article'); f.now(6000); assert.equal(f.snap(true, 'article').gallery.complete, true);
});
console.log(JSON.stringify({schema: 1, scope: 'Deterministic JavaScript instrumentation controls only; native WebKit and public browsing remain pending', passed: true, count: rows.length, rows}, null, 2));
