// Record detail: fields, images, storage location and possible duplicates.
import { adminFetch, fetchAdminSession, getJson, sessionCan } from "../api.js";
import { $, compact, escapeHtml, sourceLabel, sourceName } from "../core/dom.js";
import { state } from "../core/state.js";
import { bindMovementSection, describeMovement, renderMovementSection } from "./movements.js";

function renderFields(fields) {
  return fields
    .map(([label, value]) => `<dt>${label}</dt><dd>${compact(value)}</dd>`)
    .join("");
}

// Excel shows these when a cell holds a formula it could not work out, or a picture placed in the cell.
const EXCEL_ERROR = /^#(?:VALUE!|REF!|N\/A|DIV\/0!|NAME\?|NUM!|NULL!)$/;

function rawValue(value) {
  const text = String(value ?? "").trim();
  if (EXCEL_ERROR.test(text)) {
    return `<span class="muted" title="${escapeHtml(text)}">ภาพหรือสูตรในเซลล์ อ่านเป็นข้อความไม่ได้</span>`;
  }
  return compact(text, "");
}

// Columns whose names start with "_" are the system's own notes, not the source file's.
function renderRawDataRows(rawData) {
  return Object.entries(rawData || {})
    .filter(([key]) => !key.startsWith("_"))
    .map(([key, value]) => `<tr><th>${escapeHtml(key)}</th><td>${rawValue(value)}</td></tr>`)
    .join("");
}

function renderDuplicateCandidates(candidates) {
  if (!candidates?.length) {
    return `<p class="muted">ไม่พบเลขทะเบียนเดียวกันจากแหล่งอื่นในสำเนากลาง</p>`;
  }
  return `<ul>${candidates.map((item) => `<li>
    <button class="record-link" data-record-id="${item.id}">${compact(item.registration_no)}</button>
    — ${escapeHtml(sourceLabel(item.source_name, item.source_sheet, item.source_row_number))}
  </li>`).join("")}</ul>`;
}

function renderLinkedLocations(locations, isAdmin) {
  if (!locations?.length) {
    return `<p class="muted">ยังไม่มีตำแหน่งที่เจ้าหน้าที่อนุมัติการเชื่อม</p>`;
  }
  return `<ul class="linked-locations">${locations.map((item) => {
    const source = item.source || {};
    return `<li>
      <strong>${escapeHtml(item.location?.value || "ไม่ระบุตำแหน่ง")}</strong>
      <span>${escapeHtml(sourceLabel(source.source_name, source.source_sheet, source.source_row_number))}</span>
      ${item.note ? `<small>${escapeHtml(item.note)}</small>` : ""}
      ${isAdmin && item.review_id ? `<button class="small secondary" type="button" data-detail-review-undo="${item.review_id}">ยกเลิกการเชื่อม</button>` : ""}
    </li>`;
  }).join("")}</ul>`;
}

const PLACEMENT_NOTES = {
  pending: "มีเลขทะเบียนตรงกับบัญชีห้องคลัง แต่ยังไม่มีผู้ตรวจยืนยันคู่",
  conflict: "เลขทะเบียนนี้ถูกบันทึกไว้มากกว่า 1 ตำแหน่ง ต้องตรวจว่าอยู่ที่ใดจริง",
};

// Where the object is stored, and how sure that is (see services/placement.py).
function storageFields(record) {
  const placement = record.placement || { label: null, places: [] };
  const unique = (values) => [...new Set(values.filter(Boolean))].join("\n") || null;
  const note = placement.movement ? describeMovement(placement.movement) : PLACEMENT_NOTES[placement.status];
  return [
    ["สถานะที่เก็บ", placement.label && (note ? `${placement.label}: ${note}` : placement.label)],
    ["ห้องจัดเก็บ", unique(placement.places.map((item) => sourceName(item.room)))],
    ["ชั้นวาง", unique(placement.places.map((item) => item.position))],
  ];
}

function galleryImages(record) {
  if (record.images?.length) return record.images;
  return record.image_url ? [{ url: record.image_url, position: 1, origin: "legacy" }] : [];
}

function renderImagePane(record) {
  const images = galleryImages(record);
  if (!images.length) {
    const message = record.status_photographed
      ? "ระบุว่าถ่ายภาพแล้ว แต่ยังไม่มีภาพที่นำเข้าในคลังกลาง"
      : "ยังไม่มีภาพสำหรับระเบียนนี้";
    return `<section class="detail-media-pane image-unavailable"><p>${message}</p></section>`;
  }
  const primary = images[0];
  const thumbnails = images.map((image, index) => {
    const imageNumber = index + 1;
    return `<button class="detail-thumbnail${index === 0 ? " active" : ""}" type="button"
      data-detail-image-url="${escapeHtml(image.url)}"
      data-detail-image-alt="ภาพที่ ${imageNumber} ของ ${escapeHtml(record.registration_no || "ระเบียน")}">
      <img src="${escapeHtml(image.url)}" alt="" loading="lazy">
    </button>`;
  }).join("");
  return `<section class="detail-media-pane">
    <a id="detail-hero-link" class="detail-hero-link" href="${escapeHtml(primary.url)}" target="_blank" rel="noreferrer">
      <img id="detail-hero-image" src="${escapeHtml(primary.url)}" alt="ภาพที่ 1 ของ ${escapeHtml(record.registration_no || "ระเบียน")}">
    </a>
    ${images.length > 1 ? `<div class="detail-thumbnails" aria-label="เลือกรูปภาพ">${thumbnails}</div>` : ""}
    <p class="detail-image-caption">คลิกภาพเพื่อดูขนาดใหญ่ · ${images.length.toLocaleString()} รูป</p>
  </section>`;
}

