"use strict";
const $ = id => document.getElementById(id);
const LEVELS = {high: "סינון גבוה", none: "ללא סינון", blocked: "הגלישה חסומה"};
const SYSTEMS = {ios: "iPad או iPhone", macos: "Mac", windows: "Windows", android: "Android", linux: "Linux"};
const REASONS = {
  too_many_people: "הגעתם למספר האנשים המרבי בחשבון.",
  too_many_devices: "הגעתם למספר המכשירים המרבי בחשבון.",
  bad_name: "אי אפשר להשתמש בשם הזה.",
  slow_down: "יותר מדי ניסיונות. נסו שוב בעוד דקה.",
  not_found: "זה כבר לא קיים בחשבון.",
};
const SIGNIN = {
  cancelled: "הכניסה בוטלה.",
  not_invited: "החשבון הזה עוד לא אושר ל-Pureline. הבקשה נרשמה.",
  failed: "הכניסה לא הצליחה. נסו שוב.",
};
let people = [], asked = 0;
/* What the open window is about. A late answer for an earlier window finds another value here and changes nothing. */
let shown = null, opener;

class Problem extends Error {}

async function ask(method, path, body) {
  let answer;
  try {
    answer = await fetch("/v1/account" + path, {
      method, cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(15000),
      // Also without a body: the server accepts a change only as JSON.
      headers: method === "GET" ? {} : {"Content-Type": "application/json"},
      body: method === "GET" ? undefined : JSON.stringify(body ?? {}),
    });
  } catch { throw new Problem("offline"); }
  const value = await answer.json().catch(() => ({}));
  if (answer.status === 401) { show("signin"); throw new Problem("signed_out"); }
  if (!answer.ok) throw new Problem(value.error || "unavailable");
  return value;
}

function show(screen) {
  for (const id of ["signin", "family", "offline"]) $(id).hidden = id !== screen;
  if (screen !== "family") document.querySelectorAll("dialog[open]").forEach(d => d.close());
}

function complain(id, problem) {
  const text = problem && (REASONS[problem.message] || "משהו השתבש. נסו שוב.");
  $(id).hidden = !text;
  $(id).textContent = text || "";
}

function make(tag, name, text) {
  const item = document.createElement(tag);
  if (name) item.className = name;
  if (text !== undefined) item.textContent = text;
  return item;
}

function button(name, text, action) {
  const item = make("button", name, text);
  item.addEventListener("click", action);
  return item;
}

/* A name in the other direction must not reorder the sentence around it. */
const apart = name => "\u2068" + name + "\u2069";

function named(tag, name, text) {
  const item = make(tag, name);
  item.append(make("bdi", "", text));
  return item;
}

function open(id) {
  shown = {};
  opener = document.activeElement.dataset.key;
  $(id).querySelectorAll("button").forEach(item => item.disabled = false);
  $(id).showModal();
}

document.querySelectorAll("dialog").forEach(item => item.addEventListener("close", () => {
  if (document.querySelector("dialog[open]")) return;
  shown = null;
  // The list may have been drawn again behind the window, without the button that opened it.
  if (document.activeElement === document.body) refocus(opener);
}));

function refocus(key) {
  if (key) (document.querySelector(`[data-key="${key}"]`) || $("add-person")).focus();
}

function draw() {
  const focused = document.activeElement.dataset.key;
  $("empty").hidden = people.length > 0;
  $("people").replaceChildren(...people.map(person => {
    const card = make("section", "person"), top = make("div", "top"), list = make("ul"), add = make("div", "add");
    const face = make("span", "face", [...person.name][0]);
    face.setAttribute("aria-hidden", "true");
    top.append(face, named("h2", "", person.name),
      make("span", "level " + (person.level === "high" ? "high" : ""), LEVELS[person.level] || "רמה לא מוכרת"));
    for (const device of person.devices) {
      const row = make("li"), about = named("div", "device", device.name);
      about.append(make("small", "", SYSTEMS[device.platform] || ""));
      const remove = button("plain danger", "הסרה", () => askRemoval(device));
      remove.setAttribute("aria-label", `הסרה של ${device.name}`);
      remove.dataset.key = "remove-" + device.id;
      row.append(about, remove);
      list.append(row);
    }
    const connect = button("plain", "חיבור מכשיר", () => openDevice(person));
    connect.setAttribute("aria-label", `חיבור מכשיר של ${person.name}`);
    connect.dataset.key = "connect-" + person.id;
    add.append(connect);
    card.append(top, list, add);
    return card;
  }));
  refocus(focused);
}

