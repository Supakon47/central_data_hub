// Entry point: create each page's controller, wire them together, and route between pages.
import { getJson } from "./api.js";
import { $ } from "./core/dom.js";
import { state } from "./core/state.js";
import { initialiseTheme } from "./core/theme.js";
import { canGoBack, pushRoute, routeFromLocation } from "./router.js";
import { createAdminPageController, showAdminMessage } from "./views/admin.js";
import { loadAuditLog as loadAudit } from "./views/admin-audit.js";
import { createImageBridgeController } from "./views/admin-image-bridge.js";
import { createImageIntakeController } from "./views/admin-intake.js";
import { createAdminRecordsController } from "./views/admin-records.js";
import { createUsersController } from "./views/admin-users.js";
import { createGoogleSourcesController } from "./views/admin-sources.js";
import { createCatalogController } from "./views/catalog.js";
import { createDashboardController } from "./views/dashboard.js";
import { createDetailController } from "./views/detail.js";
import { createExplorerController } from "./views/explorer.js";
import { bindLoginEvents, openSession } from "./views/login.js";
import { createQualityController } from "./views/quality.js";

const BUILD_VERSION = "2026.12.18";

// Keep card pages even at the common six-card desktop layout.
state.pageSize = 24;

// Controllers call each other through these small wrappers, so the order in
// which they are created below does not matter.
const loadRecords = () => explorer.loadRecords();
const loadCatalog = () => catalog.loadCatalog();
const loadDashboard = () => dashboard.loadDashboard();
const loadDataQuality = () => quality.loadDataQuality();
const bindRecordLinks = (selector) => explorer.bindRecordLinks(selector);

const explorer = createExplorerController({ navigate });
const dashboard = createDashboardController({ navigate, bindRecordLinks, loadRecords });
const detail = createDetailController({
  bindRecordLinks,
  editRecord: (recordId) => {
    adminPage.editRecordNext(recordId);
    return navigate("admin");
  },
  pushRoute,
  setView,
});
const quality = createQualityController({ bindRecordLinks, loadAudit, loadCatalog });
const imageBridge = createImageBridgeController({
  loadAudit,
  loadCatalog,
  reloadSources: () => googleSources.load(),
});
const googleSources = createGoogleSourcesController({
  bindBridgeActions: (container) => imageBridge.bindActions(container),
  loadAudit,
  loadCatalog,
});
const catalog = createCatalogController({
  loadAdminGoogleSources: () => googleSources.load(),
  loadAudit,
  loadDataQuality,
  loadFilterOptions: () => explorer.loadFilterOptions(),
  loadRecords,
  openIssues: (sourceId) => {
    quality.showIssuesFor(sourceId);
    return navigate("quality");
  },
  syncImageBridge: (button) => imageBridge.sync(button),
});
const adminRecords = createAdminRecordsController({
  loadAudit,
  loadDashboard,
  loadRecords,
  // Back to the record the edit started from: the browser's Back if it leads there, else open it.
  openRecord: (recordId) => (canGoBack() ? window.history.back() : navigate("detail", recordId)),
  showMessage: showAdminMessage,
});
const imageIntake = createImageIntakeController({ loadAudit, loadDashboard, loadRecords });
const users = createUsersController({ loadAudit, currentUsername: () => adminPage.currentUsername() });
const adminPage = createAdminPageController({ adminRecords, googleSources, imageIntake, loadAudit, users });

const VIEW_LOADERS = {
  dashboard: loadDashboard,
  catalog: loadCatalog,
  review: () => quality.loadReview(),
  quality: loadDataQuality,
  admin: () => adminPage.loadAdmin(),
};

function setView(view) {
  document.querySelectorAll(".view").forEach((element) => {
    element.classList.toggle("active", element.id === view);
  });
  document.querySelectorAll(".tab").forEach((element) => {
    element.classList.toggle("active", element.dataset.view === view);
  });
  VIEW_LOADERS[view]?.();
}

async function renderRoute() {
  const route = routeFromLocation();
  if (route.view === "detail") await detail.loadDetail(route.recordId, false);
  else setView(route.view);
}

function navigate(view, recordId = null) {
  pushRoute(view, recordId);
  // A page opened from a tab or link starts at its top, not where the last page was scrolled to.
  window.scrollTo(0, 0);
  return renderRoute();
}

async function initialise() {
  const health = await getJson("/api/health");
  // The trial copy says so plainly, so nobody mistakes its test data for the real records.
  const freshness = $("#freshness");
  freshness.textContent = health.trial ? "ระบบทดลอง · ข้อมูลไม่ใช่ของจริง" : "ระบบพร้อมใช้งาน";
  freshness.classList.toggle("trial-site", Boolean(health.trial));
  freshness.title = `เวอร์ชัน ${BUILD_VERSION}`;
  $("#login-trial-note").hidden = !health.trial;
  if (!(await openSession())) return;
  if (!window.history.state) window.history.replaceState({ view: "explorer", depth: 0 }, "", window.location.href);
  explorer.restoreFromAddress();
  // None of these depend on each other; the asked-for page opens without waiting for the records.
  await Promise.all([
    renderRoute(),
    explorer.loadFilterOptions(),
    loadRecords(),
    document.body.dataset.role === "viewer" ? null : quality.loadReviewCount().catch(() => {}),
  ]);
}

document.querySelectorAll(".tab").forEach((button) => {
  button.addEventListener("click", () => navigate(button.dataset.view));
});
// Like the browser's Back: return to the list as it was, rather than add another page to go back through.
$("[data-back]").addEventListener("click", () => {
  if (canGoBack()) window.history.back();
  else navigate("explorer");
});
document.querySelectorAll("[data-open-view]").forEach((button) => {
  button.addEventListener("click", () => navigate(button.dataset.openView));
});
window.addEventListener("popstate", () => {
  if (document.body.dataset.session !== "in") return;
  renderRoute();
  if (routeFromLocation().view === "explorer") explorer.followAddress();
});
bindLoginEvents();
dashboard.bindEvents();
explorer.bindEvents();
quality.bindEvents();
adminPage.bindEvents();
initialiseTheme();
initialise().catch((error) => {
  $("#freshness").textContent = `เกิดข้อผิดพลาด: ${error.message}`;
});
