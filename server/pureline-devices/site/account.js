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
let people = [], waiting = null;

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

function draw() {
  $("empty").hidden = people.length > 0;
  $("people").replaceChildren(...people.map(person => {
    const card = make("section", "person"), top = make("div", "top"), list = make("ul"), add = make("div", "add");
    const face = make("span", "face", [...person.name][0]);
    face.setAttribute("aria-hidden", "true");
    top.append(face, make("h2", "", person.name),
      make("span", "level " + (person.level === "high" ? "high" : ""), LEVELS[person.level] || "רמה לא מוכרת"));
    for (const device of person.devices) {
      const row = make("li"), about = make("div", "device", device.name);
      about.append(make("small", "", SYSTEMS[device.platform] || ""));
      const remove = button("plain danger", "הסרה", () => askRemoval(device));
      remove.setAttribute("aria-label", `הסרה של ${device.name}`);
      row.append(about, remove);
      list.append(row);
    }
    const connect = button("plain", "חיבור מכשיר", () => openDevice(person));
    connect.setAttribute("aria-label", `חיבור מכשיר של ${person.name}`);
    add.append(connect);
    card.append(top, list, add);
    return card;
  }));
}

async function load() {
  try {
    people = (await ask("GET", "")).people;
    draw();
    show("family");
  } catch (problem) {
    if (problem.message !== "signed_out") show("offline");
  }
}

/* Disables the button while its action runs, so a double press can't add twice. */
async function busy(item, error, action) {
  item.disabled = true;
  complain(error);
  try { await action(); } catch (problem) {
    if (problem.message !== "signed_out") complain(error, problem);
  } finally { item.disabled = false; }
}

$("add-person").addEventListener("click", () => {
  complain("person-error");
  $("person-name").value = "";
  $("person-dialog").showModal();
});
$("person-dialog").querySelector("form").addEventListener("submit", event => {
  event.preventDefault();
  busy(event.submitter, "person-error", async () => {
    await ask("POST", "/people", {name: $("person-name").value.trim()});
    $("person-dialog").close();
    await load();
  });
});

function openDevice(person) {
  $("device-title").textContent = `חיבור מכשיר של ${person.name}`;
  $("device-dialog").showModal();
  newCode(person);
}

function newCode(person) {
  const ready = $("device-ready"), again = $("new-code");
  stopWaiting();
  ready.hidden = $("device-done").hidden = true;
  again.hidden = false;
  again.onclick = () => newCode(person);
  busy(again, "device-error", async () => {
    const before = new Set(person.devices.map(d => d.id)), {code, expires} = await ask("POST", "/codes", {person: person.id});
    if (!$("device-dialog").open) return;
    // After the # it stays in the browser and out of every server log.
    $("qr").replaceChildren(qrImage(location.origin + "/join#" + code, "קוד QR לחיבור המכשיר"));
    $("code").textContent = code.slice(0, 5) + " " + code.slice(5);
    $("here").href = "pureline://join?code=" + code;
    ready.hidden = false;
    again.hidden = true;
    const mine = waiting = {}, soon = () => new Promise(done => setTimeout(done, 3000));
    (async () => {
      while (waiting === mine) {
        const minutes = Math.ceil((expires * 1000 - Date.now()) / 60000);
        if (minutes <= 0) {
          ready.hidden = true;
          again.hidden = false;
          return;
        }
        $("left").textContent = minutes === 1 ? "הקוד תקף לעוד דקה." : `הקוד תקף לעוד ${minutes} דקות.`;
        await soon();
        if (waiting !== mine) return;
        try { people = (await ask("GET", "")).people; } catch (problem) {
          if (problem.message === "signed_out") return;
          continue;  // a short loss of connection; the code is still good
        }
        const now = people.find(p => p.id === person.id), added = now?.devices.find(d => !before.has(d.id));
        if (added && waiting === mine) {
          draw();
          ready.hidden = true;
          $("device-done").textContent = `${added.name} מחובר.`;
          $("device-done").hidden = false;
          return;
        }
      }
    })();
  });
}

function stopWaiting() { waiting = null; }
$("device-dialog").addEventListener("close", stopWaiting);

function askRemoval(device) {
  complain("remove-error");
  $("remove-title").textContent = `להסיר את ${device.name}?`;
  $("remove-yes").onclick = event => busy(event.currentTarget, "remove-error", async () => {
    await ask("DELETE", "/devices/" + device.id);
    $("remove-dialog").close();
    await load();
  });
  $("remove-dialog").showModal();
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
