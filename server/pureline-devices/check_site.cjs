/* Walks the family website in Chromium against the local trial (check_accounts.py). Only this computer, made-up names.
   PLAYWRIGHT=/path/to/playwright node check_site.cjs [folder for pictures] */
const {chromium} = require(process.env.PLAYWRIGHT || "playwright");
const {spawn} = require("child_process"), assert = require("assert"), net = require("net"), fs = require("fs"), os = require("os"), path = require("path");
const pictures = process.argv[2];
const LONG = ["W".repeat(60), "ש".repeat(60)];

const freePort = () => new Promise(done => {
  const s = net.createServer().listen(0, "127.0.0.1", () => { const {port} = s.address(); s.close(() => done(port)); });
});

async function trial(browser, walk, {seconds = 900, clock = 0, pause = false} = {}) {
  const port = await freePort(), home = `http://127.0.0.1:${port}`;
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "pureline-site-")), broken = path.join(folder, "broken");
  const server = spawn(process.env.PYTHON || "python3", ["-B", "check_accounts.py", "--public", home, "--code-seconds", String(seconds), "--broken", broken], {cwd: __dirname, stdio: ["ignore", "pipe", "inherit"]});
  const context = await browser.newContext({viewport: {width: 320, height: 568}, locale: "he-IL"});
  context.setDefaultTimeout(15000);
  if (clock) await context.addInitScript(by => { const now = Date.now; Date.now = () => now() + by; }, clock);
  try {
    await new Promise((ready, stop) => { server.stdout.once("data", ready); server.once("exit", () => stop(Error("the trial did not start"))); });
    const page = await context.newPage(), errors = [];
    if (pause) await page.clock.install();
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
    await walk({home, broken, context, page, call, enroll, code, focus, fits, add, connect});
    assert.deepEqual(errors, [], "page errors");
  } finally {
    await context.close();
    server.kill();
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

async function wrongClock({page, add, connect, code, enroll}) {
  await add("דנה");
  await connect(0).click();
  await page.waitForSelector("#device-ready", {state: "visible"});
  assert.match(await page.locator("#left").innerText(), /15 דקות/);
  await page.waitForResponse(r => r.url().endsWith("/v1/account") && r.request().method() === "GET");
  await page.waitForTimeout(200);
  assert.match(await page.locator("#left").innerText(), /15 דקות/);
  await enroll(await code(page), "מחשב");
  await page.waitForSelector("#device-done", {state: "visible"});
}

const DAY = 86400000;
const settings = {
  "an expired code is never reported as used": {seconds: 5},
  "joining just before expiry is still reported": {seconds: 3},
  "a code is hidden at its end, also without a connection": {seconds: 6},
  "a code is hidden after the computer slept, and shown again if it is still good": {pause: true},
  "a device that never finishes joining is not waited for forever": {pause: true},
  "connecting ends after a minute, also without a connection": {pause: true},
  "a computer whose clock is a day ahead": {clock: DAY},
  "a computer whose clock is a day behind": {clock: -DAY},
};

const walks = {
  "a late code never appears under another person's name": async ({page, add, connect, code}) => {
    await add("דנה"); await add("יוסף");
    const answers = [], release = [];
    await page.route("**/v1/account/codes", async route => {
      const n = answers.length, answer = answers[n] = {};
      const response = await route.fetch();
      Object.assign(answer, await response.json());
      await new Promise(go => { release[n] = go; });
      await route.fulfill({response});
    });
    const asked = n => page.waitForFunction(() => true).then(async () => { while (!release[n]) await page.waitForTimeout(20); });
    await connect(0).click(); await asked(0);
    await page.keyboard.press("Escape");
    await connect(1).click(); await asked(1);
    release[0]();
    await page.waitForTimeout(400);
    assert(!await page.locator("#device-ready").isVisible(), "the first person's code is shown");
    assert(await page.locator("#new-code").isDisabled(), "the first answer released the second one's button");
    release[1]();
    await page.waitForSelector("#device-ready", {state: "visible"});
    assert.equal(await code(page), answers[1].code);
    assert.match(await page.locator("#device-title").innerText(), /יוסף/);
    // Again, with the second answer first.
    await page.keyboard.press("Escape");
    await connect(0).click(); await asked(2);
    await page.keyboard.press("Escape");
    await connect(1).click(); await asked(3);
    release[3]();
    await page.waitForSelector("#device-ready", {state: "visible"});
    release[2]();
    await page.waitForTimeout(400);
    assert.equal(await code(page), answers[3].code, "a late answer replaced the code");
  },
  "a late failure stays out of another person's window": async ({page, add, connect}) => {
    await add("דנה"); await add("יוסף");
    let release, n = 0;
    await page.route("**/v1/account/codes", async route => {
      if (n++) return route.continue();
      await new Promise(go => { release = go; });
      await route.fulfill({status: 400, json: {error: "too_many_devices"}});
    });
    await connect(0).click();
    while (!release) await page.waitForTimeout(20);
    await page.keyboard.press("Escape");
    await connect(1).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    release();
    await page.waitForTimeout(400);
    assert(!await page.locator("#device-error").isVisible());
    assert(await page.locator("#device-ready").isVisible());
  },
  "only the shown code's own use counts as success": async ({page, add, connect, code, enroll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    const first = await code(page);
    await page.keyboard.press("Escape");
    await connect(0).click();
    await page.waitForFunction(old => { const t = document.getElementById("code").textContent.replace(/\s/g, ""); return t && t !== old; }, first);
    const second = await code(page);
    await enroll(first, "המכשיר הראשון");
    await page.locator(".device", {hasText: "המכשיר הראשון"}).waitFor({state: "attached"});
    assert(await page.locator("#device-ready").isVisible(), "the unused code disappeared");
    assert(!await page.locator("#device-done").isVisible());
    await enroll(second, "המכשיר השני");
    await page.waitForSelector("#device-done", {state: "visible"});
    assert.match(await page.locator("#device-done").innerText(), /המכשיר השני/);
  },
  "an expired code is never reported as used": async walk => {
    await twoCodes(walk);
    await walk.page.waitForSelector("#new-code", {state: "visible"});
    assert(!await walk.page.locator("#device-done").isVisible(), "an unused code was reported as used");
    assert(!await walk.page.locator("#device-ready").isVisible());
  },
  "joining just before expiry is still reported": async ({page, add, connect, code, enroll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await enroll(await code(page), "ברגע האחרון");
    await page.waitForSelector("#device-done", {state: "visible"});
    assert.match(await page.locator("#device-done").innerText(), /ברגע האחרון/);
  },
  "a join that failed on the server is not a success": async walk => {
    const second = await twoCodes(walk);
    fs.writeFileSync(walk.broken, "");
    await walk.enroll(second, "לא הצטרף", 503);
    await walk.page.locator(".device", {hasText: "המכשיר הראשון"}).waitFor({state: "attached"});
    await walk.page.waitForSelector("#new-code", {state: "visible"});
    assert(!await walk.page.locator("#device-done").isVisible(), "a failed join was reported as a success");
    assert.equal(await walk.page.locator(".device").count(), 1);
  },
  "a slow join is waited for": async ({broken, page, add, connect, code, enroll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    fs.writeFileSync(broken, "12");
    let finished = false;
    const joining = enroll(await code(page), "מחשב איטי").then(() => { finished = true; });
    await page.waitForSelector("#device-wait", {state: "visible"});
    assert.match(await page.locator("#device-wait").innerText(), /מחברים את המכשיר/);
    while (!finished) {
      const [ready, done, again, over] = await Promise.all(["#device-ready", "#device-done", "#new-code"].map(id => page.locator(id).isVisible()).concat(finished));
      if (!over) assert(!ready && !done && !again, "something else was shown while joining");
      await page.waitForTimeout(200);
    }
    await joining;
    await page.waitForSelector("#device-done", {state: "visible"});
    assert.match(await page.locator("#device-done").innerText(), /מחשב איטי/);
    assert(!await page.locator("#device-wait").isVisible());
  },
  "a slow join that fails offers a new code": async ({broken, page, add, connect, code, enroll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    // Made to wait like a slow join, and then removed as the server does after a failure.
    fs.writeFileSync(broken, "8");
    const joining = enroll(await code(page), "מחשב");
    await page.waitForSelector("#device-wait", {state: "visible"});
    await page.evaluate(() => ask("GET", "").then(a => ask("DELETE", "/devices/" + a.people[0].devices[0].id)));
    await page.waitForSelector("#new-code", {state: "visible"});
    assert(!await page.locator("#device-done").isVisible() && !await page.locator("#device-wait").isVisible());
    await joining;
  },
  "a code is hidden at its end, also without a connection": async ({page, add, connect}) => {
    await add("דנה");
    // The answer with the code arrives late, and nothing after it arrives at all.
    await page.route("**/v1/account/codes", async route => {
      const response = await route.fetch();
      await new Promise(go => setTimeout(go, 3000));
      await route.fulfill({response});
    });
    await page.route("**/v1/account", route => route.abort());
    const asked = Date.now();
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await page.waitForSelector("#device-ready", {state: "hidden"});
    assert(Date.now() - asked < 7500, "the code stayed after its end");
    assert(await page.locator("#new-code").isVisible());
    await page.unroute("**/v1/account");
    await page.waitForTimeout(4000);
    assert(!await page.locator("#device-ready").isVisible() && !await page.locator("#device-done").isVisible());
  },
  "a code is hidden after the computer slept, and shown again if it is still good": async ({page, add, connect}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await page.route("**/v1/account", route => route.abort());
    await page.clock.fastForward(16 * 60000);  // the timers fire once, as after sleep
    await page.waitForSelector("#device-ready", {state: "hidden"});
    assert(await page.locator("#new-code").isVisible());
    // The server never slept here, so its answer says that the code is good.
    await page.unroute("**/v1/account");
    await page.clock.runFor(4000);
    await page.waitForSelector("#device-ready", {state: "visible"});
    assert.match(await page.locator("#left").innerText(), /15 דקות/);
    assert(!await page.locator("#new-code").isVisible());
  },
  "a device that never finishes joining is not waited for forever": async ({broken, page, add, connect, code, enroll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    fs.writeFileSync(broken, "10");
    const joining = enroll(await code(page), "מחשב").catch(() => {});
    for (let n = 0; n < 40 && !await page.locator("#new-code").isVisible(); n++) { await page.clock.runFor(3000); await page.waitForTimeout(40); }
    assert.match(await page.locator("#device-wait").innerText(), /לא ידוע/);
    assert(await page.locator("#new-code").isVisible() && !await page.locator("#device-done").isVisible());
    await joining;
  },
  "connecting ends after a minute, also without a connection": async ({broken, page, add, connect, code, enroll}) => {
    await add("דנה");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    fs.writeFileSync(broken, "8");
    const joining = enroll(await code(page), "מחשב").catch(() => {});
    for (let n = 0; n < 20 && !await page.locator("#device-wait").isVisible(); n++) { await page.clock.runFor(3000); await page.waitForTimeout(40); }
    await page.route("**/v1/account", route => route.abort());
    await page.clock.runFor(50000);
    assert.match(await page.locator("#device-wait").innerText(), /מחברים/);
    await page.clock.runFor(12000);
    assert.match(await page.locator("#device-wait").innerText(), /לא ידוע/);
    assert(await page.locator("#new-code").isVisible());
    await joining;
  },
  "a computer whose clock is a day ahead": wrongClock,
  "a computer whose clock is a day behind": wrongClock,
  "the keyboard returns to where it was after the list was refreshed": async ({page, add, connect, code, enroll, focus}) => {
    await add("דנה"); await add("יוסף");
    const refreshed = () => page.waitForResponse(r => r.url().endsWith("/v1/account") && r.request().method() === "GET");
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
    await refreshed();
    await page.waitForTimeout(200);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(100);
    assert.equal(await at(), mine, "after a refresh");
    await page.keyboard.press("Enter");
    await page.waitForSelector("#device-ready", {state: "visible"});
    await enroll(await code(page), "טלפון");
    await page.waitForSelector("#device-done", {state: "visible"});
    await page.keyboard.press("Escape");
    await page.locator(".danger.plain").press("Enter");
    await page.locator("#remove-yes").press("Enter");
    await page.locator(".device").waitFor({state: "detached"});
    await page.waitForTimeout(100);
    assert.equal(await at(), "add-person", "after the removed device's button is gone");
  },
  "long names fit, and the keyboard starts on the safe choice": async ({home, context, page, add, connect, code, enroll, focus, fits}) => {
    for (const name of LONG) await add(name);
    await fits(page, "the family");
    await connect(0).click();
    await page.waitForSelector("#device-ready", {state: "visible"});
    await fits(page, "the code window");
    await enroll(await code(page), LONG[0]);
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
  const failed = (await Promise.all(Object.entries(walks).map(async ([name, walk]) => {
    try { await trial(browser, walk, settings[name]); console.log("ok  ", name); } catch (error) {
      console.log("FAIL", name, "\n    ", String(error.message).split("\n").slice(0, 5).join(" | "));
      return true;
    }
  }))).some(Boolean);
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
