/* Walks the family website in Chromium against the local trial (check_accounts.py). Only this computer, made-up names.
   PLAYWRIGHT=/path/to/playwright node check_site.cjs [folder for pictures] */
const {chromium} = require(process.env.PLAYWRIGHT || "playwright");
const {spawn} = require("child_process"), assert = require("assert"), net = require("net"), fs = require("fs"), os = require("os"), path = require("path");
const {once} = require("events");
const pictures = process.argv[2];
const LONG = ["W".repeat(60), "ש".repeat(60)];

const freePort = () => new Promise(done => {
  const s = net.createServer().listen(0, "127.0.0.1", () => { const {port} = s.address(); s.close(() => done(port)); });
});

async function trial(browser, walk, {seconds = 900, clock = 0, owner = false} = {}) {
  const port = await freePort(), home = `http://127.0.0.1:${port}`;
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "pureline-site-")), broken = path.join(folder, "broken");
  const time = path.join(folder, "time"), start = 1800000000;
  const elapsed = seconds => fs.writeFileSync(time, String(start + seconds));
  elapsed(0);
  const identity = path.join(folder, "identity");
  fs.writeFileSync(identity, "owner");
  const server = spawn(process.env.PYTHON || "python3", ["-B", "check_accounts.py", "--public", home,
    "--code-seconds", String(seconds), "--broken", broken, "--clock", time, ...(owner ? ["--identity", identity] : [])],
    {cwd: __dirname, stdio: ["pipe", "pipe", "inherit"], env: {...process.env, TMPDIR: folder}});
  const lines = require("readline").createInterface({input: server.stdout})[Symbol.asyncIterator]();
  const signal = async expected => {
    const line = await Promise.race([lines.next(), once(AbortSignal.timeout(15000), "abort")]);
    assert(line.value?.startsWith(expected), "expected trial signal " + expected);
  };
  let context;
  try {
    await signal("Temporary");
    context = await browser.newContext({viewport: {width: 320, height: 568}, locale: "he-IL"});
    context.setDefaultTimeout(15000);
    const page = await context.newPage(), errors = [];
    const now = start * 1000 + clock;
    await page.clock.install({time: new Date(now - DAY)});
    await page.clock.pauseAt(new Date(now));
    context.on("page", p => p.on("pageerror", e => errors.push(e.message)));
    page.on("pageerror", e => errors.push(e.message));
    await context.route("**/*", r => new URL(r.request().url()).origin === home ? r.continue() : r.abort());
    // From inside the page: Playwright's own request client goes around the browser's address rules.
    const call = (p, method, path, body) => p.evaluate(async ([method, path, body]) => {
      const answer = await fetch(path, {method, headers: {"Content-Type": "application/json"}, body: body && JSON.stringify(body)});
      return {status: answer.status, value: await answer.json()};
    }, [method, path, body]);
    const enroll = async (code, name, status = 200) => {
      const key = require("crypto").randomBytes(32).toString("base64");
      const joined = await call(page, "POST", "/v1/enroll", {code, public_key: key, name, platform: "linux"});
      assert.equal(joined.status, status, "joining");
      if (status === 200) await signal("answered");
    };
    const code = p => p.locator("#code").innerText().then(t => t.replace(/\s/g, ""));
    const focus = p => p.evaluate(() => document.activeElement.id || document.activeElement.textContent.trim());
    const fits = async (p, what) => assert.equal(await p.evaluate(() => Math.max(document.documentElement.scrollWidth,
      ...[...document.querySelectorAll("dialog[open],button,a")].map(e => e.scrollWidth > e.clientWidth + 1 ? 9999 : 0))), 320, what + " is too wide");
    await page.goto(home);
    await page.click("#signin a");
    await page.waitForSelector("#family:not([hidden])");
    const add = async name => {
      await page.click("#add-person");
      await page.fill("#person-name", name);
      await page.keyboard.press("Enter");
      await page.locator("h2", {hasText: name}).waitFor();
    };
    const connect = n => page.locator(".add button").nth(n);
    const holdJoin = async (name, status = 200) => {
      fs.writeFileSync(broken, "hold");
      const joining = enroll(await code(page), name, status);
      const started = signal("joining");
      await Promise.race([started, joining.then(() => assert.fail("join was not held"))]);
      return async () => {
        server.stdin.write(status === 200 ? "finish\n" : "fail\n");
        await joining;
      };
    };
    // A response event only says the headers arrived. Wait for the list to be redrawn
    // (or the failed refresh handled) before advancing to the next three-second poll.
    await page.evaluate(() => {
      const original = refresh;
      window.polls = 0;
      window.refresh = async () => {
        window.refreshed = false;
        try { return window.refreshed = await original(); } finally { window.polls++; }
      };
    });
    const poll = async (ms = 3000, {sleep = false, offline = false} = {}) => {
      const before = await page.evaluate(() => window.polls);
      if (sleep) await page.clock.fastForward(ms);
      else await page.clock.runFor(ms);
      await page.waitForFunction(n => window.polls > n, before);
      assert.equal(await page.evaluate(() => window.refreshed), !offline, "account refresh");
    };
    await walk({home, identity, broken, context, page, call, enroll, code, focus, fits, add, connect, elapsed, poll, holdJoin});
    assert.deepEqual(errors, [], "page errors");
  } finally {
    server.kill();
    await context?.close();
    fs.rmSync(folder, {recursive: true});
  }
}

