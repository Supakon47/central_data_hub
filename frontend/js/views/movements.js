// Object moves: the history on the record page, and the move form used there and in the Explorer.
import { adminFetch, getJson } from "../api.js";
import { compact, escapeHtml, setBusy } from "../core/dom.js";

let optionsPromise;
// Statuses, rooms and which fields each status needs; fetched once per page load.
export function movementOptions() {
  optionsPromise ??= getJson("/api/movement-options").catch((error) => {
    optionsPromise = undefined;
    throw error;
  });
  return optionsPromise;
}

export function formatDate(value) {
  return value ? new Date(`${value}T00:00:00`).toLocaleDateString("th-TH", { dateStyle: "medium" }) : "";
}

const today = () => new Date().toLocaleDateString("en-CA");

// "ห้องโลหะ 1 · C1-1/7.2", or the exhibition / conservator / borrower.
export function movementPlace(move) {
  return [move.room, move.position].filter(Boolean).join(" · ") || move.place_text || "";
}

function renderEntry(move, canRecord) {
  const due = move.due_date
    ? `<span class="${move.overdue ? "movement-overdue" : ""}">กำหนดคืน ${formatDate(move.due_date)}${move.overdue ? " (เกินกำหนด)" : ""}</span>`
    : "";
  const cancelled = move.cancelled
    ? `<p class="movement-cancelled-note">ยกเลิกโดย ${escapeHtml(move.cancelled_by)}: ${escapeHtml(move.cancel_reason)}</p>`
    : "";
  // Cancelling asks for a reason in place; the entry stays in the history.
  const cancel = canRecord && !move.cancelled
    ? `<button class="small secondary" type="button" data-movement-cancel="${move.id}">ยกเลิกรายการนี้</button>
      <form class="movement-cancel-form" data-movement-cancel-form="${move.id}" hidden>
        <label>เหตุผลที่ยกเลิก<input name="reason" required maxlength="2000" placeholder="เช่น บันทึกผิดชิ้น หรือบันทึกซ้ำ" /></label>
        <button class="small" type="submit">ยืนยันการยกเลิก</button>
        <button class="small secondary" type="button" data-movement-cancel-close>ไม่ยกเลิก</button>
        <span class="admin-message" role="status"></span>
      </form>`
    : "";
  return `<li class="movement-entry${move.cancelled ? " cancelled" : ""}">
    <div class="movement-head">
      <time>${formatDate(move.moved_at)}</time>
      <span class="movement-status movement-${escapeHtml(move.status)}">${escapeHtml(move.label)}</span>
      <strong>${escapeHtml(movementPlace(move))}</strong>
      ${due}
    </div>
    <p class="muted">บันทึกโดย ${escapeHtml(move.recorded_by)}${move.document_ref ? ` · เอกสาร ${escapeHtml(move.document_ref)}` : ""}</p>
    ${move.note ? `<p>${escapeHtml(move.note)}</p>` : ""}
    ${cancelled}
    ${cancel}
  </li>`;
}

// The move form's fields; `id` keeps two forms on one page apart.
export function renderMovementForm(options, { id = "movement", submitLabel = "บันทึกการย้าย" } = {}) {
  const statuses = options.statuses
    .map((item) => `<option value="${escapeHtml(item.value)}">${escapeHtml(item.label)}</option>`)
    .join("");
  const rooms = options.rooms
    .map((room) => `<option value="${room.value}">${escapeHtml(room.label)}</option>`)
    .join("");
  return `<form id="${id}-form" class="movement-form">
      <label>ย้ายไปที่ / สถานะ<select name="status" required>${statuses}</select></label>
      <label data-movement-field="room">ห้องคลัง<select name="room_id"><option value="">เลือกห้อง</option>${rooms}</select></label>
      <label data-movement-field="room">ตำแหน่ง (รหัสชั้นหรือตู้)
        <input name="position" list="${id}-positions" autocomplete="off" placeholder="เลือกหรือพิมพ์ เช่น C1-1/7.2" />
        <datalist id="${id}-positions"></datalist>
      </label>
      <label data-movement-field="place_text"><span data-place-text-label>สถานที่</span><input name="place_text" maxlength="500" /></label>
      <label data-movement-field="due_date">วันกำหนดคืน<input name="due_date" type="date" /></label>
      <label>วันที่ย้าย<input name="moved_at" type="date" required max="${today()}" value="${today()}" /></label>
      <label>เลขที่เอกสาร (ถ้ามี)<input name="document_ref" maxlength="255" placeholder="เช่น เลขใบย้าย หรือเลขหนังสือยืม" /></label>
      <label class="movement-note">เหตุผล / หมายเหตุ<textarea name="note" rows="2" maxlength="2000"></textarea></label>
      <div class="movement-actions">
        <button type="submit">${escapeHtml(submitLabel)}</button>
        <span class="admin-message" data-movement-message role="status"></span>
      </div>
    </form>`;
}

function setFormMessage(form, message = "", isError = false) {
  const target = form.querySelector("[data-movement-message], .admin-message");
  target.textContent = message;
  target.classList.toggle("error", isError);
}

