// Admin page shell: the signed-in account, sign-out, and loading the page's panels.
import { adminFetch, getJson, sessionCan } from "../api.js";
import { $, escapeHtml, showMessage } from "../core/dom.js";
import { addPasswordToggles } from "../core/password-toggle.js";

// The status line at the top of the admin page; record edits report here too.
export function showAdminMessage(text, isError) {
  showMessage("#admin-message", text, isError);
}

export function createAdminPageController({ adminRecords, googleSources, imageIntake, loadAudit, users }) {
  // A record to open in the editor once the page has loaded (from "แก้ไขระเบียนนี้" on a detail page).
  let pendingEdit = null;
  async function loadSheetOptions() {
    const select = $("#admin-sheet-filter");
    const selected = select.value;
    const data = await getJson("/api/dashboard");
    select.innerHTML = `<option value="">ทุกชีต</option>${data.by_source_sheet.map((item) => `<option value="${escapeHtml(item.label)}">${escapeHtml(item.label)} (${item.count.toLocaleString()})</option>`).join("")}`;
    select.value = [...select.options].some((option) => option.value === selected) ? selected : "";
  }

  let currentSession = {};

  async function loadAdmin() {
    const session = await getJson("/api/admin/session");
    currentSession = session;
    $("#admin-content").hidden = !session.authenticated;
    if (!session.authenticated) {
      window.dispatchEvent(new Event("session-ended"));
      return;
    }
    const isAdmin = sessionCan(session, "admin");
    const { user } = session;
    $("#admin-account-label").innerHTML =
      `เข้าสู่ระบบเป็น <strong>${escapeHtml(user.display_name)}</strong> (${escapeHtml(user.username)}) · ${escapeHtml(user.role_label)}`;
    $("#admin-only").hidden = !isAdmin;
    // For anyone else this page only holds their own account.
    $("#admin-heading").textContent = isAdmin ? "จัดการข้อมูล" : "บัญชีของฉัน";
    $("#admin-intro").hidden = !isAdmin;
    $("#admin-limited-note").hidden = isAdmin;
    // The shared password has no account, so it cannot be changed here.
    $("#admin-password-panel").hidden = user.username === "local-admin";
    showAdminMessage(
      session.shared_password_login && isAdmin
        ? "เข้าสู่ระบบด้วยรหัสผ่านร่วม: สร้างบัญชีผู้ดูแลของตัวเองในส่วน “บัญชีผู้ใช้” ด้านล่าง"
        : "",
      false,
    );
    if (!isAdmin) return;
    if (pendingEdit) {
      const recordId = pendingEdit;
      pendingEdit = null;
      await adminRecords.editFromDetail(recordId).catch((error) => showAdminMessage(error.message, true));
    } else {
      adminRecords.renderAdminEditor();
    }
    await loadSheetOptions();
    await Promise.all([
      adminRecords.loadAdminRecords(),
      loadAudit(),
      googleSources.load(),
      imageIntake.loadSources(),
      users.load(),
    ]);
  }

  function bindEvents() {
    addPasswordToggles($("#admin"));
    $("#admin-logout").addEventListener("click", async () => {
      await adminFetch("/api/admin/logout", { method: "POST", body: "{}" });
      // A fresh page drops everything this user had loaded.
      window.location.reload();
    });
    $("#admin-new-record").addEventListener("click", () => adminRecords.renderAdminEditor(null, { create: true }));
    $("#admin-search-form").addEventListener("submit", (event) => {
      event.preventDefault();
      $("#admin-records-panel").open = true;
      adminRecords.loadAdminRecords();
    });
    $("#admin-image-intake-source").addEventListener("change", () => imageIntake.renderSheets());
    $("#admin-image-intake-form").addEventListener("submit", (event) => imageIntake.upload(event));
    googleSources.bindEvents();
    users.bindEvents();
  }

  return {
    bindEvents,
    loadAdmin,
    currentUsername: () => currentSession.user?.username,
    editRecordNext: (recordId) => { pendingEdit = recordId; },
  };
}
