// CrisisNet control-room dashboard.
// Data flow: on every (re)connect -> fetch full state via REST -> apply live
// events from the WebSocket. Items are merged by `updated_at`, so a slow REST
// response can never overwrite a newer live event.

import {
  ackIncident, assignIncidentTeam, assignTeam, fetchAllSos, fetchDetail, fetchMe, fetchStats, fetchTeams, sendAck,
  setIncidentStatus, setStatus,
} from "./api.js";
import { anyOverlayOpen, initAccount, setMe } from "./admin.js";
import { ensureLogin } from "./auth.js";
import { applyDemoRole, initDemo, onDemoEvent } from "./demo.js";
import { connectLive } from "./live.js";
import { initTeams, openTeams, refreshTeams } from "./teams.js";
import { clearMap, fitTo, focus, initMap, renderIncidents, renderMarkers } from "./map.js";
import {
  ICON, KIND_LABEL, STATUSES, STATUS_LABEL, URGENCY, absTime, auditText, esc, kindTag, needsText, nowMs, people,
  plural, relTime, roleTag, setServerTime, suggestedKinds, teamMessage,
} from "./format.js";

const $ = (sel) => document.querySelector(sel);

const state = {
  me: null,                // {username, name, role} of the signed-in operator
  sos: new Map(),          // id -> SosOut (SOS and STATUS messages)
  teams: [],               // TeamOut[]: on-duty first, then by name
  stats: null,
  selectedId: null,
  detail: null,            // SosDetailOut of the selected item
  fresh: new Set(),        // ids that just arrived (animated)
  loaded: false,
  firstFitDone: false,
  sound: false,
  sort: "triage",          // "triage" | "urgency"
  filters: {
    status: new Set(["open", "acknowledged", "dispatched"]),
    urgency: new Set([0, 1, 2]),
    showStatus: true,
    team: "",              // "" any | "none" no team yet | "<id>" that team
    q: "",
  },
};

const RESPONDER_KEY = "crisisnet.responder";
/** Viewers can read everything but not reply or change status (the server enforces it too). */
const canAct = () => state.me && state.me.role !== "viewer";
const ACK_TEMPLATES = [
  "Help is coming. Stay where you are.",
  "Rescue team en route, ETA 20 min.",
  "Boat dispatched to your location.",
  "Medical team assigned. Keep the injured warm and still.",
  "Move to the highest floor or rooftop if safe.",
  "Message received. Conserve phone battery.",
];

const SIGNATURE = {
  verified: { icon: ICON.check, cls: "sig-ok", text: "Verified sender", hint: "Signed by the phone that created it; nothing was changed on the way." },
  unsigned: { icon: "", cls: "sig-none", text: "Unsigned", hint: "Sent without a signature (older app or simulator). Treat as unverified." },
  invalid: { icon: ICON.warn, cls: "sig-bad", text: "Signature invalid", hint: "The content was changed after it was signed. It may have been tampered with." },
  key_mismatch: { icon: ICON.warn, cls: "sig-bad", text: "Device key changed", hint: "Signed with a different key than this device used before: possible impersonation." },
};

// ---------------------------------------------------------------- state ----

/** Insert/update one item. Returns "new" | "updated" | null (stale/no-op). */
function upsert(item) {
  const cur = state.sos.get(item.id);
  if (cur && cur.updated_at > item.updated_at) return null;
  state.sos.set(item.id, item);
  return cur ? "updated" : "new";
}

function matchesFilters(s) {
  const f = state.filters;
  if (s.type === "STATUS") {
    if (!f.showStatus) return false;
  } else if (!f.status.has(s.status) || !f.urgency.has(s.urgency)) {
    return false;
  }
  if (f.team) {
    if (s.type === "STATUS") return false;
    if (f.team === "none" ? s.team : s.team?.id !== Number(f.team)) return false;
  }
  if (f.q) {
    const hay = `${s.note || ""} ${needsText(s.needs)} ${s.origin_device_id} ${s.first_gateway_device_id} ${s.id} ${s.team?.name || ""}`.toLowerCase();
    if (!hay.includes(f.q)) return false;
  }
  return true;
}

function byPriority(a, b) {
  const ra = a.status === "resolved" ? 1 : 0, rb = b.status === "resolved" ? 1 : 0;
  const sa = a.type === "STATUS" ? 1 : 0, sb = b.type === "STATUS" ? 1 : 0;
  if (ra - rb || sa - sb) return ra - rb || sa - sb;
  if (state.sort === "triage" && b.triage_score !== a.triage_score) return b.triage_score - a.triage_score;
  return (a.urgency ?? 9) - (b.urgency ?? 9) || a.created_at - b.created_at || a.id.localeCompare(b.id);
}

/** Unresolved reports a team is on, most urgent first. */
const teamJobs = (teamId) => [...state.sos.values()]
  .filter((s) => s.type === "SOS" && s.team?.id === teamId && s.status !== "resolved").sort(byPriority);

function setTeams(teams) {
  state.teams = teams.slice().sort((a, b) => (b.active - a.active) || a.name.localeCompare(b.name));
  renderTeamFilter();
  refreshTeams();
  if (state.selectedId) { renderTeamBlock(); renderDetailBody(); }
  scheduleRender();
}