const STATUS_BOXES = [
  ["status_data_check", "การตรวจสอบข้อมูล", ["ตรวจสอบแล้ว"]],
  ["status_photographed", "การถ่ายภาพ", ["ถ่ายภาพแล้ว"]],
  ["status_antique", "การลงระบบ Antique", ["ลงระบบแล้ว"]],
  ["status_storage", "การส่งขึ้นห้องคลัง", ["ส่งขึ้นห้องคลังแล้ว", "ส่งขึ้นห้องคลัง"]],
];

// Only the work steps the source wrote down; four "not recorded" boxes said nothing.
function renderStatusBoxes(record) {
  const boxes = STATUS_BOXES.filter(([field]) => (record[field] || "").trim()).map(([field, label, done]) => {
    const value = record[field].trim();
    return `<article class="detail-status ${done.includes(value) ? "complete" : "pending"}">
      <span>${label}</span><strong>${escapeHtml(value)}</strong>
    </article>`;
  });
  return boxes.length
    ? `<div class="detail-status-grid">${boxes.join("")}</div>`
    : `<p class="muted detail-status-none">ต้นทางไม่ได้บันทึกสถานะงานของระเบียนนี้</p>`;
}

// The picture pop-up: a large view over the page, so staff stay on the record.
const viewer = { images: [], index: 0, label: "", bound: false };

function showViewerImage(index) {
  const count = viewer.images.length;
  viewer.index = (index + count) % count;
  const { url } = viewer.images[viewer.index];
  $("#image-viewer-image").src = url;
  $("#image-viewer-image").alt = `ภาพที่ ${viewer.index + 1} ของ ${viewer.label}`;
  $("#image-viewer-open").href = url;
  $("#image-viewer-count").textContent = count > 1 ? `ภาพที่ ${viewer.index + 1} จาก ${count}` : "";
  document.querySelectorAll("[data-viewer-step]").forEach((button) => { button.hidden = count < 2; });
}

function bindViewer() {
  if (viewer.bound) return;
  viewer.bound = true;
  const dialog = $("#image-viewer");
  $("#image-viewer-close").addEventListener("click", () => dialog.close());
  // The browser's Back leaves the record; the pop-up must not stay over the next page.
  window.addEventListener("popstate", () => dialog.open && dialog.close());
  // A click on the dark area around the picture closes it, like most picture viewers.
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog || event.target.classList.contains("image-viewer-stage")) dialog.close();
  });
  dialog.addEventListener("keydown", (event) => {
    if (viewer.images.length < 2) return;
    if (event.key === "ArrowLeft") showViewerImage(viewer.index - 1);
    if (event.key === "ArrowRight") showViewerImage(viewer.index + 1);
  });
  document.querySelectorAll("[data-viewer-step]").forEach((button) => {
    button.addEventListener("click", () => showViewerImage(viewer.index + Number(button.dataset.viewerStep)));
  });
}

function openViewer(images, index, label) {
  bindViewer();
  Object.assign(viewer, { images, label });
  showViewerImage(index);
  $("#image-viewer").showModal();
}

function renderRecordNavigation(recordId) {
  const index = state.lastItems.findIndex((item) => String(item.id) === String(recordId));
  if (index < 0) return "";
  const previous = state.lastItems[index - 1];
  const next = state.lastItems[index + 1];
  return `<div class="detail-record-navigation">
    <button class="secondary" type="button" data-detail-record-id="${previous?.id ?? ""}" ${previous ? "" : "disabled"}>ก่อนหน้า</button>
    <span title="ลำดับในหน้าผลค้นหาที่เปิดมา">รายการที่ ${(index + 1).toLocaleString()} จาก ${state.lastItems.length.toLocaleString()}</span>
    <button type="button" data-detail-record-id="${next?.id ?? ""}" ${next ? "" : "disabled"}>ถัดไป</button>
  </div>`;
}

function renderSourceDetails(rawRows) {
  if (!rawRows) return "";
  return `<details class="source-details detail-section">
    <summary>ดูข้อมูลต้นทางที่นำเข้า</summary>
    <p class="muted">ข้อมูลนี้เก็บไว้เพื่อการตรวจสอบย้อนกลับจากชีตต้นทาง</p>
    <div class="table-wrap"><table class="raw-table"><tbody>${rawRows}</tbody></table></div>
  </details>`;
}

