// REST client. The API base can be overridden with ?api=http://host:8000
// (only needed when the dashboard is hosted somewhere other than the backend).

const params = new URLSearchParams(location.search);
const ORIGIN = (params.get("api") || location.origin).replace(/\/$/, "");
export const API_BASE = `${ORIGIN}/api/v1`;

// Operator login: the token lives in localStorage; any 401 drops it and asks to log in again.
const TOKEN_KEY = "crisisnet.token";
export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));
let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

export const wsUrl = () =>
  `${ORIGIN.replace(/^http/, "ws")}/api/v1/ws?token=${encodeURIComponent(getToken() || "")}`;

async function request(method, path, body) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (getToken()) headers.Authorization = `Bearer ${getToken()}`;
  const res = await fetch(API_BASE + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && !path.startsWith("/auth/login")) {
    setToken(null);
    onUnauthorized();
  }
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      if (typeof j.detail === "string") detail = j.detail;
      else if (Array.isArray(j.detail)) detail = j.detail.map((e) => e.msg).join("; ");
    } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchAllSos() {
  const out = [];
  for (let offset = 0; ; offset += 500) {
    const page = await request("GET", `/sos?type=ALL&limit=500&offset=${offset}`);
    out.push(...page.items);
    if (page.items.length === 0 || out.length >= page.total) return out;
  }
}

export const fetchStats = () => request("GET", "/stats");
export const fetchDetail = (id) => request("GET", `/sos/${encodeURIComponent(id)}`);
export const sendAck = (id, responder, message) =>
  request("POST", `/sos/${encodeURIComponent(id)}/ack`, { responder, message });
export const setStatus = (id, status) =>
  request("PATCH", `/sos/${encodeURIComponent(id)}/status`, { status });

// Phase 4: incidents + demo mode
export const ackIncident = (id, responder, message) =>
  request("POST", `/incidents/${encodeURIComponent(id)}/ack`, { responder, message });
export const setIncidentStatus = (id, status) =>
  request("PATCH", `/incidents/${encodeURIComponent(id)}/status`, { status });
export const fetchDemoState = () => request("GET", "/demo");
export const login = (name, password) => request("POST", "/auth/login", { name, password });
export const fetchMe = () => request("GET", "/auth/me");
export const demoAction = (path) => request("POST", `/demo/${path}`);
