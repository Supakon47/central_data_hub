// Helpers for talking to the Central Data Hub API.

async function errorMessage(response, fallback) {
  const data = await response.json().catch(() => ({}));
  return data.detail || fallback;
}

// GET a public endpoint and return its JSON.
export async function getJson(url) {
  return (await fetch(url)).json();
}

// Call an endpoint that needs the admin session; throws with the server's message.
export async function adminFetch(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (!response.ok) throw new Error(await errorMessage(response, "ไม่สามารถทำรายการได้"));
  return response.json();
}

// POST a multipart form (file uploads); throws with the server's message.
export async function uploadForm(url, formData, failureMessage) {
  const response = await fetch(url, { method: "POST", body: formData });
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
