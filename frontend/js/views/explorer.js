// Data Explorer: search, filter and page through records as cards or a table.
import { adminFetch, fetchAdminSession, getJson, sessionCan } from "../api.js";
import { $, badge, compact, escapeHtml, showMessage, sourceLabel, sourceName } from "../core/dom.js";
import { state } from "../core/state.js";
import { explorerParamsFromLocation, rememberExplorerAddress } from "../router.js";

// Search parameters in a fixed order, to tell whether two addresses ask for the same list.
function sortedParams(params) {
  return new URLSearchParams([...params].sort(([left], [right]) => left.localeCompare(right))).toString();
}
import { bindMovementForm, formatDate, movementOptions, renderMovementForm } from "./movements.js";

// Records picked for one bulk move; kept across pages and filter changes until cleared.
const selection = { active: false, ids: new Set() };

function selectBox(record) {
  if (!selection.active) return "";
  const checked = selection.ids.has(record.id) ? " checked" : "";
  return `<label class="record-select" title="เลือกเพื่อบันทึกการย้าย">
    <input type="checkbox" data-select-record="${record.id}"${checked} />
    <span class="sr-only">เลือก ${escapeHtml(record.registration_no || "ระเบียนนี้")}</span>
  </label>`;
}

// Room and position, with a status badge saying how sure the placement is.
function renderPlacement(placement) {
  if (!placement) return "";
  const [first, ...others] = placement.places;
  const place = first
    ? [sourceName(first.room), first.position].filter(Boolean).map(escapeHtml).join(" · ")
    : "";
  const more = others.length ? ` <span class="place-more">+${others.length} ที่</span>` : "";
  const move = placement.movement;
  // Out of storage (exhibition, loan…): say what and where instead of a shelf.
  const away = move && move.status !== "in_storage"
    ? `<span class="place-text">${escapeHtml(move.place_text || "")}${move.due_date ? ` <span class="${move.overdue ? "movement-overdue" : "place-more"}">คืน ${formatDate(move.due_date)}</span>` : ""}</span>`
    : "";
  const label = move ? move.label : placement.label;
  const statusClass = move ? `movement-status movement-${move.status}` : `place-status place-${placement.status}`;
  const title = placement.places
    .map((item) => [sourceName(item.room), item.position].filter(Boolean).join(" · "))
    .join("\n");
  return `<p class="record-place" title="${escapeHtml(title)}">
    <span class="${statusClass}">${escapeHtml(label)}</span>
    ${place ? `<span class="place-text">${place}${more}</span>` : away}
  </p>`;
}

// Every picture of a record, main one first (the API sends the gallery; older data only image_url).
function recordImages(record) {
  if (record.image_urls?.length) return record.image_urls;
  return record.image_url ? [record.image_url] : [];
}

function recordSource(record) {
  return sourceLabel(record.source_name, record.source_sheet);
}

function renderRecordRow(record) {
  const images = recordImages(record);
  const thumbnail = images.length
    ? `<span class="record-thumbnail-wrap"><img class="record-thumbnail" src="${escapeHtml(images[0])}" alt="" loading="lazy">${
      images.length > 1 ? `<span class="image-count" title="มี ${images.length} รูป">${images.length}</span>` : ""}</span>`
    : `<span class="record-thumbnail placeholder">–</span>`;
  return `<tr class="record-row" data-row-record="${record.id}">
    <td>${thumbnail}</td>
    <td>
      ${selectBox(record)}
      <button class="record-link" data-record-id="${record.id}">
        ${compact(record.registration_no, "ไม่มีเลขทะเบียน")}
      </button>
      <br>
      <span class="muted">${compact(record.previous_registration_no, "")}</span>
    </td>
    <td><div class="clamp">${compact(record.title_description)}</div></td>
    <td>${compact(record.material)}</td>
    <td>${compact(record.period)}</td>
    <td>${badge(record.status_data_check)}</td>
    <td>${renderPlacement(record.placement)}</td>
    <td>${escapeHtml(recordSource(record))}</td>
  </tr>`;
}

