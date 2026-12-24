window.Board = window.Board || {};

(() => {
  const pages = [
    ["index.html", "Overview"],
    ["traffic.html", "Traffic"],
    ["search.html", "Search"],
    ["reports.html", "Reports"],
    ["clarity.html", "Heatmaps & UX"],
    ["tools.html", "Tools"],
    ["settings.html", "Settings"],
  ];
  const here = (location.pathname.split("/").pop() || "index.html").toLowerCase();
  const current = here === "" || here === "/" ? "index.html" : here;
  const pageLabel = pages.find((p) => p[0] === current)?.[1] || "";
  const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,39}$/;

  const state = {
    slug: "",
    defaultSite: "tomlowndes",
    sites: [],
    ready: false,
    error: "",
  };

  function querySite() {
    return (new URLSearchParams(location.search).get("site") || "").trim();
  }
  function storedSite() {
    try {
      return (localStorage.getItem("seo-site") || "").trim();
    } catch {
      return "";
    }
  }
  function rememberSite(slug) {
    try {
      localStorage.setItem("seo-site", slug);
    } catch {
      /* Ignore private-mode storage failures. */
    }
  }
  function siteBySlug(slug) {
    return state.sites.find((item) => item.slug === slug) || null;
  }
  function guessSlug() {
    const fromUrl = querySite();
    if (fromUrl) return fromUrl;
    const stored = storedSite();
    if (stored && SLUG_RE.test(stored)) return stored;
    return state.defaultSite;
  }
  state.slug = guessSlug();

  function pageUrl(page, slug) {
    const file = page || current;
    const site = slug || state.slug || state.defaultSite;
    return file + "?site=" + encodeURIComponent(site);
  }
  function api(path) {
    const clean = String(path || "");
    const suffix = clean.startsWith("/") ? clean : "/" + clean;
    return "/api/sites/" + encodeURIComponent(state.slug || state.defaultSite) + suffix;
  }

  window.Board.site = () => state.slug || state.defaultSite;
  window.Board.siteMeta = () => siteBySlug(window.Board.site()) || {
    slug: window.Board.site(),
    name: window.Board.site(),
    domain: "",
  };
  window.Board.sites = () => state.sites.slice();
  window.Board.defaultSite = () => state.defaultSite;
  window.Board.api = api;
  window.Board.pageUrl = pageUrl;
  window.Board.setSite = (slug) => {
    if (!slug || slug === state.slug) return;
    rememberSite(slug);
    location.href = pageUrl(current, slug);
  };
  window.Board.siteLabel = () => {
    const meta = window.Board.siteMeta();
    return meta.domain ? meta.name + " · " + meta.domain : meta.name;
  };

  let readyResolve;
  window.Board.ready = new Promise((resolve) => {
    readyResolve = resolve;
  });

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function fillSwitcher(select) {
    const keep = select.value;
    select.replaceChildren();
    const sites = state.sites.length ? state.sites : [{
      slug: state.slug || state.defaultSite,
      name: state.slug || "Website",
      domain: "",
    }];
    sites.forEach((item) => {
      select.append(new Option(item.name, item.slug));
    });
    select.value = siteBySlug(state.slug) ? state.slug : (keep || state.slug);
  }

  function switcherBlock(id) {
    const wrap = el("div", "site-switch");
    const lab = el("label", "f", "Website");
    lab.htmlFor = id;
    const select = document.createElement("select");
    select.id = id;
    select.setAttribute("aria-label", "Current website");
    fillSwitcher(select);
    select.addEventListener("change", () => window.Board.setSite(select.value));
    lab.append(select);
    const domain = el("p", "site-domain muted");
    domain.dataset.siteDomain = "1";
    const add = el("button", "ghost add-site-btn", "+ Add website");
    add.type = "button";
    add.addEventListener("click", () => openAddSite());
    wrap.append(lab, domain, add);
    return wrap;
  }

  function navLinks() {
    const nav = el("nav", "side-nav");
    nav.setAttribute("aria-label", "Board pages");
    pages.forEach(([href, label]) => {
      const a = el("a", "", label);
      a.href = pageUrl(href);
      a.dataset.page = href;
      if (href === current) a.setAttribute("aria-current", "page");
      nav.append(a);
    });
    return nav;
  }

  const top = el("header", "top");
  const brand = el("a", "brand");
  brand.href = pageUrl("index.html");
  brand.append(document.createTextNode("SEO board"));
  const sub = el("span", "", "");
  brand.append(sub);
  const btn = el("button", "burger");
  btn.type = "button";
  btn.id = "menuBtn";
  btn.setAttribute("aria-label", "Open menu");
  btn.setAttribute("aria-expanded", "false");
  btn.setAttribute("aria-controls", "siteMenu");
  const icon = el("span");
  icon.setAttribute("aria-hidden", "true");
  btn.append(icon);
  top.append(btn, brand);

  const side = el("aside", "side");
  side.id = "siteSide";
  const sideBrand = el("a", "side-brand", "SEO board");
  sideBrand.href = pageUrl("index.html");
  side.append(sideBrand, switcherBlock("siteSwitchSide"), navLinks());

  const scrim = el("div", "scrim menu-scrim");
  scrim.hidden = true;
  const drawer = el("nav", "drawer");
  drawer.id = "siteMenu";
  drawer.setAttribute("aria-label", "Board pages");
  const drawerHead = el("div", "drawer-head");
  const drawerBrand = el("a", "drawer-brand", "SEO board");
  drawerBrand.href = pageUrl("index.html");
  const closeBtn = el("button", "ghost drawer-close", "×");
  closeBtn.type = "button";
  closeBtn.setAttribute("aria-label", "Close menu");
  drawerHead.append(drawerBrand, closeBtn);
  drawer.append(drawerHead, switcherBlock("siteSwitchDrawer"), el("h2", "", "Pages"));
  pages.forEach(([href, label]) => {
    const a = el("a", "", label);
    a.href = pageUrl(href);
    a.dataset.page = href;
    if (href === current) a.setAttribute("aria-current", "page");
    drawer.append(a);
  });

  const modalScrim = el("div", "scrim site-modal-scrim");
  modalScrim.hidden = true;
  const modal = el("div", "site-modal");
  modal.hidden = true;
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.setAttribute("aria-labelledby", "addSiteTitle");
  const modalTitle = el("h2", "", "Add website");
  modalTitle.id = "addSiteTitle";
  const form = el("form", "stack");
  form.id = "addSiteForm";
  const nameLab = el("label", "f", "Name");
  const nameInput = document.createElement("input");
  nameInput.type = "text";
  nameInput.id = "addSiteName";
  nameInput.required = true;
  nameInput.autocomplete = "off";
  nameInput.maxLength = 80;
  nameLab.append(nameInput);
  const domainLab = el("label", "f", "Domain (optional)");
  const domainInput = document.createElement("input");
  domainInput.type = "text";
  domainInput.id = "addSiteDomain";
  domainInput.autocomplete = "off";
  domainInput.placeholder = "example.co.uk";
  domainLab.append(domainInput);
  const slugLab = el("label", "f", "Website id");
  const slugInput = document.createElement("input");
  slugInput.type = "text";
  slugInput.id = "addSiteSlug";
  slugInput.autocomplete = "off";
  slugInput.spellcheck = false;
  slugLab.append(slugInput);
  const slugHint = el("p", "muted", "Lowercase letters, numbers and hyphens. Leave blank to make one from the name.");
  const err = el("p", "err");
  err.id = "addSiteErr";
  err.hidden = true;
  const actions = el("div", "row");
  const createBtn = el("button", "", "Create");
  createBtn.type = "submit";
  const cancelBtn = el("button", "ghost", "Cancel");
  cancelBtn.type = "button";
  actions.append(createBtn, cancelBtn);
  form.append(nameLab, domainLab, slugLab, slugHint, err, actions);
  modal.append(modalTitle, form);

  function slugify(text) {
    return String(text || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  }
  nameInput.addEventListener("input", () => {
    if (!slugInput.dataset.touched) slugInput.value = slugify(nameInput.value);
  });
  slugInput.addEventListener("input", () => {
    slugInput.dataset.touched = "1";
  });

  function setOpen(open) {
    drawer.classList.toggle("open", open);
    scrim.hidden = !open;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    btn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    document.body.style.overflow = open || !modal.hidden ? "hidden" : "";
    if (open) closeBtn.focus();
    else btn.focus();
  }
  function openAddSite() {
    err.hidden = true;
    err.textContent = "";
    nameInput.value = "";
    domainInput.value = "";
    slugInput.value = "";
    delete slugInput.dataset.touched;
    modal.hidden = false;
    modalScrim.hidden = false;
    document.body.style.overflow = "hidden";
    nameInput.focus();
  }
  function closeAddSite() {
    modal.hidden = true;
    modalScrim.hidden = true;
    document.body.style.overflow = drawer.classList.contains("open") ? "hidden" : "";
  }
  btn.addEventListener("click", () => setOpen(!drawer.classList.contains("open")));
  closeBtn.addEventListener("click", () => setOpen(false));
  scrim.addEventListener("click", () => setOpen(false));
  modalScrim.addEventListener("click", closeAddSite);
  cancelBtn.addEventListener("click", closeAddSite);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!modal.hidden) {
      closeAddSite();
      return;
    }
    if (drawer.classList.contains("open")) setOpen(false);
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    err.hidden = true;
    createBtn.disabled = true;
    try {
      const body = {name: nameInput.value.trim(), domain: domainInput.value.trim()};
      if (slugInput.value.trim()) body.slug = slugInput.value.trim();
      const res = await fetch("/api/sites", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(body),
        cache: "no-store",
      });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(payload.error?.message || "Could not add that website.");
      rememberSite(payload.site.slug);
      location.href = pageUrl("settings.html", payload.site.slug);
    } catch (ex) {
      err.textContent = ex.message;
      err.hidden = false;
      createBtn.disabled = false;
    }
  });

  function refreshChrome() {
    const meta = window.Board.siteMeta();
    const siteText = meta.domain ? meta.name + " · " + meta.domain : meta.name;
    sub.textContent = pageLabel + (siteText ? " · " + siteText : "");
    brand.href = pageUrl("index.html");
    sideBrand.href = pageUrl("index.html");
    drawerBrand.href = pageUrl("index.html");
    document.querySelectorAll(".side-nav a, .drawer a[data-page]").forEach((a) => {
      a.href = pageUrl(a.dataset.page);
    });
    document.querySelectorAll("#siteSwitchSide, #siteSwitchDrawer").forEach(fillSwitcher);
    document.querySelectorAll("[data-site-domain]").forEach((node) => {
      node.textContent = meta.domain || "";
      node.hidden = !meta.domain;
    });
    document.querySelectorAll("[data-site-label]").forEach((node) => {
      node.textContent = window.Board.siteLabel();
    });
  }

  document.body.prepend(modal);
  document.body.prepend(modalScrim);
  document.body.prepend(drawer);
  document.body.prepend(scrim);
  document.body.prepend(side);
  document.body.prepend(top);

  async function loadSites() {
    const fromUrl = querySite();
    try {
      const res = await fetch("/api/sites", {cache: "no-store"});
      const payload = await res.json();
      if (!res.ok) throw new Error(payload.error?.message || "Could not load websites.");
      state.defaultSite = payload.default_site || "tomlowndes";
      state.sites = Array.isArray(payload.sites) ? payload.sites : [];
      const known = new Set(state.sites.map((item) => item.slug));
      if (fromUrl) {
        if (!SLUG_RE.test(fromUrl) || !known.has(fromUrl)) {
          state.error = "That website was not found.";
          state.slug = fromUrl;
          refreshChrome();
          readyResolve(state);
          return;
        }
        state.slug = fromUrl;
      } else {
        const stored = storedSite();
        state.slug = stored && known.has(stored) ? stored : state.defaultSite;
        const next = pageUrl(current, state.slug);
        if (location.search !== "?site=" + encodeURIComponent(state.slug)) {
          history.replaceState(null, "", next);
        }
      }
      rememberSite(state.slug);
      refreshChrome();
    } catch (ex) {
      state.error = ex.message || "Could not load websites.";
      if (!state.slug) state.slug = state.defaultSite;
      refreshChrome();
    }
    state.ready = true;
    readyResolve(state);
  }
  loadSites();
})();

