(() => {
const B = window.Board, $ = B.qs;
const POLL_MS = 4000;
const POLL_LIMIT_MS = 90000;
let pollTimer = 0;
let pollUntil = 0;
let baseline = "";
let generating = false;

function fmtSize(n) {
  const size = Number(n) || 0;
  if (size < 1024) return size.toLocaleString("en-GB") + " B";
  if (size < 1024 * 1024) {
    return (size / 1024).toLocaleString("en-GB", {maximumFractionDigits: 1}) + " KB";
  }
  return (size / (1024 * 1024)).toLocaleString("en-GB", {maximumFractionDigits: 1}) + " MB";
}

function fmtWhen(iso) {
  if (!iso) return "Unknown time";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "Unknown time";
  return d.toLocaleString("en-GB", {
    timeZone: "Europe/London",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function fmtPackDate(ymd) {
  if (!ymd || !/^\d{4}-\d{2}-\d{2}$/.test(ymd)) return ymd || "Monthly pack";
  const [y, m, d] = ymd.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", {
    timeZone: "UTC",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function newestStamp(data) {
  const stamps = (data.reports || []).map((row) => row.modified_at || "").filter(Boolean);
  stamps.sort();
  return stamps.length ? stamps[stamps.length - 1] : "";
}

function setStatus(text, kind) {
  const el = $("genStatus");
  el.className = "report-status" + (kind === "ok" ? " ok" : kind === "bad" ? " bad" : "");
  el.textContent = text || "";
}

function reportHref(name, download) {
  const path = "api/reports/" + encodeURIComponent(name);
  return download ? path + "?download=1" : path;
}

function renderItem(row) {
  const item = document.createElement("div");
  item.className = "report-item";
  const meta = document.createElement("div");
  meta.className = "report-meta";
  const title = document.createElement("h3");
  title.textContent = row.label || row.name;
  const detail = document.createElement("p");
  const bits = [fmtSize(row.size_bytes), fmtWhen(row.modified_at)];
  if (!row.is_monthly_pack) bits.unshift(row.name);
  detail.textContent = bits.join(" · ");
  meta.append(title, detail);
  const actions = document.createElement("div");
  actions.className = "report-actions";
  const preview = document.createElement("a");
  preview.className = "btn ghost";
  preview.href = reportHref(row.name, false);
  preview.target = "_blank";
  preview.rel = "noopener noreferrer";
  preview.textContent = "Preview";
  const download = document.createElement("a");
  download.className = "btn ghost";
  download.href = reportHref(row.name, true);
  download.textContent = "Download";
  actions.append(preview, download);
  item.append(meta, actions);
  return item;
}

function render(data) {
  const packs = data.packs || [];
  const earlier = data.other_reports || [];
  const empty = !packs.length && !earlier.length;
  $("packs").hidden = empty || !packs.length;
  $("earlier").hidden = empty || !earlier.length;
  if (empty) {
    B.empty($("gate"), "No PDFs yet. When n8n writes a monthly pack, it will appear here.");
    $("packs").replaceChildren();
    $("earlierList").replaceChildren();
    return;
  }
  $("gate").replaceChildren();
  $("packs").replaceChildren(...packs.map((pack) => {
    const card = document.createElement("section");
    card.className = "card report-pack";
    const heading = document.createElement("h2");
    heading.textContent = "Monthly report pack · " + fmtPackDate(pack.date);
    const cap = document.createElement("p");
    cap.className = "cap";
    cap.textContent = "Combined, SEO, social media and Google Business Profile files for this date.";
    const list = document.createElement("div");
    list.className = "report-list";
    list.append(...(pack.reports || []).map(renderItem));
    card.append(heading, cap, list);
    return card;
  }));
  $("earlierList").replaceChildren(...earlier.map(renderItem));
}

function applyGenerateState(configured) {
  const btn = $("genBtn");
  if (generating) {
    btn.disabled = true;
    return;
  }
  if (!configured) {
    btn.disabled = true;
    if (!$("genStatus").textContent) {
      setStatus("PDF generation is not configured yet.");
    }
    return;
  }
  btn.disabled = false;
}

async function loadReports() {
  const res = await fetch("api/reports", {cache: "no-store"});
  const data = await res.json();
  if (!res.ok) {
    B.empty($("gate"), data.error?.message || data.error || "Could not load reports.");
    $("packs").hidden = true;
    $("earlier").hidden = true;
    return null;
  }
  render(data);
  applyGenerateState(!!data.generate_configured);
  return data;
}

function stopPolling() {
  generating = false;
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = 0;
  }
}

async function pollForNew() {
  if (!generating) return;
  try {
    const data = await loadReports();
    if (data && newestStamp(data) && newestStamp(data) > baseline) {
      stopPolling();
      $("genBtn").disabled = !data.generate_configured;
      setStatus("New PDFs are ready.", "ok");
      return;
    }
  } catch (err) {
    // Keep polling until the time limit; a single failed check is not fatal.
  }
  if (Date.now() >= pollUntil) {
    stopPolling();
    const data = await loadReports().catch(() => null);
    $("genBtn").disabled = data ? !data.generate_configured : false;
    setStatus("Still waiting for new PDFs. Check again in a moment.");
    return;
  }
  pollTimer = setTimeout(pollForNew, POLL_MS);
}

async function generate() {
  if (generating) return;
  generating = true;
  $("genBtn").disabled = true;
  setStatus("Generating… checking for new PDFs");
  try {
    const current = await loadReports();
    baseline = current ? newestStamp(current) : "";
    const res = await fetch("api/reports/generate", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: "{}",
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 503) {
      stopPolling();
      $("genBtn").disabled = true;
      setStatus(data.error || "PDF generation is not configured yet.");
      return;
    }
    if (!res.ok) {
      stopPolling();
      $("genBtn").disabled = false;
      setStatus(data.error || "Could not start PDF generation. Try again shortly.", "bad");
      return;
    }
    pollUntil = Date.now() + POLL_LIMIT_MS;
    pollTimer = setTimeout(pollForNew, POLL_MS);
  } catch (err) {
    stopPolling();
    $("genBtn").disabled = false;
    setStatus("Could not start PDF generation. Try again shortly.", "bad");
  }
}

$("genBtn").addEventListener("click", generate);
loadReports().catch(() => {
  B.empty($("gate"), "Could not load reports.");
});
})();
