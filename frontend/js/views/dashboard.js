// Dashboard: record counts, follow-up lists and duplicate registrations.
import { getJson } from "../api.js";
import { $, escapeHtml } from "../core/dom.js";
import { state } from "../core/state.js";

const FOLLOW_UP_ITEMS = [
  ["data_check", "ต้องตรวจสอบข้อมูล", "บันทึกไว้ว่ายังไม่ได้ตรวจสอบ"],
  ["photographed", "ต้องถ่ายภาพ", "บันทึกไว้ว่ายังไม่ได้ถ่ายภาพ"],
  ["antique", "ต้องลงระบบ Antique", "บันทึกไว้ว่ายังไม่ได้ลงระบบ"],
  ["storage", "ต้องส่งขึ้นห้องคลัง", "บันทึกไว้ว่ายังไม่ได้ส่งขึ้นห้องคลัง"],
];
const UNSPECIFIED = "ไม่ระบุ";

function percentOf(value, total) {
  if (!total) return "0%";
  return `${Math.round((value / total) * 100).toLocaleString()}%`;
}

function renderBar(item, max) {
  const width = (item.count / max) * 100;
  return `<div class="bar-row">
    <span class="bar-label" title="${escapeHtml(item.label)}">${escapeHtml(item.label)}</span>
    <span class="bar-track"><span class="bar-fill" style="width:${width}%"></span></span>
    <strong>${item.count.toLocaleString()}</strong>
  </div>`;
}

// Records with no status at all would dwarf every other bar, so they are a line of text instead.
function renderBars(target, items, { unspecifiedNote = false } = {}) {
  const shown = unspecifiedNote ? items.filter((item) => item.label !== UNSPECIFIED) : items;
  const unspecified = unspecifiedNote ? items.find((item) => item.label === UNSPECIFIED)?.count || 0 : 0;
  const max = Math.max(...shown.map((item) => item.count), 1);
  const note = unspecified
    ? `<p class="muted bar-note">ไม่มีข้อมูลสถานะ ${unspecified.toLocaleString()} ระเบียน</p>`
    : "";
  $(target).innerHTML = (shown.map((item) => renderBar(item, max)).join("")
    || `<p class="muted">ยังไม่มีข้อมูล</p>`) + note;
}

function renderMetric(label, value, note = "") {
  if (label === "ทะเบียนที่ซ้ำทั้งหมด") {
    return `<button id="toggle-duplicates" class="metric metric-button dashboard-metric" type="button" aria-expanded="false">
      <span class="label">${label}</span>
      <span class="number">${value.toLocaleString()}</span>
      <span class="metric-action">กดเพื่อดูรายการที่ซ้ำ</span>
    </button>`;
  }
  return `<article class="metric dashboard-metric">
    <span class="label">${label}</span>
    <span class="number">${value.toLocaleString()}</span>
    <span class="dashboard-metric-note">${escapeHtml(note)}</span>
  </article>`;
}

function renderSourceTable(items, total) {
  const target = $("#dashboard-source-table");
  target.innerHTML = items.length
    ? items.slice(0, 12).map((item) => `<tr>
      <td title="${escapeHtml(item.label)}"><button class="record-link" type="button" ${
        item.id ? `data-open-source="${item.id}"` : `data-open-sheet="${escapeHtml(item.label)}"`}>${escapeHtml(item.label)}</button></td>
      <td>${item.count.toLocaleString()}</td>
      <td><span class="table-progress"><span style="width:${percentOf(item.count, total)}"></span></span>${percentOf(item.count, total)}</td>
    </tr>`).join("")
    : `<tr><td colspan="3" class="muted">ยังไม่มีข้อมูล</td></tr>`;
}

