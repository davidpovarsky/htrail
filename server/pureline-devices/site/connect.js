"use strict";
/* Opened by an app: choose whose device this is, and hand the app a one-time code. The account doesn't stay signed in here. */
const $ = id => document.getElementById(id);
let number;
const REASONS = {
  cancelled: "הכניסה בוטלה.",
  not_invited: "החשבון הזה לא מאושר ל-Pureline.",
  signed_out: "עבר יותר מדי זמן. נכנסים שוב וממשיכים.",
  too_many_people: "הגעתם למספר האנשים המרבי בחשבון.",
  too_many_devices: "הגעתם למספר המכשירים המרבי בחשבון.",
  bad_name: "אי אפשר להשתמש בשם הזה.",
};

async function ask(method, path, body) {
  let answer;
  try {
    answer = await fetch("/v1/account" + path, {
      method, cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(15000),
      headers: body ? {"Content-Type": "application/json"} : {}, body: body && JSON.stringify(body),
    });
  } catch { throw new Error("offline"); }
  const value = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(answer.status === 401 ? "signed_out" : value.error || "unavailable");
  return value;
}

function complain(reason) {
  $("error").hidden = !reason;
  $("error").className = reason === "not_invited" && number ? "done" : "notice";
  $("error").textContent = reason ? REASONS[reason] || "משהו השתבש. נסו שוב." : "";
  if (["cancelled", "not_invited", "signed_out", "failed"].includes(reason)) {
    $("title").textContent = "חיבור ל-Pureline";
    $("choose").hidden = true;
    $("again").hidden = false;
    $("again").focus();
  }
}

async function connect(person) {
  complain();
  const buttons = document.querySelectorAll("button");
  buttons.forEach(b => b.disabled = true);
  try {
    const {code} = await ask("POST", "/codes", {person: await person()});
    $("title").textContent = "כמעט סיימנו";
    $("choose").hidden = true;
    $("ready").hidden = false;
    $("code").textContent = code.slice(0, 5) + " " + code.slice(5);
    $("open").href = "pureline://join?code=" + code;
    $("open").focus();
    location.href = $("open").href;
  } catch (problem) {
    complain(problem.message);
  } finally {
    buttons.forEach(b => b.disabled = false);
  }
}

function add(person) {
  const item = document.createElement("button");
  item.className = "button soft";
  const name = document.createElement("bdi");
  name.textContent = person.name;
  item.append(name);
  item.addEventListener("click", () => connect(() => person.id));
  $("people").append(item);
}

$("new").addEventListener("submit", event => {
  event.preventDefault();
  const name = $("name").value.trim();
  connect(async () => {
    const person = await ask("POST", "/people", {name});
    // If the next step fails, the new name is a button and isn't added twice.
    add(person);
    $("name").value = "";
    return person.id;
  });
});

(async () => {
  const error = new URLSearchParams(location.search).get("error");
  history.replaceState(null, "", "/connect");
  // From the server's cookie, never from the address, which anybody could have written.
  number = document.cookie.match(/(?:^|; )__Host-pureline-request=([0-9]{4})(?:;|$)/)?.[1];
  if (number) REASONS.not_invited = `הבקשה נרשמה. מספר הבקשה: ${number}. מסרו אותו למי שהזמין אתכם.`;
  if (error) return complain(Object.hasOwn(REASONS, error) ? error : "failed");
  try {
    (await ask("GET", "")).people.forEach(add);
    $("choose").hidden = false;
  } catch (problem) {
    complain(problem.message);
    $("again").hidden = false;
    $("again").focus();
  }
})();
