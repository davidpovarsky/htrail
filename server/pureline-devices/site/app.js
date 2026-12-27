"use strict";
const link = document.getElementById("open"), message = document.getElementById("error");

function failed(reason) {
  const number = document.cookie.match(/(?:^|; )__Host-pureline-request=([0-9]{4})(?:;|$)/)?.[1];
  const reasons = {
    cancelled: "הכניסה בוטלה.",
    not_invited: number ? `הבקשה נרשמה. מספר הבקשה: ${number}. מסרו אותו למי שהזמין אתכם.` : "החשבון הזה לא מאושר ל-Pureline.",
    failed: "הכניסה לא הצליחה. נסו שוב.",
  };
  if (!Object.hasOwn(reasons, reason)) reason = "failed";
  message.textContent = reasons[reason];
  if (reason === "not_invited" && number) message.className = "done";
  message.hidden = false;
  link.href = "pureline://account?error=" + reason;
  link.hidden = false;
}

(async () => {
  const error = new URLSearchParams(location.search).get("error");
  history.replaceState(null, "", "/app");
  if (error !== null) return failed(error);
  try {
    const answer = await fetch("/v1/account/ticket", {
      method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error",
      headers: {"Content-Type": "application/json"}, body: "{}", signal: AbortSignal.timeout(15000),
    });
    if (!answer.ok) return failed("failed");
    const {ticket} = await answer.json();
    if (typeof ticket !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(ticket)) return failed("failed");
    link.href = "pureline://account?ticket=" + ticket;
    link.hidden = false;
  } catch { return failed("failed"); }
  location.href = link.href;
})();
