// Login gate: nothing loads until an operator has a valid token.

import { fetchMe, getToken, login, setToken, setUnauthorizedHandler } from "./api.js";

const $ = (sel) => document.querySelector(sel);
const USER_KEY = "crisisnet.username"; // pre-fills the username next time

/** Resolves with {username, name, role} once logged in (immediately if the saved token still works). */
export async function ensureLogin() {
  setUnauthorizedHandler(() => location.reload()); // token expired or revoked mid-session -> back to the login
  if (getToken()) {
    try { return await fetchMe(); } catch { /* expired or revoked: ask again */ }
  }
  return showLogin();
}

function showLogin() {
  const box = $("#login");
  box.hidden = false;
  $("#login-name").value = localStorage.getItem(USER_KEY) || "";
  ($("#login-name").value ? $("#login-password") : $("#login-name")).focus();
  return new Promise((resolve) => {
    $("#login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const err = $("#login-error");
      err.textContent = "";
      try {
        const res = await login($("#login-name").value.trim(), $("#login-password").value);
        setToken(res.token);
        localStorage.setItem(USER_KEY, res.username);
        box.hidden = true;
        $("#login-password").value = "";
        resolve({ username: res.username, name: res.name, role: res.role });
      } catch (ex) {
        err.textContent = ex.message === "wrong username or password" ? "Wrong username or password." : ex.message;
        $("#login-password").select();
      }
    });
  });
}

export function logout() {
  setToken(null);
  location.reload();
}
