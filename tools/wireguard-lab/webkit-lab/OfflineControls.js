/* Native WebKit fixture only. No public target, model call, or exported URL. */
(() => {
  'use strict';
  const out = {finished: false, passed: false, checks: []};
  window.__purelineOfflineControl = out;
  const record = (name, passed, values) => out.checks.push({name, passed: !!passed, ...values});
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const png = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jB9kAAAAASUVORK5CYII=';
  const start = performance.now();
  (async () => {
    const img = document.getElementById('version-slot');
    if (!img || !window.__purelineLab) throw new Error('fixture_missing');
    img.src = 'http://127.0.0.1:18697/slow.png';
    await delay(100);
    const first = window.__purelineLab.snapshot(true).gallery;
    record('actual-local-image-starts-pending', first.discovered === 1 && first.pending === 1,
      {discovered: first.discovered, pending: first.pending});
    img.style.transform = 'translateY(2000px)';
    img.src = png;
    await img.decode();
    const retired = window.__purelineLab.snapshot(true).gallery;
    record('retired-pending-source-and-unvisited-replacement-retained',
      retired.discovered === 2 && retired.detachedUnresolved === 1 && retired.pending === 1 && retired.unvisited === 1 && !retired.complete,
      {discovered: retired.discovered, detachedUnresolved: retired.detachedUnresolved, pending: retired.pending,
        unvisited: retired.unvisited, complete: retired.complete});
    img.style.transform = '';
    const visited = window.__purelineLab.snapshot(true).gallery;
    record('replacement-must-be-visited-without-erasing-retired-pending',
      visited.unvisited === 0 && visited.pending === 1 && !visited.complete,
      {unvisited: visited.unvisited, pending: visited.pending, complete: visited.complete});
    for (let version = 1; version <= 199; version++) {
      if (performance.now() - start > 12000) throw new Error('control_budget');
      img.src = png + '#version-' + version;
      await img.decode();
      window.__purelineLab.snapshot(true);
    }
    const capped = window.__purelineLab.snapshot(true).gallery;
    record('one-real-element-with-201-versions-hits-bounded-cap',
      capped.discovered === 200 && capped.exceededLimit && capped.stopReason === 'image_limit' && !capped.complete,
      {discovered: capped.discovered, exceededLimit: capped.exceededLimit, complete: capped.complete});
    out.passed = out.checks.length === 4 && out.checks.every(x => x.passed);
  })().catch(() => { out.failure = 'offline_control_script_failed'; }).finally(() => {
    out.elapsedMs = performance.now() - start;
    out.finished = true;
  });
})();