/* Two codes for one person: the first joins a device while the second is on the screen. Returns the second. */
async function twoCodes({page, add, connect, code, enroll}) {
  await add("דנה");
  await connect(0).click();
  await page.waitForSelector("#device-ready", {state: "visible"});
  const first = await code(page);
  await page.keyboard.press("Escape");
  await connect(0).click();
  await page.waitForFunction(old => { const t = document.getElementById("code").textContent.replace(/\s/g, ""); return t && t !== old; }, first);
  await enroll(first, "המכשיר הראשון");
  return code(page);
}

async function wrongClock({page, add, connect, code, enroll, poll}) {
  await add("דנה");
  await connect(0).click();
  await page.waitForSelector("#device-ready", {state: "visible"});
  assert.match(await page.locator("#left").innerText(), /15 דקות/);
  await poll();
  assert.match(await page.locator("#left").innerText(), /15 דקות/);
  await enroll(await code(page), "מחשב");
  await poll();
  await page.waitForSelector("#device-done", {state: "visible"});
}

const DAY = 86400000;
const settings = {
  "the app receives one ticket or a reason to wait": {owner: true},
  "an expired code is never reported as used": {seconds: 5},
  "joining just before expiry is still reported": {seconds: 3},
  "a code is hidden at its end, also without a connection": {seconds: 6},
  "a stranger's request is approved by its number": {owner: true},
  "a computer whose clock is a day ahead": {clock: DAY},
  "a computer whose clock is a day behind": {clock: -DAY},
};

// Hold the real result inside the browser, including a rejected request. Releasing
// it runs the page's promise handlers before the next browser task can inspect the UI.
async function holdCode(page, click) {
  await page.evaluate(() => {
    const original = ask;
    window.held = null;
    window.ask = async (...args) => {
      window.ask = original;
      if (args[1] !== "/codes") throw Error("expected code request");
      let answer;
      try { return answer = await original(...args); }
      finally { await new Promise(release => { window.held = {answer, release}; }); }
    };
  });
  await click();
  await page.waitForFunction(() => window.held);
  const held = await page.evaluateHandle(() => window.held);
  return () => held.evaluate(({answer, release}) => { release(); return answer; });
}

