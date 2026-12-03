'use strict';
// Fixed public origin only; fresh profile, scoped lab CA SPKI, no global trust.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { chromium } = require('playwright');
const root = process.env.PURELINE_PROTOCOL_ROOT;
const run = process.env.PURELINE_PROTOCOL_RUN;
const forceH3 = process.env.PURELINE_FORCE_H3 === '1';
const switchToTCP = process.env.PURELINE_SWITCH_TO_TCP === '1';
const useFixture = process.env.PURELINE_PROTOCOL_FIXTURE === '1';
if (!root || !run || !/^[a-z0-9-]+$/.test(run)) throw new Error('Isolated root and run required');
const profileRun = process.env.PURELINE_REUSE_TEST_PROFILE || run;
if (!/^[a-z0-9-]+$/.test(profileRun)) throw new Error('Isolated test profile required');
const profile = path.join(root, 'profiles', profileRun);
if (profileRun === run && fs.existsSync(profile)) throw new Error('Fresh browser profile required');
if (profileRun !== run && !fs.existsSync(profile)) throw new Error('Previously seeded test profile required');
const cert = new crypto.X509Certificate(fs.readFileSync(path.join(root, 'mitmproxy-ca-cert.pem')));
const spki = crypto.createHash('sha256').update(cert.publicKey.export({type: 'spki', format: 'der'})).digest('base64');
const record = {schema: 1, run, force_h3: forceH3, certificate_validation: 'lab CA SPKI scoped to this isolated process',
  ignore_https_errors: false, resumed_isolated_test_profile:profileRun !== run,
  origin: 'https://example.com/', synthetic_html_js:useFixture, attempts: [], started_utc: new Date().toISOString()};
