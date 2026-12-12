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
