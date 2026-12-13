// Formatting helpers. Everything that ends up in innerHTML goes through esc().

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);

export const URGENCY = {
  0: { label: "CRITICAL", short: "Critical" },
  1: { label: "HIGH", short: "High" },
  2: { label: "MEDIUM", short: "Medium" },
};

export const STATUSES = ["open", "acknowledged", "dispatched", "resolved"];
export const STATUS_LABEL = { open: "Open", acknowledged: "Acknowledged", dispatched: "Dispatched", resolved: "Resolved" };

const NEED_LABEL = {
  MEDICAL: "Medical", TRAPPED: "Trapped", FOOD_WATER: "Food/Water",
  EVACUATION: "Evacuation", SHELTER: "Shelter", OTHER: "Other",
};
export const needsText = (needs) => (needs || []).map((n) => NEED_LABEL[n] || n).join(" · ");

// Server-corrected clock (offset set from the WebSocket hello).
let offsetMs = 0;
export const setServerTime = (serverMs) => { offsetMs = serverMs - Date.now(); };
export const nowMs = () => Date.now() + offsetMs;

export function relTime(ms) {
  const d = Math.round((nowMs() - ms) / 1000);
  if (d < 0) return `in ${dur(-d)}`;
  if (d < 45) return "just now";
  return `${dur(d)} ago`;
}

export function dur(sec) {
  const m = Math.floor(sec / 60), h = Math.floor(m / 60), days = Math.floor(h / 24);
  if (days > 0) return `${days}d ${h % 24}h`;
  if (h > 0) return `${h}h ${m % 60}m`;
  if (m > 0) return `${m}m`;
  return `${Math.max(1, sec)}s`;
}

export function absTime(ms) {
  const d = new Date(ms);
  const sameDay = new Date().toDateString() === d.toDateString();
  const t = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  return sameDay ? t : `${d.toLocaleDateString([], { day: "numeric", month: "short" })} ${t}`;
}

export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
export const people = (n) => (n === 1 ? "1 person" : `${n} people`);

// Small drawn icons (2px strokes, round caps) used instead of emoji or dingbats.
const svg = (d, extra = "") =>
  `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"${extra}>${d}</svg>`;
export const ICON = {
  check: svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>'),
  warn: svg('<path d="M12 4L2.8 19.5h18.4z"/><path d="M12 10v4.2"/><circle cx="12" cy="17" r=".6" fill="currentColor"/>'),
  close: svg('<path d="M6 6l12 12M18 6L6 18"/>'),
  arrow: svg('<path d="M4 12h15M13 6l6 6-6 6"/>'),
  back: svg('<path d="M20 12H5M11 6l-6 6 6 6"/>'),
  pin: svg('<path d="M12 21s7-6.2 7-11.5A7 7 0 0 0 5 9.5C5 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.4"/>'),
  lock: svg('<rect x="5" y="10.5" width="14" height="10" rx="1.5"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/>'),
};

// ------------------------------------------------------- accounts & activity

export const ROLE_LABEL = { viewer: "Viewer", dispatcher: "Dispatcher", admin: "Admin" };
export const roleTag = (role) => (role ? `<span class="role-tag r-${esc(role)}">${esc(ROLE_LABEL[role] || role)}</span>` : "");

const lower = (st) => (STATUS_LABEL[st] || st || "").toLowerCase();
const q = (text) => `“${esc(text)}”`;

/** One activity-log entry as a sentence (HTML, escaped). The actor's name is shown separately. */
export function auditText(e) {
  const d = e.detail || {};
  const who = `<b>${esc(e.target_id)}</b>`;
  switch (e.action) {
    case "sos.ack": return `replied ${q(d.message)} <span class="muted">as ${esc(d.responder)}</span>`;
    case "sos.status": return `marked it ${lower(d.to)} <span class="muted">(was ${lower(d.from)})</span>`;
    case "incident.ack": return `replied to all ${plural(d.reports ?? 0, "report")} at the site: ${q(d.message)}`;
    case "incident.status": return `marked ${plural(d.reports ?? 0, "report")} at the site ${lower(d.to)}`;
    case "operator.create": return `created the account ${who} as ${esc(ROLE_LABEL[d.role] || d.role)}`;
    case "operator.update": {
      const parts = [];
      if (d.role) parts.push(`changed ${who} from ${esc(ROLE_LABEL[d.role[0]])} to ${esc(ROLE_LABEL[d.role[1]])}`);
      if (d.name) parts.push(`renamed ${who} to ${q(d.name[1])}`);
      if (d.active) parts.push(`${d.active[1] ? "re-enabled" : "disabled"} ${who}`);
      if (d.password) parts.push(`reset the password of ${who}`);
      return parts.join(", ") || `edited ${who}`;
    }
    case "operator.password": return "changed their own password";
    case "auth.login": return "signed in";
    case "auth.login_failed": return `failed to sign in as ${q(e.actor || "?")}`;
    case "demo.story": return "played the relay story demo";
    case "demo.flood": return `started the flood demo (${plural(d.count ?? 0, "report")})`;
    case "demo.stop": return "stopped the demo";
    case "demo.reset": return "deleted all reports (demo reset)";
    case "sos.assign": return `sent <b>${esc(d.team)}</b>${d.from ? ` <span class="muted">(instead of ${esc(d.from)})</span>` : ""}${d.message ? `: ${q(d.message)}` : ""}`;
    case "sos.unassign": return `took ${d.team ? `<b>${esc(d.team)}</b>` : "the team"} off this report`;
    case "incident.assign": return `sent <b>${esc(d.team)}</b> to all ${plural(d.reports ?? 0, "report")} at the site${d.message ? `: ${q(d.message)}` : ""}`;
    case "incident.unassign": return `took the team off ${plural(d.reports ?? 0, "report")} at the site`;
    case "team.create": return `added the team <b>${esc(d.name)}</b> (${esc(KIND_LABEL[d.kind] || d.kind)})`;
    case "team.update": {
      const t = `<b>${esc(d.team)}</b>`, parts = [];
      if (d.name) parts.push(`renamed ${q(d.name[0])} to ${t}`);
      if (d.active) parts.push(`put ${t} ${d.active[1] ? "on duty" : "off duty"}`);
      if (d.kind) parts.push(`changed ${t} to ${esc(KIND_LABEL[d.kind[1]] || d.kind[1])}`);
      if (d.contact) parts.push(`changed the contact of ${t}`);
      return parts.join(", ") || `edited ${t}`;
    }
    default: return esc(e.action);
  }
}

// ------------------------------------------------------------ rescue teams

export const KIND_LABEL = {
  BOAT: "Boat", MEDICAL: "Medical", SEARCH: "Search & rescue", FIRE: "Fire", SUPPLIES: "Supplies", OTHER: "Other",
};
export const kindTag = (kind) => `<span class="kind-tag k-${esc(kind)}">${esc(KIND_LABEL[kind] || kind)}</span>`;

/** Which kind of team fits a report best, from its needs (first match wins). */
export function suggestedKinds(needs = []) {
  const out = [];
  if (needs.includes("TRAPPED")) out.push("SEARCH");
  if (needs.includes("MEDICAL")) out.push("MEDICAL");
  if (needs.includes("EVACUATION")) out.push("BOAT");
  if (needs.includes("FOOD_WATER") || needs.includes("SHELTER")) out.push("SUPPLIES");
  return out;
}

/** The default message sent with a team: short enough for the 140-char ACK. */
export const teamMessage = (name) => `${name} is on the way to you. Stay where you are.`;