const walks = {
  "the app receives one ticket or a reason to wait": async ({home, page, identity, fits, call, elapsed, context}) => {
    const crypto = require("crypto");
    const verifier = crypto.randomBytes(32).toString("base64url");
    const challenge = crypto.createHash("sha256").update(verifier).digest("base64url");
    const enter = async (kind = "app", shown = "#ask") => {
      await page.goto(home + "/account/signin?for=" + kind + "&challenge=" + challenge);
      await page.locator(shown).waitFor();
      assert(page.url() === home + "/app");
      await fits(page, "return to app");
    };
    const ticket = () => call(page, "GET", "/v1/account/ticket");
    await enter();
    // Nothing leaves before the parent agreed, and the page says what and for how long.
    assert(!await page.locator("#open").isVisible());
    assert.match(await page.locator("#what").innerText(), /כל בני המשפחה.*30 ימים/);
    if (pictures) await page.screenshot({path: pictures + "/app-family.png", fullPage: true});
    // Another sign-in finishes in the same browser. This page must not give away that one's permission.
    const second = await context.newPage();
    await second.goto(home + "/account/signin?for=app-once&challenge=" + challenge);
    await second.locator("#ask").waitFor();
    await page.click("#yes");
    await page.locator("#open").waitFor();
    assert.equal(await page.locator("#open").getAttribute("href"), "pureline://account?error=failed");
    assert.equal((await ticket()).status, 200, "the second sign-in was spent by the first page");
    await second.close();
    await enter();
    await page.click("#yes");
    await page.locator("#open").waitFor();
    assert(/^pureline:\/\/account\?ticket=[A-Za-z0-9_-]{43}$/.test(await page.locator("#open").getAttribute("href")));
    assert(!await page.locator("#ask").isVisible());
    assert.equal((await call(page, "POST", "/v1/account/ticket", {handoff: "x"})).status, 401);
    // One device only, and after three minutes less time is left.
    await enter("app-once");
    assert.match(await page.locator("#what").innerText(), /במכשיר הזה.*10 דקות/);
    if (pictures) await page.screenshot({path: pictures + "/app-device.png", fullPage: true});
    elapsed(180);
    await page.goto(home + "/app");
    await page.locator("#ask").waitFor();
    assert.match(await page.locator("#what").innerText(), /7 דקות/);
    await page.click("#no");
    await page.locator("#error").waitFor();
    assert.equal(await page.locator("#open").getAttribute("href"), "pureline://account?error=cancelled");
    assert.equal((await ticket()).status, 401, "cancelling left the permission");
    // The parent's website stayed signed in all along.
    assert.equal((await call(page, "GET", "/v1/account")).status, 200);
    fs.writeFileSync(identity, "stranger");
    await enter("app", "#open");
    assert.equal(await page.locator("#open").getAttribute("href"), "pureline://account?error=not_invited");
    assert(/מספר הבקשה: [0-9]{4}/.test(await page.locator("#error").innerText()));
    for (const reason of ["cancelled", "failed"]) {
      await page.goto(home + "/app?error=" + reason);
      await page.locator("#error").waitFor();
      assert.equal(await page.locator("#open").getAttribute("href"), "pureline://account?error=" + reason);
    }
  },
  "a late code never appears under another person's name": async ({page, add, connect, code}) => {
    await add("דנה"); await add("יוסף");
    const askCode = n => holdCode(page, () => connect(n).click());
    const first = await askCode(0);
    await page.keyboard.press("Escape");
    const second = await askCode(1);
    await first();
    assert(!await page.locator("#device-ready").isVisible(), "the first person's code is shown");
    assert(await page.locator("#new-code").isDisabled(), "the first answer released the second one's button");
    const answer = await second();
    await page.waitForSelector("#device-ready", {state: "visible"});
    assert.equal(await code(page), answer.code);
    assert.match(await page.locator("#device-title").innerText(), /יוסף/);
    // Again, with the second answer first.
    await page.keyboard.press("Escape");
    const third = await askCode(0);
    await page.keyboard.press("Escape");
    const fourth = await askCode(1);
    const last = await fourth();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await third();
    assert.equal(await code(page), last.code, "a late answer replaced the code");
  },
  "a late failure stays out of another person's window": async ({page, add, connect}) => {
    await add("דנה"); await add("יוסף");
    await page.route("**/v1/account/codes", route => route.fulfill({status: 400, json: {error: "too_many_devices"}}), {times: 1});
    const release = await holdCode(page, () => connect(0).click());
    await page.keyboard.press("Escape");
    await connect(1).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await release();
    assert(!await page.locator("#device-error").isVisible());
    assert(await page.locator("#device-ready").isVisible());
  },
  "only the shown code's own use counts as success": async walk => {
    const {page, enroll, poll} = walk;
    const second = await twoCodes(walk);
    await poll();
    await page.locator(".device", {hasText: "המכשיר הראשון"}).waitFor({state: "attached"});
    assert(await page.locator("#device-ready").isVisible(), "the unused code disappeared");
    assert(!await page.locator("#device-done").isVisible());
    await enroll(second, "המכשיר השני");
    await poll();
    await page.waitForSelector("#device-done", {state: "visible"});
    assert.match(await page.locator("#device-done").innerText(), /המכשיר השני/);
  },
  "an expired code is never reported as used": async walk => {
    await twoCodes(walk);
    walk.elapsed(3);
    await walk.poll();
    assert(await walk.page.locator("#device-ready").isVisible());
    walk.elapsed(5);
    await walk.page.clock.runFor(2000);
    assert(await walk.page.locator("#new-code").isVisible());
    walk.elapsed(6);
    await walk.poll(1000);
    assert(!await walk.page.locator("#device-done").isVisible(), "an unused code was reported as used");
    assert(!await walk.page.locator("#device-ready").isVisible());
  },
  "joining just before expiry is still reported": async ({page, add, connect, code, enroll, elapsed, poll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    elapsed(2);
    await page.clock.runFor(2000);
    await enroll(await code(page), "ברגע האחרון");
    elapsed(3);
    await poll(1000);
    await page.waitForSelector("#device-done", {state: "visible"});
    assert.match(await page.locator("#device-done").innerText(), /ברגע האחרון/);
  },
  "a join that failed on the server is not a success": async walk => {
    const second = await twoCodes(walk);
    fs.writeFileSync(walk.broken, "");
    await walk.enroll(second, "לא הצטרף", 503);
    for (let i = 0; i < 3; i++) await walk.poll();
    await walk.page.locator(".device", {hasText: "המכשיר הראשון"}).waitFor({state: "attached"});
    await walk.page.waitForSelector("#new-code", {state: "visible"});
    assert(!await walk.page.locator("#device-done").isVisible(), "a failed join was reported as a success");
    assert.equal(await walk.page.locator(".device").count(), 1);
  },
  "a slow join is waited for": async ({page, add, connect, holdJoin, poll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    const finish = await holdJoin("מחשב איטי");
    for (let i = 0; i < 4; i++) {
      await poll();
      assert(await page.locator("#device-wait").isVisible());
      assert.match(await page.locator("#device-wait").innerText(), /מחברים את המכשיר/);
      assert.equal(await page.locator("#device-ready:visible, #device-done:visible, #new-code:visible").count(), 0);
    }
    await finish();
    await poll();
    await page.waitForSelector("#device-done", {state: "visible"});
    assert.match(await page.locator("#device-done").innerText(), /מחשב איטי/);
    assert(!await page.locator("#device-wait").isVisible());
  },
  "a slow join that fails offers a new code": async ({page, add, connect, holdJoin, poll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    const fail = await holdJoin("מחשב", 503);
    await poll();
    assert(await page.locator("#device-wait").isVisible());
    await poll();
    await page.clock.runFor(2000);
    await fail();
    await poll(1000);
    await poll();
    await poll();
    assert(await page.locator("#new-code").isVisible());
    assert(!await page.locator("#device-done").isVisible() && !await page.locator("#device-wait").isVisible());
  },
  "a code is hidden at its end, also without a connection": async ({page, add, connect, elapsed, poll}) => {
    await add("דנה");
    const release = await holdCode(page, () => connect(0).click());
    await page.route("**/v1/account", route => route.abort());
    elapsed(3);
    await page.clock.runFor(3000);
    assert.equal((await release()).left, 6);
    await page.waitForSelector("#device-ready", {state: "visible"});
    await page.clock.runFor(2999);
    assert(await page.locator("#device-ready").isVisible());
    elapsed(6);
    await poll(1, {offline: true});
    assert(!await page.locator("#device-ready").isVisible(), "the code stayed after its end");
    assert(await page.locator("#new-code").isVisible());
    await page.unroute("**/v1/account");
    await poll();
    assert(!await page.locator("#device-ready").isVisible() && !await page.locator("#device-done").isVisible());
  },
  "a code is hidden after the computer slept, and shown again if it is still good": async ({page, add, connect, poll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await page.route("**/v1/account", route => route.abort());
    await poll(16 * 60000, {sleep: true, offline: true});
    assert(!await page.locator("#device-ready").isVisible());
    assert(await page.locator("#new-code").isVisible());
    // The server never slept here, so its answer says that the code is good.
    await page.unroute("**/v1/account");
    await poll();
    assert(await page.locator("#device-ready").isVisible());
    assert.match(await page.locator("#left").innerText(), /15 דקות/);
    assert(!await page.locator("#new-code").isVisible());
  },
  "a device that never finishes joining is not waited for forever": async ({page, add, connect, holdJoin, poll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    const finish = await holdJoin("מחשב");
    for (let i = 0; i < 21; i++) await poll();
    assert.match(await page.locator("#device-wait").innerText(), /מחברים/);
    await page.clock.runFor(1000);
    assert.match(await page.locator("#device-wait").innerText(), /לא ידוע/);
    assert(await page.locator("#new-code").isVisible() && !await page.locator("#device-done").isVisible());
    await finish();
  },
  "connecting ends after a minute, also without a connection": async ({page, add, connect, holdJoin, poll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    const finish = await holdJoin("מחשב");
    await poll();
    assert(await page.locator("#device-wait").isVisible());
    await page.route("**/v1/account", route => route.abort());
    for (let i = 0; i < 16; i++) await poll(3000, {offline: true});
    await page.clock.runFor(2000);
    assert.match(await page.locator("#device-wait").innerText(), /מחברים/);
    await poll(1000, {offline: true});
    for (let i = 0; i < 3; i++) await poll(3000, {offline: true});
    await page.clock.runFor(2000);
    assert.match(await page.locator("#device-wait").innerText(), /לא ידוע/);
    assert(await page.locator("#new-code").isVisible());
    await finish();
  },
  "a computer whose clock is a day ahead": wrongClock,
  "a computer whose clock is a day behind": wrongClock,
  "the keyboard returns to where it was after the list was refreshed": async ({page, add, connect, code, enroll, poll}) => {
    await add("דנה"); await add("יוסף");
    const at = () => page.evaluate(() => document.activeElement.dataset.key || document.activeElement.id || document.activeElement.tagName);
    await connect(1).focus();
    const mine = await at();
    assert.match(mine, /^connect-/);
    await page.keyboard.press("Enter");
    await page.waitForSelector("#device-ready", {state: "visible"});
    await page.keyboard.press("Escape");
    assert.equal(await at(), mine);
    await page.keyboard.press("Enter");
    await page.waitForSelector("#device-ready", {state: "visible"});
    await poll();
    await page.keyboard.press("Escape");
    await page.waitForFunction(key => document.activeElement.dataset.key === key, mine);
    assert.equal(await at(), mine, "after a refresh");
    await page.keyboard.press("Enter");
    await page.waitForSelector("#device-ready", {state: "visible"});
    await enroll(await code(page), "טלפון");
    await poll();
    await page.waitForSelector("#device-done", {state: "visible"});
    await page.keyboard.press("Escape");
    await page.locator(".danger.plain").press("Enter");
    await page.locator("#remove-yes").press("Enter");
    await page.locator(".device").waitFor({state: "detached"});
    await page.waitForFunction(() => document.activeElement.id === "add-person");
    assert.equal(await at(), "add-person", "after the removed device's button is gone");
  },
  "long names fit, and the keyboard starts on the safe choice": async ({home, context, page, add, connect, code, enroll, focus, fits, poll}) => {
    for (const name of LONG) await add(name);
    await fits(page, "the family");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await fits(page, "the code window");
    await enroll(await code(page), LONG[0]);
    await poll();
    await page.waitForSelector("#device-done", {state: "visible"});
    await fits(page, "the finished window");
    await page.keyboard.press("Escape");
    await page.locator(".danger.plain").click();
    await fits(page, "the removal window");
    assert.equal(await focus(page), "ביטול");
    if (pictures) await page.screenshot({path: pictures + "/remove.png"});
    await page.keyboard.press("Enter");
    assert.equal(await page.locator(".device").count(), 1, "Enter removed the device");
    const device = await context.newPage();
    await device.goto(home + "/account/signin?for=device");
    await device.waitForSelector("#people button");
    await fits(device, "the choice of person");
    if (pictures) await device.screenshot({path: pictures + "/choose.png"});
    await device.locator("#people button").first().click();
    await device.waitForSelector("#ready", {state: "visible"});
    assert.equal(await focus(device), "open");
    assert.match(await device.locator("#open").getAttribute("href"), /^pureline:\/\/join\?code=[A-Z2-7]{10}$/);
    await enroll(await code(device), "דרך החשבון");
    assert.equal(await device.evaluate(() => fetch("/v1/account").then(r => r.status)), 401, "the device stayed signed in");
  },
  "a stranger's request is approved by its number": async ({home, context, page, identity, elapsed, fits}) => {
    const stranger = await context.browser().newContext({viewport: {width: 320, height: 568}, locale: "he-IL"});
    try {
      await stranger.route("**/*", r => new URL(r.request().url()).origin === home ? r.continue() : r.abort());
      const other = await stranger.newPage(), told = other.locator("#signin-error");
      const enter = async where => {
        fs.writeFileSync(identity, "stranger");
        await other.goto(home + where);
        await other.waitForLoadState("networkidle");
      };
      await other.goto(home + "/?error=not_invited&request=1234");
      await told.waitFor();
      assert(!/[0-9]/.test(await told.innerText()), "a number from the address was shown");
      await enter("/account/signin");
      const number = (await told.innerText()).match(/מספר הבקשה: ([0-9]{4})\./)[1];
      await fits(other, "the request");
      if (pictures) await other.screenshot({path: pictures + "/request.png"});
      await enter("/account/signin?for=device");
      assert((await other.locator("#error").innerText()).includes(number), "the device page shows another number");
      assert(!await page.locator("#requests").isVisible());
      await page.reload();
      const row = page.locator("#requests li");
      assert((await row.innerText()).includes("בקשה " + number));
      await fits(page, "the requests");
      if (pictures) await page.screenshot({path: pictures + "/waiting.png", fullPage: true});
      // Ten minutes after signing in, the owner must sign in again, and then nothing was lost.
      elapsed(601);
      await row.getByText("אישור").click();
      assert((await page.locator("#approve-title").innerText()).includes(number));
      await fits(page, "the question");
      if (pictures) await page.screenshot({path: pictures + "/approve.png"});
      await page.click("#approve-yes");
      await page.locator("#approve-dialog .again").waitFor();
      assert(!await page.locator("#approve-yes").isVisible());
      fs.writeFileSync(identity, "owner");
      await page.click("#approve-dialog .again");
      await row.waitFor();
      // Refusing deletes only this request. Asking again makes a new one.
      await row.getByText("דחייה").click();
      await page.click("#approve-yes");
      await row.waitFor({state: "detached"});
      assert(!await page.locator("#requests").isVisible());
      await enter("/account/signin");
      const second = (await told.innerText()).match(/([0-9]{4})/)[1];
      await page.reload();
      assert((await row.innerText()).includes(second));
      await row.getByText("אישור").click();
      await page.click("#approve-yes");
      await row.waitFor({state: "detached"});
      await enter("/account/signin");
      await other.waitForSelector("#family:not([hidden])");
      assert.equal(await other.locator(".person:visible").count(), 0, "the stranger sees a family or requests");
    } finally { await stranger.close(); }
  },
  "leaving without approval is turned on only after a question": async ({page, call, add, connect, fits, focus}) => {
    await add("דנה"); await add(LONG[1]);
    const choice = n => page.locator("[role=switch]").nth(n), state = n => choice(n).getAttribute("aria-checked");
    const rules = async () => (await call(page, "GET", "/v1/account")).value.people.map(p => p.leave);
    assert.deepEqual([await state(0), await state(1)], ["false", "false"], "a new person starts free");
    await fits(page, "the switch");
    // Cancelling, also with the keyboard's first choice, changes nothing.
    await choice(1).press("Enter");
    await fits(page, "the question about leaving");
    if (pictures) await page.screenshot({path: pictures + "/leave.png"});
    assert.equal(await focus(page), "ביטול");
    await page.keyboard.press("Enter");
    assert.deepEqual([await state(1), ...await rules()], ["false", "approval", "approval"]);
    // A refusal stays in the window, and the switch does not move.
    await page.route("**/v1/account/people/*", route => route.fulfill({status: 503, json: {error: "unavailable"}}), {times: 1});
    await choice(0).click();
    assert.match(await page.locator("#leave-title").innerText(), /דנה/);
    await page.click("#leave-yes");
    await page.locator("#leave-error").waitFor();
    assert.equal(await state(0), "false");
    await page.click("#leave-yes");
    await page.locator("#leave-dialog").waitFor({state: "hidden"});
    await page.waitForFunction(() => document.querySelector("[role=switch]").getAttribute("aria-checked") === "true");
    assert.deepEqual(await rules(), ["free", "approval"], "another person changed");
    if (pictures) {
      await page.screenshot({path: pictures + "/leave-on.png", fullPage: true});
      await page.emulateMedia({colorScheme: "dark"});
      await page.screenshot({path: pictures + "/leave-on-dark.png", fullPage: true});
      await page.emulateMedia({colorScheme: "light"});
    }
    // Turning it off asks nothing, and the keyboard stays there.
    await page.waitForFunction(() => (document.activeElement.dataset.key || "").startsWith("leave-"));
    await page.keyboard.press("Space");
    await page.waitForFunction(() => document.querySelector("[role=switch]").getAttribute("aria-checked") === "false");
    assert.deepEqual(await rules(), ["approval", "approval"]);
    await page.waitForFunction(() => (document.activeElement.dataset.key || "").startsWith("leave-"));
    assert(await connect(0).isVisible());
  },
  "weakening the filtering asks for a new sign-in": async ({home, page, call, add, connect, code, enroll, elapsed}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await enroll(await code(page), "טלפון");
    await page.keyboard.press("Escape");
    elapsed(601);
    await page.reload();
    for (const [name, button] of [["leave", "[role=switch]"], ["remove", ".danger.plain"]]) {
      const again = page.locator(`#${name}-dialog .again`), yes = page.locator(`#${name}-yes`);
      await page.locator(button).click();
      assert(!await again.isVisible());
      await yes.click();
      await again.waitFor();
      assert(!await yes.isVisible());
      if (pictures) await page.screenshot({path: `${pictures}/again-${name}.png`});
      await page.keyboard.press("Escape");
      // The next opening starts afresh.
      await page.locator(button).click();
      assert(await yes.isVisible() && !await again.isVisible());
      await yes.click();
      await again.waitFor();
      if (name === "leave") await page.keyboard.press("Escape");
      else await again.click();
    }
    await page.waitForSelector("#family", {state: "visible"});
    const [person] = (await call(page, "GET", "/v1/account")).value.people;
    assert(person.leave === "approval" && person.devices.length === 1, "changed without a new sign-in");
    await page.locator(".danger.plain").click();
    await page.click("#remove-yes");
    await page.locator(".device").waitFor({state: "detached"});
  },
  "a code for an unprotected person asks for a new sign-in": async ({page, call, add, connect, elapsed}) => {
    await add("דנה");
    const [person] = (await call(page, "GET", "/v1/account")).value.people;
    assert.equal((await call(page, "PUT", "/v1/account/people/" + person.id, {leave: "free"})).status, 200);
    elapsed(601);
    await connect(0).click();
    const again = page.locator("#device-dialog .again");
    await again.waitFor();
    assert(!await page.locator("#new-code").isVisible() && !await page.locator("#device-ready").isVisible());
    if (pictures) await page.screenshot({path: pictures + "/again-code.png"});
    await again.click();
    await page.waitForSelector("#family", {state: "visible"});
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    assert(!await again.isVisible());
  },
  "signing out everywhere asks first": async ({page, call, fits}) => {
    await page.click("#signout-all");
    await fits(page, "the question");
    if (pictures) await page.screenshot({path: pictures + "/signout-all.png"});
    await page.keyboard.press("Enter");
    assert.equal((await call(page, "GET", "/v1/account")).status, 200, "the first choice signed out");
    await page.click("#signout-all");
    await page.click("#signout-yes");
    await page.waitForSelector("#signin", {state: "visible"});
    assert.equal((await call(page, "GET", "/v1/account")).status, 401);
  },
  "removing a device and signing out": async ({home, page, call, add, connect, code, enroll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    const link = await code(page);
    await page.keyboard.press("Escape");
    await enroll(link, "טלפון");
    await page.reload();
    await page.locator(".danger.plain").click();
    await page.click("#remove-yes");
    await page.locator(".device").waitFor({state: "detached"});
    await page.goto(home + "/join#" + link);
    await page.waitForSelector("#ready", {state: "visible"});
    assert(!page.url().includes("#"), "the code stayed in the address");
    await page.goto(home);
    await page.click("#signout");
    await page.waitForSelector("#signin", {state: "visible"});
    assert.equal((await call(page, "GET", "/v1/account")).status, 401);
  },
};

(async () => {
  const browser = await chromium.launch({args: ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]});
  const remaining = Object.entries(walks).values();
  let failed = false;
  async function worker() {
    for (const [name, walk] of remaining) {
      try { await trial(browser, walk, settings[name]); console.log("ok  ", name); } catch (error) {
        console.log("FAIL", name, "\n    ", String(error.stack).split("\n").slice(0, 6).join(" | "));
        failed = true;
      }
    }
  }
  await Promise.all([worker(), worker(), worker()]);
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