function renderRecordCard(record) {
  const images = recordImages(record);
  const alt = escapeHtml(record.title_description || record.registration_no || "ภาพวัตถุ");
  const browse = images.length > 1 ? `
      <button class="card-image-step previous" type="button" data-card-step="-1" aria-label="ภาพก่อนหน้า">‹</button>
      <button class="card-image-step next" type="button" data-card-step="1" aria-label="ภาพถัดไป">›</button>
      <span class="image-count" data-card-image-count>1/${images.length}</span>` : "";
  const image = images.length
    ? `<img src="${escapeHtml(images[0])}" alt="${alt}" loading="lazy" data-card-image>${browse}`
    : `<div class="record-image-placeholder">ยังไม่มีภาพ</div>`;
  const selected = selection.active && selection.ids.has(record.id) ? " selected" : "";
  // A room on the card already says where it is; the source line would repeat it (the table keeps both).
  const placedInRoom = record.placement?.places?.some((item) => item.room);
  // Only what is known: a chip saying "not given" on most cards was noise.
  const tags = [record.material, record.period]
    .filter((value) => value && value.trim())
    .map((value) => `<span>${escapeHtml(value)}</span>`)
    .join("");
  return `<article class="record-card${selected}" data-record-id="${record.id}" tabindex="0">
    ${selectBox(record)}
    <div class="record-image" data-card-images="${escapeHtml(JSON.stringify(images))}" data-card-index="0">${image}</div>
    <div class="record-card-body">
      <p class="record-accession">${compact(record.registration_no, "ไม่มีเลขทะเบียน")}</p>
      <h3>${compact(record.title_description, "ไม่ระบุรายการ")}</h3>
      ${tags ? `<div class="record-tags">${tags}</div>` : ""}
      ${renderPlacement(record.placement)}
      ${placedInRoom ? "" : `<p class="record-source">${escapeHtml(recordSource(record))}</p>`}
    </div>
  </article>`;
}

// Flip through a card's pictures without opening the record.
function bindCardImageSteps() {
  document.querySelectorAll("[data-card-step]").forEach((button) => {
    button.addEventListener("keydown", (event) => event.stopPropagation());
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const frame = button.closest(".record-image");
      const images = JSON.parse(frame.dataset.cardImages);
      const index = (Number(frame.dataset.cardIndex) + Number(button.dataset.cardStep) + images.length) % images.length;
      frame.dataset.cardIndex = index;
      frame.querySelector("[data-card-image]").src = images[index];
      frame.querySelector("[data-card-image-count]").textContent = `${index + 1}/${images.length}`;
    });
  });
}

// The search form's fields, in the order they go into the address and the request.
const FILTER_FIELDS = [
  "q",
  "source_sheet",
  "registration_year",
  "object_group",
  "material_group",
  "period_group",
  "status_data_check",
  "status_photographed",
  "status_antique",
  "status_storage",
  "room_id",
  "placement",
  "movement",
  "position",
  "has_description",
  "has_image",
  "sort_by",
];
const DEFAULT_SORT = "images";

// A field's value; a choice from the address waits in data-wanted until its list has loaded.
function fieldValue(field) {
  return (field.value || field.dataset.wanted || "").trim();
}

