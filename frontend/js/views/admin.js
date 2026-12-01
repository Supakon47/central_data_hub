// Admin page shell: sign-in, sign-out, and loading the page's panels.
import { adminFetch, getJson, sessionCan } from "../api.js";
import { $, escapeHtml, showMessage } from "../core/dom.js";
import { addPasswordToggles } from "../core/password-toggle.js";

// The status line at the top of the admin page; record edits report here too.
export function showAdminMessage(text, isError) {
  showMessage("#admin-message", text, isError);
}

export function createAdminPageController({ adminRecords, googleSources, imageIntake, loadAudit, users }) {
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
    $("#admin-login").hidden = session.authenticated || !session.configured;
    $("#admin-content").hidden = !session.authenticated;
    $("#admin-shared-login-note").hidden = !session.shared_password_login;
    if (!session.configured) {
      showAdminMessage("ผู้ดูแลยังไม่ได้ตั้ง ADMIN_SESSION_SECRET ในไฟล์ .env", true);
      return;
    }
    if (!session.authenticated) {
      showAdminMessage("", false);
      return;
    }
    const isAdmin = sessionCan(session, "admin");
    const { user } = session;
    $("#admin-account-label").innerHTML =
      `เข้าสู่ระบบเป็น <strong>${escapeHtml(user.display_name)}</strong> (${escapeHtml(user.username)}) · ${escapeHtml(user.role_label)}`;
    $("#admin-only").hidden = !isAdmin;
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
    adminRecords.renderAdminEditor();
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
    $("#admin-login-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await adminFetch("/api/admin/login", {
          method: "POST",
          body: JSON.stringify({ username: $("#admin-username").value.trim() || null, password: $("#admin-password").value }),
        });
        $("#admin-password").value = "";
        await loadAdmin();
      } catch (error) {
        showAdminMessage(error.message, true);
      }
    });
    $("#admin-logout").addEventListener("click", async () => {
      await adminFetch("/api/admin/logout", { method: "POST", body: "{}" });
      await loadAdmin();
    });
    $("#admin-new-record").addEventListener("click", () => adminRecords.renderAdminEditor());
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

  return { bindEvents, loadAdmin, currentUsername: () => currentSession.user?.username };
}
