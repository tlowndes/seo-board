(() => {
const B = window.Board, $ = B.qs;
const CATALOGUE = [
  ["status", "Connection status", "GA4, Search Console, Clarity and Ahrefs."],
  ["search_kpis", "Search KPIs", "Clicks, impressions, CTR and average position, with trend lines."],
  ["traffic_kpis", "Traffic KPIs", "Active users, sessions, views and engagement, with trend lines."],
  ["clarity_summary", "Clarity summary", "Sessions, scroll depth, friction, JavaScript errors and daily quota."],
  ["trend_chart", "Trend chart", "Clicks and impressions, or clicks overlaid with GA4 sessions."],
  ["ranking_bands", "Ranking bands", "Search Console queries grouped by average position."],
  ["search_queries", "Top search queries", "Search Console queries as ranked bars."],
  ["search_pages", "Top search pages", "Search Console pages as ranked bars."],
  ["search_chart", "Daily search clicks", "Search Console clicks over the selected range."],
  ["traffic_channels", "Traffic channels", "GA4 sessions by default channel group."],
  ["traffic_pages", "Top traffic pages", "GA4 pages as ranked bars."],
  ["traffic_chart", "Daily sessions", "GA4 sessions over the selected range."],
  ["device_split", "Device split", "Mobile, desktop and tablet from Search Console and GA4."],
  ["clarity_pages", "Clarity pages", "Top Clarity URLs and a heatmap link."],
  ["quick_links", "Quick links", "Jump to board pages and live Google or Clarity tools."],
  ["notes", "Notes", "A saved SEO scratchpad. One notes widget."],
  ["ahrefs", "Ahrefs Domain Rating", "Optional Domain Rating lookup when a key is saved."],
];
const DEFAULT_LAYOUT = {
  widgets: [
    {id: "status", type: "status", size: "full"},
    {id: "search_kpis", type: "search_kpis", size: "full"},
    {id: "traffic_kpis", type: "traffic_kpis", size: "half"},
    {id: "device_split", type: "device_split", size: "half"},
    {id: "trend_chart", type: "trend_chart", size: "full"},
    {id: "ranking_bands", type: "ranking_bands", size: "half"},
    {id: "traffic_channels", type: "traffic_channels", size: "half"},
    {id: "search_queries", type: "search_queries", size: "full"},
    {id: "search_pages", type: "search_pages", size: "half"},
    {id: "traffic_pages", type: "traffic_pages", size: "half"},
    {id: "clarity_summary", type: "clarity_summary", size: "full"},
    {id: "ahrefs", type: "ahrefs", size: "full"},
    {id: "quick_links", type: "quick_links", size: "full"},
  ],
};
const FULL_TYPES = new Set(["status", "search_kpis", "trend_chart", "search_queries", "clarity_summary", "quick_links", "notes", "ahrefs"]);
const DOMAIN_RE = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$/;
const cleanDomain = (s) => s.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/[\/?#].*$/, "");

let LAYOUT = {widgets: []};
let STATUS = null, GA4 = null, GSC = null, CLARITY = null, DR = [];
let editing = false;
let saveTimer = 0;
let drag = null;
let TREND_MODE = "clicks_impressions";
let QUERY_MODE = "top";
let PAGE_MODE = "top";
let TRAFFIC_PAGE_MODE = "top";
const WIDE_KEY = "seo-dash-wide";
let wideView = false;
let enteredBrowserFullscreen = false;

function catalogueItem(type) {
  return CATALOGUE.find((row) => row[0] === type);
}
function readWidePref() {
  try {
    return localStorage.getItem(WIDE_KEY) === "1";
  } catch {
    return false;
  }
}
function writeWidePref(on) {
  try {
    localStorage.setItem(WIDE_KEY, on ? "1" : "0");
  } catch {
    /* Ignore private-mode storage failures. */
  }
}
function syncWideButton() {
  const btn = $("btnWide");
  if (!btn) return;
  btn.textContent = wideView ? "Exit full screen" : "Full screen";
  btn.setAttribute("aria-pressed", wideView ? "true" : "false");
}
function applyWideView(on, redraw) {
  wideView = !!on;
  document.documentElement.classList.toggle("dash-wide", wideView);
  syncWideButton();
  if (redraw !== false) render();
}
async function enterWideView() {
  applyWideView(true);
  writeWidePref(true);
  const root = document.documentElement;
  if (typeof root.requestFullscreen !== "function") return;
  try {
    await root.requestFullscreen();
    enteredBrowserFullscreen = !!document.fullscreenElement;
  } catch {
    enteredBrowserFullscreen = false;
  }
}
async function exitWideView() {
  enteredBrowserFullscreen = false;
  applyWideView(false);
  writeWidePref(false);
  if (document.fullscreenElement && typeof document.exitFullscreen === "function") {
    try {
      await document.exitFullscreen();
    } catch {
      /* Wide view still exits if the browser blocks leaving fullscreen. */
    }
  }
}
function toggleWideView() {
  if (wideView) exitWideView();
  else enterWideView();
}
function usedTypes() {
  return new Set(LAYOUT.widgets.map((w) => w.type));
}
function widgetById(id) {
  return LAYOUT.widgets.find((w) => w.id === id);
}
function setSave(text, kind) {
  const el = $("saveState");
  el.textContent = text || "";
  el.className = "save-state" + (kind ? " " + kind : "");
}
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}
function link(href, text, extra) {
  const a = el("a", extra, text);
  a.href = href;
  return a;
}
function safeClarityUrl(url) {
  return typeof url === "string" && url.startsWith("https://clarity.microsoft.com/") ? url : "";
}
function changePill(cur, prev, goodWhenUp) {
  const pill = el("span", "delta");
  const chg = B.chg(cur, prev);
  if (chg == null) {
    pill.classList.add("neutral");
    pill.textContent = "No earlier period";
    return pill;
  }
  const up = chg > 0;
  pill.textContent = (up ? "▲ " : chg < 0 ? "▼ " : "") + Math.abs(chg).toLocaleString("en-GB", {maximumFractionDigits: 1}) + "% vs previous period";
  if (chg !== 0) pill.classList.add((up === goodWhenUp) ? "good" : "bad");
  else pill.classList.add("neutral");
  return pill;
}
function kpiTile(label, value, cur, prev, goodWhenUp, series, seriesKey) {
  const card = el("div", "kpi-tile");
  card.append(el("div", "kl", label), el("div", "kv", value), changePill(cur, prev, goodWhenUp));
  const spark = el("div", "spark");
  card.append(spark);
  if (series && series.length) Charts.sparkline(spark, series.map((r) => r[seriesKey]), label + " trend");
  return card;
}
function toggleRow(options, current, onPick) {
  const row = el("div", "range");
  options.forEach(([id, label]) => {
    const btn = el("button", "ghost", label);
    btn.type = "button";
    btn.setAttribute("aria-pressed", id === current ? "true" : "false");
    btn.addEventListener("click", () => onPick(id));
    row.append(btn);
  });
  return row;
}
function compareRows(current, previous, keyName, metric) {
  const prevMap = new Map((previous || []).map((r) => [r[keyName], r]));
  return (current || []).map((r) => {
    const prev = prevMap.get(r[keyName]);
    const now = Number(r[metric] || 0);
    const before = prev ? Number(prev[metric] || 0) : null;
    return {...r, delta: before == null ? null : now - before};
  });
}
function rankedRows(rows, mode, metric) {
  const list = rows.slice();
  if (mode === "rising") return list.filter((r) => r.delta != null && r.delta > 0).sort((a, b) => b.delta - a.delta);
  if (mode === "falling") return list.filter((r) => r.delta != null && r.delta < 0).sort((a, b) => a.delta - b.delta);
  return list.sort((a, b) => Number(b[metric] || 0) - Number(a[metric] || 0));
}
function disconnected(card, text) {
  B.empty(card, text || "Connect in Settings.", B.pageUrl("settings.html"));
}
function tableWrap(headers, rows, empty, rowFn) {
  const wrap = el("div", "tw");
  const table = document.createElement("table");
  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  headers.forEach((h, i) => {
    const th = el("th", i ? "n" : "", h);
    hr.append(th);
  });
  thead.append(hr);
  const tb = document.createElement("tbody");
  B.fillTable(tb, headers.length, rows, empty, rowFn);
  table.append(thead, tb);
  wrap.append(table);
  return wrap;
}
function gscRow(r, key) {
  const tr = document.createElement("tr");
  tr.append(
    B.td(r[key], "t"),
    B.td(B.fmt(r.clicks), "n"),
    B.td(B.fmt(r.impressions), "n"),
    B.td(B.pct(r.ctr), "n"),
    B.td(r.position == null ? "" : String(r.position), "n"),
  );
  return tr;
}

function renderStatus(body) {
  const row = el("div", "row");
  const pill = (name, on, href) => {
    const a = link(href, name + (on ? " · connected" : " · not connected"), "pill " + (on ? "on" : "off"));
    return a;
  };
  if (!STATUS) {
    body.append(el("p", "muted", "Checking connections…"));
    return;
  }
  row.append(
    pill("GA4", STATUS.google.ga4_ready, STATUS.google.ga4_ready ? B.pageUrl("traffic.html") : B.pageUrl("settings.html")),
    pill("Search Console", STATUS.google.gsc_ready, STATUS.google.gsc_ready ? B.pageUrl("search.html") : B.pageUrl("settings.html")),
    pill("Clarity", STATUS.clarity.connected, STATUS.clarity.connected ? B.pageUrl("clarity.html") : B.pageUrl("settings.html")),
    pill("Ahrefs", STATUS.ahrefs.connected, B.pageUrl("settings.html")),
  );
  body.append(row);
}

function renderSearchKpis(body) {
  if (!GSC || !GSC.connected) {
    disconnected(body, GSC && GSC.message ? GSC.message : "Search Console is not connected yet.");
    return;
  }
  const daily = GSC.daily || [];
  const grid = el("div", "kpi-mini");
  grid.append(
    kpiTile("Clicks", B.fmt(GSC.kpis.clicks), GSC.kpis.clicks, GSC.previous && GSC.previous.clicks, true, daily, "clicks"),
    kpiTile("Impressions", B.fmt(GSC.kpis.impressions), GSC.kpis.impressions, GSC.previous && GSC.previous.impressions, true, daily, "impressions"),
    kpiTile("Average CTR", B.pct(GSC.kpis.ctr), GSC.kpis.ctr, GSC.previous && GSC.previous.ctr, true, daily, "ctr"),
    kpiTile("Average position", GSC.kpis.position == null ? "—" : String(GSC.kpis.position), GSC.kpis.position, GSC.previous && GSC.previous.position, false, daily, "position"),
  );
  body.append(grid);
  body.append(el("p", "src", (GSC.start || "") + " to " + (GSC.end || "") + " · Search Console"));
}

function renderTrafficKpis(body) {
  if (!GA4 || !GA4.connected) {
    disconnected(body, GA4 && GA4.message ? GA4.message : "GA4 is not connected yet.");
    return;
  }
  const daily = GA4.daily || [];
  const grid = el("div", "kpi-mini");
  grid.append(
    kpiTile("Active users", B.fmt(GA4.kpis.active_users), GA4.kpis.active_users, GA4.previous && GA4.previous.active_users, true, daily, "active_users"),
    kpiTile("Sessions", B.fmt(GA4.kpis.sessions), GA4.kpis.sessions, GA4.previous && GA4.previous.sessions, true, daily, "sessions"),
    kpiTile("Views", B.fmt(GA4.kpis.views), GA4.kpis.views, GA4.previous && GA4.previous.views, true, daily, "views"),
    kpiTile("Engagement rate", B.pct(GA4.kpis.engagement_rate), GA4.kpis.engagement_rate, GA4.previous && GA4.previous.engagement_rate, true, daily, "sessions"),
  );
  body.append(grid);
  body.append(el("p", "src", (GA4.start || "") + " to " + (GA4.end || "") + " · GA4"));
}

function pctOrDash(block) {
  return block && block.percent != null ? B.pct(block.percent) : "—";
}
function frictionPct(block) {
  return block && block.percent != null ? Number(block.percent) : 0;
}
function renderClaritySummary(body) {
  if (!CLARITY || !CLARITY.connected) {
    disconnected(body, "Microsoft Clarity is not connected yet.");
    return;
  }
  const s = CLARITY.summary || {};
  const sessions = s.human_sessions ?? s.sessions ?? 0;
  const zero = !sessions;
  body.append(el("p", "src", B.fmt(sessions) + " sessions in the last " + (CLARITY.days || 3) + " days."));
  if (zero) body.append(el("p", "muted", "Clarity recorded 0 sessions in this export. The bars stay at zero rather than inventing figures."));
  const heat = safeClarityUrl(CLARITY.heatmaps_url);
  if (heat) {
    const p = el("p", "src");
    const a = link(heat, "Open Clarity heatmaps");
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    p.append(a);
    body.append(p);
  }
  const chart = el("div", "chart");
  body.append(chart);
  Charts.healthBars(chart, [
    {label: "Scroll depth", value: s.scroll_depth == null ? (zero ? 0 : null) : Number(s.scroll_depth), tone: ""},
    {label: "Rage clicks", value: frictionPct(s.rage_clicks), tone: "bad"},
    {label: "Dead clicks", value: frictionPct(s.dead_clicks), tone: "bad"},
    {label: "Quick backs", value: frictionPct(s.quickbacks), tone: "warn"},
    {label: "JavaScript errors", value: frictionPct(s.js_errors), tone: "warn"},
  ], {label: "Clarity UX health"});
  body.append(el("p", "src", (CLARITY.quota_remaining ?? "—") + " of " + (CLARITY.quota_limit || 10) + " Clarity API requests remain today (UTC)."));
}

function gscList(body, kind) {
  if (!GSC || !GSC.connected) {
    disconnected(body, "Search Console is not connected yet.");
    return;
  }
  const keyName = kind === "query" ? "query" : "page";
  const mode = kind === "query" ? QUERY_MODE : PAGE_MODE;
  const current = compareRows(GSC[kind === "query" ? "queries" : "pages"] || [], GSC[kind === "query" ? "previous_queries" : "previous_pages"] || [], keyName, "clicks");
  const hasPrev = (GSC[kind === "query" ? "previous_queries" : "previous_pages"] || []).length > 0;
  body.append(toggleRow(
    [["top", "Top"], ["rising", "Rising"], ["falling", "Falling"]],
    mode,
    (id) => {
      if (kind === "query") QUERY_MODE = id;
      else PAGE_MODE = id;
      render();
    },
  ));
  if ((mode === "rising" || mode === "falling") && !hasPrev) {
    body.append(el("p", "muted", "Previous-period comparison is not available for this range yet."));
    return;
  }
  const rule = GSC.low_ctr_rule || {impressions_min: 20, ctr_below_percent: 2};
  body.append(el("p", "cap", "Low CTR marks rows with at least " + rule.impressions_min + " impressions and CTR under " + rule.ctr_below_percent + "%."));
  const rows = rankedRows(current, mode, "clicks").slice(0, 10);
  const chart = el("div", "chart");
  body.append(chart);
  Charts.hBars(chart, rows, {
    empty: mode === "top" ? "No rows in this period." : "No " + mode + " rows against the previous period.",
    label: kind === "query" ? "Top search queries" : "Top search pages",
    name: (r) => r[keyName],
    value: (r) => r.clicks,
    meta: (r) => B.fmt(r.clicks) + " clicks · " + B.pct(r.ctr) + " · pos " + (r.position == null ? "—" : r.position),
    badge: (r) => (r.low_ctr ? "Low CTR" : ""),
  });
}
function renderSearchQueries(body) { gscList(body, "query"); }
function renderSearchPages(body) { gscList(body, "page"); }
function renderSearchChart(body) {
  const chart = el("div", "chart");
  body.append(chart);
  if (!GSC || !GSC.connected) {
    B.empty(chart, "Search Console is not connected yet.", B.pageUrl("settings.html"));
    return;
  }
  Charts.lineChart(chart, {current: GSC.daily || [], previous: GSC.previous_daily || []}, {
    leftKey: "clicks", leftLabel: "Clicks", area: true, label: "Daily search clicks", empty: "No daily rows for this period.",
  });
}
function renderTrendChart(body) {
  body.append(toggleRow(
    [["clicks_impressions", "Clicks & Impressions"], ["clicks_sessions", "Clicks & Sessions"]],
    TREND_MODE,
    (id) => { TREND_MODE = id; render(); },
  ));
  const chart = el("div", "chart");
  body.append(chart);
  if (TREND_MODE === "clicks_sessions") {
    if ((!GSC || !GSC.connected) && (!GA4 || !GA4.connected)) {
      B.empty(chart, "Search Console and GA4 are not connected yet.", B.pageUrl("settings.html"));
      return;
    }
    const gscDays = (GSC && GSC.connected && GSC.daily) || [];
    const ga4Map = new Map(((GA4 && GA4.connected && GA4.daily) || []).map((r) => [r.date, r]));
    const dates = [...new Set(gscDays.map((r) => r.date).concat([...ga4Map.keys()]))].sort();
    const current = dates.map((date) => ({
      date,
      clicks: (gscDays.find((r) => r.date === date) || {}).clicks || 0,
      sessions: (ga4Map.get(date) || {}).sessions || 0,
    }));
    const prevGsc = new Map(((GSC && GSC.previous_daily) || []).map((r, i) => [i, r]));
    const previous = current.map((_, i) => ({
      date: (GSC && GSC.previous_daily && GSC.previous_daily[i] && GSC.previous_daily[i].date) || "",
      clicks: (prevGsc.get(i) || {}).clicks || 0,
      sessions: ((GA4 && GA4.previous_daily && GA4.previous_daily[i]) || {}).sessions || 0,
    }));
    Charts.lineChart(chart, {current, previous: previous.some((r) => r.clicks || r.sessions) ? previous : []}, {
      leftKey: "clicks", rightKey: "sessions", leftLabel: "Clicks", rightLabel: "Sessions",
      label: "Search clicks and GA4 sessions", empty: "No daily rows for this period.",
    });
    return;
  }
  if (!GSC || !GSC.connected) {
    B.empty(chart, "Search Console is not connected yet.", B.pageUrl("settings.html"));
    return;
  }
  Charts.lineChart(chart, {current: GSC.daily || [], previous: GSC.previous_daily || []}, {
    leftKey: "clicks", rightKey: "impressions", leftLabel: "Clicks", rightLabel: "Impressions",
    area: true, label: "Search clicks and impressions", empty: "No daily rows for this period.",
  });
}
function renderRankingBands(body) {
  if (!GSC || !GSC.connected) {
    disconnected(body, "Search Console is not connected yet.");
    return;
  }
  const chart = el("div", "chart");
  body.append(chart);
  Charts.vBars(chart, GSC.position_bands || [], {
    empty: "No query positions in this period.",
    label: "Queries by ranking band",
    name: (r) => r.label,
    value: (r) => r.queries,
    fmt: (v) => B.fmt(v),
  });
  body.append(el("p", "cap", "Pos 11–20 is striking distance. Counts are queries returned for this period, not estimated."));
}
function renderTrafficChart(body) {
  const chart = el("div", "chart");
  body.append(chart);
  if (!GA4 || !GA4.connected) {
    B.empty(chart, "GA4 is not connected yet.", B.pageUrl("settings.html"));
    return;
  }
  Charts.lineChart(chart, {current: GA4.daily || [], previous: GA4.previous_daily || []}, {
    leftKey: "sessions", leftLabel: "Sessions", area: true, label: "Daily GA4 sessions", empty: "No daily rows for this period.",
  });
}
function renderTrafficChannels(body) {
  if (!GA4 || !GA4.connected) {
    disconnected(body, "GA4 is not connected yet.");
    return;
  }
  const chart = el("div", "chart");
  body.append(chart);
  Charts.donut(chart, GA4.channels || [], {
    empty: "No channel rows for this period.",
    label: "Sessions by channel",
    name: (d) => d.channel || "Unassigned",
    value: (d) => d.sessions,
    fmt: B.fmt,
    centre: "Sessions",
  });
}
function renderTrafficPages(body) {
  if (!GA4 || !GA4.connected) {
    disconnected(body, "GA4 is not connected yet.");
    return;
  }
  const current = compareRows(GA4.pages || [], GA4.previous_pages || [], "path", "views");
  const hasPrev = (GA4.previous_pages || []).length > 0;
  body.append(toggleRow(
    [["top", "Top"], ["rising", "Rising"], ["falling", "Falling"]],
    TRAFFIC_PAGE_MODE,
    (id) => { TRAFFIC_PAGE_MODE = id; render(); },
  ));
  if ((TRAFFIC_PAGE_MODE === "rising" || TRAFFIC_PAGE_MODE === "falling") && !hasPrev) {
    body.append(el("p", "muted", "Previous-period comparison is not available for this range yet."));
    return;
  }
  const rows = rankedRows(current, TRAFFIC_PAGE_MODE, "views").slice(0, 10);
  const chart = el("div", "chart");
  body.append(chart);
  Charts.hBars(chart, rows, {
    empty: TRAFFIC_PAGE_MODE === "top" ? "No pages in this period." : "No " + TRAFFIC_PAGE_MODE + " pages against the previous period.",
    label: "Top traffic pages",
    name: (r) => r.path || r.title,
    value: (r) => r.views,
    meta: (r) => B.fmt(r.views) + " views · " + B.fmt(r.sessions) + " sessions",
  });
}
function renderDeviceSplit(body) {
  const gscReady = GSC && GSC.connected;
  const ga4Ready = GA4 && GA4.connected;
  if (!gscReady && !ga4Ready) {
    disconnected(body, "Connect Search Console or GA4 in Settings to see device split.");
    return;
  }
  const devices = ["Mobile", "Desktop", "Tablet"];
  const gscMap = new Map(((GSC && GSC.devices) || []).map((r) => [r.device, r]));
  const ga4Map = new Map(((GA4 && GA4.devices) || []).map((r) => [r.device, r]));
  const rows = devices.map((device) => ({
    device,
    clicks: (gscMap.get(device) || {}).clicks || 0,
    ctr: (gscMap.get(device) || {}).ctr,
    sessions: (ga4Map.get(device) || {}).sessions || 0,
  }));
  if (gscReady) {
    body.append(el("p", "cap", "Search Console clicks"));
    const gscChart = el("div", "chart");
    body.append(gscChart);
    Charts.deviceBars(gscChart, rows, {empty: "No Search Console device rows.", label: "Search clicks by device", value: (r) => r.clicks, fmt: B.fmt});
    body.append(el("p", "src", rows.map((r) => r.device + " CTR " + B.pct(r.ctr)).join(" · ")));
  }
  if (ga4Ready) {
    body.append(el("p", "cap", "GA4 sessions"));
    const ga4Chart = el("div", "chart");
    body.append(ga4Chart);
    Charts.deviceBars(ga4Chart, rows, {empty: "No GA4 device rows.", label: "GA4 sessions by device", value: (r) => r.sessions, fmt: B.fmt});
  }
  if (gscReady && !(GSC.devices || []).length) body.append(el("p", "muted", "Search Console device split is unavailable for this period."));
  if (ga4Ready && !(GA4.devices || []).length) body.append(el("p", "muted", "GA4 device split is unavailable for this period."));
}
function renderClarityPages(body) {
  if (!CLARITY || !CLARITY.connected) {
    disconnected(body, "Microsoft Clarity is not connected yet.");
    return;
  }
  const heat = safeClarityUrl(CLARITY.heatmaps_url);
  if (heat) {
    const p = el("p", "src");
    const a = link(heat, "Open Clarity heatmaps");
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    p.append(a);
    body.append(p);
  }
  body.append(tableWrap(
    ["Page", "Sessions", "Scroll", "Rage %", "Dead %"],
    CLARITY.pages || [],
    "No page rows in this export.",
    (r) => {
      const tr = document.createElement("tr");
      tr.append(
        B.td(r.url, "t"),
        B.td(B.fmt(r.human_sessions ?? r.sessions), "n"),
        B.td(r.scroll_depth == null ? "" : B.pct(r.scroll_depth), "n"),
        B.td(r.RageClickCount && r.RageClickCount.percent != null ? B.pct(r.RageClickCount.percent) : "", "n"),
        B.td(r.DeadClickCount && r.DeadClickCount.percent != null ? B.pct(r.DeadClickCount.percent) : "", "n"),
      );
      return tr;
    },
  ));
}
function renderQuickLinks(body) {
  const grid = el("div", "quick-links");
  [
    [B.pageUrl("traffic.html"), "Traffic"],
    [B.pageUrl("search.html"), "Search"],
    [B.pageUrl("reports.html"), "Reports"],
    [B.pageUrl("clarity.html"), "Heatmaps & UX"],
    [B.pageUrl("tools.html"), "Tools"],
    [B.pageUrl("settings.html"), "Settings"],
    ["https://analytics.google.com/analytics/web/", "Open GA4"],
    ["https://search.google.com/search-console", "Open Search Console"],
  ].forEach(([href, label]) => {
    const a = link(href, label);
    if (href.startsWith("https://")) {
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    }
    grid.append(a);
  });
  const heat = CLARITY && safeClarityUrl(CLARITY.heatmaps_url);
  const clarity = link(heat || "https://clarity.microsoft.com/", heat ? "Open Clarity heatmaps" : "Open Clarity");
  clarity.target = "_blank";
  clarity.rel = "noopener noreferrer";
  grid.append(clarity);
  body.append(grid);
}
function renderNotes(body, widget) {
  const area = document.createElement("textarea");
  area.maxLength = 4000;
  area.rows = 6;
  area.placeholder = "Scratch notes for this site. Saved on the server.";
  area.value = widget.text || "";
  area.setAttribute("aria-label", "SEO notes");
  area.addEventListener("input", () => {
    const current = widgetById(widget.id);
    if (current) current.text = area.value.slice(0, 4000);
    scheduleSave();
  });
  body.append(area);
  body.append(el("p", "src", "Saved with the dashboard layout. Plain text only."));
}
function renderAhrefs(body) {
  if (!STATUS || !STATUS.ahrefs.connected) {
    disconnected(body, "Not connected — add key in Settings.");
    return;
  }
  const form = el("form", "site");
  form.append(el("p", "cap", "Live from Ahrefs. Compare your site with up to four competitors."));
  const siteLab = el("label", "f", "Your site");
  const site = document.createElement("input");
  site.type = "text";
  site.autocomplete = "off";
  site.placeholder = "example.co.uk";
  siteLab.append(site);
  const compLab = el("label", "f", "Competitors (comma separated, up to 4)");
  const comp = document.createElement("input");
  comp.type = "text";
  comp.autocomplete = "off";
  comp.placeholder = "rival.co.uk, other.com";
  compLab.append(comp);
  const btn = el("button", "", "Check");
  btn.type = "submit";
  const err = el("p", "err");
  err.hidden = true;
  const chart = el("div", "chart");
  chart.hidden = DR.length === 0;
  form.append(siteLab, compLab, btn, err, chart);
  if (DR.length) {
    Charts.hBars(chart, DR, {
      empty: "Ahrefs returned no domains.",
      label: "Domain Rating for your site and competitors",
      name: (d) => d.label,
      value: (d) => d.value == null ? 0 : d.value,
      meta: (d) => d.value == null ? "n/a" : String(d.value),
    });
  }
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const siteName = cleanDomain(site.value);
    const comps = comp.value.split(/[,\s]+/).map(cleanDomain).filter(Boolean).slice(0, 4);
    const list = [siteName, ...comps].filter((d, i, a) => d && a.indexOf(d) === i);
    if (!siteName || !list.every((d) => DOMAIN_RE.test(d))) {
      err.textContent = "Enter plain domain names, such as example.co.uk.";
      err.hidden = false;
      return;
    }
    err.hidden = true;
    btn.disabled = true;
    try {
      const r = await fetch(B.api("/dr?domains=" + encodeURIComponent(list.join(","))), {cache: "no-store"});
      const payload = await r.json();
      if (!r.ok) throw new Error(payload.error?.message || "Lookup failed.");
      DR = payload.domain_rating.targets.map((t) => ({domain: t.target, dr: t.domain_rating, label: t.target, value: t.domain_rating}));
      render();
    } catch (x) {
      err.textContent = x.message;
      err.hidden = false;
    } finally {
      btn.disabled = false;
    }
  });
  body.append(form);
}

