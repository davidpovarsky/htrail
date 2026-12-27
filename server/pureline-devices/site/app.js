"use strict";
const $ = id => document.getElementById(id);
let handoff;  // the very sign-in this page describes; another one may finish in the same browser

function failed(reason) {
  const number = document.cookie.match(/(?:^|; )__Host-pureline-request=([0-9]{4})(?:;|$)/)?.[1];
  const reasons = {
    cancelled: "הכניסה בוטלה.",
    not_invited: number ? `הבקשה נרשמה. מספר הבקשה: ${number}. מסרו אותו למי שהזמין אתכם.` : "החשבון הזה לא מאושר ל-Pureline.",
    failed: "הכניסה לא הצליחה. נסו שוב.",
  };
  if (!Object.hasOwn(reasons, reason)) reason = "failed";
  $("ask").hidden = true;
  $("title").textContent = document.title;
  $("error").textContent = reasons[reason];
  if (reason === "not_invited" && number) $("error").className = "done";
  $("error").hidden = false;
  back("error=" + reason);
}

function back(answer) {
  $("open").href = "pureline://account?" + answer;
  $("open").hidden = false;
}

async function ask(method) {
  const answer = await fetch("/v1/account/ticket", {
    method, cache: "no-store", credentials: "same-origin", redirect: "error", signal: AbortSignal.timeout(15000),
    ...(method === "GET" ? {} : {headers: {"Content-Type": "application/json"}, body: JSON.stringify({handoff})}),
  });
  if (!answer.ok) throw Error();
  return answer.json();
}

/* What the app may do and for how long, before it gets anything. */
function describe(scope, seconds) {
  const days = Math.round(seconds / 86400), minutes = Math.max(1, Math.round(seconds / 60));
  const time = scope === "app" ? (days > 1 ? `במשך ${days} ימים` : "במשך יום") : minutes === 1 ? "במשך דקה" : `במשך ${minutes} דקות`;
  $("title").textContent = scope === "app" ? "לאפשר לנהל את המשפחה מהאפליקציה?" : "לאפשר להסיר את המכשיר הזה?";
  $("what").textContent = scope === "app"
    ? `אפשר יהיה לנהל מהאפליקציה במכשיר הזה את כל בני המשפחה, ${time}.`
    : `אפשר יהיה לכבות את הסינון במכשיר הזה ולהסיר אותו מהמשפחה, ${time}. לשאר המשפחה אין מכאן גישה.`;
}

async function decide(approve) {
  $("yes").disabled = $("no").disabled = true;
  if (approve) {
    let ticket;
    try { ({ticket} = await ask("POST")); } catch { return failed("failed"); }
    if (typeof ticket !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(ticket)) return failed("failed");
    $("ask").hidden = true;
    $("title").textContent = document.title;
    back("ticket=" + ticket);
  } else {
    // Without an answer it still ends by itself, within minutes.
    try { await ask("DELETE"); } catch {}
    failed("cancelled");
  }
  location.href = $("open").href;
}

(async () => {
  const error = new URLSearchParams(location.search).get("error");
  history.replaceState(null, "", "/app");
  if (error !== null) return failed(error);
  try {
    const answer = await ask("GET"), {for: scope, expires_in: seconds} = answer;
    if (!["app", "app-once"].includes(scope) || !(seconds > 0) || typeof answer.handoff !== "string") throw Error();
    handoff = answer.handoff;
    describe(scope, seconds);
  } catch { return failed("failed"); }
  $("yes").addEventListener("click", () => decide(true));
  $("no").addEventListener("click", () => decide(false));
  $("ask").hidden = false;
})();
