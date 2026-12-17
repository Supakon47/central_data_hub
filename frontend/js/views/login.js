// The sign-in screen. While nobody is signed in, the menu and every page stay hidden
// (base.css, body[data-session]) and nothing is loaded.
import { adminFetch, fetchAdminSession } from "../api.js";
import { $, showMessage } from "../core/dom.js";
import { addPasswordToggles } from "../core/password-toggle.js";

const showLoginMessage = (text, isError) => showMessage("#login-message", text, isError);

function showLogin(session, message = "") {
  document.body.dataset.session = "out";
  $("#login-form").hidden = !session.configured;
  $("#login-shared-note").hidden = !session.shared_password_login;
  if (session.configured) {
    showLoginMessage(message, Boolean(message));
    $("#login-username").focus();
  } else if (session.configured === false) {
    showLoginMessage("ผู้ดูแลยังไม่ได้ตั้ง ADMIN_SESSION_SECRET ในไฟล์ .env", true);
  } else {
    showLoginMessage("ติดต่อระบบไม่ได้ กรุณาลองโหลดหน้านี้ใหม่", true);
  }
}

// Show the pages if someone is signed in, otherwise the sign-in screen. Returns whether signed in.
export async function openSession() {
  const session = await fetchAdminSession();
  if (session.authenticated) {
    document.body.dataset.session = "in";
    // The shared first-run password acts as an administrator and has no account of its own.
    const user = session.user;
    document.body.dataset.role = user?.role || "admin";
    // Only administrators manage data; for everyone else the tab holds just their own account.
    const accountTab = $('.tab[data-view="admin"]');
    if (accountTab) accountTab.textContent = document.body.dataset.role === "admin" ? "จัดการข้อมูล" : "บัญชีของฉัน";
    $("#account-name").textContent = user
      ? `${user.display_name || user.username} · ${user.role_label}`
      : "รหัสผ่านร่วม · ผู้ดูแลระบบ";
    $("#account-box").hidden = false;
  } else {
    showLogin(session);
  }
  return Boolean(session.authenticated);
}

export function bindLoginEvents() {
  addPasswordToggles($("#login"));
  $("#header-logout").addEventListener("click", async () => {
    await adminFetch("/api/admin/logout", { method: "POST", body: "{}" }).catch(() => {});
    // A fresh page drops everything this user had loaded.
    window.location.reload();
  });
  $("#login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.target.querySelector("button[type='submit']");
    button.disabled = true;
    try {
      await adminFetch("/api/admin/login", {
        method: "POST",
        body: JSON.stringify({ username: $("#login-username").value.trim() || null, password: $("#login-password").value }),
      });
      // A fresh page, so nothing the previous user loaded is left behind; the address is kept.
      window.location.reload();
    } catch (error) {
      showLoginMessage(error.message, true);
      button.disabled = false;
    }
  });
  // api.js sends this when the server says the session is over (expired, or account closed).
  window.addEventListener("session-ended", async () => {
    if (document.body.dataset.session !== "in") return;
    const session = await fetchAdminSession();
    // A wrong current password is also a 401, so ask before hiding the page.
    if (session.authenticated || session.configured === undefined) return;
    showLogin(session, "การเข้าสู่ระบบสิ้นสุดแล้ว กรุณาเข้าสู่ระบบอีกครั้ง");
  });
}