// Show the fields the chosen status needs, load positions for the chosen room,
// and hand the filled values to `save` (which throws to show an error).
export async function bindMovementForm(form, save) {
  const options = await movementOptions();
  const byStatus = Object.fromEntries(options.statuses.map((item) => [item.value, item]));

  function showFieldsFor(status) {
    const { requires = [], place_text_label: placeLabel } = byStatus[status] || {};
    form.querySelectorAll("[data-movement-field]").forEach((label) => {
      const needed = requires.includes(label.dataset.movementField);
      label.hidden = !needed;
      label.querySelectorAll("input, select").forEach((field) => {
        field.required = needed;
      });
    });
    form.querySelector("[data-place-text-label]").textContent = placeLabel || "สถานที่";
  }

  form.status.addEventListener("change", () => showFieldsFor(form.status.value));
  showFieldsFor(form.status.value);

  form.room_id.addEventListener("change", async () => {
    const list = form.querySelector("datalist");
    list.innerHTML = "";
    if (!form.room_id.value) return;
    const data = await getJson(`/api/rooms/${form.room_id.value}/positions`);
    list.innerHTML = data.positions.map((position) => `<option value="${escapeHtml(position)}"></option>`).join("");
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(
      [...new FormData(form)].filter(([name, value]) => value !== "" && !form.elements[name].closest("[hidden]")),
    );
    if (values.room_id) values.room_id = Number(values.room_id);
    const restore = setBusy(form.querySelector("button[type='submit']"), "กำลังบันทึก…");
    setFormMessage(form);
    try {
      await save(values);
    } catch (error) {
      setFormMessage(form, error.message, true);
    } finally {
      restore();
    }
  });
}

// The whole section; `history` comes from /api/records/{id}/movements.
export async function renderMovementSection(recordId, canRecord) {
  const [history, options] = await Promise.all([
    getJson(`/api/records/${recordId}/movements`),
    canRecord ? movementOptions() : Promise.resolve(null),
  ]);
  const items = [...history.items].reverse();
  const warning = history.source_differs
    ? `<p class="admin-notice">ตำแหน่งในบัญชีห้องคลังที่นำเข้าล่าสุดไม่ตรงกับการย้ายครั้งล่าสุด กรุณาตรวจว่าวัตถุอยู่ที่ใดจริง</p>`
    : "";
  const form = options
    ? `<details class="movement-form-panel" id="movement-form-panel">
        <summary>บันทึกการย้าย</summary>
        ${renderMovementForm(options)}
      </details>`
    : "";
  return `<div class="detail-section movement-section">
    <h3>ประวัติการย้าย</h3>
    <p class="muted">ที่อยู่ปัจจุบันมาจากการย้ายครั้งล่าสุด ถ้ายังไม่เคยบันทึก ใช้ตำแหน่งตามบัญชีห้องคลังเป็นจุดตั้งต้น ประวัติไม่ถูกลบ รายการที่ผิดให้ยกเลิกพร้อมเหตุผล</p>
    ${warning}
    ${items.length
      ? `<ol class="movement-timeline">${items.map((move) => renderEntry(move, canRecord)).join("")}</ol>`
      : `<p class="muted">ยังไม่มีการบันทึกการย้าย</p>`}
    ${form}
  </div>`;
}

export async function bindMovementSection(root, recordId, reload) {
  root.querySelectorAll("[data-movement-cancel]").forEach((button) => {
    const cancelForm = root.querySelector(`[data-movement-cancel-form="${button.dataset.movementCancel}"]`);
    button.addEventListener("click", () => {
      button.hidden = true;
      cancelForm.hidden = false;
      cancelForm.reason.focus();
    });
    cancelForm.querySelector("[data-movement-cancel-close]").addEventListener("click", () => {
      cancelForm.hidden = true;
      cancelForm.reset();
      setFormMessage(cancelForm);
      button.hidden = false;
    });
    cancelForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const reason = cancelForm.reason.value.trim();
      if (!reason) {
        setFormMessage(cancelForm, "กรุณาระบุเหตุผลที่ยกเลิก", true);
        return;
      }
      const restore = setBusy(cancelForm.querySelector("button[type='submit']"), "กำลังยกเลิก…");
      try {
        await adminFetch(`/api/movements/${button.dataset.movementCancel}/cancel`, {
          method: "POST",
          body: JSON.stringify({ reason }),
        });
        await reload();
      } catch (error) {
        setFormMessage(cancelForm, error.message, true);
        restore();
      }
    });
  });

  const form = root.querySelector("#movement-form");
  if (!form) return;
  await bindMovementForm(form, async (values) => {
    await adminFetch(`/api/records/${recordId}/movements`, { method: "POST", body: JSON.stringify(values) });
    await reload();
  });
}

export function describeMovement(movement) {
  if (!movement) return "";
  const place = movement.place_text ? ` — ${movement.place_text}` : "";
  const due = movement.due_date ? ` (กำหนดคืน ${formatDate(movement.due_date)}${movement.overdue ? " เกินกำหนด" : ""})` : "";
  return `${compact(movement.label, "")}${place}${due}`;
}
