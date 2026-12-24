(() => {
  const NS = "http://www.w3.org/2000/svg";
  const Charts = {};

  function svg(name, attrs) {
    const node = document.createElementNS(NS, name);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (v != null) node.setAttribute(k, String(v));
    });
    return node;
  }
  function css(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }
  function nums(values) {
    return (values || []).map((v) => (v == null || v === "" || Number.isNaN(Number(v)) ? 0 : Number(v)));
  }
  function maxOf(values, floor) {
    const m = Math.max(floor || 0, ...nums(values), 0);
    return m > 0 ? m : 1;
  }
  function niceMax(value) {
    const n = Math.max(1, Number(value) || 1);
    const exp = 10 ** Math.floor(Math.log10(n));
    const f = n / exp;
    const nice = f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
    return nice * exp;
  }
  function fmtTick(n) {
    const v = Number(n) || 0;
    if (Math.abs(v) >= 1000) return v.toLocaleString("en-GB", { maximumFractionDigits: 0 });
    if (Number.isInteger(v)) return String(v);
    return v.toLocaleString("en-GB", { maximumFractionDigits: 1 });
  }
  function fmtDay(iso) {
    const text = String(iso || "").slice(0, 10);
    const d = new Date(text + "T00:00:00Z");
    if (Number.isNaN(d.getTime())) return text;
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  }
  function legendRow(items) {
    const list = document.createElement("ul");
    list.className = "chart-legend";
    items.forEach((item) => {
      const li = document.createElement("li");
      const sw = document.createElement("span");
      sw.className = "legend-line" + (item.kind ? " " + item.kind : "");
      const label = document.createElement("span");
      label.textContent = item.label;
      li.append(sw, label);
      list.append(li);
    });
    return list;
  }
  function tipHost(el) {
    el.style.position = "relative";
    let tip = el.querySelector(".tip");
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "tip";
      tip.hidden = true;
      el.append(tip);
    }
    return {
      show(evt, lines) {
        tip.replaceChildren(...lines.filter(Boolean).map((line, i) => {
          const d = document.createElement("div");
          d.textContent = line;
          if (!i) d.style.fontWeight = "600";
          return d;
        }));
        tip.hidden = false;
        const r = el.getBoundingClientRect();
        const x = (evt.clientX || r.left) - r.left;
        const y = (evt.clientY || r.top) - r.top;
        tip.style.left = Math.max(0, Math.min(x + 12, el.clientWidth - tip.offsetWidth - 2)) + "px";
        tip.style.top = Math.max(0, y + 12) + "px";
      },
      hide() { tip.hidden = true; },
    };
  }
  function empty(el, text) {
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = text;
    el.replaceChildren(p);
  }
  function summary(el, text) {
    const p = document.createElement("p");
    p.className = "chart-summary";
    p.textContent = text;
    el.append(p);
  }

  Charts.sparkline = (el, values, label) => {
    el.replaceChildren();
    const data = nums(values);
    if (!data.length) {
      empty(el, "No trend for this period.");
      return;
    }
    const w = Math.max(88, el.clientWidth || 120), h = 36, pad = 2;
    const max = maxOf(data, 1);
    const step = data.length === 1 ? 0 : (w - pad * 2) / (data.length - 1);
    const pts = data.map((v, i) => [pad + i * step, h - pad - (v / max) * (h - pad * 2)]);
    const root = svg("svg", {width: w, height: h, viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "xMidYMid meet", role: "img", "aria-label": label || "Trend"});
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    root.append(svg("path", {d, fill: "none", stroke: css("--accent") || "#c96442", "stroke-width": 1.6}));
    el.append(root);
  };

  Charts.lineChart = (el, series, o) => {
    el._line = { series, o };
    el.replaceChildren();
    const rows = (series && series.current) || [];
    if (!rows.length) {
      empty(el, o.empty || "No daily rows for this period.");
      return;
    }
    const measured = el.clientWidth || el.parentElement?.clientWidth || 0;
    const w = Math.max(280, measured || 640), h = 248;
    const ml = 52, mr = o.rightKey ? 52 : 16, mt = 14, mb = 38;
    const leftVals = rows.map((r) => r[o.leftKey]);
    const rightVals = o.rightKey ? rows.map((r) => r[o.rightKey]) : [];
    const prev = (series.previous || []);
    const leftMax = niceMax(maxOf(leftVals.concat(prev.map((r) => r[o.leftKey])), 1));
    const rightMax = o.rightKey ? niceMax(maxOf(rightVals.concat(prev.map((r) => r[o.rightKey])), 1)) : 1;
    const x = (i, n) => ml + (n <= 1 ? (w - ml - mr) / 2 : (i * (w - ml - mr)) / (n - 1));
    const yL = (v) => mt + (1 - (Number(v) || 0) / leftMax) * (h - mt - mb);
    const yR = (v) => mt + (1 - (Number(v) || 0) / rightMax) * (h - mt - mb);
    const legendItems = [{ kind: "clicks", label: o.leftLabel || "Clicks" }];
    if (o.rightKey) legendItems.push({ kind: "secondary", label: o.rightLabel || "Series" });
    if (prev.length) legendItems.push({ kind: "previous", label: "Previous period" });
    el.append(legendRow(legendItems));
    const root = svg("svg", {width: w, height: h, viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "xMidYMid meet", role: "img", "aria-label": o.label});
    [0, 0.5, 1].forEach((frac) => {
      const y = mt + (1 - frac) * (h - mt - mb);
      root.append(svg("line", {x1: ml, x2: w - mr, y1: y, y2: y, stroke: css("--grid") || "#ece9e1"}));
      const left = svg("text", {x: ml - 8, y: y + 4, "text-anchor": "end"});
      left.textContent = fmtTick(leftMax * frac);
      root.append(left);
      if (o.rightKey) {
        const right = svg("text", {x: w - mr + 8, y: y + 4, "text-anchor": "start"});
        right.textContent = fmtTick(rightMax * frac);
        root.append(right);
      }
    });
    const pathFor = (list, key, yFn) => list.map((r, i) => (i ? "L" : "M") + x(i, list.length).toFixed(1) + " " + yFn(r[key]).toFixed(1)).join(" ");
    if (prev.length) {
      root.append(svg("path", {
        d: pathFor(prev, o.leftKey, yL),
        fill: "none",
        stroke: css("--muted") || "#6b6a64",
        "stroke-width": 1.4,
        "stroke-dasharray": "4 4",
      }));
    }
    if (o.area) {
      const area = pathFor(rows, o.leftKey, yL) + ` L ${x(rows.length - 1, rows.length).toFixed(1)} ${h - mb} L ${x(0, rows.length).toFixed(1)} ${h - mb} Z`;
      root.append(svg("path", {d: area, fill: css("--accent") || "#c96442", opacity: 0.12}));
    }
    root.append(svg("path", {d: pathFor(rows, o.leftKey, yL), fill: "none", stroke: css("--accent") || "#c96442", "stroke-width": 2}));
    if (o.rightKey) {
      root.append(svg("path", {d: pathFor(rows, o.rightKey, yR), fill: "none", stroke: css("--fg") || "#1d1d1b", "stroke-width": 1.8}));
    }
    const tickIdx = rows.length === 1 ? [0] : rows.length === 2 ? [0, rows.length - 1] : [0, Math.floor((rows.length - 1) / 2), rows.length - 1];
    tickIdx.forEach((i, n) => {
      const anchor = n === 0 ? "start" : n === tickIdx.length - 1 ? "end" : "middle";
      const label = svg("text", {x: x(i, rows.length), y: h - 12, "text-anchor": anchor});
      label.textContent = fmtDay(rows[i].date);
      root.append(label);
    });
    const tip = tipHost(el);
    const hit = svg("rect", {x: ml, y: mt, width: w - ml - mr, height: h - mt - mb, fill: "transparent"});
    hit.addEventListener("mousemove", (e) => {
      const box = root.getBoundingClientRect();
      const px = ((e.clientX - box.left) / box.width) * w;
      let idx = 0, best = Infinity;
      rows.forEach((_, i) => {
        const d = Math.abs(x(i, rows.length) - px);
        if (d < best) { best = d; idx = i; }
      });
      const row = rows[idx];
      const lines = [fmtDay(row.date) || row.date || "", o.leftLabel + ": " + (row[o.leftKey] ?? "—")];
      if (o.rightKey) lines.push(o.rightLabel + ": " + (row[o.rightKey] ?? "—"));
      if (prev[idx]) lines.push("Previous " + o.leftLabel.toLowerCase() + ": " + (prev[idx][o.leftKey] ?? "—"));
      tip.show(e, lines);
    });
    hit.addEventListener("mouseleave", () => tip.hide());
    root.append(hit);
    el.append(root);
    const bits = [o.label, rows.length + " days"];
    if (prev.length) bits.push("dashed line is the previous equal period");
    summary(el, bits.join(". ") + ".");
  };

  Charts.redrawLines = (root) => {
    (root || document).querySelectorAll(".chart").forEach((el) => {
      if (el._line) Charts.lineChart(el, el._line.series, el._line.o);
    });
  };

  Charts.vBars = (el, rows, o) => {
    el.replaceChildren();
    if (!rows.length) {
      empty(el, o.empty || "No rows for this period.");
      return;
    }
    const w = Math.max(240, el.clientWidth || el.parentElement?.clientWidth || 480), h = 228;
    const mb = 42, mt = 26, ml = 8, mr = 8;
    const max = maxOf(rows.map((r) => o.value(r)), 1);
    const gap = 12;
    const bw = Math.max(18, (w - ml - mr - gap * (rows.length + 1)) / rows.length);
    const root = svg("svg", {width: w, height: h, viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "xMidYMid meet", role: "img", "aria-label": o.label});
    const tip = tipHost(el);
    rows.forEach((row, i) => {
      const val = Number(o.value(row) || 0);
      const bh = ((h - mt - mb) * val) / max;
      const x = ml + gap + i * (bw + gap);
      const y = h - mb - bh;
      const rect = svg("rect", {x, y, width: bw, height: Math.max(bh, val ? 2 : 0), rx: 3, fill: i === 2 ? (css("--accent") || "#c96442") : (css("--muted") || "#6b6a64")});
      rect.addEventListener("mousemove", (e) => tip.show(e, [o.name(row), o.fmt(val)]));
      rect.addEventListener("mouseleave", () => tip.hide());
      root.append(rect);
      const label = svg("text", {x: x + bw / 2, y: h - 22, "text-anchor": "middle"});
      label.textContent = o.name(row);
      root.append(label);
      const n = svg("text", {x: x + bw / 2, y: Math.max(16, y - 8), "text-anchor": "middle"});
      n.textContent = o.fmt(val);
      root.append(n);
    });
    el.append(root);
    summary(el, o.label + ": " + rows.map((r) => o.name(r) + " " + o.fmt(o.value(r))).join(", ") + ".");
  };

  Charts.hBars = (el, rows, o) => {
    el.replaceChildren();
    if (!rows.length) {
      empty(el, o.empty || "No rows for this period.");
      return;
    }
    const wrap = document.createElement("div");
    wrap.className = "hbar-list";
    const max = maxOf(rows.map((r) => o.value(r)), 1);
    rows.forEach((row) => {
      const item = document.createElement("div");
      item.className = "hbar-row";
      const head = document.createElement("div");
      head.className = "hbar-head";
      const name = document.createElement("span");
      name.className = "hbar-name";
      name.textContent = o.name(row);
      const meta = document.createElement("span");
      meta.className = "hbar-meta";
      meta.textContent = o.meta(row);
      head.append(name, meta);
      if (o.badge && o.badge(row)) {
        const badge = document.createElement("span");
        badge.className = "badge warn";
        badge.textContent = o.badge(row);
        head.append(badge);
      }
      const track = document.createElement("div");
      track.className = "hbar-track";
      const fill = document.createElement("div");
      fill.className = "hbar-fill";
      fill.style.width = Math.max(2, (Number(o.value(row) || 0) / max) * 100) + "%";
      track.append(fill);
      item.append(head, track);
      wrap.append(item);
    });
    wrap.setAttribute("role", "img");
    wrap.setAttribute("aria-label", o.label);
    el.append(wrap);
    summary(el, o.label + ".");
  };

  Charts.donut = (el, rows, o) => {
    el.replaceChildren();
    const data = rows.filter((r) => Number(o.value(r) || 0) > 0);
    const total = data.reduce((s, r) => s + Number(o.value(r) || 0), 0);
    if (!data.length || !total) {
      empty(el, o.empty || "No channel rows for this period.");
      return;
    }
    const size = 180, cx = 90, cy = 90, r = 62, ir = 40;
    const root = svg("svg", {width: size, height: size, viewBox: `0 0 ${size} ${size}`, preserveAspectRatio: "xMidYMid meet", role: "img", "aria-label": o.label});
    const colours = [css("--accent") || "#c96442", css("--fg") || "#1d1d1b", css("--ok") || "#2f7d4f", css("--warn") || "#9a6b00", css("--muted") || "#6b6a64", "#7a8aa0"];
    let angle = -Math.PI / 2;
    const tip = tipHost(el);
    data.forEach((row, i) => {
      const slice = (Number(o.value(row)) / total) * Math.PI * 2;
      const a2 = angle + slice;
      const large = slice > Math.PI ? 1 : 0;
      const p = (rad, a) => [cx + rad * Math.cos(a), cy + rad * Math.sin(a)];
      const [x1, y1] = p(r, angle), [x2, y2] = p(r, a2), [x3, y3] = p(ir, a2), [x4, y4] = p(ir, angle);
      const d = `M ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2} L ${x3} ${y3} A ${ir} ${ir} 0 ${large} 0 ${x4} ${y4} Z`;
      const path = svg("path", {d, fill: colours[i % colours.length]});
      path.addEventListener("mousemove", (e) => tip.show(e, [o.name(row), o.fmt(o.value(row)) + " · " + ((Number(o.value(row)) / total) * 100).toFixed(1) + "%"]));
      path.addEventListener("mouseleave", () => tip.hide());
      root.append(path);
      angle = a2;
    });
    const centre = svg("text", {x: cx, y: cy - 4, "text-anchor": "middle", class: "lbl"});
    centre.textContent = o.fmt(total);
    const sub = svg("text", {x: cx, y: cy + 14, "text-anchor": "middle"});
    sub.textContent = o.centre || "Total";
    root.append(centre, sub);
    const layout = document.createElement("div");
    layout.className = "donut-wrap";
    const legend = document.createElement("ul");
    legend.className = "legend";
    data.forEach((row, i) => {
      const li = document.createElement("li");
      const sw = document.createElement("span");
      sw.className = "swatch";
      sw.style.background = colours[i % colours.length];
      const text = document.createElement("span");
      const pct = ((Number(o.value(row)) / total) * 100).toFixed(1) + "%";
      text.textContent = o.name(row) + " · " + o.fmt(o.value(row)) + " · " + pct;
      li.append(sw, text);
      legend.append(li);
    });
    layout.append(root, legend);
    el.append(layout);
    summary(el, o.label + ". Total " + o.fmt(total) + ".");
  };

  Charts.healthBars = (el, rows, o) => {
    el.replaceChildren();
    const wrap = document.createElement("div");
    wrap.className = "health-list";
    rows.forEach((row) => {
      const item = document.createElement("div");
      item.className = "health-row";
      const head = document.createElement("div");
      head.className = "hbar-head";
      const name = document.createElement("span");
      name.textContent = row.label;
      const val = document.createElement("span");
      val.className = "hbar-meta";
      val.textContent = row.value == null ? "—" : row.value + "%";
      head.append(name, val);
      const track = document.createElement("div");
      track.className = "hbar-track";
      const fill = document.createElement("div");
      fill.className = "hbar-fill" + (row.tone ? " " + row.tone : "");
      const pct = row.value == null ? 0 : Math.max(0, Math.min(100, Number(row.value)));
      fill.style.width = pct + "%";
      track.append(fill);
      item.append(head, track);
      wrap.append(item);
    });
    wrap.setAttribute("role", "img");
    wrap.setAttribute("aria-label", o.label || "Clarity health");
    el.append(wrap);
  };

  Charts.deviceBars = (el, rows, o) => {
    Charts.vBars(el, rows, {
      empty: o.empty,
      label: o.label,
      name: (r) => r.device,
      value: (r) => o.value(r),
      fmt: o.fmt,
    });
  };

  window.Charts = Charts;
})();
