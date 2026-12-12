// Login gate: nothing loads until an operator has a valid token.

import { fetchMe, getToken, login, setToken, setUnauthorizedHandler } from "./api.js";

const $ = (sel) => document.querySelector(sel);
const NAME_KEY = "crisisnet.responder"; // the same key app.js uses for the ACK "Responder" field

/** Resolves with the operator name once logged in (immediately if the saved token still works). */
export async function ensureLogin() {
  setUnauthorizedHandler(() => location.reload()); // token expired mid-session -> back to the login
  if (getToken()) {
    try { return (await fetchMe()).name; } catch { /* expired or revoked: ask again */ }
  }
  return showLogin();
}

function showLogin() {
  const box = $("#login");
  box.hidden = false;
  $("#login-name").value = localStorage.getItem(NAME_KEY) || "";
  ($("#login-name").value ? $("#login-password") : $("#login-name")).focus();
  return new Promise((resolve) => {
    $("#login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = $("#login-name").value.trim();
      const err = $("#login-error");
      err.textContent = "";
      try {
        const res = await login(name, $("#login-password").value);
        setToken(res.token);
        localStorage.setItem(NAME_KEY, res.name);
        box.hidden = true;
        resolve(res.name);
      } catch (ex) {
        err.textContent = ex.message === "wrong password" ? "Wrong password." : ex.message;
        $("#login-password").select();
      }
    });
  });
}

export function logout() {
  setToken(null);
  location.reload();
}
