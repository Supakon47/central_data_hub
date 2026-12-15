// Admin page: staff accounts (administrators only) and changing one's own password.
import { adminFetch } from "../api.js";
import { $, escapeHtml, setBusy, showMessage } from "../core/dom.js";

const ROLE_OPTIONS = [["reviewer", "ผู้ตรวจข้อมูล"], ["viewer", "ผู้ดูอย่างเดียว"], ["admin", "ผู้ดูแลระบบ"]];

const message = (text, isError) => showMessage("#admin-users-message", text, isError);

function formatDate(value) {
  return value ? new Date(value).toLocaleString("th-TH") : "ยังไม่เคย";
}

function renderUser(user, currentUsername) {
  const roleSelect = `<select data-user-role="${user.id}" aria-label="บทบาทของ ${escapeHtml(user.username)}">
    ${ROLE_OPTIONS.map(([value, label]) => `<option value="${value}"${value === user.role ? " selected" : ""}>${label}</option>`).join("")}
  </select>`;
  const self = user.username === currentUsername;
  const toggle = self
    ? `<span class="muted">บัญชีของคุณ</span>`
    : `<button class="small secondary" type="button" data-user-active="${user.id}" data-active="${user.is_active}">${user.is_active ? "ปิดบัญชี" : "เปิดบัญชี"}</button>`;
  return `<tr class="${user.is_active ? "" : "user-inactive"}">
    <td><strong>${escapeHtml(user.username)}</strong></td>
    <td>${escapeHtml(user.display_name)}</td>
    <td>${roleSelect}</td>
    <td>${user.is_active ? `<span class="badge">ใช้งาน</span>` : `<span class="badge empty">ปิดแล้ว</span>`}</td>
    <td>${formatDate(user.last_login_at)}</td>
    <td class="actions">${toggle}<button class="small secondary" type="button" data-user-password="${user.id}" data-username="${escapeHtml(user.username)}">ตั้งรหัสผ่านใหม่</button></td>
  </tr>`;
}

export function createUsersController({ loadAudit, currentUsername }) {
  async function load() {
    const data = await adminFetch("/api/admin/users");
    $("#admin-users-body").innerHTML = data.items.map((user) => renderUser(user, currentUsername())).join("")
      || `<tr><td colspan="6" class="muted">ยังไม่มีบัญชีผู้ใช้</td></tr>`;
    document.querySelectorAll("#admin-users-body [data-user-role]").forEach((select) => {
      // A role decides what the person may change, so ask first and put the old one back on "no".
      select.addEventListener("change", () => {
        const before = [...select.options].find((option) => option.defaultSelected);
        const username = select.closest("tr").querySelector("strong").textContent;
        const after = select.selectedOptions[0].textContent;
        const question = `เปลี่ยนบทบาทของ ${username} จาก “${before?.textContent || "-"}” เป็น “${after}” ใช่หรือไม่?`;
        if (window.confirm(question)) update(select.dataset.userRole, { role: select.value });
        else if (before) select.value = before.value;
      });
    });
    document.querySelectorAll("#admin-users-body [data-user-active]").forEach((button) => {
      button.addEventListener("click", () => {
        const activate = button.dataset.active !== "true";
        const question = activate ? "เปิดบัญชีนี้ให้ใช้งานอีกครั้งใช่หรือไม่?" : "ปิดบัญชีนี้ใช่หรือไม่? ผู้ใช้จะออกจากระบบทันที แต่ประวัติการทำงานยังอยู่";
        if (window.confirm(question)) update(button.dataset.userActive, { is_active: activate });
      });
    });
    document.querySelectorAll("#admin-users-body [data-user-password]").forEach((button) => {
      button.addEventListener("click", () => resetPassword(button));
    });
  }

  async function update(userId, changes) {
    try {
      await adminFetch(`/api/admin/users/${userId}`, { method: "PATCH", body: JSON.stringify(changes) });
      message("บันทึกการเปลี่ยนแปลงบัญชีแล้ว");
    } catch (error) {
      message(error.message, true);
    }
    await Promise.all([load(), loadAudit()]);
  }

  async function resetPassword(button) {
    const password = window.prompt(
      `ตั้งรหัสผ่านใหม่ให้ ${button.dataset.username} (อย่างน้อย 12 ตัวอักษร) แล้วแจ้งให้ผู้ใช้เปลี่ยนเองหลังเข้าสู่ระบบ`,
    );
    if (!password) return;
    try {
      await adminFetch(`/api/admin/users/${button.dataset.userPassword}/password`, {
        method: "POST",
        body: JSON.stringify({ password }),
      });
      message(`ตั้งรหัสผ่านใหม่ให้ ${button.dataset.username} แล้ว`);
      await loadAudit();
    } catch (error) {
      message(error.message, true);
    }
  }

  async function create(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    const restore = setBusy(form.querySelector("button[type='submit']"), "กำลังสร้าง…");
    try {
      const user = await adminFetch("/api/admin/users", { method: "POST", body: JSON.stringify(values) });
      message(`สร้างบัญชี ${user.username} (${user.role_label}) แล้ว แจ้งรหัสผ่านเริ่มต้นให้ผู้ใช้ และให้เปลี่ยนเองหลังเข้าสู่ระบบ`);
      form.reset();
      await Promise.all([load(), loadAudit()]);
    } catch (error) {
      message(error.message, true);
    } finally {
      restore();
    }
  }

  async function changeOwnPassword(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    try {
      await adminFetch("/api/admin/me/password", { method: "POST", body: JSON.stringify(values) });
      showMessage("#admin-password-message", "เปลี่ยนรหัสผ่านแล้ว");
      form.reset();
    } catch (error) {
      showMessage("#admin-password-message", error.message, true);
    }
  }

  function bindEvents() {
    $("#admin-user-form").addEventListener("submit", create);
    $("#admin-password-form").addEventListener("submit", changeOwnPassword);
  }

  return { bindEvents, load };
}