const RENDER = {
  status: renderStatus,
  search_kpis: renderSearchKpis,
  traffic_kpis: renderTrafficKpis,
  clarity_summary: renderClaritySummary,
  search_queries: renderSearchQueries,
  search_pages: renderSearchPages,
  search_chart: renderSearchChart,
  trend_chart: renderTrendChart,
  ranking_bands: renderRankingBands,
  traffic_channels: renderTrafficChannels,
  traffic_pages: renderTrafficPages,
  traffic_chart: renderTrafficChart,
  device_split: renderDeviceSplit,
  clarity_pages: renderClarityPages,
  quick_links: renderQuickLinks,
  notes: renderNotes,
  ahrefs: renderAhrefs,
};

function moveWidget(index, dir) {
  const next = index + dir;
  if (next < 0 || next >= LAYOUT.widgets.length) return;
  const copy = LAYOUT.widgets.slice();
  const [item] = copy.splice(index, 1);
  copy.splice(next, 0, item);
  LAYOUT.widgets = copy;
  render();
  scheduleSave();
}
function toolbar(widget, index) {
  const bar = el("div", "widget-toolbar");
  const handle = el("button", "ghost drag-handle", "Drag");
  handle.type = "button";
  handle.setAttribute("aria-label", "Drag to reorder " + (catalogueItem(widget.type)?.[1] || widget.type));
  handle.addEventListener("pointerdown", (e) => startDrag(e, widget.id));
  const up = el("button", "ghost", "Move up");
  up.type = "button";
  up.disabled = index === 0;
  up.addEventListener("click", () => moveWidget(index, -1));
  const down = el("button", "ghost", "Move down");
  down.type = "button";
  down.disabled = index === LAYOUT.widgets.length - 1;
  down.addEventListener("click", () => moveWidget(index, 1));
  const width = el("button", "ghost", widget.size === "full" ? "Width: Full" : "Width: Half");
  width.type = "button";
  width.addEventListener("click", () => {
    const current = widgetById(widget.id);
    if (!current) return;
    current.size = current.size === "full" ? "half" : "full";
    render();
    scheduleSave();
  });
  const remove = el("button", "ghost", "Remove");
  remove.type = "button";
  remove.addEventListener("click", () => {
    LAYOUT.widgets = LAYOUT.widgets.filter((w) => w.id !== widget.id);
    render();
    scheduleSave();
  });
  bar.append(handle, up, down, width, remove);
  return bar;
}

