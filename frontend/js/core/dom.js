export const $ = (selector) => document.querySelector(selector);

export function escapeHtml(value) {
  return String(value ?? "").replace(
    /[&<>'"]/g,
    (char) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[
        char
      ],
  );
}

// Source names keep notes from setting the system up ("(Pilot)", "(ต้นแบบ)"); readers get the plain name.
const SETUP_NOTE = /\s*\((?:pilot|ต้นแบบ)\)\s*$/i;
// Sheet names a file gets by default ("Sheet1", "แผ่นงาน1") tell a reader nothing.
const GENERIC_SHEET = /^(?:sheet|แผ่นงาน)\s*\d*$/i;

export function sourceName(name) {
  return (name || "").replace(SETUP_NOTE, "").trim();
}

// Where a record came from, in words for people: "ห้องโลหะ 1 · C1-1 · แถว 12". Plain text: escape before use.
export function sourceLabel(name, sheet, row = null) {
  const plainName = sourceName(name);
  const plainSheet = (sheet || "").trim();
  let place;
  if (!plainSheet || GENERIC_SHEET.test(plainSheet)) place = plainName || "ไม่ระบุแหล่งข้อมูล";
  else place = plainName && !plainSheet.includes(plainName) ? `${plainName} · ${plainSheet}` : plainSheet;
  return row ? `${place} · แถว ${row}` : place;
}

export function compact(value, fallback = "ไม่ระบุ") {
  return value ? escapeHtml(value) : fallback;
}

export function badge(value) {
  return `<span class="badge${value ? "" : " empty"}">${compact(value)}</span>`;
}

export function renderMetric(label, value) {
  return `<article class="metric">
    <span class="label">${label}</span>
    <span class="number">${value.toLocaleString()}</span>
  </article>`;
}

// Show a status line under a form or list; an empty message clears it.
export function showMessage(selector, message = "", isError = false) {
  const target = $(selector);
  target.textContent = message;
  target.classList.toggle("error", isError);
}

// Disable a button and show progress text while work runs; returns a function that undoes it.
export function setBusy(button, busyText) {
  const originalText = button.textContent;
  button.disabled = true;
  button.textContent = busyText;
  return () => {
    button.disabled = false;
    button.textContent = originalText;
  };
}