async function refresh() {
  const turn = ++asked, answer = await ask("GET", "");
  if (turn !== asked) return false;  // a newer list is on its way
  people = answer.people;
  draw();
  return true;
}

async function load() {
  try {
    await refresh();
    show("family");
  } catch (problem) {
    if (problem.message !== "signed_out") show("offline");
  }
}

/* Disables the button while its action runs, so a double press can't add twice. */
async function busy(item, error, action) {
  const mine = shown, current = () => mine === shown || !item.closest("dialog");
  item.disabled = true;
  complain(error);
  try { await action(); } catch (problem) {
    if (problem.message !== "signed_out" && current()) complain(error, problem);
  } finally { if (current()) item.disabled = false; }
}

$("add-person").addEventListener("click", () => {
  complain("person-error");
  $("person-name").value = "";
  open("person-dialog");
});
$("person-dialog").querySelector("form").addEventListener("submit", event => {
  event.preventDefault();
  busy(event.submitter, "person-error", async () => {
    const mine = shown;
    await ask("POST", "/people", {name: $("person-name").value.trim()});
    if (mine === shown) $("person-dialog").close();
    await load();
  });
});

function openDevice(person) {
  $("device-title").textContent = `חיבור מכשיר של ${apart(person.name)}`;
  open("device-dialog");
  newCode(person);
}

function newCode(person) {
  const ready = $("device-ready"), again = $("new-code");
  const mine = shown = {};
  ready.hidden = $("device-done").hidden = true;
  again.hidden = false;
  again.onclick = () => newCode(person);
  busy(again, "device-error", async () => {
    // Times come from the server and are counted here without the computer's own clock, which may be wrong.
    const asked = performance.now(), {code, ref, left} = await ask("POST", "/codes", {person: person.id});
    // Another person's window, or a newer code, may be open by now.
    if (mine !== shown) return;
    // After the # it stays in the browser and out of every server log.
    $("qr").replaceChildren(qrImage(location.origin + "/join#" + code, "קוד QR לחיבור המכשיר"));
    $("code").textContent = code.slice(0, 5) + " " + code.slice(5);
    $("here").href = "pureline://join?code=" + code;
    ready.hidden = false;
    again.hidden = true;
    (async () => {
      let end = asked + left * 1000, missing = 0;
      while (true) {
        const minutes = Math.max(1, Math.ceil((end - performance.now()) / 60000));
        $("left").textContent = minutes === 1 ? "הקוד תקף לעוד דקה." : `הקוד תקף לעוד ${minutes} דקות.`;
        await new Promise(done => setTimeout(done, 3000));
        if (mine !== shown) return;
        const over = performance.now() >= end;
        try { if (!await refresh()) continue; } catch (problem) {
          if (problem.message === "signed_out") return;
          if (over) break;
          continue;  // a short loss of connection; the code is still good
        }
        if (mine !== shown) return;
        const now = people.find(p => p.id === person.id), device = now?.devices.find(d => d.ref === ref);
        // Only a device that finished joining with this very code is a success. A used or expired code alone says nothing.
        if (device) {
          ready.hidden = true;
          $("device-done").textContent = `${apart(device.name)} מחובר.`;
          $("device-done").hidden = false;
          return;
        }
        const waiting = now?.codes.find(c => c.ref === ref);
        if (waiting) {
          end = performance.now() + waiting.left * 1000;
          missing = 0;
        } else if (over || ++missing === 3) break;  // the device may be finishing right now
      }
      if (mine !== shown) return;
      ready.hidden = true;
      again.hidden = false;
    })();
  });
}

function askRemoval(device) {
  complain("remove-error");
  $("remove-title").textContent = `להסיר את ${apart(device.name)}?`;
  $("remove-yes").onclick = event => busy(event.currentTarget, "remove-error", async () => {
    const mine = shown;
    await ask("DELETE", "/devices/" + device.id);
    if (mine === shown) $("remove-dialog").close();
    await load();
  });
  open("remove-dialog");
}

document.querySelectorAll("[data-close]").forEach(item => item.addEventListener("click", () => item.closest("dialog").close()));
$("signout").addEventListener("click", event => busy(event.currentTarget, "family-error", async () => {
  await ask("DELETE", "/session");
  show("signin");
}));
$("retry").addEventListener("click", load);

const error = new URLSearchParams(location.search).get("error");
if (error) {
  $("signin-error").textContent = SIGNIN[error] || SIGNIN.failed;
  $("signin-error").hidden = false;
  history.replaceState(null, "", "/");
}
load();