function widgetCard(widget, index) {
  const meta = catalogueItem(widget.type) || [widget.type, widget.type, ""];
  const card = el("article", "card widget " + widget.size + (editing ? " editing" : ""));
  card.dataset.id = widget.id;
  card.dataset.type = widget.type;
  if (editing) card.append(toolbar(widget, index));
  card.append(el("h2", "", meta[1]));
  if (meta[2]) card.append(el("p", "cap", meta[2]));
  const body = el("div", "widget-body");
  const draw = RENDER[widget.type];
  if (draw) draw(body, widget);
  else body.append(el("p", "muted", "This widget is not available."));
  card.append(body);
  return card;
}

function render() {
  const grid = $("dashGrid");
  if (!LAYOUT.widgets.length) {
    const empty = el("div", "card");
    empty.append(el("p", "muted", editing ? "No widgets yet. Use Add widget to start." : "No widgets on this dashboard. Choose Customise to add some."));
    grid.replaceChildren(empty);
  } else {
    grid.replaceChildren(...LAYOUT.widgets.map(widgetCard));
  }
  fillAddList();
  updateTake();
  requestAnimationFrame(() => Charts.redrawLines(grid));
}

function updateTake() {
  const bits = [];
  if (GSC && GSC.connected) bits.push(B.fmt(GSC.kpis.clicks) + " search clicks");
  if (GA4 && GA4.connected) bits.push(B.fmt(GA4.kpis.active_users) + " active users");
  const site = B.siteLabel();
  $("take").textContent = bits.length
    ? (site ? site + " · " : "") + bits.join(" · ") + "."
    : (site ? site + ". " : "") + "Connect Google, Clarity or Ahrefs in Settings to see live figures. Nothing here is estimated.";
}

