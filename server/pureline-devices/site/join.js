"use strict";
const code = location.hash.slice(1), good = /^[A-Z2-7]{10}$/.test(code);
document.getElementById(good ? "ready" : "bad").hidden = false;
if (good) {
  document.getElementById("open").href = "pureline://join?code=" + code;
  document.getElementById("code").textContent = code.slice(0, 5) + " " + code.slice(5);
  history.replaceState(null, "", "/join");  // so the code doesn't stay in the browser's history
}