function renderTeamFilter() {
  const sel = $("#filter-team");
  const known = state.teams.some((t) => String(t.id) === state.filters.team);
  if (state.filters.team && state.filters.team !== "none" && !known) state.filters.team = "";
  sel.innerHTML = `<option value="">Any</option><option value="none">No team yet</option>${state.teams.map((t) =>
    `<option value="${t.id}">${esc(t.name)}${t.active ? "" : " (off duty)"}</option>`).join("")}`;
  sel.value = state.filters.team;
}

const visibleItems = () => [...state.sos.values()].filter(matchesFilters).sort(byPriority);
const incidentMembers = (incidentId) =>
  [...state.sos.values()].filter((x) => x.type === "SOS" && x.incident_id === incidentId).sort(byPriority);

/** Group visible SOS by incident (2+ reports) for the map circles. */
function incidentGroups(items) {
  const groups = new Map();
  for (const s of items) {
    if (s.type !== "SOS" || s.incident_id == null || s.incident_size < 2) continue;
    if (!groups.has(s.incident_id)) groups.set(s.incident_id, []);
    groups.get(s.incident_id).push(s);
  }
  const out = [];
  for (const [id, members] of groups) {
    if (members.length < 2) continue;
    const lat = members.reduce((a, m) => a + m.lat, 0) / members.length;
    const lng = members.reduce((a, m) => a + m.lng, 0) / members.length;
    const far = Math.max(...members.map((m) => metres(lat, lng, m.lat, m.lng)));
    out.push({
      id, lat, lng, radius: Math.max(80, far + 40), count: members.length,
      people: members.reduce((a, m) => a + m.people_count, 0),
      maxUrgency: Math.min(...members.map((m) => m.urgency)),
      topId: members.slice().sort(byPriority)[0].id,
    });
  }
  return out;
}

function metres(lat1, lng1, lat2, lng2) {
  const dy = (lat2 - lat1) * 111_320;
  const dx = (lng2 - lng1) * 111_320 * Math.cos((lat1 * Math.PI) / 180);
  return Math.hypot(dx, dy);
}

// --------------------------------------------------------------- render ----

let renderQueued = false;
function scheduleRender() {
  if (renderQueued) return;
  renderQueued = true;
  requestAnimationFrame(() => {
    renderQueued = false;
    const items = visibleItems();
    renderList(items);
    renderMarkers(items, { selectedId: state.selectedId, freshIds: state.fresh });
    renderIncidents(incidentGroups(items));
    renderKpis();
  });
}

function renderList(items) {
  const sosCount = items.filter((s) => s.type !== "STATUS").length;
  $("#list-count").textContent = state.loaded
    ? `${plural(sosCount, "report")}${items.length > sosCount ? `, ${plural(items.length - sosCount, "update")}` : ""}`
    : "Loading";
  const ul = $("#sos-list");
  if (!items.length) {
    ul.innerHTML = `<li class="empty">${state.loaded
      ? "Nothing in the queue matches these filters."
      : "Loading reports"}</li>`;
    return;
  }
  ul.innerHTML = items.map(itemHtml).join("");
  // Cascade the rows in once, on the first load only (re-renders happen every few seconds).
  if (state.loaded && !ul.dataset.intro) {
    ul.dataset.intro = "1";
    ul.classList.add("intro");
    setTimeout(() => ul.classList.remove("intro"), 1600);
  }
}

function scoreClass(score) {
  return score >= 75 ? "hot" : score >= 50 ? "warm" : "cool";
}

function itemHtml(s, i) {
  const cls = [
    "entry",
    s.type === "STATUS" ? "t-status" : `u${s.urgency}`,
    `s-${s.status}`,
    s.id === state.selectedId ? "selected" : "",
    state.fresh.has(s.id) ? "fresh" : "",
  ].join(" ");
  const style = `style="--i:${Math.min(i, 14)}"`;
  if (s.type === "STATUS") {
    return `<li class="${cls}" data-id="${esc(s.id)}" ${style}>
      <div class="entry-score muted-score">Upd</div>
      <div class="entry-body">
        <div class="entry-top"><span class="tag tag-plain">Field update</span><span class="entry-age">${esc(relTime(s.created_at))}</span></div>
        <div class="entry-note">${esc(s.note || "No note")}</div>
        <div class="entry-meta">${esc(s.origin_device_id)} · ${people(s.people_count)}</div>
      </div>
    </li>`;
  }
  const sig = SIGNATURE[s.signature_status] || SIGNATURE.unsigned;
  return `<li class="${cls}" data-id="${esc(s.id)}" ${style}>
    <div class="entry-score ${scoreClass(s.triage_score)}" title="Priority score, 0 to 100">${s.triage_score}</div>
    <div class="entry-body">
      <div class="entry-top">
        <span class="tag u${s.urgency}">${URGENCY[s.urgency].short}</span>
        <span class="tag s-${s.status}">${STATUS_LABEL[s.status]}</span>
        ${sig.icon ? `<span class="sig-mark ${sig.cls}" title="${esc(sig.text)}">${sig.icon}</span>` : ""}
        <span class="entry-age">${esc(relTime(s.created_at))}</span>
      </div>
      <div class="entry-needs">${esc(needsText(s.needs))}</div>
      <div class="entry-meta">${people(s.people_count)} · ${plural(s.hop_count, "hop")}${
        s.incident_size > 1 ? ` · <span class="site-mark">${s.incident_size} at site</span>` : ""}${
        s.team ? ` · <span class="team-mark">${esc(s.team.name)}</span>` : ""}</div>
      ${s.note ? `<div class="entry-note">${esc(s.note)}</div>` : ""}
    </div>
  </li>`;
}
function renderKpis() {
  const st = state.stats;
  const set = (id, v) => { $(id).textContent = v ?? "–"; };
  let critical = 0;
  for (const s of state.sos.values()) if (s.type === "SOS" && s.urgency === 0 && s.status === "open") critical++;
  set("#kpi-critical", state.loaded ? critical : "–");
  $("#kpi-critical").parentElement.classList.toggle("zero", state.loaded && critical === 0);
  if (!st) return;
  set("#kpi-open", st.by_status.open);
  set("#kpi-ack", st.by_status.acknowledged);
  set("#kpi-dispatched", st.by_status.dispatched);
  set("#kpi-resolved", st.by_status.resolved);
  set("#kpi-people", st.total_people_affected);
  set("#kpi-incidents", st.incidents);
  set("#kpi-hops", st.avg_hop_count);
}