function fillAddList() {
  const list = $("addList");
  const used = usedTypes();
  list.replaceChildren(...CATALOGUE.map(([type, title, desc]) => {
    const btn = el("button", "widget-choice");
    btn.type = "button";
    btn.append(el("strong", "", title), el("span", "muted", used.has(type) ? desc + " Already on the dashboard." : desc));
    btn.disabled = used.has(type);
    btn.addEventListener("click", () => {
      if (usedTypes().has(type)) return;
      const widget = {id: type, type, size: FULL_TYPES.has(type) ? "full" : "half"};
      if (type === "notes") widget.text = "";
      LAYOUT.widgets.push(widget);
      render();
      scheduleSave();
    });
    return btn;
  }));
}

function setEditing(on) {
  editing = on;
  $("btnCustomise").hidden = on;
  $("btnDone").hidden = !on;
  $("editBar").hidden = !on;
  $("resetConfirm").hidden = true;
  if (!on) closeAdd();
  render();
}
function openAdd() {
  $("addPanel").hidden = false;
  $("addScrim").hidden = false;
  fillAddList();
  $("addPanel").querySelector("button")?.focus();
}
function closeAdd() {
  $("addPanel").hidden = true;
  $("addScrim").hidden = true;
}

function payload() {
  return {
    widgets: LAYOUT.widgets.map((w) => {
      const item = {id: w.id, type: w.type, size: w.size};
      if (w.type === "notes") item.text = String(w.text || "").slice(0, 4000);
      return item;
    }),
  };
}
function scheduleSave() {
  setSave("Saving…");
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveLayout, 400);
}
async function saveLayout() {
  setSave("Saving…");
  try {
    const r = await fetch(B.api("/dashboard/layout"), {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload()),
      cache: "no-store",
    });
    const body = await r.json();
    if (!r.ok) throw new Error(body.error?.message || "Could not save the dashboard.");
    setSave("Saved", "ok");
  } catch (err) {
    setSave(err.message || "Could not save", "bad");
  }
}