export function createDashboardController({ navigate, bindRecordLinks, loadRecords }) {
  function filterParams() {
    const params = new URLSearchParams();
    const sourceId = $("#dashboard-source-filter").value;
    const sourceSheet = $("#dashboard-sheet-filter").value;
    if (sourceId) params.set("source_id", sourceId);
    if (sourceSheet) params.set("source_sheet", sourceSheet);
    return params;
  }

  async function loadFilterSources() {
    if (state.dashboardSources.length) return;
    const catalog = await getJson("/api/catalog");
    state.dashboardSources = catalog.sources;
    const sourceSelect = $("#dashboard-source-filter");
    const selectedSource = sourceSelect.value;
    sourceSelect.innerHTML = `<option value="">ทุกแหล่งข้อมูล</option>${catalog.sources
      .map((source) => `<option value="${source.id}">${escapeHtml(source.name)} (${source.record_count.toLocaleString()})</option>`)
      .join("")}`;
    sourceSelect.value = [...sourceSelect.options].some(
      (option) => option.value === selectedSource,
    ) ? selectedSource : "";
  }

  async function updateSheetOptions() {
    const sourceId = $("#dashboard-source-filter").value;
    const sheetSelect = $("#dashboard-sheet-filter");
    const selectedSheet = sheetSelect.value;
    if (!sourceId) {
      sheetSelect.innerHTML = `<option value="">ทุกชีต</option>`;
      sheetSelect.disabled = true;
      return;
    }
    sheetSelect.innerHTML = `<option value="">กำลังโหลดชีต…</option>`;
    sheetSelect.disabled = true;
    let sheets = state.dashboardSheetsBySource.get(sourceId);
    if (!sheets) {
      const source = state.dashboardSources.find((item) => String(item.id) === sourceId);
      const configuredSheets = (source?.configured_sheets || []).map((item) => item.name);
      const sourceDashboard = await getJson(`/api/dashboard?source_id=${encodeURIComponent(sourceId)}`);
      sheets = [...new Set([
        ...configuredSheets,
        ...sourceDashboard.by_source_sheet.map((item) => item.label),
      ])].sort((left, right) => left.localeCompare(right, "th"));
      state.dashboardSheetsBySource.set(sourceId, sheets);
    }
    sheetSelect.innerHTML = `<option value="">ทุกชีต</option>${sheets
      .map((sheet) => `<option value="${escapeHtml(sheet)}">${escapeHtml(sheet)}</option>`)
      .join("")}`;
    sheetSelect.disabled = false;
    sheetSelect.value = sheets.includes(selectedSheet) ? selectedSheet : "";
  }

  function scopeLabel() {
    const sourceSelect = $("#dashboard-source-filter");
    const sheetSelect = $("#dashboard-sheet-filter");
    const scope = [];
    if (sourceSelect.value) scope.push(sourceSelect.selectedOptions[0].text);
    if (sheetSelect.value) scope.push(sheetSelect.value);
    return scope.length ? ` · ${scope.join(" / ")}` : " · ทุกข้อมูล";
  }

  async function openFollowUpInExplorer(attention) {
    const sourceSelect = $("#dashboard-source-filter");
    const sheetSelect = $("#dashboard-sheet-filter");
    const [, label] = FOLLOW_UP_ITEMS.find(([key]) => key === attention);
    state.explorerSourceId = sourceSelect.value;
    state.explorerAttention = attention;
    state.explorerContextLabel = `ติดตามงาน: ${label}`;
    if (sourceSelect.value) state.explorerContextLabel += ` · ${sourceSelect.selectedOptions[0].text}`;
    if (sheetSelect.value) {
      $("#sheet-filter").value = sheetSelect.value;
      state.explorerContextLabel += ` / ${sheetSelect.value}`;
    }
    state.page = 1;
    await navigate("explorer");
    await loadRecords();
  }

  async function openOverdueLoans() {
    state.explorerSourceId = "";
    state.explorerAttention = "";
    state.explorerContextLabel = "";
    $("#search-form").reset();
    $("#movement-filter").value = "overdue";
    state.page = 1;
    await navigate("explorer");
    await loadRecords();
  }

  function renderFollowUp(data, loans) {
    const cards = FOLLOW_UP_ITEMS.map(([key, label, description]) => {
      const count = data.follow_up?.[key] || 0;
      return `<button class="follow-up-card" type="button" data-follow-up="${key}">
        <span class="follow-up-label">${label}</span>
        <strong>${count.toLocaleString()}</strong>
        <span class="follow-up-description">${description}</span>
        <span class="follow-up-action">ดูระเบียน →</span>
      </button>`;
    });
    cards.forEach((card, index) => {
      const [key] = FOLLOW_UP_ITEMS[index];
      const unrecorded = data.follow_up_unrecorded?.[key] || 0;
      if (unrecorded) {
        cards[index] = card.replace(
          `<span class="follow-up-action">`,
          `<span class="follow-up-unrecorded">ไม่มีข้อมูลสถานะอีก ${unrecorded.toLocaleString()} ระเบียน</span><span class="follow-up-action">`,
        );
      }
    });
    cards.push(`<button class="follow-up-card follow-up-duplicates" type="button" data-follow-up="duplicates">
      <span class="follow-up-label">ทะเบียนที่ซ้ำ</span>
      <strong>${data.duplicate_registration_groups.toLocaleString()}</strong>
      <span class="follow-up-description">กลุ่มเลขทะเบียนที่ควรตรวจสอบ</span>
      <span class="follow-up-action">ดูรายการ →</span>
    </button>`);
    if (loans) {
      cards.push(`<button class="follow-up-card${loans.overdue ? " follow-up-overdue" : ""}" type="button" data-follow-up="overdue_loans">
        <span class="follow-up-label">ให้ยืมเกินกำหนดคืน</span>
        <strong>${loans.overdue.toLocaleString()}</strong>
        <span class="follow-up-description">จากที่ให้ยืมอยู่ ${loans.on_loan.toLocaleString()} ชิ้น (ทั้งระบบ)</span>
        <span class="follow-up-action">ดูระเบียน →</span>
      </button>`);
    }
    $("#follow-up-list").innerHTML = cards.join("");
    document.querySelectorAll("[data-follow-up]").forEach((button) => {
      button.onclick = () => {
        if (button.dataset.followUp === "duplicates") {
          $("#toggle-duplicates").click();
          return;
        }
        if (button.dataset.followUp === "overdue_loans") {
          openOverdueLoans();
          return;
        }
        openFollowUpInExplorer(button.dataset.followUp);
      };
    });
  }

  const DUPLICATE_PAGE_SIZE = 50;
  let duplicateOffset = 0;

  // Each record with its own name and where it was found, so staff can tell at a glance
  // whether the rows describe one object or several.
  function renderDuplicateGroup(group) {
    const records = group.records.map((record) => `<li>
      <button class="record-link" data-record-id="${record.id}">${escapeHtml(record.title_description || "ไม่ระบุรายการ")}</button>
      <span class="muted"> — ${escapeHtml([record.source_name, record.source_sheet].filter(Boolean).join(" / "))} · แถว ${record.source_row_number ?? "-"}</span>
    </li>`).join("");
    return `<tr><td>${escapeHtml(group.registration_no)}</td><td>${group.count.toLocaleString()}</td><td><ul class="duplicate-records">${records}</ul></td></tr>`;
  }

  async function loadDuplicateGroups() {
    $("#duplicate-groups").innerHTML = `<p class="muted">กำลังค้นหารายการที่ซ้ำ…</p>`;
    const params = filterParams();
    params.set("limit", String(DUPLICATE_PAGE_SIZE));
    params.set("offset", String(duplicateOffset));
    const wanted = $("#duplicate-q").value.trim();
    if (wanted) params.set("q", wanted);
    const duplicates = await getJson(`/api/duplicates?${params}`);
    const total = duplicates.total_groups;
    const first = total ? duplicateOffset + 1 : 0;
    const last = duplicateOffset + duplicates.groups.length;
    const caption = `<p class="muted">${total ? `กลุ่มที่ ${first.toLocaleString()}–${last.toLocaleString()} จาก ${total.toLocaleString()} กลุ่ม เรียงจากกลุ่มที่มีระเบียนมากที่สุด` : ""}</p>`;
    const table = duplicates.groups.length
      ? `<div class="table-wrap"><table class="duplicate-table"><thead><tr><th>เลขทะเบียน</th><th>จำนวน</th><th>ระเบียนที่ต้องตรวจสอบ</th></tr></thead><tbody>${duplicates.groups.map(renderDuplicateGroup).join("")}</tbody></table></div>`
      : `<p class="muted">${wanted ? "ไม่พบเลขทะเบียนที่ซ้ำตามคำค้น" : "ไม่พบเลขทะเบียนที่ซ้ำกัน"}</p>`;
    $("#duplicate-groups").innerHTML = `${caption}${table}`;
    const pages = Math.max(1, Math.ceil(total / DUPLICATE_PAGE_SIZE));
    $("#duplicate-pagination").hidden = pages <= 1;
    $("#duplicate-page-label").textContent = `หน้า ${(Math.floor(duplicateOffset / DUPLICATE_PAGE_SIZE) + 1).toLocaleString()} จาก ${pages.toLocaleString()}`;
    $("#duplicate-previous").disabled = duplicateOffset === 0;
    $("#duplicate-next").disabled = last >= total;
    bindRecordLinks("#duplicate-groups [data-record-id]");
  }

  async function showDuplicatePage(offset) {
    duplicateOffset = Math.max(0, offset);
    await loadDuplicateGroups();
    $("#duplicate-panel").scrollIntoView({ block: "start" });
  }

  async function toggleDuplicateGroups() {
    const panel = $("#duplicate-panel");
    const button = $("#toggle-duplicates");
    const opening = panel.hidden;
    panel.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
    if (opening) {
      duplicateOffset = 0;
      await loadDuplicateGroups();
      panel.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  async function loadDashboard() {
    await loadFilterSources();
    const params = filterParams();
    const endpoint = params.size ? `/api/dashboard?${params}` : "/api/dashboard";
    const [data, loans] = await Promise.all([
      getJson(endpoint),
      getJson("/api/movement-summary").catch(() => null),
    ]);
    const metrics = [
      ["ระเบียนทั้งหมด", data.total_records, "ข้อมูลที่นำเข้าในระบบกลาง"],
      ["มีเลขทะเบียน", data.with_registration_no, `${percentOf(data.with_registration_no, data.total_records)} ของทั้งหมด`],
      ["มีรายละเอียดรายการ", data.with_description, `${percentOf(data.with_description, data.total_records)} ของทั้งหมด`],
      ["มีรูปภาพ", data.with_image_url, `${percentOf(data.with_image_url, data.total_records)} ของทั้งหมด`],
      ["ทะเบียนที่ซ้ำทั้งหมด", data.duplicate_registration_groups],
    ];
    $("#metrics").innerHTML = metrics.map(([label, value, note]) => renderMetric(label, value, note)).join("");
    $("#dashboard-status").textContent = `มีข้อมูล ${data.total_records.toLocaleString()} ระเบียน${scopeLabel()}`;
    // Across all sources, sheet names repeat ("Sheet1" in four files), so count by source;
    // within one source, its sheets are what tell the parts apart.
    const bySource = !$("#dashboard-source-filter").value;
    const groups = bySource ? data.by_source : data.by_source_sheet;
    $("#chart-sheets-title").textContent = bySource ? "จำนวนระเบียนตามแหล่งข้อมูล" : "จำนวนระเบียนตามชีต";
    $("#source-table-title").textContent = bySource ? "สรุปตามแหล่งข้อมูล" : "สรุปตามชีตต้นทาง";
    $("#source-table-heading").textContent = bySource ? "แหล่งข้อมูล" : "ชีตต้นทาง";
    renderBars("#chart-sheets", groups);
    renderBars("#chart-check", data.by_data_check, { unspecifiedNote: true });
    renderBars("#chart-photo", data.by_photo, { unspecifiedNote: true });
    renderBars("#chart-antique", data.by_antique, { unspecifiedNote: true });
    renderBars("#chart-storage", data.by_storage, { unspecifiedNote: true });
    renderSourceTable(groups, data.total_records);
    document.querySelectorAll("[data-open-source], [data-open-sheet]").forEach((button) => {
      button.onclick = () => openInExplorer(button.dataset.openSource || $("#dashboard-source-filter").value, button.dataset.openSheet || "");
    });
    renderFollowUp(data, loans);
    $("#duplicate-panel").hidden = true;
    $("#toggle-duplicates").onclick = toggleDuplicateGroups;
    $("#duplicate-search").onsubmit = (event) => {
      event.preventDefault();
      showDuplicatePage(0);
    };
    $("#duplicate-previous").onclick = () => showDuplicatePage(duplicateOffset - DUPLICATE_PAGE_SIZE);
    $("#duplicate-next").onclick = () => showDuplicatePage(duplicateOffset + DUPLICATE_PAGE_SIZE);
    $("#open-explorer").onclick = () => openInExplorer($("#dashboard-source-filter").value, $("#dashboard-sheet-filter").value);
  }

  // Open the search page on one source (and sheet), from the overview.
  async function openInExplorer(sourceId, sheet) {
    const source = state.dashboardSources.find((item) => String(item.id) === String(sourceId));
    $("#search-form").reset();
    state.explorerSourceId = sourceId || "";
    state.explorerAttention = "";
    state.explorerContextLabel = source ? `จากภาพรวม: ${source.name}` : "";
    if (sheet) {
      $("#sheet-filter").value = sheet;
      state.explorerContextLabel += `${state.explorerContextLabel ? " / " : "จากภาพรวม: "}${sheet}`;
    }
    state.page = 1;
    await navigate("explorer");
    await loadRecords();
  }

  function bindEvents() {
    $("#dashboard-source-filter").addEventListener("change", () => {
      updateSheetOptions().catch((error) => {
        $("#dashboard-status").textContent = `เกิดข้อผิดพลาด: ${error.message}`;
      });
    });
    $("#dashboard-filter-form").addEventListener("submit", (event) => {
      event.preventDefault();
      loadDashboard().catch((error) => {
        $("#dashboard-status").textContent = `เกิดข้อผิดพลาด: ${error.message}`;
      });
    });
    $("#dashboard-filter-reset").addEventListener("click", async () => {
      $("#dashboard-source-filter").value = "";
      await updateSheetOptions();
      await loadDashboard();
    });
  }

  return { bindEvents, loadDashboard };
}
