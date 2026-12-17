// Data quality (import issues, reports, saved reviews) and the pair review page.
import { adminFetch, fetchAdminSession, request, sessionCan } from "../api.js";
import { $, compact, escapeHtml, renderMetric, setBusy, sourceLabel, sourceName } from "../core/dom.js";

function renderSelectOptions(items, selectedValue = "") {
  return items
    .map(
      (item) =>
        `<option value="${item.id}"${String(item.id) === String(selectedValue) ? " selected" : ""}>${escapeHtml(sourceName(item.name))}</option>`,
    )
    .join("");
}

// Location pairs ticked for one bulk decision, as "objectId:locationId". Kept across pages,
// filters and tabs, and in sessionStorage so a reload of this browser tab keeps them too.
const BULK_REVIEW_LIMIT = 200; // schemas.LocationMatchBulkReview.pairs max_length
// Ticked pairs live only in memory for the current filter: a reload or a new filter starts
// empty, so a large selection made earlier can never ride along with a few new ticks.
const selectedMatches = new Set();
try {
  // Older builds kept the selection across reloads; drop what they left behind.
  window.sessionStorage.removeItem("central-data-hub:selected-location-pairs");
} catch {
  // Storage can be blocked; nothing was saved then either.
}

export function createQualityController({ bindRecordLinks, loadAudit, loadCatalog }) {
  // A small picture of a record for judging a pair; opens full size in a new tab.
  function pairPicture(record) {
    if (!record.image_url) return `<span class="pair-picture pair-picture-empty">ไม่มีภาพ</span>`;
    const url = escapeHtml(record.image_url);
    return `<a class="pair-picture" href="${url}" target="_blank" rel="noopener" title="เปิดภาพขนาดเต็ม">
      <img src="${url}" alt="ภาพของ ${escapeHtml(record.registration_no || "ระเบียนนี้")}" loading="lazy"></a>`;
  }

  function renderLocationRecord(record, location = null) {
    const source = sourceLabel(record.source_name, record.source_sheet);
    return `<button class="record-link" data-record-id="${record.id}">${compact(record.registration_no, `ระเบียน #${record.id}`)}</button>
      <br><strong>${compact(record.title_description, "ไม่ระบุรายการ")}</strong>
      ${location?.value ? `<br><span class="location-value">${escapeHtml(location.value)}</span>` : ""}
      <br><span class="muted clamp">${escapeHtml(source)}</span>`;
  }

  function renderLocationMatch(candidate, isAdmin) {
    const kind = candidate.piece
      ? `<span class="badge piece-badge" title="เลขในห้องคลังเป็นเลขชิ้นส่วน (/n หรือ (n)) ของเลขในทะเบียน">ชิ้นส่วนของชุด</span>`
      : `<span class="badge">เลขทะเบียนตรงกัน</span>`;
    const evidence = {
      agree: `<span class="badge evidence-agree">ชื่อตรงกัน</span>`,
      category: `<span class="badge evidence-category" title="ฝั่งหนึ่งใช้ชื่อหมวด เช่น “เงินโบราณ” และอีกฝั่งมีคำของหมวดนั้น ควรเปิดดูรายละเอียดก่อนอนุมัติ">ชื่อหมวดกว้าง</span>`,
      no_title: `<span class="badge evidence-no-title" title="ฝั่งใดฝั่งหนึ่งไม่มีชื่อวัตถุ จึงยืนยันได้จากเลขทะเบียนอย่างเดียว">ไม่มีชื่อให้เทียบ</span>`,
      differ: `<span class="quality-severity warning">ชื่อวัตถุไม่ตรงกัน</span>`,
    }[candidate.evidence] || "";
    const caution = `${kind} ${evidence}`;
    const actions = isAdmin
      ? `<div class="location-match-actions">
          <button class="small" data-location-match-approve="${candidate.object_record.id}:${candidate.location_record.id}">อนุมัติการเชื่อม</button>
          <button class="small secondary" data-location-match-reject="${candidate.object_record.id}:${candidate.location_record.id}">ไม่ใช่รายการเดียวกัน</button>
        </div>`
      : `<span class="muted">บัญชีนี้ดูได้อย่างเดียว บันทึกผลตรวจไม่ได้</span>`;
    const pair = `${candidate.object_record.id}:${candidate.location_record.id}`;
    const checked = selectedMatches.has(pair) ? " checked" : "";
    const select = isAdmin
      ? `<input type="checkbox" data-match-pair="${pair}"${checked} aria-label="เลือกคู่ ${escapeHtml(candidate.registration_no)}">`
      : "";
    return `<tr>
      <td class="match-select-column">${select}</td>
      <td class="match-number"><strong>${escapeHtml(candidate.registration_no)}</strong></td>
      <td data-label="ข้อมูลวัตถุ"><div class="pair-side">${pairPicture(candidate.object_record)}<div>${renderLocationRecord(candidate.object_record)}</div></div></td>
      <td data-label="ตำแหน่งที่เสนอ"><div class="pair-side">${pairPicture(candidate.location_record)}<div>${renderLocationRecord(candidate.location_record, candidate.location_record.location)}</div></div></td>
      <td class="match-evidence">${caution}</td>
      <td class="match-actions-cell">${actions}</td>
    </tr>`;
  }

  function renderReportRow(source, startYear) {
    const n = (value) => Number(value || 0).toLocaleString();
    const percent = (part, whole) => (whole ? ` (${Math.round((part / whole) * 100)}%)` : "");
    const years = source.unmatched_by_year;
    return `<tr>
      <td><strong>${escapeHtml(sourceName(source.source_name) || `แหล่ง #${source.source_id}`)}</strong></td>
      <td>${n(source.rows)}${source.missing_location ? `<br><span class="muted">ไม่มีตำแหน่ง ${n(source.missing_location)}</span>` : ""}</td>
      <td>${n(source.with_key)}</td>
      <td>${n(source.missing_registration + source.placeholder_registration)}
        <br><span class="muted">ว่าง ${n(source.missing_registration)} · ชั่วคราว ${n(source.placeholder_registration)}</span></td>
      <td><strong>${n(source.matched)}</strong>${percent(source.matched, source.with_key)}</td>
      <td>${n(source.unmatched)}
        <br><span class="muted">ก่อนปี ${startYear} ${n(years.before_register)} · ตั้งแต่ ${startYear} ${n(years.since_register)} · ไม่มีปี ${n(years.no_year)}</span></td>
      <td>${n(source.duplicate_keys)} เลข<br><span class="muted">${n(source.duplicate_rows)} แถว</span></td>
      <td>${n(source.location_conflict_keys)} เลข</td>
      <td>${n(source.title_conflict_pairs)} / ${n(source.pairs)} คู่</td>
      <td>อนุมัติ ${n(source.approved)}<br>ไม่ใช่ ${n(source.rejected)}<br>รอตรวจ ${n(source.pending)}</td>
    </tr>`;
  }

  function renderReviewedMatch(review, isAdmin) {
    const decision = review.decision === "approved"
      ? `<span class="badge">อนุมัติแล้ว</span>`
      : `<span class="quality-severity warning">ไม่ใช่รายการเดียวกัน</span>`;
    const reviewer = review.reviewed_by ? ` · โดย ${escapeHtml(review.reviewed_by)}` : "";
    const reviewedAt = review.reviewed_at
      ? `<br><span class="muted">${new Date(review.reviewed_at).toLocaleString("th-TH")}${reviewer}</span>`
      : "";
    const action = isAdmin
      ? `<button class="small secondary" data-location-review-undo="${review.id}">ยกเลิกผลตรวจ</button>`
      : `<span class="muted">บัญชีนี้ดูได้อย่างเดียว</span>`;
    return `<tr>
      <td><strong>${escapeHtml(review.object_record.registration_no || "")}</strong></td>
      <td>${renderLocationRecord(review.object_record)}</td>
      <td>${renderLocationRecord(review.location_record, review.location_record.location)}</td>
      <td>${decision}${reviewedAt}${review.note ? `<br><small>${escapeHtml(review.note)}</small>` : ""}</td>
      <td>${action}</td>
    </tr>`;
  }

  function renderQualityIssue(issue, isAdmin) {
    const location = escapeHtml(sourceLabel(issue.source_name, issue.source_sheet, issue.source_row_number));
    const record = issue.record_id
      ? `<button class="record-link" data-record-id="${issue.record_id}">
          ${compact(issue.registration_no, `ระเบียน #${issue.record_id}`)}
        </button><br>
        <span class="muted clamp">${compact(issue.title_description, "")}</span>`
      : `<span class="muted">ไม่มีระเบียนที่เชื่อมอยู่</span>`;
    const state = issue.is_resolved
      ? `<span class="badge">ปิดแล้ว</span>${isAdmin ? `<button class="small secondary" data-quality-reopen="${issue.id}">เปิดอีกครั้ง</button>` : ""}`
      : isAdmin
        ? `<button class="small" data-quality-resolve="${issue.id}">ทำเครื่องหมายว่าตรวจแล้ว</button>`
        : `<span class="badge empty">รอตรวจสอบ</span>`;
    const severityLabel = issue.severity === "error" ? "ต้องแก้ไข" : "ควรตรวจสอบ";
    return `<tr>
      <td><span class="quality-severity ${escapeHtml(issue.severity)}">${severityLabel}</span></td>
      <td title="${escapeHtml(issue.code)}">${escapeHtml(issue.message)}</td>
      <td>${location}</td>
      <td>${record}</td>
      <td class="quality-state">${state}</td>
    </tr>`;
  }


  const OPEN_PANELS_KEY = "quality-open-panels";
  // Sections whose table shows current data; a stale section reloads when opened.
  const freshPanels = new Set();
  const metricValues = {};
  let isAdmin = false;
  let panelsBound = false;

  function rememberOpenPanels() {
    const open = [...document.querySelectorAll("[data-quality-panel]")]
      .filter((panel) => panel.open)
      .map((panel) => panel.dataset.qualityPanel);
    try {
      window.localStorage.setItem(OPEN_PANELS_KEY, JSON.stringify(open));
    } catch {
      // Remembering open sections is only a convenience.
    }
  }

  function restoreOpenPanels() {
    let open = [];
    try {
      open = JSON.parse(window.localStorage.getItem(OPEN_PANELS_KEY) || "[]");
    } catch {
      open = [];
    }
    document.querySelectorAll("[data-quality-panel]").forEach((panel) => {
      panel.open = open.includes(panel.dataset.qualityPanel);
    });
  }

  function setPanelCount(name, text) {
    const target = document.querySelector(`[data-quality-count="${name}"]`);
    if (target) target.textContent = text;
  }

  function bindActions(container) {
    bindRecordLinks(`${container} [data-record-id]`);
    document.querySelectorAll(`${container} [data-location-review-undo]`).forEach((button) => {
      button.addEventListener("click", () => undoLocationReview(button.dataset.locationReviewUndo));
    });
    document.querySelectorAll(`${container} [data-quality-resolve]`).forEach((button) => {
      button.addEventListener("click", () => updateQualityIssue(button.dataset.qualityResolve, true));
    });
    document.querySelectorAll(`${container} [data-quality-reopen]`).forEach((button) => {
      button.addEventListener("click", () => updateQualityIssue(button.dataset.qualityReopen, false));
    });
    document.querySelectorAll(`${container} [data-location-match-approve]`).forEach((button) => {
      button.addEventListener("click", () => {
        const [objectRecordId, locationRecordId] = button.dataset.locationMatchApprove.split(":");
        updateLocationMatch(objectRecordId, locationRecordId, "approved");
      });
    });
    document.querySelectorAll(`${container} [data-location-match-reject]`).forEach((button) => {
      button.addEventListener("click", () => {
        const [objectRecordId, locationRecordId] = button.dataset.locationMatchReject.split(":");
        updateLocationMatch(objectRecordId, locationRecordId, "rejected");
      });
    });
  }

  async function fetchJson(url, failureMessage) {
    const response = await request(url);
    if (!response.ok) throw new Error(failureMessage);
    return response.json();
  }

  function renderMetrics() {
    const metrics = [
      ["ประเด็นที่แสดง", metricValues.issues],
      ["ต้องแก้ไข", metricValues.errors],
      ["ควรตรวจสอบ", metricValues.warnings],
      ["รอตรวจตำแหน่ง", metricValues.pending],
    ];
    $("#quality-metrics").innerHTML = metrics
      .map(([label, value]) => renderMetric(label, value ?? "…"))
      .join("");
  }

  // A source picked on the sources page, applied by the next load of the issue list.
  let wantedIssueSource = null;

  async function loadIssues() {
    const sourceSelect = $("#quality-source-filter");
    const selectedSource = wantedIssueSource ?? sourceSelect.value;
    wantedIssueSource = null;
    const params = new URLSearchParams({ page: "1", page_size: "100" });
    if (selectedSource) params.set("source_id", selectedSource);
    const severity = $("#quality-severity-filter").value;
    if (severity) params.set("severity", severity);
    if ($("#quality-include-resolved").checked) params.set("include_resolved", "true");
    const [data, catalog] = await Promise.all([
      fetchJson(`/api/data-quality/issues?${params}`, "ไม่สามารถโหลดประเด็นคุณภาพข้อมูลได้"),
      fetchJson("/api/catalog", "ไม่สามารถโหลดรายชื่อแหล่งข้อมูลได้"),
    ]);
    const sourceStillExists = catalog.sources.some((source) => String(source.id) === selectedSource);
    sourceSelect.innerHTML = `<option value="">ทุกแหล่งข้อมูล</option>${renderSelectOptions(catalog.sources, sourceStillExists ? selectedSource : "")}`;
    Object.assign(metricValues, {
      issues: data.total,
      errors: data.summary.errors,
      warnings: data.summary.warnings,
    });
    renderMetrics();
    setPanelCount("issues", `${data.total.toLocaleString()} ประเด็น`);
    $("#quality-summary").textContent =
      data.total > data.items.length
        ? `พบ ${data.total.toLocaleString()} ประเด็น · แสดง 100 รายการล่าสุด`
        : `พบ ${data.total.toLocaleString()} ประเด็น`;
    $("#quality-body").innerHTML =
      data.items.map((issue) => renderQualityIssue(issue, isAdmin)).join("")
      || `<tr><td colspan="5" class="muted">ไม่พบประเด็นตามเงื่อนไข</td></tr>`;
    bindActions("#quality-body");
  }

  async function loadReport() {
    $("#location-report-summary").textContent = "กำลังโหลดรายงาน…";
    const report = await fetchJson("/api/location-match-report", "ไม่สามารถโหลดรายงานผลการจับคู่ได้");
    const objects = report.object_records;
    $("#location-report-summary").textContent =
      `ทะเบียนวัตถุ ${objects.rows.toLocaleString()} แถว (${objects.distinct_keys.toLocaleString()} เลข) · `
      + `มีตำแหน่งเสนอให้ ${objects.keys_with_location.toLocaleString()} เลข · ${report.message}`;
    $("#location-report-body").innerHTML = report.location_sources
      .map((source) => renderReportRow(source, report.register_start_year))
      .join("") || `<tr><td colspan="10" class="muted">ยังไม่มีแหล่งข้อมูลที่มีคอลัมน์ตำแหน่ง</td></tr>`;
    const matched = report.location_sources.reduce((sum, source) => sum + source.matched, 0);
    setPanelCount("report", `พบในทะเบียน ${matched.toLocaleString()} แถว`);
  }

  const COMPLETENESS_FIELDS = ["registration", "matching_key", "title", "material", "period", "dimensions", "location", "image"];
  const ROLE_LABELS = { register: "ทะเบียน", location: "ตำแหน่ง" };

  // A filled count with its share of the rows; empty fields are highlighted.
  function completenessCell(filled, rows) {
    const share = rows ? Math.round((filled / rows) * 100) : 0;
    const tone = share === 0 ? " completeness-none" : share < 50 ? " completeness-low" : "";
    return `<td class="completeness-cell${tone}">${share}%<br><span class="muted">${filled.toLocaleString()}</span></td>`;
  }

  function completenessRow(label, counts, className = "") {
    return `<tr class="${className}">
      <td>${label}</td><td>${counts.rows.toLocaleString()}</td>
      ${COMPLETENESS_FIELDS.map((field) => completenessCell(counts[field], counts.rows)).join("")}
    </tr>`;
  }

  async function loadCompleteness() {
    $("#completeness-summary").textContent = "กำลังคำนวณ…";
    const data = await fetchJson("/api/data-completeness", "ไม่สามารถโหลดรายงานความครบถ้วนได้");
    const rows = data.sources.flatMap((source) => [
      completenessRow(`<strong>${escapeHtml(sourceName(source.source_name) || `แหล่ง #${source.source_id}`)}</strong>`,
        source.totals, "completeness-source"),
      ...source.sheets.map((sheet) => completenessRow(
        `<span class="completeness-sheet">${escapeHtml(sheet.sheet)}</span>${sheet.role ? ` <span class="badge">${ROLE_LABELS[sheet.role] || sheet.role}</span>` : ""}`,
        sheet,
      )),
    ]);
    $("#completeness-body").innerHTML = rows.join("")
      || `<tr><td colspan="10" class="muted">ยังไม่มีข้อมูล</td></tr>`;
    $("#completeness-summary").textContent =
      "ร้อยละของแถวที่มีข้อมูลในแต่ละช่อง · ช่องสีแดงคือไม่มีข้อมูลเลย สีเหลืองคือมีไม่ถึงครึ่ง";
    setPanelCount("completeness", `${data.sources.length.toLocaleString()} แหล่ง`);
  }

  function renderConflict(item) {
    const rows = item.rows.map((row) => `<div class="conflict-row">
      ${renderLocationRecord(row, row.location)}
    </div>`).join("");
    return `<tr><td><strong>${escapeHtml(item.registration_no)}</strong></td><td><div class="conflict-rows">${rows}</div></td></tr>`;
  }

  async function loadConflicts({ countOnly = false } = {}) {
    const data = await fetchJson(
      `/api/location-conflicts?limit=${countOnly ? 1 : 100}`,
      "ไม่สามารถโหลดรายการตำแหน่งขัดแย้งได้",
    );
    setPanelCount("conflicts", `${data.total.toLocaleString()} เลข`);
    if (countOnly) return;
    $("#conflicts-summary").textContent = data.total
      ? `พบ ${data.total.toLocaleString()} เลขทะเบียน · แสดงสูงสุด 100 เลข · ${data.message}`
      : "ไม่พบเลขทะเบียนที่ถูกบันทึกต่างตำแหน่ง";
    $("#conflicts-body").innerHTML = data.items.map(renderConflict).join("")
      || `<tr><td colspan="2" class="muted">ไม่มีรายการ</td></tr>`;
    bindActions("#conflicts-body");
  }

  let matchOffset = 0;

  // Tick every pending pair that passes the current filters, across all pages.
  async function selectFiltered() {
    const params = matchParams();
    params.delete("offset");
    params.delete("limit");
    const button = $("#match-select-filtered");
    const restore = setBusy(button, "กำลังเลือก…");
    try {
      const result = await adminFetch(`/api/admin/location-match-candidates/pairs?${params}`);
      result.pairs.forEach((pair) => selectedMatches.add(`${pair.object_record_id}:${pair.location_record_id}`));
      document.querySelectorAll("#location-match-body [data-match-pair]").forEach((box) => {
        box.checked = selectedMatches.has(box.dataset.matchPair);
      });
      if (result.total > result.pairs.length) {
        window.alert(`เลือกได้ครั้งละไม่เกิน ${result.limit.toLocaleString()} คู่ `
          + `จึงเลือกไว้ ${result.pairs.length.toLocaleString()} จาก ${result.total.toLocaleString()} คู่`);
      }
    } catch (error) {
      window.alert(error.message);
    } finally {
      restore();
      updateSelectedCount();
    }
  }

  function matchParams() {
    const params = new URLSearchParams({ offset: String(matchOffset), limit: $("#match-page-size").value });
    const source = $("#match-source-filter").value;
    const evidence = $("#match-evidence-filter").value;
    const kind = $("#match-kind-filter").value;
    const query = $("#match-query").value.trim();
    if (source) params.set("location_source_id", source);
    if (evidence) params.set("evidence", evidence);
    if (kind) params.set("kind", kind);
    if (query) params.set("q", query);
    return params;
  }

  function renderMatchSourceOptions(counts) {
    const select = $("#match-source-filter");
    const selected = select.value;
    const options = counts.by_location_source
      .map((item) => `<option value="${item.source_id}">${escapeHtml(sourceName(item.source_name) || `แหล่ง #${item.source_id}`)} (${item.count.toLocaleString()})</option>`)
      .join("");
    select.innerHTML = `<option value="">ทุกแหล่ง (${counts.all.toLocaleString()})</option>${options}`;
    select.value = [...select.options].some((option) => option.value === selected) ? selected : "";
  }

  function selectedPairs() {
    return [...selectedMatches].map((pair) => {
      const [objectRecordId, locationRecordId] = pair.split(":").map(Number);
      return { object_record_id: objectRecordId, location_record_id: locationRecordId };
    });
  }

  // Tick or untick one pair; the choice is kept when the page, filter or tab changes.
  function setPairSelected(pair, selected) {
    if (selected) selectedMatches.add(pair);
    else selectedMatches.delete(pair);
  }

  function updateSelectedCount() {
    const count = selectedMatches.size;
    const boxes = [...document.querySelectorAll("#location-match-body [data-match-pair]")];
    const onPage = boxes.filter((box) => box.checked).length;
    const elsewhere = count - onPage;
    $("#match-selected-count").textContent = count
      ? `เลือก ${count.toLocaleString()} คู่${elsewhere ? ` (อยู่หน้าอื่น ${elsewhere.toLocaleString()} คู่)` : ""}`
      : "ยังไม่ได้เลือก";
    $("#match-selected-count").classList.toggle("selection-elsewhere", elsewhere > 0);
    $("#match-bulk-approve").disabled = !count;
    $("#match-bulk-reject").disabled = !count;
    $("#match-select-clear").hidden = !count;
    $("#match-select-all").checked = boxes.length > 0 && onPage === boxes.length;
  }

  async function loadCandidates({ countOnly = false } = {}) {
    if (!countOnly) $("#location-match-summary").textContent = "กำลังโหลดคู่ที่รอตรวจ…";
    const matches = await fetchJson(
      countOnly ? "/api/location-match-candidates?limit=1" : `/api/location-match-candidates?${matchParams()}`,
      "ไม่สามารถโหลดรายการตรวจการเชื่อมตำแหน่งได้",
    );
    metricValues.pending = matches.counts.all;
    renderMetrics();
    showReviewCount(matches.counts.all);
    if (countOnly) return;
    renderMatchSourceOptions(matches.counts);
    const pageSize = Number($("#match-page-size").value);
    const first = matches.total ? matches.offset + 1 : 0;
    const last = matches.offset + matches.items.length;
    let summary = matches.message;
    if (matches.total) {
      summary = `ตรงตัวกรอง ${matches.total.toLocaleString()} คู่ จากที่รอตรวจ ${matches.counts.all.toLocaleString()} คู่`
        + ` · ชื่อตรงกัน ${matches.counts.by_evidence.agree.toLocaleString()}`
        + ` · ชื่อหมวดกว้าง ${matches.counts.by_evidence.category.toLocaleString()}`
        + ` · ไม่มีชื่อให้เทียบ ${matches.counts.by_evidence.no_title.toLocaleString()}`
        + ` · ชื่อต่างกัน ${matches.counts.by_evidence.differ.toLocaleString()}`
        + ` · ชิ้นส่วนของชุด ${matches.counts.piece.toLocaleString()} คู่ · ${matches.message}`;
    } else if (matches.counts.all) {
      summary = $("#match-evidence-filter").value === "agree"
        ? `คู่ที่ชื่อตรงกันตรวจครบแล้ว ยังเหลือ ${matches.counts.all.toLocaleString()} คู่แบบอื่น เลือกที่ “หลักฐานจากชื่อ”`
        : "ไม่มีคู่ที่ตรงตัวกรองนี้";
    }
    $("#location-match-summary").textContent = summary;
    $("#location-match-body").innerHTML = matches.items
      .map((candidate) => renderLocationMatch(candidate, isAdmin))
      .join("") || `<tr><td colspan="6" class="muted">ไม่มีคู่ที่รอตรวจในเงื่อนไขนี้</td></tr>`;
    $("#match-page-label").textContent = matches.total
      ? `คู่ที่ ${first.toLocaleString()}–${last.toLocaleString()} จาก ${matches.total.toLocaleString()}`
      : "";
    $("#match-previous").disabled = matches.offset === 0;
    $("#match-next").disabled = matches.offset + pageSize >= matches.total;
    $("#match-bulk-bar").hidden = !isAdmin || (!matches.items.length && !selectedMatches.size);
    $("#match-select-filtered").textContent = `เลือกทุกคู่ที่ตรงตัวกรอง (${matches.total.toLocaleString()} คู่)`;
    $("#match-select-filtered").disabled = !matches.total;
    updateSelectedCount();
    bindActions("#location-match-body");
  }

  async function reviewSelected(decision) {
    const pairs = selectedPairs();
    if (!pairs.length) return;
    const action = decision === "approved" ? "อนุมัติการเชื่อม" : "ระบุว่าไม่ใช่รายการเดียวกัน";
    const evidence = $("#match-evidence-filter");
    const scope = evidence.value ? ` (ตัวกรอง: ${evidence.selectedOptions[0].textContent})` : "";
    const onPage = document.querySelectorAll("#location-match-body [data-match-pair]:checked").length;
    const elsewhere = pairs.length - onPage;
    if (elsewhere > 0) {
      // Pairs the reviewer cannot see right now: make them type the number, not just click OK.
      const typed = window.prompt(
        `คำเตือน: กำลัง${action}ทั้งหมด ${pairs.length.toLocaleString()} คู่${scope} `
        + `ในนี้ ${elsewhere.toLocaleString()} คู่ไม่ได้อยู่บนหน้านี้\n`
        + `ถ้าตั้งใจจริง พิมพ์จำนวน ${pairs.length} เพื่อยืนยัน (ถ้าไม่ใช่ กดยกเลิก แล้วกด “ล้างที่เลือก”)`,
      );
      if (typed === null) return;
      if (Number(typed.replace(/[,\s]/g, "")) !== pairs.length) {
        window.alert("จำนวนที่พิมพ์ไม่ตรงกับคู่ที่เลือก ระบบยังไม่ได้บันทึกอะไร");
        return;
      }
    } else {
      const question = `ยืนยัน${action} ${pairs.length.toLocaleString()} คู่ที่เลือก${scope}ใช่หรือไม่? `
        + "ระบบบันทึกผลและประวัติแยกทีละคู่ ยกเลิกภายหลังได้ และไม่แก้ Excel ต้นทาง";
      if (!window.confirm(question)) return;
    }
    const button = $(decision === "approved" ? "#match-bulk-approve" : "#match-bulk-reject");
    const restore = setBusy(button, "กำลังบันทึก…");
    try {
      // The server takes up to 200 pairs per call; a selection from many pages goes in parts.
      let saved = 0;
      const refused = [];
      const note = $("#match-note").value.trim() || null;
      for (let start = 0; start < pairs.length; start += BULK_REVIEW_LIMIT) {
        if (pairs.length > BULK_REVIEW_LIMIT) {
          button.textContent = `กำลังบันทึก ${start.toLocaleString()}/${pairs.length.toLocaleString()}…`;
        }
        const part = pairs.slice(start, start + BULK_REVIEW_LIMIT);
        const result = await adminFetch("/api/admin/location-match-reviews/bulk", {
          method: "POST",
          body: JSON.stringify({ decision, note, pairs: part }),
        });
        saved += result.saved;
        refused.push(...result.refused);
        part.forEach((pair) => selectedMatches.delete(`${pair.object_record_id}:${pair.location_record_id}`));
      }
      if (refused.length) {
        const reasons = refused.slice(0, 10).map((item) => item.reason).join("\n");
        window.alert(`บันทึกแล้ว ${saved.toLocaleString()} คู่ · บันทึกไม่ได้ ${refused.length.toLocaleString()} คู่:\n${reasons}`);
      }
      $("#match-note").value = "";
      await Promise.all([loadCandidates(), loadAudit()]);
    } catch (error) {
      window.alert(error.message);
      await loadCandidates().catch(() => {});
    } finally {
      restore();
    }
  }

  async function loadReviewed({ countOnly = false } = {}) {
    const reviewed = await fetchJson(
      `/api/location-match-reviews?limit=${countOnly ? 1 : 200}`,
      "ไม่สามารถโหลดผลตรวจที่บันทึกแล้วได้",
    );
    setPanelCount("reviewed", `${reviewed.total.toLocaleString()} คู่`);
    if (countOnly) return;
    $("#location-reviewed-summary").textContent = reviewed.total
      ? `บันทึกผลตรวจแล้ว ${reviewed.total.toLocaleString()} คู่`
      : "ยังไม่มีผลตรวจที่บันทึก";
    $("#location-reviewed-body").innerHTML = reviewed.items
      .map((review) => renderReviewedMatch(review, isAdmin))
      .join("") || `<tr><td colspan="5" class="muted">ยังไม่มีผลตรวจ</td></tr>`;
    bindActions("#location-reviewed-body");
  }

  const PANEL_LOADERS = {
    issues: loadIssues,
    report: loadReport,
    candidates: () => loadCandidates(),
    reviewed: () => loadReviewed(),
    completeness: loadCompleteness,
    conflicts: () => loadConflicts(),
  };
  const PANEL_SUMMARY_TARGETS = {
    issues: "#quality-summary",
    report: "#location-report-summary",
    candidates: "#location-match-summary",
    reviewed: "#location-reviewed-summary",
    completeness: "#completeness-summary",
    conflicts: "#conflicts-summary",
  };

  function loadPanel(name) {
    freshPanels.add(name);
    return runPanel(name);
  }

  async function runPanel(name) {
    try {
      await PANEL_LOADERS[name]();
    } catch (error) {
      freshPanels.delete(name);
      $(PANEL_SUMMARY_TARGETS[name]).textContent = error.message;
    }
  }

  function bindPanels() {
    if (panelsBound) return;
    panelsBound = true;
    restoreOpenPanels();
    document.querySelectorAll("[data-quality-panel]").forEach((panel) => {
      panel.addEventListener("toggle", () => {
        rememberOpenPanels();
        const name = panel.dataset.qualityPanel;
        if (panel.open && !freshPanels.has(name)) loadPanel(name);
      });
    });
  }

  function isPanelOpen(name) {
    return Boolean(document.querySelector(`[data-quality-panel="${name}"]`)?.open);
  }

  // Counts for every section come first; a table loads only while its section is open.
  // From the sources page: open the issue list on one source. Call before going to the page.
  function showIssuesFor(sourceId) {
    bindPanels();
    wantedIssueSource = String(sourceId);
    document.querySelector('[data-quality-panel="issues"]').open = true;
  }

  async function loadDataQuality() {
    bindPanels();
    // Claim the sections loaded here before awaiting, so the toggle events
    // queued by restoring open sections do not load them a second time.
    freshPanels.clear();
    const panels = ["issues", ...["report", "reviewed", "completeness", "conflicts"].filter(isPanelOpen)];
    panels.forEach((name) => freshPanels.add(name));
    const session = await fetchAdminSession();
    // "isAdmin" here means the account may record review decisions (reviewer or administrator).
    isAdmin = sessionCan(session, "reviewer");
    // The report is a bulk export of storage locations, so only administrators get it.
    $("#data-request-actions").hidden = !isAdmin;
    const ignore = () => {};
    await Promise.all([
      ...panels.map(runPanel),
      loadCandidates({ countOnly: true }).catch(ignore),
      panels.includes("reviewed") ? null : loadReviewed({ countOnly: true }).catch(ignore),
      panels.includes("conflicts") ? null : loadConflicts({ countOnly: true }).catch(ignore),
    ]);
  }

  async function updateQualityIssue(issueId, isResolved) {
    try {
      await adminFetch(`/api/admin/data-quality/issues/${issueId}`, {
        method: "PATCH",
        body: JSON.stringify({ is_resolved: isResolved }),
      });
      await Promise.all([loadDataQuality(), loadCatalog(), loadAudit()]);
    } catch (error) {
      window.alert(error.message);
    }
  }

  async function updateLocationMatch(objectRecordId, locationRecordId, decision) {
    const action = decision === "approved" ? "อนุมัติ" : "ระบุว่าไม่ใช่รายการเดียวกัน";
    if (!window.confirm(`ยืนยัน${action}สำหรับคู่นี้ใช่หรือไม่? การทำรายการนี้ไม่แก้ Excel ต้นทาง`)) return;
    try {
      await adminFetch("/api/admin/location-match-reviews", {
        method: "POST",
        body: JSON.stringify({
          object_record_id: Number(objectRecordId),
          location_record_id: Number(locationRecordId),
          decision,
          note: $("#match-note").value.trim() || null,
        }),
      });
      selectedMatches.delete(`${objectRecordId}:${locationRecordId}`);
      await Promise.all([loadCandidates(), loadCatalog(), loadAudit()]);
    } catch (error) {
      window.alert(error.message);
    }
  }

  async function undoLocationReview(reviewId) {
    if (!window.confirm("ยกเลิกผลตรวจของคู่นี้ใช่หรือไม่? คู่นี้จะกลับไปอยู่ในรายการรอตรวจ")) return;
    try {
      await adminFetch(`/api/admin/location-match-reviews/${reviewId}`, { method: "DELETE" });
      await Promise.all([loadDataQuality(), loadAudit()]);
    } catch (error) {
      window.alert(error.message);
    }
  }

  // How many pairs wait, on the tab itself, so reviewers see the work without opening the page.
  function showReviewCount(count) {
    const badge = $("#review-tab-count");
    badge.textContent = count.toLocaleString();
    badge.hidden = !count;
  }

  async function loadReview() {
    const session = await fetchAdminSession();
    isAdmin = sessionCan(session, "reviewer");
    await loadCandidates().catch((error) => {
      $("#location-match-summary").textContent = error.message;
    });
  }

  // Bring the top of the list into view after changing page, not leave the reader at the bottom.
  function showListTop() {
    const top = $("#location-match-summary");
    if (top.getBoundingClientRect().top < 0) top.scrollIntoView({ block: "start" });
  }

  function bindEvents() {
    $("#quality-filter-form").addEventListener("submit", (event) => {
      event.preventDefault();
      loadPanel("issues");
    });
    $("#match-filter-form").addEventListener("submit", (event) => {
      event.preventDefault();
      matchOffset = 0;
      // A selection belongs to the filter it was made under; a new filter starts empty.
      selectedMatches.clear();
      loadReview();
    });
    $("#match-previous").addEventListener("click", () => {
      matchOffset = Math.max(0, matchOffset - Number($("#match-page-size").value));
      loadReview().then(showListTop);
    });
    $("#match-next").addEventListener("click", () => {
      matchOffset += Number($("#match-page-size").value);
      loadReview().then(showListTop);
    });
    $("#match-select-all").addEventListener("change", (event) => {
      document.querySelectorAll("#location-match-body [data-match-pair]").forEach((box) => {
        box.checked = event.target.checked;
        setPairSelected(box.dataset.matchPair, box.checked);
      });
      updateSelectedCount();
    });
    $("#location-match-body").addEventListener("change", (event) => {
      if (!event.target.matches("[data-match-pair]")) return;
      setPairSelected(event.target.dataset.matchPair, event.target.checked);
      updateSelectedCount();
    });
    $("#match-select-clear").addEventListener("click", () => {
      selectedMatches.clear();
      document.querySelectorAll("#location-match-body [data-match-pair]").forEach((box) => {
        box.checked = false;
      });
      updateSelectedCount();
    });
    $("#match-select-filtered").addEventListener("click", selectFiltered);
    $("#match-bulk-approve").addEventListener("click", () => reviewSelected("approved"));
    $("#match-bulk-reject").addEventListener("click", () => reviewSelected("rejected"));
    $("#data-request-download").addEventListener("click", () => {
      // The browser downloads the file; building it takes a few seconds on the full data.
      window.location.href = "/api/admin/reports/data-request.xlsx";
    });
  }

  return {
    bindEvents,
    loadDataQuality,
    loadReview,
    loadReviewCount: () => loadCandidates({ countOnly: true }),
    showIssuesFor,
  };
}