function startDrag(e, id) {
  if (!editing || (e.pointerType === "mouse" && e.button !== 0)) return;
  const card = $("dashGrid").querySelector('[data-id="' + id + '"]');
  if (!card) return;
  e.preventDefault();
  const rect = card.getBoundingClientRect();
  const placeholder = el("div", "widget-placeholder " + (card.classList.contains("full") ? "full" : "half"));
  placeholder.style.minHeight = rect.height + "px";
  card.after(placeholder);
  const ghost = card.cloneNode(true);
  ghost.classList.add("widget-ghost");
  ghost.style.width = rect.width + "px";
  ghost.style.left = rect.left + "px";
  ghost.style.top = rect.top + "px";
  document.body.append(ghost);
  card.classList.add("dragging");
  card.hidden = true;
  drag = {
    id,
    card,
    placeholder,
    ghost,
    dx: e.clientX - rect.left,
    dy: e.clientY - rect.top,
    pointer: e.pointerId,
  };
  card.setPointerCapture?.(e.pointerId);
  window.addEventListener("pointermove", onDragMove, {passive: false});
  window.addEventListener("pointerup", onDragEnd);
  window.addEventListener("pointercancel", onDragEnd);
}
function onDragMove(e) {
  if (!drag) return;
  e.preventDefault();
  drag.ghost.style.left = (e.clientX - drag.dx) + "px";
  drag.ghost.style.top = (e.clientY - drag.dy) + "px";
  const grid = $("dashGrid");
  const others = [...grid.querySelectorAll(".widget")].filter((n) => n !== drag.card);
  let placed = false;
  for (const node of others) {
    const r = node.getBoundingClientRect();
    const before = e.clientY < r.top + r.height / 2 || (Math.abs(e.clientY - (r.top + r.height / 2)) < r.height / 2 && e.clientX < r.left + r.width / 2);
    if (e.clientY < r.bottom && e.clientY > r.top - 12) {
      if (before) node.before(drag.placeholder);
      else node.after(drag.placeholder);
      placed = true;
      break;
    }
  }
  if (!placed && others.length) {
    const last = others[others.length - 1].getBoundingClientRect();
    if (e.clientY > last.bottom) grid.append(drag.placeholder);
  }
  if (e.clientY < 48) window.scrollBy(0, -16);
  if (e.clientY > window.innerHeight - 48) window.scrollBy(0, 16);
}
function onDragEnd() {
  if (!drag) return;
  window.removeEventListener("pointermove", onDragMove, {passive: false});
  window.removeEventListener("pointerup", onDragEnd);
  window.removeEventListener("pointercancel", onDragEnd);
  drag.placeholder.replaceWith(drag.card);
  drag.card.hidden = false;
  drag.card.classList.remove("dragging");
  drag.ghost.remove();
  const ids = [...$("dashGrid").querySelectorAll(".widget")].map((n) => n.dataset.id);
  LAYOUT.widgets = ids.map((id) => LAYOUT.widgets.find((w) => w.id === id)).filter(Boolean);
  drag = null;
  render();
  scheduleSave();
}

