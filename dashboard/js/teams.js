// Rescue teams board. Everyone sees each team, whether it is free, and the reports it is on
// (click one to open it). Admins also add teams, edit them and put them on or off duty
// (the server enforces it too). Sending a team happens in a report's detail panel (app.js).

import { createTeam, updateTeam } from "./api.js";
import { ICON, KIND_LABEL, URGENCY, esc, kindTag, needsText, people, plural, relTime } from "./format.js";

const $ = (sel) => document.querySelector(sel);

let ctx = null;        // {toast, onGoto, getTeams, getJobs, isAdmin}
let editing = null;    // id of the team whose row is being edited

/**
 * opts.getTeams() -> TeamOut[] (current list), opts.getJobs(teamId) -> unresolved SosOut[] of that team,
 * opts.isAdmin() -> bool, opts.onGoto(sosId) opens a report, opts.onChanged(teams) after an edit.
 */
export function initTeams(opts) {
  ctx = opts;
  $("#teams-close").innerHTML = ICON.close;
  $("#teams-btn").addEventListener("click", openTeams);
  $("#teams-close").addEventListener("click", closeTeams);
  $("#teams").addEventListener("click", (e) => { if (e.target.id === "teams") closeTeams(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#teams").hidden) closeTeams(); });
  $("#team-add-kind").innerHTML = kindOptions("BOAT");
  $("#team-add").addEventListener("submit", onAdd);
  $("#teamboard").addEventListener("click", onBoardClick);
}

export function openTeams() {
  editing = null;
  $("#teams").hidden = false;
  refreshTeams();
}

function closeTeams() {
  $("#teams").hidden = true;
  editing = null;
}

/** Re-draw the board if it is open (called on live updates). Leaves a row being edited alone. */
export function refreshTeams() {
  if (!ctx || $("#teams").hidden) return;
  const admin = ctx.isAdmin();
  $("#team-add").hidden = !admin;
  if (editing != null) return;
  const teams = ctx.getTeams();
  const onDuty = teams.filter((t) => t.active);
  const free = onDuty.filter((t) => !ctx.getJobs(t.id).length).length;
  $("#teams-sub").textContent = teams.length ? `${onDuty.length} on duty · ${free} free` : "";
  $("#teamboard").innerHTML = teams.length ? teams.map((t) => rowHtml(t, admin)).join("")
    : `<li class="empty">No teams yet.${admin ? " Add the boats, medics and search teams you can send below." : " An admin can add them."}</li>`;
}

function rowHtml(t, admin) {
  const jobs = ctx.getJobs(t.id);
  const ppl = jobs.reduce((a, s) => a + s.people_count, 0);
  const load = !t.active ? `<span class="load off">Off duty</span>`
    : jobs.length ? `<span class="load busy">On ${plural(jobs.length, "report")} · ${people(ppl)}</span>`
    : `<span class="load free">Free</span>`;
  return `<li class="roster-row team-row ${t.active ? "" : "off"}" data-team="${t.id}">
    <div class="roster-who">
      <div class="roster-name">${esc(t.name)} ${kindTag(t.kind)}</div>
      <div class="roster-user">${t.contact ? esc(t.contact) : "No contact saved"}</div>
    </div>
    <div class="team-load">${load}</div>
    <div class="roster-acts">${admin ? `
      <button type="button" class="mini-btn" data-edit>Edit</button>
      <button type="button" class="mini-btn" data-duty>${t.active ? "Off duty" : "On duty"}</button>` : ""}
    </div>
    ${jobs.length ? `<ul class="team-jobs">${jobs.map((s) => `
      <li><a href="#" data-job="${esc(s.id)}">
        <span class="tag u${s.urgency}">${URGENCY[s.urgency].short}</span>
        <span class="site-needs">${esc(needsText(s.needs))}, ${people(s.people_count)}</span>
        <span class="job-age">sent ${esc(relTime(s.assigned_at))}</span>
      </a></li>`).join("")}</ul>` : ""}
  </li>`;
}

function editHtml(t) {
  return `<div class="roster-pw team-edit">
    <input data-f="name" maxlength="64" value="${esc(t.name)}" aria-label="Team name" />
    <select class="select" data-f="kind" aria-label="Kind">${kindOptions(t.kind)}</select>
    <input data-f="contact" maxlength="64" value="${esc(t.contact || "")}" placeholder="Radio or phone" aria-label="Contact" />
    <button type="button" class="btn btn-ink btn-sm" data-save>Save</button>
    <button type="button" class="mini-btn" data-cancel>Cancel</button>
  </div>`;
}

const kindOptions = (sel) => Object.entries(KIND_LABEL)
  .map(([v, l]) => `<option value="${v}" ${v === sel ? "selected" : ""}>${esc(l)}</option>`).join("");

async function onBoardClick(e) {
  const job = e.target.closest("[data-job]");
  if (job) {
    e.preventDefault();
    closeTeams();
    ctx.onGoto(job.dataset.job);
    return;
  }
  const b = e.target.closest("button");
  if (!b) return;
  const row = b.closest(".team-row");
  const t = ctx.getTeams().find((x) => x.id === Number(row.dataset.team));
  if (!t) return;
  if (b.hasAttribute("data-edit")) {
    if (editing != null) return;
    editing = t.id;
    row.insertAdjacentHTML("beforeend", editHtml(t));
    row.querySelector('[data-f="name"]').select();
  } else if (b.hasAttribute("data-cancel")) {
    editing = null;
    refreshTeams();
  } else if (b.hasAttribute("data-save")) {
    const f = (k) => row.querySelector(`[data-f="${k}"]`).value.trim();
    if (!f("name")) { ctx.toast("The team needs a name", "", "error"); return; }
    await save(t, { name: f("name"), kind: f("kind"), contact: f("contact") }, `${f("name")} saved`);
  } else if (b.hasAttribute("data-duty")) {
    const jobs = ctx.getJobs(t.id).length;
    if (t.active && jobs && !confirm(`${t.name} is on ${plural(jobs, "report")}. Put it off duty anyway? Those reports keep the team; it just can't be sent to new ones.`)) return;
    await save(t, { active: !t.active }, t.active ? `${t.name} is off duty` : `${t.name} is on duty`);
  }
}

async function save(t, body, title) {
  try {
    const updated = await updateTeam(t.id, body);
    editing = null;
    ctx.onChanged(ctx.getTeams().map((x) => (x.id === updated.id ? updated : x)));
    ctx.toast(title, "", "ok");
  } catch (err) {
    ctx.toast("Team not changed", err.message, "error");
  }
}

async function onAdd(e) {
  e.preventDefault();
  const err = $("#team-add-error");
  err.textContent = "";
  const body = {
    name: $("#team-add-name").value.trim(),
    kind: $("#team-add-kind").value,
    contact: $("#team-add-contact").value.trim() || null,
  };
  try {
    const t = await createTeam(body);
    ctx.onChanged([...ctx.getTeams().filter((x) => x.id !== t.id), t]);
    ctx.toast(`${t.name} added`, "Dispatchers can now send it from any report.", "ok");
    $("#team-add").reset();
    $("#team-add-kind").value = "BOAT";
  } catch (ex) {
    err.textContent = ex.message;
  }
}
