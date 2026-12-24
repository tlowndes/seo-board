(() => {
const B = window.Board, $ = B.qs;
const params = new URLSearchParams(location.search);
const googleFlash = {
  connected: "Google is connected.",
  denied: "Google connection was cancelled.",
  state: "The Google sign-in check failed. Try Connect with Google again.",
  error: "Could not finish connecting Google. Check the client ID, secret and redirect URI.",
};

function setMsg(id, text, ok) {
  const el = $(id);
  el.className = ok === true ? "ok" : ok === false ? "bad" : "muted";
  el.textContent = text;
}

async function api(path, opt) {
  const r = await fetch(path, Object.assign({cache: "no-store"}, opt || {}));
  const j = await r.json().catch(() => ({}));
  return {r, j};
}

function slugify(text) {
  return String(text || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
}

function fill(j) {
  $("gStatus").textContent = j.google_connected
    ? ("Connected" + (j.google_email ? " as " + j.google_email : "") + ".")
    : (j.google_client_id_set && j.google_client_secret_set ? "Client saved. Connect with Google to finish." : "Not connected.");
  $("gSecretHint").textContent = j.google_client_secret_set ? "Secret saved (ends " + j.google_client_secret_hint + ")." : "No client secret saved yet.";
  $("gid").value = j.google_client_id || "";
  $("redirect").value = j.google_redirect_uri || "";
  $("ga4").value = j.ga4_property_id || "";
  $("gsc").value = j.gsc_site_url || "";
  $("connectBtn").hidden = !(j.google_client_id_set && j.google_client_secret_set);
  $("connectBtn").href = B.api("/google/connect");
  $("disconnectBtn").hidden = !j.google_connected;
  $("cStatus").textContent = j.clarity_token_set ? "Token saved (ends " + j.clarity_token_hint + ")." : "No Clarity token saved yet.";
  $("cproject").value = j.clarity_project_id || "";
  $("aStatus").textContent = j.ahrefs_key_set ? "Key saved (ends " + j.ahrefs_key_hint + ")." : "No Ahrefs key saved. This is optional.";
  $("n8nUrl").value = j.n8n_pdf_webhook_url || "";
  $("n8nHint").textContent = j.n8n_pdf_webhook_secret_set
    ? "Secret saved (ends " + j.n8n_pdf_webhook_secret_hint + ")."
    : "No PDF webhook secret saved yet.";
}

function renderSites() {
  const list = $("siteList");
  const sites = B.sites();
  const active = B.site();
  const defaultSite = B.defaultSite();
  list.replaceChildren(...sites.map((item) => {
    const row = document.createElement("div");
    row.className = "site-row";
    const main = document.createElement("div");
    main.className = "site-row-main";
    const titleRow = document.createElement("div");
    titleRow.className = "site-row-title";
    const title = document.createElement("strong");
    title.textContent = item.name;
    titleRow.append(title);
    if (item.slug === active) {
      const pill = document.createElement("span");
      pill.className = "pill on";
      pill.textContent = "Active";
      titleRow.append(pill);
    }
    if (item.slug === defaultSite) {
      const pill = document.createElement("span");
      pill.className = "pill";
      pill.textContent = "Default";
      titleRow.append(pill);
    }
    const meta = document.createElement("p");
    meta.className = "muted";
    meta.textContent = (item.domain || "No domain yet") + " · " + item.slug;
    main.append(titleRow, meta);
    const actions = document.createElement("div");
    actions.className = "site-row-actions";
    if (item.slug !== active) {
      const open = document.createElement("a");
      open.className = "btn ghost";
      open.href = B.pageUrl("settings.html", item.slug);
      open.textContent = "Switch";
      actions.append(open);
    }
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "ghost";
    edit.textContent = "Edit";
    actions.append(edit);
    if (item.slug !== defaultSite) {
      const del = document.createElement("button");
      del.type = "button";
      del.className = "ghost";
      del.textContent = "Delete";
      actions.append(del);
      const confirm = document.createElement("div");
      confirm.className = "reset-confirm";
      confirm.hidden = true;
      const note = document.createElement("span");
      note.className = "muted";
      note.textContent = "Delete this website and its saved keys?";
      const yes = document.createElement("button");
      yes.type = "button";
      yes.textContent = "Delete";
      const no = document.createElement("button");
      no.type = "button";
      no.className = "ghost";
      no.textContent = "Cancel";
      confirm.append(note, yes, no);
      del.addEventListener("click", () => { confirm.hidden = false; });
      no.addEventListener("click", () => { confirm.hidden = true; });
      yes.addEventListener("click", async () => {
        const {r, j} = await api("/api/sites/" + encodeURIComponent(item.slug), {method: "DELETE"});
        if (!r.ok) return setMsg("siteMsg", j.error?.message || "Could not delete that website.", false);
        if (item.slug === active) {
          location.href = B.pageUrl("settings.html", j.default_site || defaultSite);
          return;
        }
        location.reload();
      });
      row.append(main, actions, confirm);
    } else {
      row.append(main, actions);
    }
    const editor = document.createElement("form");
    editor.className = "site-edit";
    editor.hidden = true;
    const nameLab = document.createElement("label");
    nameLab.className = "f";
    nameLab.append(document.createTextNode("Name"));
    const nameInput = document.createElement("input");
    nameInput.type = "text";
    nameInput.value = item.name;
    nameInput.maxLength = 80;
    nameLab.append(nameInput);
    const domainLab = document.createElement("label");
    domainLab.className = "f";
    domainLab.append(document.createTextNode("Domain"));
    const domainInput = document.createElement("input");
    domainInput.type = "text";
    domainInput.value = item.domain || "";
    domainLab.append(domainInput);
    const save = document.createElement("button");
    save.type = "submit";
    save.textContent = "Save website";
    editor.append(nameLab, domainLab, save);
    edit.addEventListener("click", () => { editor.hidden = !editor.hidden; });
    editor.addEventListener("submit", async (e) => {
      e.preventDefault();
      const {r, j} = await api("/api/sites/" + encodeURIComponent(item.slug), {
        method: "PATCH",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({name: nameInput.value, domain: domainInput.value}),
      });
      if (!r.ok) return setMsg("siteMsg", j.error?.message || "Could not save that website.", false);
      location.reload();
    });
    row.append(editor);
    return row;
  }));
}

async function refresh() {
  const {j} = await api(B.api("/settings"));
  fill(j);
  if (j.google_connected) {
    const props = await api(B.api("/google/properties"));
    if (props.j.connected) {
      const ga = $("ga4Pick");
      ga.replaceChildren(new Option("Choose a property", ""));
      (props.j.properties || []).forEach((p) => ga.append(new Option((p.account ? p.account + " · " : "") + p.name + " (" + p.id + ")", p.id)));
      $("ga4PickWrap").hidden = !(props.j.properties || []).length;
      const gs = $("gscPick");
      gs.replaceChildren(new Option("Choose a site", ""));
      (props.j.sites || []).forEach((s) => gs.append(new Option(s.url, s.url)));
      $("gscPickWrap").hidden = !(props.j.sites || []).length;
    }
  }
}

$("copyRedirect").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("redirect").value);
    $("copyRedirect").textContent = "Copied";
    setMsg("gMsg", "Redirect URI copied.", true);
    setTimeout(() => { $("copyRedirect").textContent = "Copy"; }, 1600);
  }
  catch { $("redirect").select(); setMsg("gMsg", "Select the URI and copy it.", false); }
});
$("saveGoogle").addEventListener("click", async () => {
  setMsg("gMsg", "Saving…");
  const body = {google_client_id: $("gid").value};
  if ($("gsecret").value) body.google_client_secret = $("gsecret").value;
  const {r, j} = await api(B.api("/settings"), {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  if (!r.ok) return setMsg("gMsg", j.error?.message || "Could not save.", false);
  $("gsecret").value = "";
  fill(j);
  setMsg("gMsg", "Saved.", true);
});
$("saveProps").addEventListener("click", async () => {
  const {r, j} = await api(B.api("/settings"), {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({
    ga4_property_id: $("ga4").value, gsc_site_url: $("gsc").value,
  })});
  if (!r.ok) return setMsg("gMsg", j.error?.message || "Could not save.", false);
  fill(j);
  setMsg("gMsg", "Property and site saved.", true);
});
$("ga4Pick").addEventListener("change", () => { if ($("ga4Pick").value) $("ga4").value = $("ga4Pick").value; });
$("gscPick").addEventListener("change", () => { if ($("gscPick").value) $("gsc").value = $("gscPick").value; });
$("disconnectBtn").addEventListener("click", async () => {
  const {r, j} = await api(B.api("/google/disconnect"), {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
  if (!r.ok) return setMsg("gMsg", j.error?.message || "Could not disconnect.", false);
  fill(j);
  $("ga4PickWrap").hidden = true;
  $("gscPickWrap").hidden = true;
  setMsg("gMsg", "Google disconnected.", true);
});
$("saveClarity").addEventListener("click", async () => {
  const body = {clarity_project_id: $("cproject").value};
  if ($("ctoken").value) body.clarity_token = $("ctoken").value;
  const {r, j} = await api(B.api("/settings"), {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  if (!r.ok) return setMsg("cMsg", j.error?.message || "Could not save.", false);
  $("ctoken").value = "";
  fill(j);
  setMsg("cMsg", "Saved.", true);
});
$("saveAhrefs").addEventListener("click", async () => {
  const {r, j} = await api(B.api("/settings"), {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ahrefs_key: $("akey").value})});
  if (!r.ok) return setMsg("aMsg", j.error?.message || "Could not save.", false);
  $("akey").value = "";
  fill(j);
  setMsg("aMsg", "Saved.", true);
});
$("saveN8n").addEventListener("click", async () => {
  const body = {n8n_pdf_webhook_url: $("n8nUrl").value};
  if ($("n8nSecret").value) body.n8n_pdf_webhook_secret = $("n8nSecret").value;
  const {r, j} = await api(B.api("/settings"), {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  if (!r.ok) return setMsg("nMsg", j.error?.message || "Could not save.", false);
  $("n8nSecret").value = "";
  fill(j);
  setMsg("nMsg", "Saved.", true);
});
$("newSiteName").addEventListener("input", () => {
  if (!$("newSiteSlug").dataset.touched) $("newSiteSlug").value = slugify($("newSiteName").value);
});
$("newSiteSlug").addEventListener("input", () => { $("newSiteSlug").dataset.touched = "1"; });
$("addSitePageForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {name: $("newSiteName").value.trim(), domain: $("newSiteDomain").value.trim()};
  if ($("newSiteSlug").value.trim()) body.slug = $("newSiteSlug").value.trim();
  const {r, j} = await api("/api/sites", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  if (!r.ok) return setMsg("siteMsg", j.error?.message || "Could not add that website.", false);
  location.href = B.pageUrl("settings.html", j.site.slug);
});

if (googleFlash[params.get("google")]) setMsg("gMsg", googleFlash[params.get("google")], params.get("google") === "connected");
B.ready.then(() => {
  renderSites();
  refresh();
});
})();