async function loadLayout() {
  try {
    const r = await fetch(B.api("/dashboard/layout"), {cache: "no-store"});
    const body = await r.json();
    if (r.ok && body && Array.isArray(body.widgets)) {
      const known = new Set(CATALOGUE.map((row) => row[0]));
      LAYOUT = {widgets: body.widgets.filter((w) => w && known.has(w.type))};
      if (!LAYOUT.widgets.length) LAYOUT = structuredClone(DEFAULT_LAYOUT);
    } else LAYOUT = structuredClone(DEFAULT_LAYOUT);
  } catch {
    LAYOUT = structuredClone(DEFAULT_LAYOUT);
  }
}

async function loadData() {
  const range = B.range();
  $("rangeCap").textContent = "Showing the last " + range.replace("d", "") + " days for Search Console and GA4. Clarity covers the last 3 days.";
  STATUS = await fetch(B.api("/status"), {cache: "no-store"}).then((r) => r.json());
  const jobs = [
    STATUS.google.ga4_ready ? fetch(B.api("/ga4?range=" + range), {cache: "no-store"}).then((r) => r.json()) : Promise.resolve({connected: false}),
    STATUS.google.gsc_ready ? fetch(B.api("/gsc?range=" + range), {cache: "no-store"}).then((r) => r.json()) : Promise.resolve({connected: false}),
    STATUS.clarity.connected ? fetch(B.api("/clarity?days=3"), {cache: "no-store"}).then((r) => r.json()) : Promise.resolve({connected: false}),
  ];
  [GA4, GSC, CLARITY] = await Promise.all(jobs);
  render();
}

