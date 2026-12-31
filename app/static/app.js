"use strict";

const levelsUI = typeof window === "undefined" ? require("./levels.js") : window.Levels;
const findings = {
  integrity: "Integrity failure",
  partial_ar: "Partial AccurateRip",
  lossy: "Suspected lossy source",
  padded: "Padded depth",
  upsampled: "Suspected upsampling",
  attenuation: "Suspected attenuation",
  quiet: "Unusually quiet",
  vinyl: "Probable vinyl transfer",
  imbalance: "Channel imbalance",
  vinyl_possible: "Possible vinyl transfer",
  quiet_dynamic: "Quiet but dynamic",
  quiet_verified: "Verified quiet CD",
  diagnostic: "Diagnostic",
  uncertain: "Inconclusive",
  error: "Scan error"
};
const statuses = ["Open", "Accepted", "Hold", "TBD", "Resolved"];
const collator = new Intl.Collator(undefined, {numeric: true, sensitivity: "base"});
const compare = collator.compare;
const queues = new Set(["Open", "All", "Reviewed", "Scan errors"]);

function matchesQueue(album, queue) {
  switch (queue) {
    case "All": return true;
    case "Reviewed": return album.status !== "Open";
    case "Scan errors": return album.findings.includes("error");
    default: return album.status === "Open" && album.findings.length > 0;
  }
}

function selectAlbums(albums, filters) {
  const {queue = "All", q = "", status, format, codes = [], sort, mode, artist} = filters;
  const words = q.toLowerCase().split(/\s+/);
  return albums.filter(a => {
    if ((artist && artist !== a.artist) || !matchesQueue(a, queue) || (status && status !== a.status) || (format && format !== a.format)) return false;
    if (!levelsUI.inRange(a, filters.min_lufs, filters.max_lufs)) return false;
    if (codes.length && !codes[mode === "all" ? "every" : "some"](code => a.findings.includes(code))) return false;
    const text = [a.artist, a.album, a.folder, a.notes].join(" ").toLowerCase();
    return words.every(word => text.includes(word));
  }).sort((a, b) => {
    let delta;
    switch (sort) {
      case "quietest": case "loudest": case "headroom": case "vinyl":
        delta = levelsUI.compareLevel(a,b,sort); break;
      case "affected": case "total": delta = b[sort] - a[sort]; break;
      case "scanned": delta = compare(b.scanned || "", a.scanned || ""); break;
      case "oldest": delta = compare(a.scanned || "", b.scanned || ""); break;
      case "album": case "status": case "format": delta = compare(a[sort], b[sort]); break;
      case "artist": break;
      default:
        delta = a.priority - b.priority ||
          b.affected / (b.total || 1) - a.affected / (a.total || 1) ||
          b.affected - a.affected;
    }
    return delta || compare(a.artist, b.artist) || compare(a.album, b.album) || compare(a.folder, b.folder);
  });
}

function searchLink(template, a) {
  if (!template || !template.includes("{query}")) return "";
  try {
    const url = new URL(template.replace("{query}", encodeURIComponent([a.artist, a.album].join(" ").trim())));
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : "";
  } catch { return ""; }
}

function csv(albums) {
  const fields = ["priority","artist","album","format","findings","affected","total","status","notes","scanned","folder",...levelsUI.columns];
  const quote = value => {
    if (Number.isFinite(value)) return String(value);
    let s = String(value ?? "");
    if (/^\s*[=+@-]|^[\t\r\n]/.test(s)) s = "'" + s;
    return '"' + s.replaceAll('"','""') + '"';
  };
  return [fields.join(","), ...albums.map(a => fields.map(key => quote(
    key === "findings" ? a.findings.map(code => findings[code] || code).join(", ") :
      levelsUI.columns.includes(key) ? a.levels?.[key] : a[key]
  )).join(","))].join("\r\n");
}

