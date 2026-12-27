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
  sign_in_again: "צריך להיכנס שוב, ואז לחזור לכאן בתוך עשר דקות.",
};
const SIGNIN = {
  cancelled: "הכניסה בוטלה.",
  not_invited: "החשבון הזה לא מאושר ל-Pureline.",
  failed: "הכניסה לא הצליחה. נסו שוב.",
};
const JOINING = 60000;  // longer than the server may need to connect a device
let people = [], requests = [], asked = 0;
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
  signInAgain($(id), false);
  $(id).showModal();
}

/* Instead of the action itself: it needs a sign-in of the last ten minutes. */
function signInAgain(dialog, needed) {
  const link = dialog?.querySelector(".again");
  if (!link) return;
  link.hidden = !needed;
  link.previousElementSibling.hidden = needed;
  if (needed) link.focus();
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
  $("requests").hidden = !requests.length;
  $("requests").querySelector("ul").replaceChildren(...requests.map(request => {
    const row = make("li"), about = make("div", "device", "בקשה " + request.number);
    about.append(make("small", "", new Date(request.asked * 1000).toLocaleString("he-IL", {day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"})));
    row.append(about, ...[["אישור", true], ["דחייה", false]].map(([text, approve]) => {
      const item = button(approve ? "plain" : "plain danger", text, () => askAnswer(request, approve));
      item.setAttribute("aria-label", `${text} של בקשה ${request.number}`);
      item.dataset.key = (approve ? "approve-" : "dismiss-") + request.id;
      return item;
    }));
    return row;
  }));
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
    card.append(top, list, ...("leave" in person ? [leaving(person)] : []), add);
    return card;
  }));
  refocus(focused);
}

/* Whether this person may remove Pureline without the family's manager. It shows what the server said, never the press itself. */
function leaving(person) {
  const free = person.leave === "free", key = "leave-" + person.id;
  const row = button("choice", "הסרת מכשירים בלי אישור", event => free ? busy(event.currentTarget, "family-error", async () => {
    await ask("PUT", "/people/" + person.id, {leave: "approval"});
    await load();
    if (!shown) refocus(key);
  }) : askLeaving(person));
  row.setAttribute("role", "switch");
  row.setAttribute("aria-checked", free);
  row.setAttribute("aria-label", `הסרת מכשירים בלי אישור, ${person.name}`);
  row.dataset.key = key;
  row.append(make("span", "switch"));
  return row;
}

function askLeaving(person) {
  complain("leave-error");
  $("leave-title").textContent = `לאפשר ל${apart(person.name)} להסיר מכשירים לבד?`;
  $("leave-name").textContent = person.name;
  $("leave-yes").onclick = event => busy(event.currentTarget, "leave-error", async () => {
    const mine = shown;
    await ask("PUT", "/people/" + person.id, {leave: "free"});
    if (mine === shown) $("leave-dialog").close();
    await load();
  });
  open("leave-dialog");
}

async function refresh() {
  const turn = ++asked, answer = await ask("GET", "");
  if (turn !== asked) return false;  // a newer list is on its way
  people = answer.people;
  requests = answer.requests || [];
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
    if (problem.message !== "signed_out" && current()) {
      complain(error, problem);
      if (problem.message === "sign_in_again") signInAgain(item.closest("dialog"), true);
    }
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

/* Time since now. The first clock may stop while the computer sleeps, and the second may be corrected; the larger time counts. */
function stopwatch() {
  const steady = performance.now(), date = Date.now();
  return () => Math.max(performance.now() - steady, Date.now() - date);
}

function newCode(person) {
  const again = $("new-code"), mine = shown = {}, issued = stopwatch();
  const known = new Set(people.flatMap(p => p.devices.map(d => d.id)));
  let state;
  const view = (now, text) => {
    if (now === state) return;
    state = now;
    $("device-ready").hidden = state !== "code";
    $("device-wait").hidden = state !== "joining" && state !== "unknown";
    $("device-done").hidden = state !== "done";
    again.hidden = !["asking", "again", "unknown"].includes(state);
    if (text) $(state === "done" ? "device-done" : "device-wait").textContent = text;
  };
  view("asking");
  again.onclick = () => newCode(person);
  busy(again, "device-error", async () => {
    const {code, ref, left} = await ask("POST", "/codes", {person: person.id});
    // Another person's window, or a newer code, may be open by now.
    if (mine !== shown) return;
    // After the # it stays in the browser and out of every server log.
    $("qr").replaceChildren(qrImage(location.origin + "/join#" + code, "קוד QR לחיבור המכשיר"));
    $("code").textContent = code.slice(0, 5) + " " + code.slice(5);
    $("here").href = "pureline://join?code=" + code;
    follow(ref, left, issued);
  });

  /* The server says how many seconds are left. They count from before the question was sent, so a code never looks good for too long. */
  async function follow(ref, left, since) {
    let joining;
    const tick = () => {
      if (mine !== shown) return clearInterval(timer);
      if (state === "joining" && joining() > JOINING)
        return view("unknown", "לא ידוע אם החיבור הסתיים. אם המכשיר לא עובד, נסו קוד חדש.");
      if (state !== "code") return;
      const minutes = Math.ceil((left * 1000 - since()) / 60000);
      if (minutes < 1) return view("again");
      $("left").textContent = minutes === 1 ? "הקוד תקף לעוד דקה." : `הקוד תקף לעוד ${minutes} דקות.`;
    };
    const timer = setInterval(tick, 1000);
    view("code");
    tick();
    try {
      let missing = 0;
      while (true) {
        await new Promise(done => setTimeout(done, 3000));
        if (mine !== shown || state === "unknown") return;
        const sent = stopwatch();
        try { if (!await refresh()) continue; } catch (problem) {
          if (problem.message === "signed_out") return;
          continue;  // a short loss of connection
        }
        if (mine !== shown) return;
        const now = people.find(p => p.id === person.id), waiting = now?.codes.find(c => c.ref === ref);
        // Only a device that finished joining with this very code is a success. A used or expired code alone says nothing.
        const device = now?.devices.find(d => d.ref === ref);
        if (device) return view("done", `${apart(device.name)} מחובר.`);
        if (waiting) {
          [left, since, missing] = [waiting.left, sent, 0];
          view("code");
          tick();
        } else if (now?.devices.some(d => !d.ref && !known.has(d.id))) {
          // The code was used, and the server is still connecting the device.
          joining ??= stopwatch();
          view("joining", "מחברים את המכשיר…");
          tick();
        } else if (++missing === 3) return view("again");
      }
    } finally { clearInterval(timer); }
  }
}

function askAnswer(request, approve) {
  const yes = $("approve-yes");
  complain("approve-error");
  $("approve-title").textContent = `${approve ? "לאשר" : "לדחות"} את בקשה ${request.number}?`;
  $("approve-dialog").querySelector(".quiet").hidden = !approve;
  yes.textContent = approve ? "אישור" : "דחייה";
  yes.onclick = () => busy(yes, "approve-error", async () => {
    const mine = shown;
    await ask("POST", "/requests/" + request.id, {approve});
    if (mine === shown) $("approve-dialog").close();
    await load();
  });
  open("approve-dialog");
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
$("signout-all").addEventListener("click", () => {
  complain("signout-error");
  open("signout-dialog");
});
$("signout-yes").addEventListener("click", event => busy(event.currentTarget, "signout-error", async () => {
  await ask("DELETE", "/sessions");
  show("signin");
}));
$("retry").addEventListener("click", load);

const error = new URLSearchParams(location.search).get("error");
if (error) {
  // From the server's cookie, never from the address, which anybody could have written.
  const number = error === "not_invited" && document.cookie.match(/(?:^|; )__Host-pureline-request=([0-9]{4})(?:;|$)/)?.[1];
  $("signin-error").textContent = number ? `הבקשה נרשמה. מספר הבקשה: ${number}. מסרו אותו למי שהזמין אתכם.` : SIGNIN[error] || SIGNIN.failed;
  $("signin-error").className = number ? "done" : "notice";
  $("signin-error").hidden = false;
  history.replaceState(null, "", "/");
}
load();