$("btnCustomise").addEventListener("click", () => setEditing(true));
$("btnDone").addEventListener("click", () => setEditing(false));
$("btnAdd").addEventListener("click", openAdd);
$("btnAddClose").addEventListener("click", closeAdd);
$("addScrim").addEventListener("click", closeAdd);
$("btnReset").addEventListener("click", () => { $("resetConfirm").hidden = false; });
$("btnResetNo").addEventListener("click", () => { $("resetConfirm").hidden = true; });
$("btnResetYes").addEventListener("click", () => {
  LAYOUT = structuredClone(DEFAULT_LAYOUT);
  $("resetConfirm").hidden = true;
  render();
  scheduleSave();
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  if (!$("addPanel").hidden) {
    closeAdd();
    return;
  }
  if (wideView && !document.fullscreenElement) exitWideView();
});
$("btnWide").addEventListener("click", () => toggleWideView());
document.addEventListener("fullscreenchange", () => {
  if (document.fullscreenElement) {
    enteredBrowserFullscreen = true;
    if (!wideView) applyWideView(true);
    return;
  }
  if (enteredBrowserFullscreen) {
    enteredBrowserFullscreen = false;
    if (wideView) {
      applyWideView(false);
      writeWidePref(false);
    }
  }
});

$("btnPrint").addEventListener("click", () => window.print());
$("btnSnap").addEventListener("click", () => {
  const doc = document.documentElement.cloneNode(true);
  doc.classList.remove("dash-wide");
  doc.querySelectorAll("script, .export, .dash-actions, .edit-bar, form.site, .top, .side, .drawer, .scrim, .site-modal, .foot, .widget-toolbar, .widget-panel").forEach((n) => n.remove());
  const stamp = new Date().toISOString().slice(0, 10);
  const blob = new Blob(["<!doctype html>\n" + doc.outerHTML], {type: "text/html"});
  const a = Object.assign(document.createElement("a"), {href: URL.createObjectURL(blob), download: "seo-board-" + stamp + ".html"});
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});

B.bindRange($("range"), () => loadData());
window.addEventListener("resize", () => { clearTimeout(window._rz); window._rz = setTimeout(render, 150); });

(async () => {
  await B.ready;
  if (readWidePref()) applyWideView(true, false);
  else syncWideButton();
  await loadLayout();
  render();
  await loadData();
})();
})();