function escapeHtml(value) {
  return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

function date(value) {
  if (!value) return "Never";
  const d = new Date(typeof value === "number" ? value * 1000 : value);
  return Number.isNaN(+d) ? String(value) : d.toLocaleString(undefined, {dateStyle:"medium", timeStyle:"short"});
}
const h = escapeHtml;
const option = (v, selected) => `<option${selected === v ? " selected" : ""}>${h(v)}</option>`;
const explanations = {
  attenuation: "Low loudness and low peaks leave room to turn up most tracks without clipping. Compare a trusted copy to check whether someone reduced the level.",
  quiet: "The album and many of its tracks play quietly. A different edition might sound louder, but the recording may have been mastered this way.",
  vinyl: "Repeated low frequencies across tracks resemble a turntable in motion. Compare the timing and source with a known digital release.",
  imbalance: "One side is consistently louder across multiple tracks. Check the stereo image against another copy before assuming a transfer problem.",
  vinyl_possible: "Some low-frequency evidence resembles a record transfer. Other sources can produce similar signals, so treat this as a clue.",
  quiet_dynamic: "The album plays quietly while preserving strong peaks. This can be a deliberate choice to leave space for contrast.",
  quiet_verified: "The audio matches other rips of this CD. The quiet level appears to belong to this edition and re-ripping is unlikely to raise it.",
  integrity: "The audio could not be decoded or its checksum did not match. You might hear skips or missing audio. Rescan before replacing the file.",
  partial_ar: "Other tracks on this disc match verified CD rips, but this one differs. A read error could cause clicks or gaps. A different pressing or track boundary can also explain it.",
  lossy: "Several checks suggest that an MP3 or another compressed source was converted to lossless audio. Conversion cannot recover discarded detail. Check the master before replacing it.",
  padded: "The lowest eight bits are zero throughout this 24-bit track. It carries at most 16 bits of detail. That can waste space without making the audio sound worse.",
  upsampled: "High frequencies stop earlier than the sample rate suggests. The source may have been converted from a lower rate. Studio filters can produce the same pattern.",
  diagnostic: "A check found something worth reviewing, such as clipped peaks, long silence or a missing checksum. Expand the track to see which check triggered. Some are harmless.",
  uncertain: "The checks disagree or lack enough evidence. A different CD edition or an unusual recording could explain the result. Compare the release before replacing it.",
  error: "A scan step could not finish. A storage, network or analysis problem can leave results incomplete. Check the details and try Rescan.",
  Open: "This album has a finding that needs review. Expand the row to see which tracks are affected.",
  Accepted: "You accepted this album or it matched an automatic acceptance rule. The findings remain visible.",
  Hold: "You plan to revisit this album later, for example when a replacement arrives. It stays out of the open queue.",
  TBD: "The decision is pending more information, such as confirmation of the correct release or pressing.",
  Resolved: "No action remains. The scan found no issues or the original concern was addressed. Earlier findings remain in the history."
};

function badge(code, status = false) {
  const known = status ? statuses.includes(code) : Object.hasOwn(findings, code);
  if (!known) return h(code);
  const label = status ? code : findings[code];
  const css = status ? "review-" + code.toLowerCase() : code;
  return `<span class="badge ${css}" tabindex="0" aria-description="${h(explanations[code])}">${h(label)}</span>`;
}
const badges = codes => codes.map(code => badge(code)).join(" ") || '<span class="muted">No findings</span>';

function installTips() {
  const tip = document.createElement("div");
  tip.className = "tooltip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.body.append(tip);
  let current;
  function hide() {
    tip.hidden = true;
    current = null;
  }
  function show(target) {
    current = target;
    tip.textContent = target.getAttribute("aria-description");
    tip.hidden = false;
    const box = target.getBoundingClientRect();
    const left = box.left + (box.width - tip.offsetWidth) / 2;
    tip.style.left = Math.max(8, Math.min(left, innerWidth - tip.offsetWidth - 8)) + "px";
    const above = box.top - tip.offsetHeight - 7;
    tip.style.top = (above >= 8 ? above : Math.max(8, Math.min(box.bottom + 7, innerHeight - tip.offsetHeight - 8))) + "px";
  }
  const selector = ".badge[aria-description]";
  for (const event of ["pointerover", "focusin"]) {
    document.addEventListener(event, e => {
      const target = e.target.closest(selector);
      if (target) show(target);
      else hide();
    });
  }
  for (const event of ["pointerout", "focusout"]) {
    document.addEventListener(event, e => {
      if (current === e.target && e.pointerType !== "touch") hide();
    });
  }
  document.addEventListener("click", e => {
    const target = e.target.closest(selector);
    if (target) {
      e.preventDefault();
      show(target);
    } else hide();
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape") hide(); });
  window.addEventListener("scroll", hide, true);
  window.addEventListener("resize", hide);
}

function track(t) {
  const e = t.evidence || {};
  const s = e.extended || e.spectrum || {};
  const cnn = e.cnn || {};
  const probability = cnn.abstained ? "Abstained" :
    Number.isFinite(cnn.p_cal) ? (cnn.p_cal * 100).toFixed(1) + "%" : cnn.status;
  const metrics = {
    "Integrity": t.integrity, "AccurateRip": t.accuraterip, "Spectral verdict": t.verdict,
    "ML lossy estimate": probability, "Cutoff (Hz)": s.cutoff_freq,
    "Estimated source (Hz)": s.suspected_original_rate, "Estimated bits": s.estimated_bit_depth,
    "Clipping (%)": s.clipping_percentage, "Duration (s)": t.duration
  };
  const title = t.title || String(t.path).split("/").pop();
  return `<details class="track"><summary>
    <span class="trackname">${h(t.disc || 1)}.${h(t.track)} &nbsp; ${h(title)}${levelsUI.trackMeter(t.levels)}</span>
    <span class="muted">${h(t.format)} ${h(t.bits || "–")} bit · ${h(t.rate / 1000 || "–")} kHz</span>
    <span>${badges(t.findings)}</span></summary>
    <div class="metrics">${Object.entries(metrics).map(([label, v]) =>
      `<div><small>${label}</small>${h(v ?? "—")}</div>`).join("")}${t.levels ? levelsUI.metrics(t.levels) : ""}</div>
    ${t.levels ? levelsUI.vinylEvidence(t.levels) : ""}
    <p>${h([e.message, e.disc_result, e.eligibility, s.reason, s.hires_reason].filter(Boolean).join(" · "))}</p>
    <p>${h(t.path)}</p>
    <details><summary>Full analysis evidence</summary><pre>${h(JSON.stringify(e,null,2))}</pre></details>
  </details>`;
}

function detail(a) {
  const history = (a.history || []).map(item => `<li>
    <time>${h(date(item.reviewed || item.scanned))}</time> · ${badge(item.status, true)} · ${h(item.affected)}/${h(item.total)}
    ${badges(item.findings || [])} ${Number.isFinite(item.levels?.lufs) ? item.levels.lufs.toFixed(2) + " LUFS" : ""} ${h(item.notes)}</li>`).join("");
  return `<form>
    <label>Decision<select name="status">${statuses.map(s => option(s, a.status)).join("")}</select></label>
    <label>Review notes<textarea rows="1" name="notes" maxlength="4000" placeholder="Reason or next step">${h(a.notes)}</textarea></label>
    <button class="primary">Save review</button>
  </form>
  <p>${h(a.folder)} · Scanned ${h(date(a.scanned))}</p>
  <details class="history"><summary>Scan and review history</summary><ol>${history || "<li>No previous scans</li>"}</ol></details>
  ${levelsUI.albumDetail(a)}
  <h2>Track analysis</h2>${(a.tracks || []).map(track).join("") || "<p>No track details available.</p>"}`;
}

function row(a, template, expanded) {
  const link = searchLink(template, a);
  const waiting = a.job === "waiting";
  const busy = a.job && !["complete","idle","failed","cancelled"].includes(a.job);
  const next = waiting && a.retry_at ? new Date(a.retry_at * 1000).toLocaleTimeString() : "";
  const waitLabel = waiting ? `<span class="badge file-wait" tabindex="0" aria-description="Files are still settling. The next check is scheduled for ${h(next)}. Previous results stay visible. If audio stays absent through ten retries, a healthy library check moves the album to Removed.">Waiting for files</span>` : "";
  return `<article data-id="${h(a.id)}">
    <div class="row">
      <div class="album-cell">
        <input type="checkbox" class="choose" aria-label="Select ${h(a.artist)} — ${h(a.album)}">
        <div>
          <button class="expand" aria-expanded="${expanded}" aria-controls="tracks-${h(a.id)}">
            <span class="arrow" aria-hidden="true">›</span><strong>${h(a.album)}</strong>
          </button>
          <button class="artist">${h(a.artist)}</button>
        </div>
      </div>
      <div class="badges">${waitLabel} ${badges(a.findings)}</div>
      <div class="numbers">${h(a.affected)}<span> / ${h(a.total)}</span></div>
      <div class="format">${h(a.format)}${levelsUI.summary(a.levels)}<small>${h(date(a.scanned))}</small></div>
      <div class="status">${badge(a.status, true)}</div>
      <div class="actions">${link ? `<a href="${h(link)}" target="_blank" rel="noopener noreferrer">Tidarr ↗</a>` : '<button disabled title="Configure Tidarr search">Tidarr</button>'}
        <button class="rescan" ${busy ? "disabled" : ""}>${waiting ? "Waiting" : busy ? h(a.job) : "Rescan"}</button>
      </div>
    </div>
    <div class="detail" id="tracks-${h(a.id)}" ${expanded ? "" : "hidden"}></div>
  </article>`;
}

async function api(url, body) {
  const response = await fetch(url, body === undefined ? {cache:"no-store"} : {
    method:"POST", body:JSON.stringify(body),
    headers:{"Content-Type":"application/json", "X-Music-Audit":"1"}
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.error || data?.detail || "Request failed (" + response.status + ")");
  return data;
}

function destination(action, current, last) {
  const targets = {first:1, prev:current - 1, next:current + 1, last};
  const target = Object.hasOwn(targets, action) ? targets[action] :
    (/^\d+$/.test(action) ? Number(action) : current);
  return Math.min(last, Math.max(1, target));
}

function albumParams(filters = {}, page = 1) {
  const params = new URLSearchParams({tab:"albums", queue:filters.queue || "All", page});
  for (const key of ["artist","q","format","sort","status","mode","min_lufs","max_lufs"]) {
    if (filters[key]) params.set(key, filters[key]);
  }
  for (const code of filters.codes || []) params.append("code", code);
  return params;
}

function scopeIds(rows, chosen) {
  return rows.filter(a => chosen.has(a.id)).map(a => a.id);
}

function landing(params, views) {
  if (params.has("tab")) return params.get("tab");
  if (params.size) return "albums"; // Existing bookmarks predate the navigation bar.
  return views.find(view => view.default)?.query || "overview";
}

function init() {
  installTips();
  const $ = id => document.getElementById(id);
  const size = 30;
  const topPager = document.querySelector(".pager");
  const bottomPager = topPager.cloneNode(true);
  bottomPager.setAttribute("aria-label", "Pages below results");
  $("results").after(bottomPager);
  const pagers = [topPager, bottomPager];
  const pageCount = () => Math.ceil(selected.length / size) || 1;
  const params = new URLSearchParams(location.search);
  let queue = queues.has(params.get("queue")) ? params.get("queue") : "Open";
  let page = Math.max(1, Number.parseInt(params.get("page"), 10) || 1);
  let albums = [], selected = [], template = "", timer, request = 0;
  const expanded = new Map();
  const chosen = new Set();
  let tab, filters, artist = params.get("artist") || "", visible = [], selectionKey = "";
  const actions = {
    api, notice, reload: () => reload(true),
    albums: values => location.assign("?" + albumParams(values)),
    artist: name => location.assign("?" + new URLSearchParams({tab:"artists", artist:name})),
    async rescanArtist(name) {
      const ids = albums.filter(a => a.artist === name).map(a => a.id);
      if (!ids.length || !confirm(`Rescan ${ids.length} albums by ${name}? This includes unchanged albums.`)) return;
      try {
        await api("/api/bulk-rescan", {ids});
        notice("Artist queued for analysis");
        await reload(true);
      } catch (err) { notice(err.message); }
    }
  };
  actions.view = actions.albums;
  $("save-view").onclick = () => window.saveView(filters, actions);

  function showScreen(data, force) {
    if (!tab) {
      tab = landing(params, data.views);
      if (typeof tab === "object") {
        location.replace("?" + albumParams(tab));
        return;
      }
      const link = [...$("pages").children].find(a => a.search === "?tab=" + tab) || $("pages").firstElementChild;
      tab = link.search.slice(5);
      link.setAttribute("aria-current", "page");
      document.title = "Music Audit · " + link.textContent;
      $("library").hidden = tab !== "albums";
      $("screen").hidden = tab === "albums";
    }
    const screen = $("screen");
    if (tab === "overview") window.renderOverview(screen, data, actions);
    if (tab === "artists") window.renderArtists(screen, data, actions, artist);
    if (tab === "views") window.renderViews(screen, data, actions);
    if (tab === "settings" && (force || !screen.querySelector("h1"))) window.renderSettings(screen, data, actions);
    if (tab === "albums") render();
  }

  $("status").innerHTML += statuses.map(s => option(s)).join("");
  $("options").innerHTML = Object.entries(findings).map(([code, label]) =>
    `<label><input type="checkbox" value="${code}" ${params.getAll("code").includes(code) ? "checked" : ""}> ${label}</label>`
  ).join("") + '<select aria-label="Match findings" id="mode"><option value="any">Match any</option><option value="all">Match all</option></select>';
  $("sort").innerHTML += Object.entries(levelsUI.sorts).map(([key,label]) =>
    `<option value="${key}">${label}</option>`).join("");
  const controls = ["q", "status", "sort", "mode", "format", "min_lufs", "max_lufs"];
  for (const id of controls) {
    if (params.has(id)) $(id).value = params.get(id);
    if ($(id).selectedIndex === -1) $(id).selectedIndex = 0;
  }

  function notice(message) {
    clearTimeout(timer);
    $("notice").textContent = message;
    $("notice").hidden = false;
    timer = setTimeout(() => $("notice").hidden = true, 6500);
  }

  function render() {
    const codes = [...$("options").querySelectorAll("input:checked")].map(c => c.value);
    filters = {...Object.fromEntries(controls.map(key => [key, $(key).value])), codes, queue, artist};
    const key = JSON.stringify(filters);
    if (selectionKey !== key) chosen.clear();
    selectionKey = key;
    selected = selectAlbums(albums, filters);
    const matches = new Set(selected.map(a => a.id));
    for (const id of chosen) if (!matches.has(id)) chosen.delete(id);
    $("artist-filter").hidden = !artist;
    $("artist-filter").textContent = artist + "  ×";
    $("artist-filter").title = "Remove artist filter";
    page = Math.min(page, pageCount());
    const start = (page - 1) * size;
    visible = selected.slice(start, start + size);
    history.replaceState(null, "", "?" + albumParams(filters, page));
    $("filter").querySelector("summary").textContent = codes.length ? `Findings (${codes.length})` : "Findings";
    const {min_lufs:low, max_lufs:high} = filters;
    $("range-filter").querySelector("summary").textContent = low || high ?
      `${low || "…"} to ${high || "…"} LUFS` : "Loudness";
    $("range-error").hidden = !low || !high || Number(low) <= Number(high);
    $("summary").textContent = `${albums.length.toLocaleString()} albums · ${albums.reduce((sum, a) => sum + a.total, 0).toLocaleString()} tracks`;
    $("queues").innerHTML = Array.from(queues, label =>
      `<button data-queue="${label}" aria-pressed="${label === queue}">${label} <span>${albums.filter(album => matchesQueue(album, label)).length}</span></button>`
    ).join("");
    $("export").disabled = !selected.length;
    for (const pager of pagers) {
      pager.querySelector(".range").textContent = selected.length ?
        `${start + 1}–${start + visible.length} of ${selected.length} albums` : "0 albums";
      const input = pager.querySelector("input");
      input.disabled = pageCount() === 1;
      if (input !== document.activeElement) input.value = page;
      pager.querySelector("label span").textContent = pageCount();
      for (const button of pager.querySelectorAll("button")) {
        button.disabled = destination(button.dataset.page, page, pageCount()) === page;
      }
    }
    const results = $("results");
    results.setAttribute("aria-busy","false");
    const body = visible.map(a => row(a, template, expanded.has(String(a.id)))).join("");
    if (body === results.dataset.previous) return syncSelection();
    results.dataset.previous = body;
    results.innerHTML = body ? `<div class="row labels"><span>Album / Artist</span><span>Findings</span><span>Affected</span>
      <span>Format / Levels</span><span>Review</span><span>Actions</span></div>${body}` :
      `<div class="empty">${!albums.length ? "No albums yet. Start a scan to check your library." :
        "No albums match this view. Try All or reset your filters."}</div>`;
    for (const el of results.children) {
      const panel = expanded.get(el.dataset.id);
      if (panel) el.querySelector(".detail").replaceWith(panel);
    }
    syncSelection();
  }

  function syncSelection() {
    const count = scopeIds(visible, chosen).length;
    $("page-check").checked = count > 0 && count === visible.length;
    $("page-check").indeterminate = count > 0 && count < visible.length;
    $("page-check").disabled = !visible.length;
    $("select-all").textContent = `Select all ${selected.length.toLocaleString()} matches`;
    $("select-all").disabled = chosen.size === selected.length;
    $("selection-count").textContent = chosen.size ? `${chosen.size.toLocaleString()} selected` : "";
    $("deselect").hidden = $("review-selected").hidden = !chosen.size;
    for (const box of $("results").querySelectorAll(".choose")) {
      box.checked = chosen.has(Number(box.closest("article").dataset.id));
    }
  }
  $("page-check").onchange = event => {
    for (const a of visible) event.target.checked ? chosen.add(a.id) : chosen.delete(a.id);
    syncSelection();
  };
  $("select-all").onclick = () => { selected.forEach(a => chosen.add(a.id)); syncSelection(); };
  $("deselect").onclick = () => { chosen.clear(); syncSelection(); };
  $("results").onchange = event => {
    if (!event.target.matches(".choose")) return;
    const id = Number(event.target.closest("article").dataset.id);
    event.target.checked ? chosen.add(id) : chosen.delete(id);
    syncSelection();
  };
  $("bulk-status").innerHTML = '<option value="">Choose a decision…</option>' +
    statuses.map(s => option(s)).join("");
  $("bulk-cancel").onclick = () => $("bulk").close();
  $("review-selected").onclick = () => {
    const ids = scopeIds(selected, chosen);
    if (!ids.length) return;
    const title = ids.length === 1 ? "1 album" : `${ids.length.toLocaleString()} albums`;
    $("bulk-title").textContent = "Review " + title;
    $("bulk-scope").textContent = "This updates the selection across pages. Existing notes and earlier decisions are retained.";
    $("bulk-note").value = $("bulk-status").value = $("bulk-error").textContent = "";
    $("bulk-apply").disabled = true;
    $("bulk-apply").textContent = "Apply to " + title;
    $("bulk-status").onchange = () => { $("bulk-apply").disabled = !$("bulk-status").value; };
    $("bulk-apply").onclick = async () => {
      const status = $("bulk-status").value;
      if (!status) return;
      if (ids.some(id => !chosen.has(id) || expanded.get(String(id))?.querySelector("form[data-dirty]"))) {
        $("bulk-error").textContent = "Selection changed or there are unsaved notes. Cancel and check your selection.";
        return;
      }
      $("bulk-apply").disabled = $("bulk-cancel").disabled = $("bulk-status").disabled = true;
      try {
        await api("/api/bulk-review", {ids, status, notes:$("bulk-note").value.trim()});
        for (const id of ids) expanded.delete(String(id));
        chosen.clear();
        $("bulk").close();
        notice(`${title} marked ${status}`);
        await reload(true);
      } catch (err) { $("bulk-error").textContent = err.message; }
      finally { $("bulk-apply").disabled = $("bulk-cancel").disabled = $("bulk-status").disabled = false; }
    };
    $("bulk").showModal();
  };

  let lastData;
  async function reload(force = false) {
    const seq = ++request;
    try {
      const data = await api("/api/albums");
      if (seq !== request) return;
      const scan = data.scan;
      const active = ["waiting", "running", "queued", "scanning", "cancelling", "inventory"].includes(scan.state) || data.albums.some(a => ["running","queued","waiting"].includes(a.job));
      const state = scan.state === "waiting" ? "Waiting for files" :
        scan.waiting ? `${scan.state} · ${scan.waiting} waiting for files` : scan.state;
      $("scan-state").textContent = `${state}${scan.total ? " · " + scan.done + " / " + scan.total : ""}${scan.removed ? " · Removed " + scan.removed : ""}`;
      $("scan-error").hidden = !scan.error;
      $("scan-error").textContent = scan.error || "";
      $("scan").disabled = $("full").disabled = active;
      $("stop").hidden = $("progress").hidden = !active;
      $("progress").max = scan.total || 1;
      if (scan.total) $("progress").value = scan.done;
      else $("progress").removeAttribute("value");
      const signature = JSON.stringify(data);
      if (!force && signature === lastData) return;
      template = data.tidarr;
      const format = albums.length ? $("format").value : params.get("format");
      albums = data.albums;
      $("format").innerHTML = '<option value="">All formats</option>' +
        [...new Set(albums.map(a => a.format).filter(Boolean))].sort(compare).map(v => option(v, format)).join("");
      for (const a of albums) {
        const panel = expanded.get(String(a.id));
        if (panel && panel.dataset.revision !== revisionOf(a)) loadPanel(panel, a);
      }
      showScreen(data, force);
      lastData = signature;
    } catch (err) {
      $("scan-state").textContent = "Disconnected · retrying";
      notice(err.message);
    }
  }

  function revisionOf(album) {
    return JSON.stringify([album.scanned,album.levels,album.findings]);
  }

  async function loadPanel(panel, album) {
    const revision = panel.dataset.revision = revisionOf(album);
    if (!panel.children.length) panel.textContent = "Loading analysis…";
    try {
      const a = await api("/api/albums/" + encodeURIComponent(album.id));
      if (revision !== panel.dataset.revision) return;
      const form = panel.querySelector("form");
      panel.innerHTML = detail(a);
      if (form?.dataset.dirty) panel.querySelector("form").replaceWith(form);
    } catch (err) {
      if (!panel.children.length) panel.textContent = err.message;
      else notice(err.message);
    }
  }

  async function post(button, endpoint, data, message) {
    button.disabled = true;
    try {
      await api(endpoint, data);
      notice(message);
      await reload();
      return true;
    } catch (err) { button.disabled = false; notice(err.message); return false; }
    finally { if (button.isConnected && !["scan","full"].includes(button.id)) button.disabled = false; }
  }

  $("results").onclick = event => {
    const button = event.target.closest("button");
    if (!button) return;
    const el = button.closest("article");
    const id = el.dataset.id;
    if (button.classList.contains("artist")) return actions.artist(button.textContent);
    if (button.classList.contains("rescan")) {
      post(button, "/api/albums/" + encodeURIComponent(id) + "/rescan", {}, "Album queued for analysis");
    } else if (button.classList.contains("expand")) {
      const panel = el.querySelector(".detail");
      panel.hidden = !panel.hidden;
      button.setAttribute("aria-expanded", String(!panel.hidden));
      delete $("results").dataset.previous;
      if (panel.hidden) expanded.delete(id);
      else {
        expanded.set(id, panel);
        loadPanel(panel, albums.find(a => String(a.id) === id));
      }
    }
  };
  $("results").oninput = event => { if (event.target.form) event.target.form.dataset.dirty = "1"; };
  $("results").onsubmit = async event => {
    event.preventDefault();
    const form = event.target;
    const id = form.closest("article").dataset.id;
    const body = Object.fromEntries(new FormData(form));
    if (await post(form.querySelector("button"), "/api/albums/" + encodeURIComponent(id) + "/review", body, "Review saved")) {
      delete form.dataset.dirty;
      const panel = expanded.get(id);
      if (panel) loadPanel(panel, albums.find(a => String(a.id) === id) || {id});
    }
  };
  $("queues").onclick = event => {
    const button = event.target.closest("button");
    if (!button) return;
    queue = queues.has(button.dataset.queue) ? button.dataset.queue : "Open";
    $("status").value = "";
    page = 1;
    render();
  };
  $("artist-filter").onclick = () => { artist = ""; page = 1; render(); };
  $("clear").onclick = () => {
    artist = "";
    for (const key of controls) $(key).value = $(key).options?.[0].value || "";
    $("options").querySelectorAll("input").forEach(c => c.checked = false);
    page = 1;
    render();
  };
  $("q").oninput = () => { page = 1; render(); };
  for (const id of ["options","sort","status","format"]) $(id).onchange = () => {
    if (id === "status" && $("status").value) queue = "All";
    page = 1;
    render();
  };
  $("range-clear").onclick = () => {
    $("min_lufs").value = $("max_lufs").value = "";
    page = 1;
    render();
  };
  $("min_lufs").oninput = $("max_lufs").oninput = () => { page = 1; render(); };
  for (const id of ["filter","range-filter"]) {
    document.addEventListener("click", e => { if (!$(id).contains(e.target)) $(id).open = false; });
    document.addEventListener("keydown", e => { if (e.key === "Escape") $(id).open = false; });
  }
  function navigate(action) {
    page = destination(action, page, pageCount());
    render();
    $("selection").scrollIntoView();
  }
  for (const pager of pagers) {
    for (const button of pager.querySelectorAll("button")) {
      button.onclick = () => navigate(button.dataset.page);
    }
    const input = pager.querySelector("input");
    input.onfocus = () => input.select();
    input.onblur = () => { input.value = page; };
    input.onkeydown = event => {
      if (event.key === "Enter") {
        const value = input.value.trim();
        input.blur();
        if (/^\d+$/.test(value)) navigate(value);
      } else if (event.key === "Escape") input.blur();
    };
  }
  $("scan").onclick = () => post($("scan"), "/api/scan", {full:false}, "Checking for changes");
  $("full").onclick = () => {
    if (confirm("Recheck all albums? This can take several hours.")) post($("full"), "/api/scan", {full:true}, "Full scan requested");
  };
  $("stop").onclick = () => post($("stop"), "/api/cancel", {}, "Cancellation requested");
  $("export").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["\uFEFF", csv(selected)], {type:"text/csv;charset=utf-8"}));
    a.download = "music-audit.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  reload();
  setInterval(() => { if (!document.hidden) reload(); }, 10000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) reload(); });
}

if (typeof document !== "undefined") init();
if (typeof module !== "undefined") module.exports = {albumParams, landing, scopeIds, destination, selectAlbums, searchLink, csv, detail, row};
