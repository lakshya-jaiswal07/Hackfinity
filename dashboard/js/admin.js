// Operator accounts: the account menu (everyone), "Change password" (everyone), and the
// Accounts panel with the roster and the activity log (admins only; the server enforces it too).

import { changePassword, createOperator, fetchAudit, fetchOperators, setToken, updateOperator } from "./api.js";
import { logout } from "./auth.js";
import { ICON, ROLE_LABEL, absTime, auditText, esc, relTime, roleTag } from "./format.js";

const $ = (sel) => document.querySelector(sel);
const PAGE = 50;

let me = null;
let toast = () => {};
let onGoto = () => {};
let team = [];
const log = { action: "", actor: "", items: [], total: 0, timer: null };

/** Wire up the account menu and panels. `goto({type, id})` opens a report from the activity log. */
export function initAccount(opts) {
  toast = opts.toast;
  onGoto = opts.onGoto;
  bindMenu();
  bindPassword();
  bindAdmin();
  setMe(opts.me);
}

/** Show who is signed in; called again if an admin changed this account's role. */
export function setMe(next) {
  me = next;
  $("#account-wrap").hidden = false;
  $("#account-name").textContent = me.name;
  const tag = $("#account-role");
  tag.className = `role-tag r-${me.role}`;
  tag.textContent = ROLE_LABEL[me.role] || me.role;
  document.querySelectorAll("[data-admin-only]").forEach((b) => { b.hidden = me.role !== "admin"; });
  if (me.role !== "admin") closeAdmin();
}

export const anyOverlayOpen = () => !!document.querySelector(".overlay:not([hidden])");

// ------------------------------------------------------------------ menu ----

function bindMenu() {
  const btn = $("#account-btn"), menu = $("#account-menu");
  btn.addEventListener("click", (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; });
  document.addEventListener("click", () => { menu.hidden = true; });
  menu.addEventListener("click", (e) => {
    const b = e.target.closest("[data-account]");
    if (!b) return;
    menu.hidden = true;
    ({ team: () => openAdmin("team"), activity: () => openAdmin("activity"), password: openPassword, logout })[b.dataset.account]();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("#pw-modal").hidden) closePassword();
    else if (!$("#admin").hidden) closeAdmin();
  });
}

// -------------------------------------------------------------- password ----

function bindPassword() {
  $("#pw-cancel").addEventListener("click", closePassword);
  $("#pw-modal").addEventListener("click", (e) => { if (e.target.id === "pw-modal") closePassword(); });
  $("#pw-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("#pw-error");
    err.textContent = "";
    if ($("#pw-new").value !== $("#pw-again").value) { err.textContent = "The two new passwords are different."; return; }
    try {
      const res = await changePassword($("#pw-current").value, $("#pw-new").value);
      setToken(res.token); // this browser stays signed in; every other session is signed out
      closePassword();
      toast("Password changed", "Other browsers signed in to your account were signed out.", "ok");
    } catch (ex) {
      err.textContent = ex.message === "current password is wrong" ? "Your current password is wrong." : ex.message;
    }
  });
}

function openPassword() {
  $("#pw-form").reset();
  $("#pw-error").textContent = "";
  $("#pw-modal").hidden = false;
  $("#pw-current").focus();
}

function closePassword() { $("#pw-modal").hidden = true; }

// ---------------------------------------------------------------- admin ----