export function createExplorerController({ navigate }) {
  function bindRecordLinks(selector = "[data-record-id]") {
    document.querySelectorAll(selector).forEach((button) => {
      button.addEventListener("click", () => {
        navigate("detail", button.dataset.recordId);
      });
    });
  }

  function clearDashboardContext() {
    state.explorerSourceId = "";
    state.explorerAttention = "";
    state.explorerContextLabel = "";
  }

  function filters() {
    const params = new URLSearchParams({ page: state.page, page_size: state.pageSize });
    FILTER_FIELDS.forEach((name) => {
      const value = fieldValue(document.querySelector(`[name="${name}"]`));
      if (value) params.set(name, value);
    });
    if (state.explorerSourceId) params.set("source_id", state.explorerSourceId);
    if (state.explorerAttention) params.set("attention", state.explorerAttention);
    return params;
  }

  // What goes in the address: the filters in use and the page, without the defaults.
  function addressParams() {
    const params = filters();
    params.delete("page_size");
    if (params.get("page") === "1") params.delete("page");
    if (params.get("sort_by") === DEFAULT_SORT) params.delete("sort_by");
    return params;
  }

  // Put the search from the address (a reload or a shared link) back into the form.
  function restoreFromAddress() {
    const params = explorerParamsFromLocation();
    FILTER_FIELDS.forEach((name) => {
      const field = document.querySelector(`[name="${name}"]`);
      const value = params.get(name);
      if (!value) return;
      field.value = value;
      // A list not loaded yet cannot take the value; keep it until setOptions fills the list.
      if (field.value !== value) field.dataset.wanted = value;
    });
    state.explorerSourceId = params.get("source_id") || "";
    state.explorerAttention = params.get("attention") || "";
    state.explorerContextLabel = state.explorerSourceId || state.explorerAttention ? "ตัวกรองจากหน้าภาพรวม" : "";
    const page = Number(params.get("page"));
    state.page = Number.isInteger(page) && page > 0 ? page : 1;
    // Show the extra filters when the address uses one of them, so nothing narrows the list unseen.
    const hiddenInUse = [...document.querySelectorAll("#more-filters [name]")].some((field) => params.get(field.name));
    if (hiddenInUse) $("#more-filters").hidden = false;
  }

  // The address changed to another search (typed, pasted or a link in this tab): show that search.
  // Back from a record finds the list it left, so nothing reloads then.
  function followAddress() {
    if (sortedParams(explorerParamsFromLocation()) === sortedParams(addressParams())) return;
    $("#search-form").reset();
    forgetWantedValues();
    clearDashboardContext();
    restoreFromAddress();
    loadRecords();
  }

  function forgetWantedValues() {
    document.querySelectorAll("#search-form [data-wanted]").forEach((field) => delete field.dataset.wanted);
  }

  // Mark the filters in use, and count the ones tucked away so they never narrow the list unseen.
  function showFiltersInUse() {
    document.querySelectorAll(".explorer-filters select, .explorer-filters input").forEach((field) => {
      field.classList.toggle("in-use", field.value.trim() !== "");
    });
    const hiddenCount = document.querySelectorAll("#more-filters .in-use").length;
    const open = !$("#more-filters").hidden;
    $("#more-filters-toggle").textContent =
      `${open ? "ซ่อนตัวกรองเพิ่มเติม" : "ตัวกรองเพิ่มเติม"}${hiddenCount ? ` (ใช้อยู่ ${hiddenCount})` : ""}`;
    $("#more-filters-toggle").setAttribute("aria-expanded", String(open));
    // On a phone every filter sits behind one button; it says how many are narrowing the list.
    const inUse = document.querySelectorAll(".explorer-filters .in-use").length;
    const shown = $("#search-form").classList.contains("filters-open");
    $("#filters-toggle").textContent = `${shown ? "ซ่อนตัวกรอง" : "ตัวกรอง"}${inUse ? ` (ใช้อยู่ ${inUse})` : ""}`;
    $("#filters-toggle").setAttribute("aria-expanded", String(shown));
  }

  // Fill a filter <select>, keeping its first "all" option. `valueKey` picks the option value.
  function setOptions(target, items, valueKey = "label") {
    const select = $(target);
    const placeholder = select.options[0].outerHTML;
    select.innerHTML = `${placeholder}${items
      .map((item) => `<option value="${escapeHtml(item[valueKey])}">${escapeHtml(item.label)} (${item.count.toLocaleString()})</option>`)
      .join("")}`;
    if (select.dataset.wanted) {
      select.value = select.dataset.wanted;
      delete select.dataset.wanted;
      showFiltersInUse();
    }
  }

  async function loadFilterOptions() {
    const [data, filterData, placementData] = await Promise.all([
      getJson("/api/dashboard"),
      getJson("/api/filter-options"),
      getJson("/api/placement-options"),
    ]);
    setOptions("#sheet-filter", data.by_source_sheet);
    setOptions("#year-filter", filterData.registration_years);
    setOptions("#check-filter", data.by_data_check);
    setOptions("#photo-filter", data.by_photo);
    setOptions("#antique-filter", data.by_antique);
    setOptions("#storage-filter", data.by_storage);
    setOptions("#object-filter", filterData.object_groups, "value");
    setOptions("#material-filter", filterData.material_groups, "value");
    setOptions("#period-filter", filterData.period_groups, "value");
    setOptions("#room-filter", placementData.rooms, "value");
    setOptions("#placement-filter", placementData.statuses, "value");
    setOptions("#movement-filter", placementData.movements, "value");
  }

  // --- Bulk move: pick records (across pages), then record one move for all of them. ---
  function updateSelectionBar() {
    const count = selection.ids.size;
    $("#bulk-move-count").textContent = count ? `เลือกไว้ ${count.toLocaleString()} ชิ้น` : "ยังไม่ได้เลือก";
    $("#bulk-move-open").disabled = count === 0;
    if (count === 0) $("#bulk-move-form").hidden = true;
  }

  function setSelectMode(active) {
    selection.active = active;
    $("#bulk-move-toggle").setAttribute("aria-pressed", String(active));
    $("#bulk-move-toggle").textContent = active ? "ปิดการเลือกหลายชิ้น" : "เลือกหลายชิ้นเพื่อบันทึกการย้าย";
    $("#bulk-move-bar").hidden = !active;
    if (!active) {
      selection.ids.clear();
      $("#bulk-move-form").hidden = true;
    }
    showMessage("#bulk-move-message");
    updateSelectionBar();
    loadRecords();
  }

  function bindSelectBoxes() {
    document.querySelectorAll(".record-select").forEach((label) => {
      // The box sits on a clickable card; picking it must not open the record.
      label.addEventListener("click", (event) => event.stopPropagation());
      label.addEventListener("keydown", (event) => event.stopPropagation());
    });
    document.querySelectorAll("[data-select-record]").forEach((box) => {
      box.addEventListener("change", () => {
        const id = Number(box.dataset.selectRecord);
        if (box.checked) selection.ids.add(id);
        else selection.ids.delete(id);
        box.closest(".record-card")?.classList.toggle("selected", box.checked);
        updateSelectionBar();
      });
    });
  }

  function syncSelectBoxes() {
    document.querySelectorAll("[data-select-record]").forEach((box) => {
      box.checked = selection.ids.has(Number(box.dataset.selectRecord));
      box.closest(".record-card")?.classList.toggle("selected", box.checked);
    });
    updateSelectionBar();
  }

  async function selectAllMatching() {
    const params = filters();
    params.set("ids_only", "true");
    const data = await getJson(`/api/records?${params}`);
    data.ids.forEach((id) => selection.ids.add(id));
    syncSelectBoxes();
    const message = data.total > data.limit
      ? `ตัวกรองนี้มี ${data.total.toLocaleString()} ระเบียน เลือกไว้ ${data.limit.toLocaleString()} ระเบียนแรก กรองให้แคบลงแล้วบันทึกเป็นชุด ๆ`
      : `เลือกเพิ่มจากตัวกรอง ${data.ids.length.toLocaleString()} ระเบียน`;
    showMessage("#bulk-move-message", message, data.total > data.limit);
  }

  async function openBulkForm() {
    const panel = $("#bulk-move-form");
    if (!panel.hidden) {
      panel.hidden = true;
      return;
    }
    panel.innerHTML = renderMovementForm(await movementOptions(), {
      id: "bulk-movement",
      submitLabel: "บันทึกการย้ายทั้งหมดที่เลือก",
    });
    panel.hidden = false;
    await bindMovementForm(panel.querySelector("form"), async (values) => {
      const ids = [...selection.ids];
      if (ids.length > 500) throw new Error("เลือกได้ครั้งละไม่เกิน 500 ชิ้น กรุณาล้างบางส่วนออกก่อน");
      if (!window.confirm(`บันทึกการย้ายให้ ${ids.length.toLocaleString()} ชิ้นที่เลือกใช่หรือไม่?`)) return;
      const result = await adminFetch("/api/movements/bulk", {
        method: "POST",
        body: JSON.stringify({ ...values, record_ids: ids }),
      });
      const merged = result.selected - result.recorded;
      selection.ids.clear();
      panel.hidden = true;
      updateSelectionBar();
      showMessage(
        "#bulk-move-message",
        `บันทึกการย้ายแล้ว ${result.recorded.toLocaleString()} ชิ้น${merged ? ` (อีก ${merged.toLocaleString()} ระเบียนเป็นวัตถุชิ้นเดียวกันกับที่บันทึกแล้ว)` : ""}`,
      );
      await Promise.all([loadRecords(), loadFilterOptions()]);
    });
  }

  // Fill both the card list and the table with one message instead of records.
  function showListMessage(html) {
    $("#records-cards").innerHTML = `<div class="list-message">${html}</div>`;
    $("#records-body").innerHTML = `<tr><td colspan="8" class="list-message">${html}</td></tr>`;
  }

  // Records already on screen stay (dimmed) while the next ones load; an empty list says it is loading.
  function showLoading() {
    $("#explorer").setAttribute("aria-busy", "true");
    $("#result-summary").textContent = "กำลังโหลด…";
    $("#previous-page").disabled = true;
    $("#next-page").disabled = true;
    if (!document.querySelector("#records-cards .record-card")) {
      showListMessage(`<span class="loading-ring" aria-hidden="true"></span>กำลังโหลดรายการ… ครั้งแรกหลังเปิดระบบอาจใช้เวลาหลายวินาที`);
    }
  }

  function showLoadFailure() {
    $("#explorer").removeAttribute("aria-busy");
    $("#result-summary").textContent = "โหลดรายการไม่สำเร็จ";
    showListMessage(`โหลดรายการไม่สำเร็จ ตรวจสอบการเชื่อมต่อแล้วลองใหม่ <button class="small" type="button" data-retry-records>ลองใหม่</button>`);
    document.querySelectorAll("[data-retry-records]").forEach((button) => {
      button.addEventListener("click", loadRecords);
    });
  }

  let latestLoad = 0;

  async function loadRecords() {
    showFiltersInUse();
    rememberExplorerAddress(addressParams());
    showLoading();
    latestLoad += 1;
    const thisLoad = latestLoad;
    let data;
    let session;
    try {
      [data, session] = await Promise.all([getJson(`/api/records?${filters()}`), fetchAdminSession()]);
      if (!Array.isArray(data.items)) throw new Error("unexpected answer");
    } catch {
      if (thisLoad === latestLoad) showLoadFailure();
      return;
    }
    // A slower, older search must not replace the results of a newer one.
    if (thisLoad !== latestLoad) return;
    $("#explorer").removeAttribute("aria-busy");
    const canMove = sessionCan(session, "reviewer");
    $("#bulk-move-toggle").hidden = !canMove;
    if (!canMove && selection.active) {
      selection.active = false;
      selection.ids.clear();
      $("#bulk-move-bar").hidden = true;
    }
    state.total = data.total;
    state.lastItems = data.items;
    $("#result-summary").textContent =
      `พบ ${data.total.toLocaleString()} ระเบียน${state.explorerContextLabel ? ` · ${state.explorerContextLabel}` : ""}`;
    $("#records-body").innerHTML = data.items.map(renderRecordRow).join("")
      || `<tr><td colspan="8" class="muted">ไม่พบข้อมูลตามเงื่อนไข</td></tr>`;
    $("#records-cards").innerHTML = data.items.map(renderRecordCard).join("")
      || `<p class="muted">ไม่พบข้อมูลตามเงื่อนไข</p>`;
    $("#page-label").textContent = `หน้า ${state.page} จาก ${Math.max(1, Math.ceil(data.total / state.pageSize))}`;
    $("#previous-page").disabled = state.page === 1;
    $("#next-page").disabled = state.page * state.pageSize >= data.total;
    // Only the table's links: a card opens its record itself (below), and binding both opened it twice.
    bindRecordLinks("#records-body [data-record-id]");
    bindSelectBoxes();
    bindCardImageSteps();
    // Anywhere on a table row opens its record. The number stays a button for the keyboard;
    // clicks on it, the select box or a text selection are left alone.
    document.querySelectorAll("#records-body [data-row-record]").forEach((row) => {
      row.addEventListener("click", (event) => {
        if (event.target.closest("button, a, label, input")) return;
        if (window.getSelection()?.toString()) return;
        navigate("detail", row.dataset.rowRecord);
      });
    });
    document.querySelectorAll(".record-card").forEach((card) => {
      const openDetail = () => navigate("detail", card.dataset.recordId);
      card.addEventListener("click", openDetail);
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") openDetail();
      });
    });
  }

  function bindEvents() {
    $("#search-form").addEventListener("submit", (event) => {
      event.preventDefault();
      clearDashboardContext();
      state.page = 1;
      loadRecords();
    });
    $("#reset-filters").addEventListener("click", () => {
      $("#search-form").reset();
      forgetWantedValues();
      clearDashboardContext();
      state.page = 1;
      loadRecords();
    });
    $("#filters-toggle").addEventListener("click", () => {
      $("#search-form").classList.toggle("filters-open");
      showFiltersInUse();
    });
    $("#more-filters-toggle").addEventListener("click", () => {
      $("#more-filters").hidden = !$("#more-filters").hidden;
      showFiltersInUse();
    });
    document.querySelectorAll("#search-form select, #sort-filter").forEach((select) => {
      select.addEventListener("change", () => {
        delete select.dataset.wanted;
        clearDashboardContext();
        state.page = 1;
        loadRecords();
      });
    });
    $("#bulk-move-toggle").addEventListener("click", () => setSelectMode(!selection.active));
    $("#bulk-select-page").addEventListener("click", () => {
      state.lastItems.forEach((record) => selection.ids.add(record.id));
      syncSelectBoxes();
    });
    $("#bulk-select-all").addEventListener("click", () => {
      selectAllMatching().catch((error) => showMessage("#bulk-move-message", error.message, true));
    });
    $("#bulk-select-clear").addEventListener("click", () => {
      selection.ids.clear();
      showMessage("#bulk-move-message");
      syncSelectBoxes();
    });
    $("#bulk-move-open").addEventListener("click", () => {
      openBulkForm().catch((error) => showMessage("#bulk-move-message", error.message, true));
    });
    let queryTimer;
    $("#query").addEventListener("input", () => {
      window.clearTimeout(queryTimer);
      queryTimer = window.setTimeout(() => {
        clearDashboardContext();
        state.page = 1;
        loadRecords();
      }, 300);
    });
    // After changing page, bring the top of the new list into view instead of leaving the reader at the bottom.
    const showListTop = () => {
      const top = document.querySelector(".explorer-toolbar");
      if (top.getBoundingClientRect().top < 0) top.scrollIntoView({ block: "start" });
    };
    $("#previous-page").addEventListener("click", () => {
      state.page -= 1;
      loadRecords().then(showListTop);
    });
    $("#next-page").addEventListener("click", () => {
      state.page += 1;
      loadRecords().then(showListTop);
    });
    document.querySelectorAll("[data-explorer-view]").forEach((button) => {
      button.addEventListener("click", () => {
        state.explorerView = button.dataset.explorerView;
        const cards = state.explorerView === "cards";
        $("#records-cards").hidden = !cards;
        $("#records-table-wrap").hidden = cards;
        document.querySelectorAll("[data-explorer-view]").forEach((item) =>
          item.classList.toggle("active", item === button),
        );
      });
    });
  }

  return {
    bindEvents,
    bindRecordLinks,
    clearDashboardContext,
    followAddress,
    loadFilterOptions,
    loadRecords,
    restoreFromAddress,
  };
}