window.Board.esc = (s) => String(s ?? "");
window.Board.fmt = (n) => (n == null || n === "" ? "—" : Number(n).toLocaleString("en-GB"));
window.Board.pct = (n) => (n == null ? "—" : Number(n).toLocaleString("en-GB", {maximumFractionDigits: 1}) + "%");
window.Board.range = () => {
  const slug = window.Board.site ? window.Board.site() : "";
  const keyed = slug ? localStorage.getItem("seo-range:" + slug) : null;
  if (keyed) return keyed;
  if (!slug || slug === (window.Board.defaultSite && window.Board.defaultSite())) {
    return localStorage.getItem("seo-range") || "28d";
  }
  return "28d";
};
window.Board.setRange = (r) => {
  const slug = window.Board.site ? window.Board.site() : "";
  if (slug) localStorage.setItem("seo-range:" + slug, r);
  if (!slug || slug === (window.Board.defaultSite && window.Board.defaultSite())) {
    localStorage.setItem("seo-range", r);
  }
};
window.Board.qs = (id) => document.getElementById(id);
window.Board.chg = (cur, prev) => {
  if (cur == null || prev == null || Number(prev) === 0) return null;
  return Math.round(((Number(cur) - Number(prev)) / Number(prev)) * 1000) / 10;
};
window.Board.setChange = (el, value, goodWhenUp) => {
  if (!el) return;
  el.classList.remove("good", "bad");
  if (value == null) {
    el.textContent = "no earlier period";
    return;
  }
  el.textContent = (value > 0 ? "+" : "") + value.toLocaleString("en-GB", {maximumFractionDigits: 1}) + "%";
  if (value !== 0) el.classList.add((value > 0) === goodWhenUp ? "good" : "bad");
};
window.Board.empty = (el, text, href) => {
  const wrap = document.createElement("div");
  wrap.className = "empty";
  const p = document.createElement("p");
  p.className = "muted";
  p.textContent = text;
  wrap.append(p);
  if (href) {
    const a = document.createElement("a");
    a.href = href.indexOf("?") >= 0 || href.startsWith("http") ? href : window.Board.pageUrl(href);
    a.textContent = "Open Settings";
    wrap.append(a);
  }
  el.replaceChildren(wrap);
};
window.Board.td = (text, cls = "") => Object.assign(document.createElement("td"), {textContent: text ?? "", className: cls});
window.Board.fillTable = (tb, cols, rows, empty, rowFn) => {
  if (!rows.length) {
    const tr = document.createElement("tr");
    const c = window.Board.td(empty, "msg");
    c.colSpan = cols;
    tr.append(c);
    tb.replaceChildren(tr);
    return;
  }
  tb.replaceChildren(...rows.map(rowFn));
};
window.Board.tooltip = (el) => {
  el.style.position = "relative";
  const t = document.createElement("div");
  t.className = "tip";
  t.hidden = true;
  el.appendChild(t);
  return {
    show(e, lines) {
      t.replaceChildren(...lines.filter(Boolean).map((l, i) => {
        const d = document.createElement("div");
        d.textContent = l;
        if (!i) d.style.fontWeight = "600";
        return d;
      }));
      t.hidden = false;
      const r = el.getBoundingClientRect();
      t.style.left = Math.max(0, Math.min(e.clientX - r.left + 12, el.clientWidth - t.offsetWidth - 2)) + "px";
      t.style.top = (e.clientY - r.top + 12) + "px";
    },
    hide() { t.hidden = true; },
  };
};
window.Board.lineChart = (el, rows, yKey, label) => {
  el.replaceChildren();
  const p = d3.utcParse("%Y-%m-%d");
  const data = rows.map((d) => ({...d, t: p(String(d.date).slice(0, 10))})).filter((d) => d.t && d[yKey] != null).sort((a, b) => a.t - b.t);
  if (!data.length) {
    const m = document.createElement("div");
    m.className = "msg";
    m.textContent = "No daily rows for this period.";
    el.append(m);
    return;
  }
  const w = Math.max(240, el.clientWidth), h = 200, ml = 48, mr = 14;
  const y = d3.scaleLinear().domain([0, d3.max(data, (d) => d[yKey]) || 1]).nice().range([h - 24, 8]);
  const x = d3.scaleUtc().domain(d3.extent(data, (d) => d.t)).range([ml, w - mr]);
  const svg = d3.select(el).append("svg").attr("width", w).attr("height", h).attr("role", "img").attr("aria-label", label);
  svg.append("g").attr("transform", `translate(${ml},0)`).call(d3.axisLeft(y).ticks(4).tickSize(-(w - ml - mr)).tickFormat(d3.format(",")))
    .call((g) => { g.select(".domain").remove(); g.selectAll("line").style("stroke", "var(--grid)"); });
  svg.append("g").attr("transform", `translate(0,${h - 24})`).call(d3.axisBottom(x).ticks(w < 420 ? 3 : 6).tickFormat(d3.utcFormat("%-d %b")).tickSizeOuter(0))
    .call((g) => g.selectAll("line").remove());
  svg.append("path").datum(data).attr("fill", "none").attr("stroke", "var(--accent)").attr("stroke-width", 2)
    .attr("d", d3.line().x((d) => x(d.t)).y((d) => y(d[yKey])));
  const dot = svg.append("circle").attr("r", 4).attr("fill", "var(--accent)").attr("opacity", 0);
  const tip = window.Board.tooltip(el), bis = d3.bisector((d) => d.t).center;
  svg.append("rect").attr("x", ml).attr("y", 0).attr("width", w - ml - mr).attr("height", h - 24).attr("fill", "transparent")
    .on("mousemove", (e) => {
      const [px] = d3.pointer(e, svg.node());
      const d = data[bis(data, x.invert(px))];
      dot.attr("cx", x(d.t)).attr("cy", y(d[yKey])).attr("opacity", 1);
      tip.show(e, [d3.utcFormat("%a %-d %b %Y")(d.t), window.Board.fmt(d[yKey]) + " " + yKey.replace("_", " ")]);
    })
    .on("mouseleave", () => { dot.attr("opacity", 0); tip.hide(); });
};
window.Board.hbars = (el, rows, o) => {
  el.replaceChildren();
  if (!rows.length) {
    const m = document.createElement("div");
    m.className = "msg";
    m.textContent = o.empty;
    el.append(m);
    return;
  }
  const w = Math.max(200, el.clientWidth), rh = 38, h = rows.length * rh + 4;
  const max = o.max ?? (d3.max(rows, o.value) || 1);
  const x = d3.scaleLinear().domain([0, max]).range([0, w - 70]);
  const svg = d3.select(el).append("svg").attr("width", w).attr("height", h).attr("role", "img").attr("aria-label", o.aria);
  const tip = window.Board.tooltip(el);
  const g = svg.selectAll("g").data(rows).join("g").attr("transform", (d, i) => `translate(0,${i * rh})`);
  g.append("text").attr("class", "lbl").attr("y", 12).text(o.label);
  g.append("rect").attr("y", 18).attr("height", 13).attr("rx", 2)
    .attr("width", (d) => Math.max(1, x(o.value(d) || 0)))
    .attr("fill", (d, i) => (o.hi(d, i) ? "var(--accent)" : "var(--muted)"))
    .on("mousemove", (e, d) => tip.show(e, [o.label(d), o.fmt(o.value(d))])).on("mouseleave", () => tip.hide());
  g.append("text").attr("y", 29).attr("x", (d) => x(o.value(d) || 0) + 6).text((d) => (o.value(d) == null ? "n/a" : o.fmt(o.value(d))));
};
window.Board.bindRange = (root, onChange) => {
  const current = window.Board.range();
  root.querySelectorAll("[data-range]").forEach((btn) => {
    btn.setAttribute("aria-pressed", btn.dataset.range === current ? "true" : "false");
    btn.addEventListener("click", () => {
      window.Board.setRange(btn.dataset.range);
      root.querySelectorAll("[data-range]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.range === btn.dataset.range ? "true" : "false"));
      onChange(btn.dataset.range);
    });
  });
  return current;
};
