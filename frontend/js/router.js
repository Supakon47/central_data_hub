export function routeFromLocation() {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const recordId = params.get("record");
  if (recordId && /^\d+$/.test(recordId)) return { view: "detail", recordId };
  const view = params.get("view");
  return ["dashboard", "catalog", "review", "quality", "admin"].includes(view)
    ? { view }
    : { view: "explorer" };
}

// The search page keeps its words, filters and page in the address, so a reload or a shared
// link opens the same list. This is the latest of those addresses, to return to it from a tab.
let explorerHash = "";

export function rememberExplorerAddress(params) {
  explorerHash = params.size ? `#${params}` : "";
  if (routeFromLocation().view !== "explorer") return;
  const url = `${window.location.pathname}${explorerHash}`;
  if (url !== `${window.location.pathname}${window.location.hash}`) {
    window.history.replaceState({ ...window.history.state, view: "explorer" }, "", url);
  }
}

// The search words and filters in the address, when it is a search-page address.
export function explorerParamsFromLocation() {
  if (routeFromLocation().view !== "explorer") return new URLSearchParams();
  return new URLSearchParams(window.location.hash.slice(1));
}

export function pushRoute(view, recordId = null) {
  const hash = view === "detail"
    ? `#record=${recordId}`
    : view === "explorer" ? explorerHash : `#view=${view}`;
  // How many pages deep in this site, so the page's own Back can use the browser's history.
  const depth = (window.history.state?.depth || 0) + 1;
  window.history.pushState({ view, recordId, depth }, "", `${window.location.pathname}${hash}`);
}

// Whether the browser's Back would stay in this site (and not leave it or reload it).
export function canGoBack() {
  return (window.history.state?.depth || 0) > 0;
}
