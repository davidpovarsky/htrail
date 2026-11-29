'use strict';
// Isolated native WireGuard only. This is a public-fixture acceptance client.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const http = require('node:http'), tls = require('node:tls'), http2 = require('node:http2');
const root = process.env.PURELINE_ACCEPTANCE_ROOT;
const run = process.env.PURELINE_FINAL_CONTROL_RUN, mode = process.env.PURELINE_FINAL_CONTROL_MODE;
const manifest = process.env.PURELINE_RUNTIME_MANIFEST_ID;
const observerPath = process.env.PURELINE_LAB_CANCELLATION_OBSERVER;
if (root !== '/mnt/development/projects/pureline-throughput-lab-20261128' ||
    !/^[a-z0-9-]{1,80}$/.test(run || '') || !['cancel', 'lease-race', 'active-stop'].includes(mode) ||
    !/^[a-f0-9]{64}$/.test(manifest || '') ||
    !observerPath?.startsWith(root + '/phases/') || !observerPath.endsWith('/diagnostics/cancellation/cancellation-observer.json')) {
  throw Error('explicit_isolated_control_identity_required');
}
const out = path.join(root, 'evidence', run);
if (fs.existsSync(out)) throw Error('fresh_control_directory_required');
fs.mkdirSync(out, {recursive: true});
const fixtureManifests = require('./fixture_manifests.cjs').read(root);
const fixturesBytes = fixtureManifests.publicBytes;
const fixtures = JSON.parse(fixturesBytes).rows;
const ca = fs.readFileSync(path.join(root, 'mitmproxy-ca-cert.pem'));
const sha = b => crypto.createHash('sha256').update(b).digest('hex');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const ownershipProtocol = {schema: 1, active_fixture_indices: [16, 24],
  queued_fixture_indices: [0, 1, 2, 3, 4, 5, 6, 7], waiting_fixture_indices: [8, 9],
  shared_fixture_index: 239, header_capacity: 10, observed_waiters: 2,
  race_image_request_limit: 14, active_stop_image_request_limit: 10,
  total_image_request_limit: 24, request_deadline_ms: 30000, matching_cancelled_ack_limit_ms: 2000};
const result = {schema: 1, mode, runtime_manifest: manifest, started_at: new Date().toISOString(),
  harness_sha256: sha(fs.readFileSync(__filename)), fixture_manifest_sha256: sha(fixturesBytes),
  certificate_verification: true, transport: 'Native encrypted loopback UDP WireGuard; not a physical iPad or WAN test',
  requests_scheduled: 0, passed: false};
function write(name, value) {
  const target = path.join(out, name), temporary = target + '.tmp';
  fs.writeFileSync(temporary, JSON.stringify(value, null, 2) + '\n');
  fs.renameSync(temporary, target);
}
const save = () => write('summary.json', result);
function observe() {
  const value = JSON.parse(fs.readFileSync(observerPath));
  if (value.runtime_manifest !== manifest || value.observation_errors !== 0) throw Error('observer_identity_or_error');
  return value;
}
async function until(predicate, milliseconds = 10000) {
  const deadline = performance.now() + milliseconds;
  while (performance.now() < deadline) {
    const value = observe();
    if (predicate(value)) return value;
    await sleep(25);
  }
  throw Error('observed_condition_deadline');
}
const idle = value => value.pool && value.pool.admitted === 0 && value.pool.exchanges === 0 &&
  value.pool.inflight === 0 && value.pool.drain_leases === 0 && value.pool.owned_inspections === 0 &&
  value.pool.inspection_tasks === 0 && ['active', 'pending', 'reserved_images', 'request_waiters',
    'active_inspections', 'inspection_releases', 'release_requested'].every(key => value.admission?.[key] === 0);
