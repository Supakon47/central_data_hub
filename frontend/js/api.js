// Helpers for talking to the Central Data Hub API.

async function errorMessage(response, fallback) {
  const data = await response.json().catch(() => ({}));
  return data.detail || fallback;
}

// fetch(), but tells the page when the server no longer accepts the session (see views/login.js).
export async function request(url, options) {
  const response = await fetch(url, options);
  if (response.status === 401) window.dispatchEvent(new Event("session-ended"));
  return response;
}

// GET an endpoint and return its JSON.
export async function getJson(url) {
  const response = await request(url);
  if (response.status === 401) throw new Error(await errorMessage(response, "ต้องเข้าสู่ระบบ"));
  return response.json();
}

// Call an endpoint with a JSON body; throws with the server's message.
export async function adminFetch(url, options = {}) {
  const response = await request(url, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (!response.ok) throw new Error(await errorMessage(response, "ไม่สามารถทำรายการได้"));
  return response.json();
}

// POST a multipart form (file uploads); throws with the server's message.
export async function uploadForm(url, formData, failureMessage) {
  const response = await request(url, { method: "POST", body: formData });
  if (!response.ok) throw new Error(await errorMessage(response, failureMessage));
  return response.json();
}

// The admin session: { configured, authenticated, user: { username, role, ... } }; {} when it cannot be read.
export async function fetchAdminSession() {
  return fetch("/api/admin/session")
    .then((response) => (response.ok ? response.json() : {}))
    .catch(() => ({}));
}

const ROLE_RANK = { viewer: 0, reviewer: 1, admin: 2 };

// Whether the signed-in account has at least this role ("viewer", "reviewer" or "admin").
export function sessionCan(session, role) {
  const current = session?.user?.role;
  return current !== undefined && ROLE_RANK[current] >= ROLE_RANK[role];
}