// --------------------------------------------------------------- detail ----

function select(id, { fromMap = false } = {}) {
  if (!id || !state.sos.has(id)) return closeDetail();
  const changed = id !== state.selectedId;
  state.selectedId = id;
  history.replaceState(null, "", `#sos=${id}`);
  if (changed) {
    state.detail = null;
    $("#detail").hidden = false;
    document.body.classList.add("detail-open");
    renderDetailActions();
    renderDetailBody();
    focus(state.sos.get(id), { fly: !fromMap });
    document.querySelector(`.entry[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
  }
  loadDetail();
  scheduleRender();
}

function closeDetail() {
  state.selectedId = null;
  state.detail = null;
  $("#detail").hidden = true;
  document.body.classList.remove("detail-open");
  if (location.hash) history.replaceState(null, "", location.pathname + location.search);
  focus(null, {});
  scheduleRender();
}

let detailTimer = null;
function loadDetail() {
  clearTimeout(detailTimer);
  detailTimer = setTimeout(async () => {
    const id = state.selectedId;
    if (!id) return;
    try {
      const d = await fetchDetail(id);
      if (state.selectedId !== id) return; // user moved on
      state.detail = d;
      renderDetailBody();
    } catch (e) {
      toast("Could not load details", e.message, "error");
    }
  }, 80);
}

/** Info section: safe to re-render any time (holds no user input). */
function renderDetailBody() {
  const s = state.sos.get(state.selectedId);
  if (!s) return;
  const d = state.detail;
  const isStatus = s.type === "STATUS";
  const sig = SIGNATURE[s.signature_status] || SIGNATURE.unsigned;

  $("#detail-badges").innerHTML = isStatus
    ? `<span class="tag tag-plain">Field update</span>`
    : `<span class="tag u${s.urgency}">${URGENCY[s.urgency].short}</span><span class="tag s-${s.status}">${STATUS_LABEL[s.status]}</span>`;

  const title = isStatus ? `Update from ${esc(s.origin_device_id)}` : `${people(s.people_count)}, ${esc(needsText(s.needs).toLowerCase())}`;
  const idx = STATUSES.indexOf(s.status);
  const steps = isStatus ? "" : `<ol class="track" aria-label="Disposition">${STATUSES.map((st, i) =>
    `<li class="${i <= idx ? "done" : ""} ${i === idx ? "current" : ""}">${STATUS_LABEL[st]}</li>`).join("")}</ol>`;

  const triage = isStatus ? "" : `
    <section class="block score-block">
      <div class="score-figure ${scoreClass(s.triage_score)}">${s.triage_score}<span>/100</span></div>
      <div class="score-why">
        <h3>Why this priority</h3>
        <ul class="reasons">${s.triage_reasons.map((r) => {
          const m = r.match(/^(.*?)\s*(\+\d+)$/);
          return m ? `<li><span>${esc(m[1])}</span><b>${esc(m[2])}</b></li>` : `<li><span>${esc(r)}</span></li>`;
        }).join("")}</ul>
      </div>
    </section>`;

  $("#detail-body").innerHTML = `
    <div class="block">
      <h2 class="sheet-title">${title}</h2>
      ${s.note ? `<blockquote class="quote">${esc(s.note)}</blockquote>` : ""}
      <div class="sig ${sig.cls}">${sig.icon}<span><b>${esc(sig.text)}.</b> ${esc(sig.hint)}</span></div>
    </div>
    ${steps}
    ${triage}
    <dl class="kv">
      <dt>Sent</dt><dd>${esc(relTime(s.created_at))} <span class="muted">(${esc(absTime(s.created_at))})</span></dd>
      <dt>Reached server</dt><dd>${esc(relTime(s.first_received_at))} via <b>${esc(s.first_gateway_device_id)}</b></dd>
      <dt>Time in mesh</dt><dd>${esc(delayText(s.first_received_at - s.created_at))}</dd>
      <dt>Expires</dt><dd>${esc(relTime(s.expires_at))}</dd>
      <dt>Location</dt><dd>${s.lat.toFixed(5)}, ${s.lng.toFixed(5)} <span class="muted">±${Math.round(s.accuracy_m)} m</span>
        <a class="kv-link" href="https://www.google.com/maps?q=${s.lat},${s.lng}" target="_blank" rel="noopener">Map</a></dd>
      ${isStatus ? "" : `<dt>Team</dt><dd>${s.team
        ? `<b>${esc(s.team.name)}</b> <span class="muted">${esc(KIND_LABEL[s.team.kind] || s.team.kind)}${
          teamContact(s.team.id) ? ` · ${esc(teamContact(s.team.id))}` : ""} · sent ${esc(relTime(s.assigned_at))}</span>`
        : `<span class="muted">None sent yet</span>`}</dd>`}
      <dt>Origin device</dt><dd>${esc(s.origin_device_id)}</dd>
      <dt>Hops</dt><dd>${s.hop_count} of max ${s.max_hops}</dd>
      ${s.ref_id ? `<dt>Refers to</dt><dd><a href="#" data-goto="${esc(s.ref_id)}">${esc(s.ref_id.slice(0, 8))}…</a></dd>` : ""}
    </dl>`;

  const siblings = !isStatus && s.incident_size > 1 ? incidentMembers(s.incident_id) : [];
  const updates = isStatus ? [] : [...state.sos.values()]
    .filter((u) => u.type === "STATUS" && (u.ref_id === s.id || u.origin_device_id === s.origin_device_id))
    .sort((a, b) => b.created_at - a.created_at);
  const sightings = d ? d.sightings : [];
  const acks = d ? d.acks : [];
  const history = d ? d.history || [] : [];

  $("#detail-extra").innerHTML = `
    ${siblings.length > 1 ? `<section class="block site">
      <h3>Site: ${siblings.length} reports within 150 m</h3>
      <p class="fine">Sent close together in time. Up to ${people(siblings.reduce((a, m) => a + m.people_count, 0))}; reports may describe the same people.</p>
      <ul class="site-list">${siblings.map((m) => `
        <li><a href="#" class="${m.id === s.id ? "current" : ""}" data-goto="${esc(m.id)}">
          <span class="tag u${m.urgency}">${URGENCY[m.urgency].short}</span>
          <span class="site-needs">${esc(needsText(m.needs))}, ${people(m.people_count)}</span>
          <span class="tag s-${m.status}">${STATUS_LABEL[m.status]}</span>
        </a></li>`).join("")}</ul>
      ${canAct() ? `<div class="actions">
        <button class="btn btn-line" data-incident-status="dispatched" ${siblings.every((m) => STATUSES.indexOf(m.status) >= 2) ? "disabled" : ""}>Dispatch all</button>
        <button class="btn btn-line" data-incident-status="resolved" ${siblings.every((m) => m.status === "resolved") ? "disabled" : ""}>Resolve all</button>
      </div>` : ""}
    </section>` : ""}
    ${updates.length ? `<section class="block"><h3>Updates from this person</h3>${updates.map((u) => `
      <div class="logline"><div class="logline-head"><b>${esc(u.note || "No note")}</b><span>${esc(relTime(u.created_at))}</span></div>
      <div class="fine">${people(u.people_count)}</div></div>`).join("")}</section>` : ""}
    <section class="block">
      <h3>How it travelled</h3>
      <p class="fine">First arrival, phone by phone.</p>
      ${pathHtml(s.relay_path, s.origin_device_id)}
    </section>
    <section class="block">
      <h3>Routes to the server <span class="count">${d ? sightings.length : ""}</span></h3>
      ${!d ? `<p class="fine">Loading</p>` : sightings.map((g) => `
        <div class="logline">
          <div class="logline-head"><b class="mono">${esc(g.gateway_device_id)}</b><span>${plural(g.hop_count, "hop")} · ${esc(relTime(g.received_at))}</span></div>
          ${pathHtml(g.relay_path, s.origin_device_id)}
        </div>`).join("")}
    </section>
    ${isStatus ? "" : `<section class="block">
      <h3>Replies sent <span class="count">${d ? acks.length : ""}</span></h3>
      ${d && !acks.length ? `<p class="fine warn-text">No reply yet. This person does not know help is coming.</p>` : ""}
      ${acks.slice().reverse().map((a) => `
        <div class="logline">
          <div class="logline-head"><b>${esc(a.responder)}</b><span>${esc(relTime(a.created_at))}</span></div>
          <div class="logline-msg">${esc(a.message)}</div>
          ${a.signature ? `<div class="fine sig-ok inline-ico">${ICON.check}Signed by the server, so phones can check it is real</div>` : ""}
        </div>`).join("")}
    </section>
    <section class="block">
      <h3>Activity <span class="count">${d ? history.length : ""}</span></h3>
      <p class="fine">Who in the control room acted on this report.</p>
      ${!d ? "" : !history.length ? `<p class="fine">No operator has acted on it yet.</p>` : history.map((e) => `
        <div class="logline">
          <div class="logline-head"><b>${esc(e.actor_name || e.actor)}${roleTag(e.actor_role)}</b><span title="${esc(absTime(e.at))}">${esc(relTime(e.at))}</span></div>
          <div class="act-line">${auditText(e)}</div>
        </div>`).join("")}
    </section>`}`;

  updateActionStates();
}

function delayText(ms) {
  if (ms < 0) return "phone clock ahead of server";
  const sec = Math.round(ms / 1000);
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

function pathHtml(path, origin) {
  if (!path || !path.length) return `<p class="fine">No route recorded</p>`;
  return `<div class="path">${path.map((n, i) => {
    const cls = i === 0 && n === origin ? "origin" : i === path.length - 1 && i > 0 ? "gw" : "";
    return `<span class="hop">${i ? `<span class="path-arrow">${ICON.arrow}</span>` : ""}<span class="node ${cls}">${esc(n)}</span></span>`;
  }).join("")}</div>`;
}

/** Actions section: rendered once per selection so typed text survives live updates. */
function renderDetailActions() {
  const s = state.sos.get(state.selectedId);
  const el = $("#detail-actions");
  if (!s || s.type === "STATUS") { el.innerHTML = ""; return; }
  if (!canAct()) {
    el.innerHTML = `<div class="block readonly">
      <h3>View only</h3>
      <p class="fine">Your account can read reports but not reply or change their status. Ask an admin for dispatcher access.</p>
    </div>`;
    return;
  }
  const responder = localStorage.getItem(RESPONDER_KEY) || state.me?.name || "Control Room";
  teamEditing = false;
  teamKey = "";
  el.innerHTML = `
    <div id="team-block"></div>
    <form class="block reply" id="ack-form" autocomplete="off">
      <h3 id="ack-title">Reply to this person</h3>
      <p class="fine">Travels back through the phones with the next gateway sync, signed so it can't be faked.</p>
      <label for="ack-message" class="sr-only">Message</label>
      <textarea id="ack-message" rows="3" maxlength="140" required placeholder="Help is coming. Stay where you are."></textarea>
      <div class="reply-row">
        <label class="reply-from" for="ack-responder">From <input id="ack-responder" maxlength="128" required value="${esc(responder)}" /></label>
        <span class="counter" id="ack-counter">0 / 140</span>
      </div>
      <div class="templates">${ACK_TEMPLATES.map((t) => `<button type="button" data-tpl="${esc(t)}">${esc(t)}</button>`).join("")}</div>
      <label class="check" id="ack-all-row" hidden><input type="checkbox" id="ack-all" checked /> <span id="ack-all-label"></span></label>
      <div class="actions">
        <button class="btn btn-ink" id="act-ack" type="submit">Send reply</button>
        <button class="btn btn-line" type="button" id="act-dispatch">Mark dispatched</button>
        <button class="btn btn-line" type="button" id="act-resolve">Mark resolved</button>
      </div>
    </form>`;

  const msg = $("#ack-message");
  msg.addEventListener("input", updateCounter);
  el.querySelectorAll("[data-tpl]").forEach((b) => b.addEventListener("click", () => { msg.value = b.dataset.tpl; updateCounter(); msg.focus(); }));
  $("#ack-form").addEventListener("submit", onAck);
  $("#act-dispatch").addEventListener("click", () => onStatus("dispatched"));
  $("#act-resolve").addEventListener("click", () => onStatus("resolved"));
  $("#team-block").addEventListener("click", onTeamClick);
  $("#team-block").addEventListener("change", onTeamChange);
  updateActionStates();
}

// ----------------------------------------------------------- send a team ----

let teamEditing = false;   // "Change team" open while a team is already assigned
let teamKey = "";          // what the team block was last drawn from (skip needless redraws)

const teamContact = (id) => state.teams.find((t) => t.id === id)?.contact || "";

/** On-duty teams, best fit first: a kind matching the needs, then the least busy, then by name. */
function rankedTeams(s) {
  const kinds = suggestedKinds(s.needs);
  const rank = (t) => { const i = kinds.indexOf(t.kind); return i < 0 ? kinds.length : i; };
  return state.teams.filter((t) => t.active && t.id !== s.team?.id)
    .map((t) => ({ t, jobs: teamJobs(t.id).length }))
    .sort((a, b) => rank(a.t) - rank(b.t) || a.jobs - b.jobs || a.t.name.localeCompare(b.t.name))
    .map(({ t, jobs }) => ({ t, jobs, fits: rank(t) < kinds.length }));
}

/** The "Rescue team" block above the reply form. Keeps the operator's choices across live redraws. */
function renderTeamBlock() {
  const el = $("#team-block");
  const s = state.sos.get(state.selectedId);
  if (!el || !s || s.type === "STATUS") return;
  const options = rankedTeams(s);
  const key = JSON.stringify([s.id, s.status, s.team, s.assigned_at, s.incident_size, teamEditing,
    options.map((o) => [o.t.id, o.t.name, o.jobs]), state.teams.length]);
  if (key === teamKey) return;
  teamKey = key;
  const prev = { team: $("#team-select")?.value, notify: $("#team-notify")?.checked, all: $("#team-all")?.checked };

  const current = s.team ? `<div class="team-current">
      ${kindTag(s.team.kind)}<b>${esc(s.team.name)}</b>
      <span class="muted">${teamContact(s.team.id) ? `${esc(teamContact(s.team.id))} · ` : ""}sent ${esc(relTime(s.assigned_at))}</span>
    </div>` : "";

  let body;
  if (s.status === "resolved") {
    body = `<p class="fine">${s.team ? "This report is resolved." : "Resolved without a team."}</p>`;
  } else if (s.team && !teamEditing) {
    body = `<div class="actions team-acts">
        <button type="button" class="btn btn-line btn-sm" data-team-change>Change team</button>
        <button type="button" class="btn btn-line btn-sm" data-team-off>Take team off</button>
      </div>`;
  } else if (!options.length) {
    body = `<p class="fine">${state.teams.some((t) => t.active) ? "Every team on duty is already on this report."
      : "No team is on duty."} <a href="#" data-open-teams>See teams</a></p>`;
  } else {
    const multi = s.incident_size > 1;
    body = `<div class="team-pick">
        <select class="select" id="team-select" aria-label="Team to send">${options.map(({ t, jobs, fits }) =>
          `<option value="${t.id}">${esc(t.name)} · ${esc(KIND_LABEL[t.kind] || t.kind)} · ${jobs ? `on ${jobs}` : "free"}${fits ? " · suggested" : ""}</option>`).join("")}
        </select>
        <button type="button" class="btn btn-ink" data-team-send>${s.team ? "Switch team" : "Send team"}</button>
        ${teamEditing ? `<button type="button" class="mini-btn" data-team-cancel>Cancel</button>` : ""}
      </div>
      <label class="check"><input type="checkbox" id="team-notify" checked /> <span>Tell them: <q id="team-msg"></q></span></label>
      ${multi ? `<label class="check"><input type="checkbox" id="team-all" checked /> <span>Send to all open reports at this site</span></label>` : ""}
      <p class="fine team-note">Marks the report dispatched. The message goes back through the phones, signed, from the team.</p>`;
  }

  el.innerHTML = `<section class="block teamblock">
      <h3>Rescue team</h3>
      ${current}${body}
    </section>`;

  const sel = $("#team-select");
  if (sel) {
    if (prev.team && options.some((o) => String(o.t.id) === prev.team)) sel.value = prev.team;
    if (prev.notify === false) $("#team-notify").checked = false;
    if (prev.all === false && $("#team-all")) $("#team-all").checked = false;
    updateTeamMsg();
  }
}

function updateTeamMsg() {
  const t = state.teams.find((x) => String(x.id) === $("#team-select")?.value);
  if (t) $("#team-msg").textContent = teamMessage(t.name);
}

function onTeamChange(e) {
  if (e.target.id === "team-select") updateTeamMsg();
}

async function onTeamClick(e) {
  const s = state.sos.get(state.selectedId);
  if (!s) return;
  const b = e.target.closest("button, a");
  if (!b) return;
  if (b.hasAttribute("data-open-teams")) { e.preventDefault(); openTeams(); return; }
  if (b.hasAttribute("data-team-change")) { teamEditing = true; renderTeamBlock(); return; }
  if (b.hasAttribute("data-team-cancel")) { teamEditing = false; renderTeamBlock(); return; }
  if (b.hasAttribute("data-team-off")) {
    const name = s.team?.name;
    b.disabled = true;
    try {
      upsert(await assignTeam(s.id, null));
      toast(`${name} taken off`, "The report stays dispatched; send another team or resolve it.", "ok");
    } catch (err) {
      toast("Team not changed", err.message, "error");
    }
    afterTeamChange();
    return;
  }
  if (b.hasAttribute("data-team-send")) {
    const team = state.teams.find((x) => String(x.id) === $("#team-select").value);
    if (!team) return;
    const message = $("#team-notify").checked ? teamMessage(team.name) : null;
    const all = s.incident_size > 1 && $("#team-all")?.checked;
    b.disabled = true;
    try {
      if (all) await assignIncidentTeam(s.incident_id, team.id, message);
      else upsert(await assignTeam(s.id, team.id, message));
      toast(all ? `${team.name} sent to the site` : `${team.name} sent`,
        message ? "They will hear it with the next gateway sync." : "Marked dispatched.", "ok");
      teamEditing = false;
    } catch (err) {
      toast("Team not sent", err.message, "error");
      b.disabled = false;
    }
    afterTeamChange();
  }
}

function afterTeamChange() {
  teamKey = "";
  renderTeamBlock();
  renderDetailBody();
  loadDetail();
  refreshTeams();
  scheduleRender();
}

function updateCounter() {
  const msg = $("#ack-message");
  $("#ack-counter").textContent = `${msg.value.length} / 140`;
  $("#ack-counter").classList.toggle("over", msg.value.length > 140);
}

function updateActionStates() {
  const s = state.sos.get(state.selectedId);
  if (!s || s.type === "STATUS" || !$("#act-dispatch")) return;  // also: viewers have no form
  renderTeamBlock();
  const idx = STATUSES.indexOf(s.status);
  $("#act-dispatch").disabled = idx >= 2;
  $("#act-resolve").disabled = idx >= 3;
  $("#ack-title").textContent = idx === 0 ? "Reply to this person" : "Send another reply";
  const multi = s.incident_size > 1;
  $("#ack-all-row").hidden = !multi;
  if (multi) $("#ack-all-label").textContent = `Send to all ${s.incident_size} reports at this site`;
}

async function onAck(e) {
  e.preventDefault();
  const s = state.sos.get(state.selectedId);
  const responder = $("#ack-responder").value.trim();
  const message = $("#ack-message").value.trim();
  if (!s || !responder || !message) return;
  localStorage.setItem(RESPONDER_KEY, responder);
  const btn = $("#act-ack");
  btn.disabled = true;
  try {
    const all = s.incident_size > 1 && $("#ack-all").checked;
    if (all) await ackIncident(s.incident_id, responder, message);
    else await sendAck(s.id, responder, message);
    $("#ack-message").value = "";
    updateCounter();
    toast(all ? `Reply queued for ${s.incident_size} reports` : "Reply queued",
      "It reaches the phones with the next gateway sync.", "ok");
  } catch (err) {
    toast("Reply not sent", err.message, "error");
  } finally {
    btn.disabled = false;
  }
}

async function onStatus(status) {
  try {
    upsert(await setStatus(state.selectedId, status)); // the live event will also arrive; merge is idempotent
    renderDetailBody();
    scheduleRender();
  } catch (err) {
    toast("Status change refused", err.message, "error");
  }
}

async function onIncidentStatus(status) {
  const s = state.sos.get(state.selectedId);
  if (!s?.incident_id) return;
  try {
    await setIncidentStatus(s.incident_id, status);
    toast(`Incident marked ${STATUS_LABEL[status].toLowerCase()}`, "Every report from this spot was updated.", "ok");
  } catch (err) {
    toast("Status change refused", err.message, "error");
  }
}

// --------------------------------------------------------------- toasts ----

function toast(title, body, kind = "", onClick = null, ttl = 6000) {
  const el = document.createElement("div");
  el.className = `toast ${kind}${onClick ? " clickable" : ""}`;
  el.innerHTML = `<div class="t-title">${esc(title)}</div>${body ? `<div class="t-body">${esc(body)}</div>` : ""}`;
  if (onClick) el.addEventListener("click", () => { onClick(); el.remove(); });
  const box = $("#toasts");
  box.prepend(el);
  while (box.children.length > 5) box.lastChild.remove();
  setTimeout(() => el.remove(), ttl);
}

function announceNew(items) {
  const sos = items.filter((s) => s.type === "SOS");
  if (!sos.length) return;
  const critical = sos.filter((s) => s.urgency === 0);
  if (critical.length) beep();
  if (sos.length <= 3) {
    for (const s of sos.sort(byPriority)) {
      toast(`New ${URGENCY[s.urgency].short.toLowerCase()} report`,
        `${people(s.people_count)} · ${needsText(s.needs)} · via ${s.first_gateway_device_id}`,
        s.urgency === 0 ? "critical" : "", () => select(s.id), s.urgency === 0 ? 12000 : 6000);
    }
  } else {
    const gws = [...new Set(sos.map((s) => s.first_gateway_device_id))].join(", ");
    toast(`${sos.length} new reports`, `${critical.length} critical · via ${gws}`,
      critical.length ? "critical" : "", critical.length ? () => select(critical.sort(byPriority)[0].id) : null, 8000);
  }
}

let audioCtx = null;
function beep() {
  if (!state.sound) return;
  try {
    audioCtx ||= new AudioContext();
    const t = audioCtx.currentTime;
    for (const [i, f] of [880, 660].entries()) {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.frequency.value = f;
      g.gain.setValueAtTime(0.15, t + i * 0.18);
      g.gain.exponentialRampToValueAtTime(0.001, t + i * 0.18 + 0.16);
      o.connect(g).connect(audioCtx.destination);
      o.start(t + i * 0.18);
      o.stop(t + i * 0.18 + 0.17);
    }
  } catch { /* audio unavailable */ }
}

// ----------------------------------------------------------- live data ----

/** An admin may have changed this account's role or name: keep the UI in step with the server. */
async function refreshMe() {
  try {
    const me = await fetchMe();
    if (me.role === state.me.role && me.name === state.me.name) return;
    const roleChanged = me.role !== state.me.role;
    state.me = me;
    setMe(me);
    applyDemoRole(me.role);
    if (roleChanged) {
      toast("Your access changed", `You are now ${me.role}.`, "");
      if (state.selectedId) { renderDetailActions(); renderDetailBody(); }
      refreshTeams();
    }
  } catch { /* a 401 reloads to the login */ }
}

async function resync() {
  refreshMe();
  try {
    const [items, stats, teams] = await Promise.all([fetchAllSos(), fetchStats(), fetchTeams()]);
    items.forEach(upsert);
    state.stats = stats;
    setTeams(teams);
    state.loaded = true;
    if (!state.firstFitDone && items.length) {
      state.firstFitDone = true;
      fitTo(visibleItems());
      const linked = new URLSearchParams(location.hash.slice(1)).get("sos");
      if (linked && state.sos.has(linked)) select(linked);
    }
    if (state.selectedId) { renderDetailBody(); loadDetail(); }
    scheduleRender();
  } catch (e) {
    toast("Could not load data", e.message, "error");
  }
}

function markFresh(ids) {
  ids.forEach((id) => state.fresh.add(id));
  setTimeout(() => { ids.forEach((id) => state.fresh.delete(id)); scheduleRender(); }, 4000);
}

function onEvent(ev) {
  switch (ev.type) {
    case "hello":
      setServerTime(ev.server_time);
      resync(); // subscribed before hello was sent -> no event can be missed
      break;
    case "resync":
      resync();
      break;
    case "reset": // demo data wiped: start from scratch
      state.sos.clear();
      state.firstFitDone = false;
      closeDetail();
      clearMap();
      resync();
      break;
    case "sos.upsert": {
      const created = [];
      let selectedChanged = false;
      for (const item of ev.items) {
        const r = upsert(item);
        if (r === "new" && state.loaded) created.push(item);
        if (r && item.id === state.selectedId) selectedChanged = true;
      }
      if (created.length) { markFresh(created.map((s) => s.id)); announceNew(created); }
      if (selectedChanged) { renderDetailBody(); loadDetail(); }
      refreshTeams();
      scheduleRender();
      break;
    }
    case "teams":
      setTeams(ev.items);
      break;
    case "ack.created":
      if (ev.item.ack_for === state.selectedId) loadDetail();
      break;
    case "stats":
      state.stats = ev.item;
      scheduleRender();
      break;
    case "demo.step":
      onDemoEvent(ev);
      if ((ev.select || ev.waiting_for_ack) && ev.sos_id && state.sos.has(ev.sos_id)) {
        if (state.selectedId !== ev.sos_id) select(ev.sos_id);
        if (ev.waiting_for_ack && $("#ack-message") && !$("#ack-message").value) {
          $("#ack-message").value = "Boat team dispatched, ETA 15 min. Stay upstairs.";
          updateCounter();
          $("#ack-form").classList.add("pulse");
        }
      }
      break;
    case "demo.done":
      onDemoEvent(ev);
      $("#ack-form")?.classList.remove("pulse");
      break;
  }
}

function setConn(status) {
  const el = $("#conn");
  el.dataset.state = status;
  el.querySelector(".conn-text").textContent =
    status === "live" ? "Live" : status === "connecting" ? "Connecting" : "Offline, retrying";
}

// ----------------------------------------------------------------- init ----

function bindUi() {
  $("#sos-list").addEventListener("click", (e) => {
    const li = e.target.closest(".entry");
    if (li) select(li.dataset.id);
  });
  $("#detail-close").addEventListener("click", closeDetail);
  $("#detail").addEventListener("click", (e) => {
    const a = e.target.closest("[data-goto]");
    if (a) { e.preventDefault(); select(a.dataset.goto); return; }
    const inc = e.target.closest("[data-incident-status]");
    if (inc) onIncidentStatus(inc.dataset.incidentStatus);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !anyOverlayOpen() && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) closeDetail();
  });

  let searchTimer;
  $("#search").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { state.filters.q = e.target.value.trim().toLowerCase(); scheduleRender(); }, 120);
  });
  $("#filter-status").addEventListener("click", (e) => {
    const b = e.target.closest("[data-status]");
    if (b) toggle(state.filters.status, b.dataset.status, b);
  });
  $("#filter-urgency").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.showStatus) {
      state.filters.showStatus = !state.filters.showStatus;
      b.classList.toggle("on", state.filters.showStatus);
      scheduleRender();
    } else {
      toggle(state.filters.urgency, Number(b.dataset.urgency), b);
    }
  });
  $("#filter-team").addEventListener("change", (e) => { state.filters.team = e.target.value; scheduleRender(); });
  document.querySelectorAll("[data-sort]").forEach((b) => b.addEventListener("click", () => {
    state.sort = b.dataset.sort;
    document.querySelectorAll("[data-sort]").forEach((x) => x.classList.toggle("on", x === b));
    scheduleRender();
  }));
  $("#fit-btn").addEventListener("click", () => fitTo(visibleItems()));
  $("#sound-toggle").addEventListener("click", (e) => {
    state.sound = !state.sound;
    e.currentTarget.setAttribute("aria-pressed", String(state.sound));
    e.currentTarget.textContent = `Sound ${state.sound ? "on" : "off"}`;
    if (state.sound) beep(); // also unlocks audio after a user gesture
  });

  // keep relative times fresh; refetch every minute so waiting-time triage points stay current
  setInterval(() => { scheduleRender(); refreshTeams(); if (state.selectedId) renderDetailBody(); }, 30_000);
  setInterval(resync, 60_000);
}

/** From the activity log: open a report, or the most urgent report of a site. */
function gotoTarget({ type, id }) {
  if (type === "incident") {
    const top = incidentMembers(Number(id))[0];
    if (top) return select(top.id);
  } else if (state.sos.has(id)) {
    return select(id);
  }
  toast("Not on the board any more", "That report was deleted (demo reset) or has not loaded yet.", "");
}

function toggle(set, value, btn) {
  if (set.has(value)) set.delete(value); else set.add(value);
  btn.classList.toggle("on", set.has(value));
  scheduleRender();
}

document.querySelectorAll("#detail-close, #demo-close").forEach((b) => { b.innerHTML = ICON.close; });
initMap($("#map"), select);
bindUi();
scheduleRender();
state.me = await ensureLogin();
initAccount({ me: state.me, toast, onGoto: gotoTarget });
initDemo({ toast, role: state.me.role });
initTeams({
  toast, getTeams: () => state.teams, getJobs: teamJobs, isAdmin: () => state.me?.role === "admin",
  onGoto: (id) => gotoTarget({ type: "sos", id }), onChanged: setTeams,
});
connectLive({ onEvent, onStatus: setConn });
// expose for debugging in the browser console
window.crisisnet = { state, nowMs };
