import { adminFetch } from "../api.js";
import { $, escapeHtml } from "../core/dom.js";

function entityLabel(type) {
  if (type === "data_source") return "แหล่งข้อมูล";
  if (type === "data_quality_issue") return "ประเด็นคุณภาพข้อมูล";
  if (type === "location_match_review") return "ผลตรวจการเชื่อมตำแหน่ง";
  if (type === "user") return "บัญชีผู้ใช้";
  return "ระเบียน";
}

// What was done, in words; the stored action names are for the log itself.
const ACTION_LABELS = {
  create: "เพิ่ม",
  update: "แก้ไข",
  delete: "ลบ",
  sync: "ดึงข้อมูลจากต้นทาง",
  configure: "ตั้งค่า",
  clear_central_data: "ล้างข้อมูลที่นำเข้า",
  delete_google_sheet_source: "ลบการเชื่อมต่อ Google Sheets",
  create_user: "สร้างบัญชี",
  update_user: "แก้ไขบัญชี",
  change_own_password: "เปลี่ยนรหัสผ่านของตัวเอง",
  reset_user_password: "ตั้งรหัสผ่านใหม่ให้ผู้ใช้",
  sync_image_bridge: "ดึงรูปภาพจากต้นทาง",
  upload_image: "อัปโหลดรูปภาพ",
  resolve_quality_issue: "ปิดประเด็น",
  reopen_quality_issue: "เปิดประเด็นอีกครั้ง",
  review_location_match: "ตรวจคู่ตำแหน่ง",
  undo_location_match: "ยกเลิกผลตรวจคู่",
};

export async function loadAuditLog() {
  const data = await adminFetch("/api/admin/audit");
  $("#audit-list").innerHTML =
    data.items
      .map(
        (item) =>
          `<div class="audit-item"><strong title="${escapeHtml(item.action)}">${escapeHtml(ACTION_LABELS[item.action] || item.action)}</strong> ${entityLabel(item.entity_type)} #${escapeHtml(item.entity_id)}<br><span class="muted">${new Date(item.created_at).toLocaleString("th-TH")} · โดย ${escapeHtml(item.actor)}</span></div>`,
      )
      .join("") || `<p class="muted">ยังไม่มีประวัติการแก้ไข</p>`;
}