function cachedH3Count() {
  for (const file of ['Default/Network Persistent State', 'Default/Network/Network Persistent State']) {
    const target = path.join(profile, file);
    if (!fs.existsSync(target)) continue;
    const state = JSON.parse(fs.readFileSync(target));
    let count = 0;
    const visit = value => {
      if (!value || typeof value !== 'object') return;
      if (value.protocol_str === 'h3') count++;
      for (const child of Object.values(value)) visit(child);
    };
    visit(state); return count;
  }
  return 0;
}
record.cached_h3_entries_before = cachedH3Count();
(async () => {
  const args = ['--ignore-certificate-errors-spki-list=' + spki,
    '--host-resolver-rules=MAP example.com 127.0.0.1:18643',
    '--disable-background-networking', '--disable-component-update'];
  if (forceH3) args.push('--origin-to-force-quic-on=example.com:443');
  const context = await chromium.launchPersistentContext(profile, {headless: true, ignoreHTTPSErrors: false, args});
  record.browser_version = context.browser()?.version() || 'persistent-context';
  try {
    const page = await context.newPage();
    const session = await context.newCDPSession(page);
    await session.send('Network.enable');
    await session.send('Network.setCacheDisabled', {cacheDisabled: true});
    let active;
    session.on('Network.responseReceived', event => {
      if (active && event.type === 'Document') active.cdp = {status: event.response.status,
        protocol: event.response.protocol, remote_port: event.response.remotePort,
        from_disk_cache: event.response.fromDiskCache || false};
      if (active && event.type === 'Script') {
        active.script_responses.push({status:event.response.status,protocol:event.response.protocol,
          from_disk_cache:event.response.fromDiskCache || false});
      }
    });
    page.on('pageerror', () => {if (active) active.script_errors++;});
    const rounds = switchToTCP ? 6 : (forceH3 ? 2 : 4);
    for (let iteration = 0; iteration < rounds; iteration++) {
      if (switchToTCP && iteration === 4) {
        console.log(JSON.stringify({event:'seed_ready', observed_h3:record.attempts.some(a => a.cdp?.protocol === 'h3'),
          h3_advertised:record.attempts.some(a => a.h3_advertised)}));
        const marker = path.join(root, 'continue-' + run);
        const deadline = Date.now() + 25000;
        while (!fs.existsSync(marker)) {
          if (Date.now() > deadline) throw new Error('Isolated policy switch deadline');
          await new Promise(resolve => setTimeout(resolve, 100));
        }
        fs.unlinkSync(marker);
      }
      active = {iteration, phase:switchToTCP && iteration >= 4 ? 'after_tcp_switch' : 'initial',
        script_responses:[],script_errors:0,started_utc: new Date().toISOString()};
      const started = performance.now();
      try {
        const url = useFixture ? 'https://example.com/.well-known/pureline-lab-protocol/' + run + '-' + iteration :
          'https://example.com/?protocol-control=' + run + '-' + iteration;
        const response = await page.goto(url,
          {waitUntil: 'load', timeout: 15000});
        active.status = response?.status();
        active.content_type = response?.headers()['content-type'];
        active.content_encoding = response?.headers()['content-encoding'];
        active.alt_svc_cleared = response?.headers()['alt-svc'] === 'clear';
        active.h3_advertised = /(?:^|,)\s*h3(?:-[0-9]+)?=/.test(response?.headers()['alt-svc'] || '');
        const body = await response.body();
        active.response_bytes = body.length;
        active.response_sha256 = crypto.createHash('sha256').update(body).digest('hex');
        active.response_has_expected_text = body.toString('utf8').includes(useFixture ? 'Pureline protocol fixture' : 'Example Domain');
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        active.performance = await page.evaluate(() => {
          const n = performance.getEntriesByType('navigation')[0];
          return {next_hop_protocol: n?.nextHopProtocol, first_byte_ms: n?.responseStart,
            duration_ms: n?.duration, dom_content_loaded_ms: n?.domContentLoadedEventEnd,
            transfer_size: n?.transferSize,
            first_contentful_paint_ms: performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? null};
        });
        active.dom = await page.evaluate(() => ({content_type:document.contentType,
          title:document.title,
          text_length:document.body?.innerText.length || 0,
          expected_text:document.body?.textContent.includes('This domain is for use in documentation examples'),
          fixture_js_executed:window.__pureline_protocol_fixture===true,
          fixture_expected_text:document.body?.textContent.includes('Pureline protocol control ready')}));
        active.example_content_present = useFixture ? active.dom.title === 'Pureline protocol fixture' && active.dom.fixture_js_executed && active.dom.fixture_expected_text :
          active.dom.title === 'Example Domain' && active.dom.expected_text;
      } catch (error) {
        active.error = String(error).match(/net::ERR_[A-Z_]+/)?.[0] || error.name;
      }
      active.elapsed_ms = Math.round((performance.now() - started) * 100) / 100;
      record.attempts.push(active);
      active = null;
    }
    record.observed_h3 = record.attempts.some(a => a.cdp?.protocol === 'h3' && a.performance?.next_hop_protocol === 'h3');
    record.passed = record.attempts.every(a => a.status === 200 && a.example_content_present && !a.cdp?.from_disk_cache && a.performance?.transfer_size > 0 &&
      a.script_responses.length > 0 && a.script_responses.every(s => s.status === 200) && a.script_errors === 0) && (!forceH3 || record.observed_h3);
    if (switchToTCP) record.successful_h3_to_h2_switch_verified = record.passed && record.attempts.slice(0,4).some(a => a.cdp?.protocol === 'h3') &&
      record.attempts.slice(4).every(a => a.cdp?.protocol === 'h2' && a.alt_svc_cleared);
  } finally {
    await context.close();
    record.cached_h3_entries_after = cachedH3Count();
    record.finished_utc = new Date().toISOString();
    fs.mkdirSync(path.join(root, 'evidence'), {recursive: true});
    fs.writeFileSync(path.join(root, 'evidence', run + '.json'), JSON.stringify(record, null, 2) + '\n');
    console.log(JSON.stringify(record));
  }
})().catch(error => {console.log(JSON.stringify({error_class: error.name})); process.exitCode = 1;});
