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