function bindAdmin() {
  $("#admin-close").innerHTML = ICON.close;
  $("#admin-close").addEventListener("click", closeAdmin);
  $("#admin").addEventListener("click", (e) => { if (e.target.id === "admin") closeAdmin(); });
  document.querySelectorAll("#admin .tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));

  $("#roster").addEventListener("change", onRosterChange);
  $("#roster").addEventListener("click", onRosterClick);
  $("#add-generate").addEventListener("click", () => { $("#add-password").value = makePassword(); });
  $("#add-form").addEventListener("submit", onAdd);

  $("#act-kind").addEventListener("change", (e) => { log.action = e.target.value; loadLog(true); });
  $("#act-actor").addEventListener("change", (e) => { log.actor = e.target.value; loadLog(true); });
  $("#act-more").addEventListener("click", () => loadLog(false));
  $("#actlog").addEventListener("click", (e) => {
    const a = e.target.closest("[data-goto-type]");
    if (!a) return;
    e.preventDefault();
    closeAdmin();
    onGoto({ type: a.dataset.gotoType, id: a.dataset.gotoId });
  });
}

function openAdmin(tab) {
  if (me?.role !== "admin") return;
  $("#admin").hidden = false;
  showTab(tab);
}

function closeAdmin() {
  $("#admin").hidden = true;
  clearInterval(log.timer);
}

async function showTab(tab) {
  document.querySelectorAll("#admin .tab").forEach((t) => {
    t.classList.toggle("on", t.dataset.tab === tab);
    t.setAttribute("aria-selected", String(t.dataset.tab === tab));
  });
  $("#admin-title").textContent = tab === "team" ? "Accounts" : "Activity";
  $("#admin-team").hidden = tab !== "team";
  $("#admin-activity").hidden = tab !== "activity";
  clearInterval(log.timer);
  await loadTeam();
  if (tab === "activity") {
    loadLog(true);
    // keep the newest entries coming in while the log is open (only when showing the first page)
    log.timer = setInterval(() => { if (log.items.length <= PAGE) loadLog(true, { quiet: true }); }, 20_000);
  }
}

// ----------------------------------------------------------- team (roster) --

async function loadTeam() {
  try {
    team = await fetchOperators();
  } catch (e) {
    toast("Could not load accounts", e.message, "error");
    return;
  }
  renderRoster();
  const sel = $("#act-actor");
  sel.innerHTML = `<option value="">Every operator</option>${team.map((o) =>
    `<option value="${esc(o.username)}">${esc(o.name)} (${esc(o.username)})</option>`).join("")}`;
  sel.value = log.actor;
}

function renderRoster() {
  $("#roster").innerHTML = team.map((o) => {
    const self = o.username === me.username;
    return `<li class="roster-row ${o.active ? "" : "off"}" data-user="${esc(o.username)}">
      <div class="roster-who">
        <div class="roster-name">${esc(o.name)}${self ? ` <span class="you">You</span>` : ""}</div>
        <div class="roster-user">${esc(o.username)}${o.active ? "" : " · disabled"}</div>
      </div>
      <select class="select" data-role aria-label="Role of ${esc(o.name)}" ${self ? "disabled title=\"You can't change your own role\"" : ""}>
        ${Object.entries(ROLE_LABEL).map(([v, l]) => `<option value="${v}" ${v === o.role ? "selected" : ""}>${l}</option>`).join("")}
      </select>
      <div class="roster-seen">${o.last_login_at ? `Signed in ${esc(relTime(o.last_login_at))}` : "Never signed in"}</div>
      <div class="roster-acts">
        <button type="button" class="mini-btn" data-reset>Reset password</button>
        <button type="button" class="mini-btn" data-toggle ${self ? "disabled title=\"You can't disable yourself\"" : ""}>${o.active ? "Disable" : "Enable"}</button>
      </div>
      <div class="roster-pw" hidden>
        <input class="mono" minlength="8" maxlength="256" aria-label="New password for ${esc(o.name)}" />
        <button type="button" class="mini-btn" data-generate>Generate</button>
        <button type="button" class="btn btn-ink btn-sm" data-save>Set password</button>
        <button type="button" class="mini-btn" data-cancel>Cancel</button>
      </div>
    </li>`;
  }).join("");
}

const rowOf = (el) => el.closest(".roster-row");
const personOf = (row) => team.find((o) => o.username === row.dataset.user);

async function onRosterChange(e) {
  if (!e.target.matches("[data-role]")) return;
  const row = rowOf(e.target), o = personOf(row);
  try {
    await updateOperator(o.username, { role: e.target.value });
    toast(`${o.name} is now ${ROLE_LABEL[e.target.value].toLowerCase()}`, "Takes effect at once, even in an open dashboard.", "ok");
  } catch (err) {
    toast("Role not changed", err.message, "error");
  }
  loadTeam();
}

async function onRosterClick(e) {
  const b = e.target.closest("button");
  if (!b) return;
  const row = rowOf(b), o = personOf(row), pw = row.querySelector(".roster-pw");
  if (b.hasAttribute("data-reset")) {
    pw.hidden = false;
    pw.querySelector("input").value = makePassword();
    pw.querySelector("input").select();
  } else if (b.hasAttribute("data-cancel")) {
    pw.hidden = true;
  } else if (b.hasAttribute("data-generate")) {
    pw.querySelector("input").value = makePassword();
  } else if (b.hasAttribute("data-save")) {
    const value = pw.querySelector("input").value;
    if (value.length < 8) { toast("Password too short", "Use at least 8 characters.", "error"); return; }
    try {
      await updateOperator(o.username, { password: value });
      toast(`New password set for ${o.name}`, `Give it to them in person: ${value}. They were signed out everywhere.`, "ok", null, 20_000);
      loadTeam();
    } catch (err) {
      toast("Password not changed", err.message, "error");
    }
  } else if (b.hasAttribute("data-toggle")) {
    const disable = o.active;
    if (disable && !confirm(`Disable ${o.name}? They are signed out at once and cannot sign in until an admin enables the account again.`)) return;
    try {
      await updateOperator(o.username, { active: !disable });
      toast(disable ? `${o.name} disabled` : `${o.name} enabled`, disable ? "Signed out everywhere." : "They can sign in again.", "ok");
    } catch (err) {
      toast("Not changed", err.message, "error");
    }
    loadTeam();
  }
}

async function onAdd(e) {
  e.preventDefault();
  const err = $("#add-error");
  err.textContent = "";
  const body = {
    name: $("#add-name").value.trim(),
    username: $("#add-username").value.trim().toLowerCase(),
    role: $("#add-role").value,
    password: $("#add-password").value,
  };
  try {
    await createOperator(body);
    toast(`Account created for ${body.name}`, `Username ${body.username}, password ${body.password}. Share it in person.`, "ok", null, 20_000);
    $("#add-form").reset();
    $("#add-role").value = "dispatcher";
    loadTeam();
  } catch (ex) {
    err.textContent = ex.message;
  }
}

/** Readable random password, e.g. "kq7m-x3pd-9wta" (no look-alike characters). */
function makePassword() {
  const abc = "abcdefghjkmnpqrstuvwxyz23456789";
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  const s = [...bytes].map((b) => abc[b % abc.length]).join("");
  return `${s.slice(0, 4)}-${s.slice(4, 8)}-${s.slice(8)}`;
}

// ----------------------------------------------------------- activity log --

async function loadLog(reset, { quiet = false } = {}) {
  try {
    const page = await fetchAudit({ action: log.action, actor: log.actor, limit: PAGE, offset: reset ? 0 : log.items.length });
    log.items = reset ? page.items : log.items.concat(page.items);
    log.total = page.total;
  } catch (e) {
    if (!quiet) toast("Could not load the activity log", e.message, "error");
    return;
  }
  $("#act-count").textContent = log.total === 1 ? "1 entry" : `${log.total} entries`;
  $("#act-more").hidden = log.items.length >= log.total;
  $("#actlog").innerHTML = log.items.length ? log.items.map(actRow).join("")
    : `<li class="empty">Nothing logged${log.action || log.actor ? " for these filters" : " yet"}.</li>`;
}

function actRow(e) {
  const failed = e.action === "auth.login_failed";
  const who = failed ? "Unknown" : esc(e.actor_name || e.actor);
  let link = "";
  if (e.target_type === "sos") link = `<a href="#" data-goto-type="sos" data-goto-id="${esc(e.target_id)}">Open report</a>`;
  if (e.target_type === "incident") link = `<a href="#" data-goto-type="incident" data-goto-id="${esc(e.target_id)}">Open site</a>`;
  return `<li class="act-row ${failed ? "act-warn" : ""}">
    <div class="act-when"><span>${esc(relTime(e.at))}</span><span class="act-abs">${esc(absTime(e.at))}</span></div>
    <div class="act-body">
      <span class="act-who">${who}</span>${roleTag(e.actor_role)}
      <span class="act-what">${auditText(e)}</span>
      ${link ? `<span class="act-link">${link}</span>` : ""}
    </div>
  </li>`;
}
