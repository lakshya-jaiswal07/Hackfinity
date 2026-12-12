// REST client. The API base can be overridden with ?api=http://host:8000
// (only needed when the dashboard is hosted somewhere other than the backend).

const params = new URLSearchParams(location.search);
const ORIGIN = (params.get("api") || location.origin).replace(/\/$/, "");
export const API_BASE = `${ORIGIN}/api/v1`;
export const WS_URL = `${ORIGIN.replace(/^http/, "ws")}/api/v1/ws`;

async function request(method, path, body) {
  const res = await fetch(API_BASE + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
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
export const demoAction = (path) => request("POST", `/demo/${path}`);
