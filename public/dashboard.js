(() => {
const B = window.Board, $ = B.qs;
const CATALOGUE = [
  ["status", "Connection status", "GA4, Search Console, Clarity and Ahrefs."],
  ["search_kpis", "Search KPIs", "Clicks, impressions, CTR and average position."],
  ["traffic_kpis", "Traffic KPIs", "Active users, sessions, views and engagement."],
  ["clarity_summary", "Clarity summary", "Sessions, scroll depth, friction and daily quota."],
  ["search_queries", "Top search queries", "Search Console queries by clicks."],
  ["search_pages", "Top search pages", "Search Console pages by clicks."],
  ["search_chart", "Daily search clicks", "Search Console clicks over the selected range."],
  ["traffic_channels", "Traffic channels", "GA4 sessions by default channel group."],
  ["traffic_pages", "Top traffic pages", "GA4 pages by views."],
  ["traffic_chart", "Daily sessions", "GA4 sessions over the selected range."],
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
    {id: "clarity_summary", type: "clarity_summary", size: "half"},
    {id: "search_chart", type: "search_chart", size: "half"},
    {id: "traffic_chart", type: "traffic_chart", size: "half"},
    {id: "ahrefs", type: "ahrefs", size: "full"},
    {id: "quick_links", type: "quick_links", size: "full"},
  ],
};
const DOMAIN_RE = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$/;
const cleanDomain = (s) => s.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/[\/?#].*$/, "");

let LAYOUT = {widgets: []};
let STATUS = null, GA4 = null, GSC = null, CLARITY = null, DR = [];
let editing = false;
let saveTimer = 0;
let drag = null;

function catalogueItem(type) {
  return CATALOGUE.find((row) => row[0] === type);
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
function kpiBlock(label, value, sub) {
  const card = el("div", "kpi-cell");
  card.append(el("div", "kl", label), el("div", "kv", value), el("div", "sub", sub || ""));
  return card;
}
function changeLine(cur, prev, goodWhenUp) {
  const sub = el("div", "sub");
  B.setChange(sub, B.chg(cur, prev), goodWhenUp);
  return sub;
}
function disconnected(card, text) {
  B.empty(card, text || "Connect in Settings.", "settings.html");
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
    pill("GA4", STATUS.google.ga4_ready, STATUS.google.ga4_ready ? "traffic.html" : "settings.html"),
    pill("Search Console", STATUS.google.gsc_ready, STATUS.google.gsc_ready ? "search.html" : "settings.html"),
    pill("Clarity", STATUS.clarity.connected, STATUS.clarity.connected ? "clarity.html" : "settings.html"),
    pill("Ahrefs", STATUS.ahrefs.connected, "settings.html"),
  );
  body.append(row);
}

function renderSearchKpis(body) {
  if (!GSC || !GSC.connected) {
    disconnected(body, GSC && GSC.message ? GSC.message : "Search Console is not connected yet.");
    return;
  }
  const grid = el("div", "kpi-mini");
  const clicks = kpiBlock("Clicks", B.fmt(GSC.kpis.clicks), "");
  clicks.append(changeLine(GSC.kpis.clicks, GSC.previous && GSC.previous.clicks, true));
  const impr = kpiBlock("Impressions", B.fmt(GSC.kpis.impressions), "");
  impr.append(changeLine(GSC.kpis.impressions, GSC.previous && GSC.previous.impressions, true));
  const ctr = kpiBlock("Average CTR", B.pct(GSC.kpis.ctr), "");
  ctr.append(changeLine(GSC.kpis.ctr, GSC.previous && GSC.previous.ctr, true));
  const pos = kpiBlock("Average position", GSC.kpis.position == null ? "—" : String(GSC.kpis.position), "Lower is better");
  const posChg = GSC.kpis.position == null || !GSC.previous || GSC.previous.position == null
    ? null
    : Math.round((GSC.kpis.position - GSC.previous.position) * 10) / 10;
  const posSub = el("div", "sub");
  posSub.textContent = posChg == null ? "no earlier period" : ((posChg > 0 ? "+" : "") + posChg + " places");
  if (posChg) posSub.classList.add(posChg < 0 ? "good" : "bad");
  pos.append(posSub);
  grid.append(clicks, impr, ctr, pos);
  body.append(grid);
  body.append(el("p", "src", (GSC.start || "") + " to " + (GSC.end || "") + " · Search Console"));
}

function renderTrafficKpis(body) {
  if (!GA4 || !GA4.connected) {
    disconnected(body, GA4 && GA4.message ? GA4.message : "GA4 is not connected yet.");
    return;
  }
  const grid = el("div", "kpi-mini");
  const users = kpiBlock("Active users", B.fmt(GA4.kpis.active_users), "");
  users.append(changeLine(GA4.kpis.active_users, GA4.previous && GA4.previous.active_users, true));
  const sess = kpiBlock("Sessions", B.fmt(GA4.kpis.sessions), "");
  sess.append(changeLine(GA4.kpis.sessions, GA4.previous && GA4.previous.sessions, true));
  const views = kpiBlock("Views", B.fmt(GA4.kpis.views), "");
  views.append(changeLine(GA4.kpis.views, GA4.previous && GA4.previous.views, true));
  grid.append(users, sess, views, kpiBlock("Engagement rate", B.pct(GA4.kpis.engagement_rate), "Engaged sessions"));
  body.append(grid);
  body.append(el("p", "src", (GA4.start || "") + " to " + (GA4.end || "") + " · GA4"));
}

function pctOrDash(block) {
  return block && block.percent != null ? B.pct(block.percent) : "—";
}
function renderClaritySummary(body) {
  if (!CLARITY || !CLARITY.connected) {
    disconnected(body, "Microsoft Clarity is not connected yet.");
    return;
  }
  const s = CLARITY.summary || {};
  const grid = el("div", "kpi-mini");
  grid.append(
    kpiBlock("Sessions", B.fmt(s.human_sessions ?? s.sessions), "Last " + (CLARITY.days || 3) + " days"),
    kpiBlock("Scroll depth", s.scroll_depth == null ? "—" : B.pct(s.scroll_depth), "Average"),
    kpiBlock("Dead clicks", pctOrDash(s.dead_clicks), "Share of sessions"),
    kpiBlock("Rage clicks", pctOrDash(s.rage_clicks), "Share of sessions"),
    kpiBlock("Quickbacks", pctOrDash(s.quickbacks), "Share of sessions"),
    kpiBlock("Excessive scrolling", pctOrDash(s.excessive_scroll), "Share of sessions"),
  );
  body.append(grid);
  body.append(el("p", "src", (CLARITY.quota_remaining ?? "—") + " of " + (CLARITY.quota_limit || 10) + " Clarity API requests remain today (UTC)."));
}

function renderSearchQueries(body) {
  if (!GSC || !GSC.connected) {
    disconnected(body, "Search Console is not connected yet.");
    return;
  }
  body.append(tableWrap(
    ["Query", "Clicks", "Impr.", "CTR", "Pos."],
    GSC.queries || [],
    "No queries in this period.",
    (r) => gscRow(r, "query"),
  ));
}
function renderSearchPages(body) {
  if (!GSC || !GSC.connected) {
    disconnected(body, "Search Console is not connected yet.");
    return;
  }
  body.append(tableWrap(
    ["Page", "Clicks", "Impr.", "CTR", "Pos."],
    GSC.pages || [],
    "No pages in this period.",
    (r) => gscRow(r, "page"),
  ));
}
function renderSearchChart(body) {
  const chart = el("div", "chart");
  body.append(chart);
  if (!GSC || !GSC.connected) {
    B.empty(chart, "Search Console is not connected yet.", "settings.html");
    return;
  }
  B.lineChart(chart, GSC.daily || [], "clicks", "Daily search clicks");
}
function renderTrafficChart(body) {
  const chart = el("div", "chart");
  body.append(chart);
  if (!GA4 || !GA4.connected) {
    B.empty(chart, "GA4 is not connected yet.", "settings.html");
    return;
  }
  B.lineChart(chart, GA4.daily || [], "sessions", "Daily GA4 sessions");
}
function renderTrafficChannels(body) {
  if (!GA4 || !GA4.connected) {
    disconnected(body, "GA4 is not connected yet.");
    return;
  }
  const chart = el("div", "chart");
  body.append(chart);
  B.hbars(chart, GA4.channels || [], {
    empty: "No channel rows for this period.",
    label: (d) => d.channel,
    value: (d) => d.sessions,
    fmt: B.fmt,
    hi: (d) => /organic search/i.test(d.channel),
    aria: "Bar chart of sessions by channel",
  });
}
function renderTrafficPages(body) {
  if (!GA4 || !GA4.connected) {
    disconnected(body, "GA4 is not connected yet.");
    return;
  }
  body.append(tableWrap(
    ["Page", "Views", "Users", "Sessions"],
    GA4.pages || [],
    "No pages in this period.",
    (row) => {
      const tr = document.createElement("tr");
      tr.append(B.td(row.path || row.title, "t"), B.td(B.fmt(row.views), "n"), B.td(B.fmt(row.users), "n"), B.td(B.fmt(row.sessions), "n"));
      return tr;
    },
  ));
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
    ["traffic.html", "Traffic"],
    ["search.html", "Search"],
    ["clarity.html", "Heatmaps & UX"],
    ["tools.html", "Tools"],
    ["settings.html", "Settings"],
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
    B.hbars(chart, DR, {
      empty: "Ahrefs returned no domains.", max: 100, label: (d) => d.label, value: (d) => d.value,
      fmt: (v) => String(v), hi: (d, i) => i === 0, aria: "Bar chart of Domain Rating for your site and competitors",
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
      const r = await fetch("api/dr?domains=" + encodeURIComponent(list.join(",")), {cache: "no-store"});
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
  traffic_channels: renderTrafficChannels,
  traffic_pages: renderTrafficPages,
  traffic_chart: renderTrafficChart,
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
}

function updateTake() {
  const bits = [];
  if (GSC && GSC.connected) bits.push(B.fmt(GSC.kpis.clicks) + " search clicks");
  if (GA4 && GA4.connected) bits.push(B.fmt(GA4.kpis.active_users) + " active users");
  $("take").textContent = bits.length ? bits.join(" · ") + "." : "Connect Google, Clarity or Ahrefs in Settings to see live figures. Nothing here is estimated.";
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
      const widget = {id: type, type, size: type === "status" || type === "quick_links" || type === "notes" || type === "ahrefs" ? "full" : "half"};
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
    const r = await fetch("api/dashboard/layout", {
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
    const r = await fetch("api/dashboard/layout", {cache: "no-store"});
    const body = await r.json();
    if (r.ok && body && Array.isArray(body.widgets)) LAYOUT = body;
    else LAYOUT = structuredClone(DEFAULT_LAYOUT);
  } catch {
    LAYOUT = structuredClone(DEFAULT_LAYOUT);
  }
}

async function loadData() {
  const range = B.range();
  $("rangeCap").textContent = "Showing the last " + range.replace("d", "") + " days for Search Console and GA4. Clarity covers the last 3 days.";
  STATUS = await fetch("api/status", {cache: "no-store"}).then((r) => r.json());
  const jobs = [
    STATUS.google.ga4_ready ? fetch("api/ga4?range=" + range, {cache: "no-store"}).then((r) => r.json()) : Promise.resolve({connected: false}),
    STATUS.google.gsc_ready ? fetch("api/gsc?range=" + range, {cache: "no-store"}).then((r) => r.json()) : Promise.resolve({connected: false}),
    STATUS.clarity.connected ? fetch("api/clarity?days=3", {cache: "no-store"}).then((r) => r.json()) : Promise.resolve({connected: false}),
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
  if (e.key === "Escape" && !$("addPanel").hidden) closeAdd();
});

$("btnPrint").addEventListener("click", () => window.print());
$("btnSnap").addEventListener("click", () => {
  const doc = document.documentElement.cloneNode(true);
  doc.querySelectorAll("script, .export, .dash-actions, .edit-bar, form.site, .top, .drawer, .scrim, .foot, .widget-toolbar, .widget-panel").forEach((n) => n.remove());
  const stamp = new Date().toISOString().slice(0, 10);
  const blob = new Blob(["<!doctype html>\n" + doc.outerHTML], {type: "text/html"});
  const a = Object.assign(document.createElement("a"), {href: URL.createObjectURL(blob), download: "seo-board-" + stamp + ".html"});
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});

B.bindRange($("range"), () => loadData());
window.addEventListener("resize", () => { clearTimeout(window._rz); window._rz = setTimeout(render, 150); });

(async () => {
  await loadLayout();
  render();
  await loadData();
})();
})();
