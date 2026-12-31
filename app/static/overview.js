"use strict";

(() => {
  const number = n => n.toLocaleString();
  const open = a => a.status === "Open" && a.findings.length > 0;
  const byName = (a,b) => a.name.localeCompare(b.name, undefined, {numeric:true, sensitivity:"base"});

  function aggregate(albums) {
    const artists = new Map(), formats = new Map(), counts = new Map();
    let tracks = 0, attention = 0, clean = 0;
    for (const a of albums) {
      if (!artists.has(a.artist)) artists.set(a.artist, {name:a.artist, total:0, tracks:0, open:0});
      const group = artists.get(a.artist);
      group.total++;
      group.tracks += a.total;
      tracks += a.total;
      if (open(a)) {
        group.open++;
        attention++;
      }
      if (!a.findings.length) clean++;
      formats.set(a.format, (formats.get(a.format) || 0) + 1);
      for (const code of new Set(a.findings)) counts.set(code, (counts.get(code) || 0) + 1);
    }
    return {artists:[...artists.values()], tracks, attention, clean, counts,
      formats:[...formats].sort((a,b) => b[1] - a[1])};
  }

  function metric(label, count, action = "") {
    const tag = action ? "button" : "div";
    return `<${tag} class="ov-metric" ${action}><span>${label}</span><strong>${number(count)}</strong></${tag}>`;
  }

  function bar(name, value, total, attr, color = "") {
    const width = total ? 100 * value / total : 0;
    return `<button class="ov-bar ${color}" ${attr} ${value ? "" : "disabled"}>
      <span>${h(name)}</span><svg viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">
      <rect width="${width}" height="6"/></svg><strong>${number(value)}</strong></button>`;
  }

  function breakdown(stats, total) {
    const formats = stats.formats.map(([name,count]) => bar(name, count, total, `data-format="${h(name)}"`, "ov-blue"));
    return `<section class="ov-panel"><h2>Findings</h2><p>Albums can appear in more than one category.</p>
      ${Object.entries(findings).map(([code,label]) =>
        bar(label, stats.counts.get(code) || 0, total, `data-code="${h(code)}"`, "ov-" + code)).join("")}</section>
      <section class="ov-panel"><h2>Audio formats</h2><p>Albums by bit depth and sample rate in kHz</p>
      ${formats.slice(0,8).join("") || "<p>No albums scanned yet.</p>"}
      ${formats.length > 8 ? `<details><summary>Show ${formats.length-8} more formats</summary>${formats.slice(8).join("")}</details>` : ""}</section>`;
  }

  function trendChart(days) {
    if (days.length < 2) return "<p>The chart starts after two daily snapshots.</p>";
    const peak = Math.max(...days.map(day => day.open));
    const first = days[0], last = days.at(-1);
    const diff = last.open - first.open;
    const change = diff === 0 ? "No net change" : number(Math.abs(diff)) + (diff > 0 ? " more open" : " fewer open");
    return `<p>${change} · ${h(first.day)} to ${h(last.day)} UTC</p>
      <svg class="ov-chart" viewBox="0 0 ${days.length * 10} 100" preserveAspectRatio="none" role="img"
        aria-label="Open albums by day, from ${first.open} to ${last.open}, peak ${peak}">
        ${days.map(({day,open},i) => {
          const height = 98 * open / (peak || 1);
          return `<rect x="${10*i+1}" y="${100-height}" width="8" height="${height}"><title>${h(day)} · ${open} open</title></rect>`;
        }).join("")}</svg><div class="ov-line"><span>${number(first.open)} open</span><strong>${number(last.open)} open</strong></div>`;
  }

  // Keep the comparison point fixed while this tab is open, even during polling.
  const visitKey = "music-audit.last-event";
  let previous;
  function sinceVisit(events) {
    const latest = events[0]?.id || 0;
    try {
      const saved = Number(localStorage.getItem(visitKey));
      previous ??= saved;
      if (latest > saved) localStorage.setItem(visitKey, String(latest));
    } catch { previous ??= latest; }
    return events.filter(event => event.id > previous);
  }

  const categories = {
    Recent: () => true,
    "Needs review": e => e.status === "Open" && e.kind !== "error",
    Improved: e => e.kind === "improved",
    Added: e => e.kind === "added",
    Errors: e => e.kind === "error"
  };
  const kinds = {added:"Added", improved:"Improved", changed:"Changed", error:"Scan error"};
  let category = "Recent";
  function activity(events, fresh, inbox) {
    const relevant = events.filter(categories[category]);
    const rows = relevant.map(e => `
      <button class="ov-event" ${e.album_id == null ? "disabled" : ""} data-artist="${h(e.artist)}" data-album="${h(e.album)}">
        <span><strong>${h(e.album)}</strong><small>${h(e.artist)} · ${h(date(e.at))}</small></span>
        <span class="ov-kind ${e.kind === "error" ? "ov-red" : e.status === "Open" ? "ov-gold" : ""}">
          ${e.id > previous ? '<b aria-label="New">●</b> ' : ""}${h(kinds[e.kind] || "Changed")}${categories["Needs review"](e) ? " · Open" : ""}
        </span></button>`);
    return `<div class="ov-line"><h2>Since your last visit</h2><strong class="ov-count">${number(fresh.length)}${fresh.length === 250 ? "+" : ""} new</strong></div>
      <p>${fresh.length ? `${fresh.filter(categories["Needs review"]).length} open · ${fresh.filter(categories.Improved).length} improved · ${fresh.filter(categories.Errors).length} scan errors` : "No new activity in this browser."}</p>
      <div class="ov-tabs">${Object.keys(categories).map(key => `<button data-category="${key}" aria-pressed="${key===category}">${key}</button>`).join("")}</div>
      ${rows.slice(0,4).join("") || "<p>No matching scans yet.</p>"}
      ${category === "Recent" && rows.length < 4 && inbox.length ? `<h2 class="ov-next">Up for review</h2>
        ${inbox.map(a => `<button class="ov-event" data-artist="${h(a.artist)}" data-album="${h(a.album)}">
          <span><strong>${h(a.album)}</strong><small>${h(a.artist)}</small></span>
          <span class="ov-gold">${h(findings[a.findings[0]])}</span></button>`).join("")}` : ""}
      ${rows.length > 4 ? `<details><summary>Show ${rows.length - 4} more</summary>${rows.slice(4).join("")}</details>` : ""}`;
  }

  function bind(el, actions, artist = "") {
    el.onclick = event => {
      const button = event.target.closest("button");
      if (!button) return;
      const d = button.dataset;
      if (d.rescan !== undefined) return actions.rescanArtist(artist);
      if (d.album !== undefined) return actions.albums({artist:d.artist, queue:"All", q:d.album});
      if (d.artist !== undefined) return actions.artist(d.artist);
      if (d.queue || d.code || d.sort || d.format !== undefined) {
        const filters = {queue:d.queue || "All", artist};
        if (d.sort) filters.sort = d.sort;
        if (d.min) filters.min_lufs = d.min;
        if (d.max) filters.max_lufs = d.max;
        if (d.code) filters.codes = [d.code];
        if (d.format !== undefined) filters.format = d.format;
        actions.albums(filters);
      }
    };
  }

  // Show the current review decision only on the latest event for each album.
  function currentEvents(events, albums) {
    const pending = new Map(albums.filter(open).map(a => [a.id, a]));
    return events.map(event => {
      const album = pending.get(event.album_id);
      pending.delete(event.album_id);
      return {...event, status:album ? "Open" : ""};
    });
  }

  function renderOverview(el, data, actions) {
    const {albums, trend = []} = data;
    const events = currentEvents(data.events || [], albums);
    const stats = aggregate(albums), fresh = sinceVisit(events);
    const inbox = albums.filter(open).sort((a,b) => a.priority - b.priority ||
      b.affected / (b.total || 1) - a.affected / (a.total || 1)).slice(0,3);
    const top = stats.artists.filter(a => a.open).sort((a,b) => b.open - a.open || byName(a,b)).slice(0,5);
    el.innerHTML = `<div class="ov-line"><h1>Collection health</h1><button class="primary" data-queue="Open">Review open albums →</button></div>
      <div class="ov-metrics">${metric("Artists",stats.artists.length,'data-artist=""')}${metric("Albums", albums.length,'data-queue="All"')}
        ${metric("Tracks",stats.tracks)}${metric("Needs review", stats.attention,'data-queue="Open"')}</div>
      <div class="ov-grid"><section class="ov-panel ov-activity"></section>
        <div class="ov-stack">
          <section class="ov-panel"><h2>Open albums over time</h2>${trendChart(trend)}</section>
          <section class="ov-panel"><h2>Artists with the most open albums</h2>
            ${top.map(a => `<button class="ov-event" data-artist="${h(a.name)}"><span>${h(a.name)}</span><span class="ov-gold">${number(a.open)} of ${number(a.total)}</span></button>`).join("") || "<p>All caught up.</p>"}
          </section>
        </div>
        ${levelsUI.overview(albums,h)}
        ${breakdown(stats, albums.length)}
      </div>`;
    bind(el,actions);
    const panel = el.querySelector(".ov-activity");
    panel.innerHTML = activity(events,fresh,inbox);
    panel.onclick = event => {
      const tab = event.target.closest("[data-category]");
      if (!tab) return;
      category = tab.dataset.category;
      panel.innerHTML = activity(events,fresh,inbox);
      panel.querySelector('[aria-pressed="true"]').focus({preventScroll:true});
    };
  }

  const artistOrder = {
    "Most open": (a,b) => b.open - a.open || byName(a,b),
    "Artist A–Z": byName,
    "Most albums": (a,b) => b.total - a.total || byName(a,b)
  };
  let query = "", order = "Most open", limit = 60;

  function renderArtists(el,data,actions,artist) {
    if (artist) {
      const albums = data.albums.filter(a => a.artist === artist);
      const stats = aggregate(albums);
      el.innerHTML = `<button class="ov-back" data-artist="">← All artists</button>
        <div class="ov-line"><h1>${h(artist)}</h1><div class="ov-line">
          <button data-rescan ${albums.length ? "" : "disabled"}>Rescan artist</button>
          <button class="primary" data-queue="All">Review albums →</button></div></div>
        <div class="ov-metrics">${metric("Albums",albums.length,'data-queue="All"')}${metric("Tracks",stats.tracks)}
          ${metric("No findings",stats.clean)}${metric("Needs review",stats.attention,'data-queue="Open"')}</div>
        <section class="ov-panel"><h2>Albums in your library</h2>
          ${albums.sort((a,b) => a.album.localeCompare(b.album)).map(a => {
            const link = searchLink(data.tidarr,a);
            return `<div class="ov-record">
              <button data-artist="${h(artist)}" data-album="${h(a.album)}"><strong>${h(a.album)}</strong><small>${h(a.format)} · ${h(a.total)} tracks</small>${levelsUI.summary(a.levels)}</button>
              <div>${badges(a.findings)}</div><div>${badge(a.status,true)}</div>
              ${link ? `<a href="${h(link)}" target="_blank" rel="noopener noreferrer">Tidarr ↗</a>` : ""}
            </div>`;
          }).join("")}
        </section>
        <div class="ov-grid">${levelsUI.overview(albums,h)}${breakdown(stats, albums.length)}</div>`;
      bind(el,actions,artist);
      return;
    }

    const {artists} = aggregate(data.albums);
    if (!el.querySelector(".ov-directory")) {
      el.innerHTML = `<h1>Artists</h1><section class="ov-panel ov-directory">
        <div class="ov-line"><input type="search" aria-label="Search artists" placeholder="Search artists" value="${h(query)}">
          <select aria-label="Sort artists">${Object.keys(artistOrder).map(k => `<option ${k === order ? "selected" : ""}>${k}</option>`).join("")}</select>
          <span role="status"></span></div><div class="ov-artists"></div><button class="ov-more">Show more artists</button></section>`;
    }
    bind(el, actions);
    const more = el.querySelector(".ov-more");
    function refresh() {
      const list = artists.filter(a => a.name.toLowerCase().includes(query.trim().toLowerCase())).sort(artistOrder[order]);
      el.querySelector('[role="status"]').textContent = `${number(list.length)} artists`;
      el.querySelector(".ov-artists").innerHTML = list.slice(0,limit).map(a =>
        `<button data-artist="${h(a.name)}"><strong>${h(a.name)}</strong>
          <small>${number(a.total)} ${a.total===1?"album":"albums"} · ${number(a.tracks)} ${a.tracks===1?"track":"tracks"}</small>
          <span class="${a.open ? "ov-gold" : ""}">${number(a.open)} open</span></button>`).join("") || "<p>No artists match this search.</p>";
      more.hidden = list.length <= limit;
    }
    el.querySelector("input").oninput = event => { query = event.target.value; limit = 60; refresh(); };
    el.querySelector("select").onchange = event => { order = event.target.value; limit = 60; refresh(); };
    more.onclick = () => { limit += 60; refresh(); };
    refresh();
  }

  if (typeof window !== "undefined") Object.assign(window,{renderOverview,renderArtists});
  if (typeof module !== "undefined") module.exports = {currentEvents, aggregate, sinceVisit, categories, artistOrder};
})();