export function createDetailController({ bindRecordLinks, editRecord, pushRoute, setView }) {
  async function loadMovements(recordId, canRecord) {
    const target = $("#detail-movements");
    try {
      target.outerHTML = await renderMovementSection(recordId, canRecord);
      if (state.currentDetailId !== recordId) return;
      const section = $("#detail-content .movement-section");
      await bindMovementSection(section, recordId, () => loadDetail(recordId, false));
    } catch (error) {
      target.innerHTML = `<p class="warning-text">${escapeHtml(error.message)}</p>`;
    }
  }

  async function loadDetail(recordId, updateHistory = true) {
    if (updateHistory) pushRoute("detail", recordId);
    const [record, adminSession] = await Promise.all([
      getJson(`/api/records/${recordId}`),
      fetchAdminSession(),
    ]);
    state.currentDetailId = recordId;
    setView("detail");
    // A newly opened record starts at its number and name; Back lets the browser restore the list.
    if (updateHistory) window.scrollTo(0, 0);
    const fields = [
      ["เลขทะเบียนเดิม", record.previous_registration_no],
      ["รายการ", record.title_description],
      ["ขนาด", record.dimensions_text],
      ["ชนิด", record.material],
      ["อายุสมัย", record.period],
      ["ประวัติที่มา", record.provenance],
      ...storageFields(record),
    ];
    $("#detail-content").innerHTML = `<article class="detail-card">
      <div class="detail-layout">
        ${renderImagePane(record)}
        <section class="detail-info-pane">
          <p class="detail-accession">${compact(record.registration_no, "ไม่มีเลขทะเบียน")}</p>
          <h2>${compact(record.title_description, "ไม่ระบุรายการ")}</h2>
          <dl class="detail-grid">${renderFields(fields)}</dl>
          ${renderStatusBoxes(record)}
          <p class="detail-source">ที่มา: ${escapeHtml(sourceLabel(record.source_name, record.source_sheet, record.source_row_number))}</p>
          ${sessionCan(adminSession, "admin") ? `<button class="secondary small detail-edit" type="button" data-detail-edit="${record.id}">แก้ไขระเบียนนี้</button>` : ""}
          ${renderRecordNavigation(record.id)}
        </section>
      </div>
      <div class="detail-extras">
        <div id="detail-movements" class="detail-section"><p class="muted">กำลังโหลดประวัติการย้าย…</p></div>
        ${renderSourceDetails(renderRawDataRows(record.raw_data))}
        <div class="detail-section">
          <h3>ตำแหน่งจัดเก็บที่ยืนยันแล้ว</h3>
          <p class="muted">แสดงเฉพาะความสัมพันธ์ที่ผู้ดูแลอนุมัติจากหลักฐานต้นทาง ไม่ใช่การแก้ไข Excel ต้นฉบับ</p>
          ${renderLinkedLocations(record.linked_locations, sessionCan(adminSession, "reviewer"))}
        </div>
        <div class="detail-section">
          <h3>ระเบียนที่อาจซ้ำ</h3>
          <p class="muted">แสดงจากเลขทะเบียนเดียวกันเท่านั้น และไม่ยืนยันว่าเป็นข้อมูลชิ้นเดียวกัน</p>
          ${renderDuplicateCandidates(record.duplicate_candidates)}
        </div>
      </div>
    </article>`;
    bindRecordLinks("#detail-content [data-record-id]");
    $("#detail-content [data-detail-edit]")?.addEventListener("click", () => editRecord(record.id));
    loadMovements(recordId, sessionCan(adminSession, "reviewer"));
    document.querySelectorAll("#detail-content [data-detail-record-id]").forEach((button) => {
      button.addEventListener("click", () => {
        if (button.dataset.detailRecordId) loadDetail(button.dataset.detailRecordId);
      });
    });
    document.querySelectorAll("#detail-content [data-detail-review-undo]").forEach((button) => {
      button.addEventListener("click", async () => {
        if (!window.confirm("ยกเลิกการเชื่อมตำแหน่งนี้ใช่หรือไม่? คู่นี้จะกลับไปอยู่ในรายการรอตรวจ และไม่แก้ Excel ต้นทาง")) return;
        try {
          await adminFetch(`/api/admin/location-match-reviews/${button.dataset.detailReviewUndo}`, { method: "DELETE" });
          await loadDetail(recordId, false);
        } catch (error) {
          window.alert(error.message);
        }
      });
    });
    // The main picture opens the pop-up on whichever picture is showing.
    const images = galleryImages(record);
    let shown = 0;
    $("#detail-hero-link")?.addEventListener("click", (event) => {
      event.preventDefault();
      openViewer(images, shown, record.registration_no || "ระเบียนนี้");
    });
    document.querySelectorAll(".detail-thumbnail").forEach((button, index) => {
      button.addEventListener("click", () => {
        shown = index;
        $("#detail-hero-image").src = button.dataset.detailImageUrl;
        $("#detail-hero-image").alt = button.dataset.detailImageAlt;
        $("#detail-hero-link").href = button.dataset.detailImageUrl;
        document.querySelectorAll(".detail-thumbnail").forEach((item) =>
          item.classList.toggle("active", item === button),
        );
      });
    });
  }

  return { loadDetail };
}