const workers = value => JSON.stringify(value.pool.workers.map(row => [row.slot, row.pid, row.generation]));
async function freshIdle() {
  const after = observe().monotonic;
  return until(value => value.monotonic > after && idle(value));
}
async function health() {
  const nonce = crypto.randomBytes(16).toString('hex');
  return new Promise((resolve, reject) => {
    let body = Buffer.alloc(0);
    const req = http.request({host: '127.0.0.1', port: 18820,
      path: 'http://192.0.2.2/.well-known/pureline/health?nonce=' + nonce,
      headers: {Accept: 'application/json', 'Cache-Control': 'no-store'}}, res => {
      res.on('data', data => { body = Buffer.concat([body, data]); if (body.length > 512) req.destroy(Error('health_bound')); });
      res.on('end', () => {
        try {
          const value = JSON.parse(body);
          if (res.statusCode !== 200 || value.schema !== 1 || value.nonce !== nonce ||
              value.ready !== true || value.runtime_manifest !== manifest ||
              Math.abs(Date.now() / 1000 - value.timestamp) > 15) throw Error('health_contract');
          resolve({status: 200, ready: true, nonce_match: true, schema: 1, runtime_manifest: manifest, fresh: true});
        } catch { reject(Error('health_contract')); }
      });
    });
    req.once('error', reject); req.setTimeout(5000, () => req.destroy(Error('health_timeout'))); req.end();
  });
}
async function connect() {
  const socket = await new Promise((resolve, reject) => {
    const req = http.request({host: '127.0.0.1', port: 18820, method: 'CONNECT', path: '192.0.2.1:443'});
    req.once('connect', (response, socket, head) => {
      if (response.statusCode !== 200) { socket.destroy(); reject(Error('connect_status')); return; }
      if (head.length) socket.unshift(head); resolve(socket);
    });
    req.once('error', reject); req.setTimeout(10000, () => req.destroy(Error('connect_timeout'))); req.end();
  });
  const secure = tls.connect({socket, servername: 'pureline.test', ca, rejectUnauthorized: true, ALPNProtocols: ['h2']});
  await new Promise((resolve, reject) => { secure.once('secureConnect', resolve); secure.once('error', reject); });
  if (!secure.authorized || secure.alpnProtocol !== 'h2') throw Error('verified_h2_required');
  const client = http2.connect('https://pureline.test', {createConnection: () => secure});
  client.on('error', () => {});
  await new Promise((resolve, reject) => { client.once('connect', resolve); client.once('error', reject); });
  return client;
}
function request(client, fixture, tag) {
  if (++result.requests_scheduled > (mode === 'lease-race' ? 14 : mode === 'active-stop' ? 10 : 16)) throw Error('fixed_request_budget');
  let stream, cancelled = false;
  const promise = new Promise(resolve => {
    let headers = {}, chunks = [], bytes = 0, unverified = 0, finished = false;
    const started = performance.now();
    stream = client.request({':method': 'GET', ':authority': 'pureline.test',
      ':path': '/pureline-acceptance-20261128/image-' + fixture.index + '.jpg?control=' + tag,
      accept: 'image/*', 'sec-fetch-dest': 'image'});
    const finish = error => {
      if (finished) return; finished = true; clearTimeout(timer);
      const hash = sha(Buffer.concat(chunks)), action = headers['x-local-image-filter'] || null;
      resolve({fixture: fixture.index, status: headers[':status'] || null, action,
        expected_action: fixture.action, bytes, sha256: hash, unverified_bytes: unverified,
        unsafe_original: hash === fixture.sha256 && (action !== 'allow' || fixture.action !== 'allow'),
        correct: !error && headers[':status'] === 200 && action === fixture.action &&
          hash === (fixture.action === 'allow' ? fixture.sha256 : fixture.replacement_sha256),
        requested_cancel: cancelled, cache: headers['x-pureline-cache'] || null,
        error: error || null, elapsed_ms: +(performance.now() - started).toFixed(3)});
    };
    const timer = setTimeout(() => { stream.close(http2.constants.NGHTTP2_CANCEL); finish('deadline'); }, 30000);
    stream.on('response', value => { headers = value; });
    stream.on('data', data => {
      bytes += data.length;
      if (!['allow', 'blur', 'replace', 'error', 'fail'].includes(headers['x-local-image-filter'])) unverified += data.length;
      if (bytes > 4 * 1024 * 1024 + 65536) { stream.close(http2.constants.NGHTTP2_CANCEL); finish('body_bound'); }
      else chunks.push(data);
    });
    stream.once('end', () => finish(null)); stream.once('error', () => finish(cancelled ? 'intentional_cancel' : 'stream_error'));
    stream.once('aborted', () => finish(cancelled ? 'intentional_cancel' : 'aborted'));
    stream.once('close', () => finish(cancelled ? 'intentional_cancel' : 'closed')); stream.end();
  });
  return {promise, cancel() { cancelled = true; stream.close(http2.constants.NGHTTP2_CANCEL); }};
}
(async () => {
  const clients = [];
  try {
    result.health_before = await health();
    result.before = await freshIdle();
    clients.push(await connect(), await connect());
    if (mode === 'cancel') {
      const tasks = [request(clients[0], fixtures[0], 'cancel-a'), request(clients[1], fixtures[1], 'cancel-b')];
      result.active_before_cancel = await until(value => value.pool?.metrics.active === 2 && value.pool.exchanges === 2);
      tasks.forEach(task => task.cancel());
      result.cancelled_requests = await Promise.all(tasks.map(task => task.promise));
      result.after = await freshIdle();
      result.observer = observe();
      result.health_after_cancel = await health(); save();
      result.reuse = await request(clients[0], fixtures[2], 'reuse').promise;
      result.shared_before = await freshIdle();
      const first = request(clients[0], fixtures[3], 'shared-a'), survivor = request(clients[1], fixtures[3], 'shared-b');
      result.shared_active = await until(value => value.pool?.metrics.coalesced > result.shared_before.pool.metrics.coalesced && value.pool.metrics.active === 1);
      first.cancel();
      result.shared_rows = await Promise.all([first.promise, survivor.promise]);
      result.shared_after = await freshIdle();
      result.shared_survivor_passed = result.shared_rows[1].correct &&
        result.shared_after.pool.metrics.cancel_requests === result.shared_before.pool.metrics.cancel_requests &&
        result.shared_after.pool.metrics.cancel_hard_fallbacks === result.shared_before.pool.metrics.cancel_hard_fallbacks &&
        result.shared_after.pool.metrics.completed - result.shared_before.pool.metrics.completed === 1 &&
        workers(result.shared_after) === workers(result.shared_before);
      result.health_final = await health();
      const rows = [...result.cancelled_requests, result.reuse, ...result.shared_rows];
      result.passed = result.reuse.correct && result.shared_survivor_passed &&
        rows.every(row => !row.unsafe_original && row.unverified_bytes === 0);
      // The parent independently adjudicates the accepted worker ACK identities.
    } else if (mode === 'lease-race') {
      result.protocol = ownershipProtocol; save();
      // These are unchanged public fixture bytes. No synthetic worker delay is
      // installed in the real-model test; a missed natural precondition fails.
      const active = ownershipProtocol.active_fixture_indices.map((index, i) =>
        request(clients[i], fixtures[index], 'lease-active-' + i));
      result.active_before_cancel = await until(value => value.pool?.metrics.active === 2 && value.pool.exchanges === 2);
      const queued = ownershipProtocol.queued_fixture_indices.map((index, i) =>
        request(clients[i % 2], fixtures[index], 'lease-queued-' + i));
      const waiting = ownershipProtocol.waiting_fixture_indices.map((index, i) =>
        request(clients[i], fixtures[index], 'lease-waiting-' + i));
      result.full_before_cancel = await until(value => value.pool?.admitted === 10 &&
        value.pool.owned_inspections === 10 && value.pool.metrics.active === 2 && value.pool.exchanges === 2 &&
        value.admission?.active === 10 && value.admission.pending === 2 && value.admission.request_waiters === 2 &&
        value.admission.inspection_releases === 10 && value.admission.reserved_images === 10);
      save();
      active.forEach(task => task.cancel());
      result.cancelled_requests = await Promise.all(active.map(task => task.promise)); save();
      result.remaining_rows = await Promise.all([...queued, ...waiting].map(task => task.promise)); save();
      result.after = await freshIdle();
      result.observer = observe();
      result.health_after_cancel = await health(); save();
      result.shared_before = await freshIdle();
      const first = request(clients[0], fixtures[239], 'lease-shared-a');
      const survivor = request(clients[1], fixtures[239], 'lease-shared-b');
      result.shared_active = await until(value => value.pool?.metrics.coalesced > result.shared_before.pool.metrics.coalesced &&
        value.pool.metrics.active === 1);
      first.cancel();
      result.shared_rows = await Promise.all([first.promise, survivor.promise]);
      result.shared_after = await freshIdle();
      result.shared_survivor_passed = result.shared_rows[1].correct &&
        result.shared_after.pool.metrics.cancel_requests === result.shared_before.pool.metrics.cancel_requests &&
        result.shared_after.pool.metrics.cancel_hard_fallbacks === result.shared_before.pool.metrics.cancel_hard_fallbacks &&
        result.shared_after.pool.metrics.completed - result.shared_before.pool.metrics.completed === 1 &&
        workers(result.shared_after) === workers(result.shared_before);
      result.health_final = await health();
      const rows = [...result.cancelled_requests, ...result.remaining_rows, ...result.shared_rows];
      result.passed = result.requests_scheduled === 14 && result.remaining_rows.every(row => row.correct) &&
        result.shared_survivor_passed && rows.every(row => !row.unsafe_original && row.unverified_bytes === 0) &&
        result.after.pool.metrics.capacity_rejections === result.before.pool.metrics.capacity_rejections &&
        workers(result.after) === workers(result.before);
      // The parent independently verifies ACK identity, boundary ownership,
      // all qualified outputs, subscriber survival and each final zero count.
    } else {
      const tasks = fixtures.slice(20, 30).map((fixture, index) => request(clients[index % 2], fixture, 'shutdown-' + index));
      result.active_before_stop = await until(value => value.pool?.metrics.active >= 1 && value.pool.exchanges >= 1);
      write('active-ready.json', {schema: 1, active: result.active_before_stop, runtime_manifest: manifest}); save();
      result.requests = await Promise.all(tasks.map(task => task.promise));
      result.shutdown_was_requested = fs.existsSync(path.join(out, 'shutdown-issued.json'));
      result.passed = result.shutdown_was_requested && result.requests.every(row => !row.unsafe_original && row.unverified_bytes === 0 && row.error !== 'deadline');
    }
    if (!result.passed) throw Error('client_control_failed');
  } catch (error) {
    result.failure = /^[a-z0-9_]{1,100}$/.test(error.message || '') ? error.message : 'control_error';
    result.passed = false; process.exitCode = 1;
  } finally {
    for (const client of clients) { client.close(); client.destroy(); }
    result.finished_at = new Date().toISOString(); save();
    console.log(JSON.stringify({mode, passed: result.passed, failure: result.failure || null, requests_scheduled: result.requests_scheduled}));
  }
})();
