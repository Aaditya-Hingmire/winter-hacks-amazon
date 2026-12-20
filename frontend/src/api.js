// Thin wrapper around the backend. Same routes locally (FastAPI) and on AWS (API Gateway).
const BASE = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

async function call(method, path, body) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = data.error || data.detail || `Request failed (${res.status})`;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

export const api = {
  sample: () => call("GET", "/sample"),
  eventId: () => call("GET", "/event-id"),
  parseRules: (text, guests, hall) => call("POST", "/parse-rules", { text, guests, hall }),
  solve: (payload) => call("POST", "/solve", payload),
  explain: (payload) => call("POST", "/explain", payload),
  warmth: (hall, scenario = {}) => call("POST", "/warmth", { hall, step: 1, ...scenario }),
  // Control room: {event_id, text} or {event_id, events: [...]}. Re-seats with minimal change.
  liveEvent: (payload) => call("POST", "/live-event", payload),
  history: (eventId) => call("GET", `/plans/${encodeURIComponent(eventId)}/history`),
};
