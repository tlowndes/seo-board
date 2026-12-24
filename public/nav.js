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

  const top = document.createElement("header");
  top.className = "top";
  const brand = document.createElement("a");
  brand.className = "brand";
  brand.href = "index.html";
  brand.append(document.createTextNode("SEO board"));
  const sub = document.createElement("span");
  sub.textContent = pages.find((p) => p[0] === current)?.[1] || "";
  brand.append(sub);
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "burger";
  btn.id = "menuBtn";
  btn.setAttribute("aria-label", "Open menu");
  btn.setAttribute("aria-expanded", "false");
  btn.setAttribute("aria-controls", "siteMenu");
  const icon = document.createElement("span");
  icon.setAttribute("aria-hidden", "true");
  btn.append(icon);
  top.append(btn, brand);

  const scrim = document.createElement("div");
  scrim.className = "scrim";
  scrim.hidden = true;
  const drawer = document.createElement("nav");
  drawer.className = "drawer";
  drawer.id = "siteMenu";
  drawer.setAttribute("aria-label", "Board pages");
  const heading = document.createElement("h2");
  heading.textContent = "Pages";
  drawer.append(heading);
  for (const [href, label] of pages) {
    const a = document.createElement("a");
    a.href = href;
    a.textContent = label;
    if (href === current) a.setAttribute("aria-current", "page");
    drawer.append(a);
  }

  function setOpen(open) {
    drawer.classList.toggle("open", open);
    scrim.hidden = !open;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    btn.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    document.body.style.overflow = open ? "hidden" : "";
    if (open) drawer.querySelector("a")?.focus();
    else btn.focus();
  }
  btn.addEventListener("click", () => setOpen(!drawer.classList.contains("open")));
  scrim.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && drawer.classList.contains("open")) setOpen(false);
  });

  document.body.prepend(drawer);
  document.body.prepend(scrim);
  document.body.prepend(top);
})();

window.Board = window.Board || {};
window.Board.esc = (s) => String(s ?? "");
window.Board.fmt = (n) => (n == null || n === "" ? "—" : Number(n).toLocaleString("en-GB"));
window.Board.pct = (n) => (n == null ? "—" : Number(n).toLocaleString("en-GB", {maximumFractionDigits: 1}) + "%");
window.Board.range = () => localStorage.getItem("seo-range") || "28d";
window.Board.setRange = (r) => localStorage.setItem("seo-range", r);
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
    a.href = href;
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
