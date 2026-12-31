"use strict";

(() => {
  const finite = Number.isFinite;
  const display = (value, places = 1) => finite(value) ? value.toFixed(places) : "—";
  const signed = value => finite(value) && value > 0 ? "+" + display(value) : display(value);
  const sorts = {quietest:"Quietest first", loudest:"Loudest first", headroom:"Most headroom", vinyl:"Vinyl score"};
  const columns = ["lufs","peak","sample","plr","lra","lr","vinyl","rpm","percentile","artist_median","library_median"];

  function inRange(album, min, max) {
    const value = album.levels?.lufs;
    const hasMin = min != null && min !== "", hasMax = max != null && max !== "";
    if (!hasMin && !hasMax) return true;
    return finite(value) && (!hasMin || value >= Number(min)) && (!hasMax || value <= Number(max));
  }

  function compareLevel(a, b, sort) {
    const field = sort === "headroom" ? "peak" : sort === "vinyl" ? "vinyl" : "lufs";
    const left = a.levels?.[field], right = b.levels?.[field];
    if (!finite(left) || !finite(right)) return Number(finite(right)) - Number(finite(left));
    return sort === "vinyl" || sort === "loudest" ? right - left : left - right;
  }

  function distribution(albums) {
    const measured = albums.filter(a => finite(a.levels?.lufs)).sort((a,b) => a.levels.lufs - b.levels.lufs);
    const n = measured.length;
    const median = n ? (measured[Math.floor((n-1)/2)].levels.lufs + measured[Math.floor(n/2)].levels.lufs) / 2 : null;
    // The analyzer reports hundredths. Bounds are inclusive to match saved range filters.
    const bins = Array.from({length:11}, (_,i) => ({
      min:i ? String(-24 + 2*i) : "",
      max:i < 10 ? (-22 + 2*i - 0.01).toFixed(2) : "",
      count:0
    }));
    for (const album of measured) {
      const index = Math.max(0, Math.min(10, Math.floor((album.levels.lufs + 24) / 2)));
      bins[index].count++;
    }
    return {measured, median, bins};
  }

  function overview(albums, escape) {
    const {measured, median, bins} = distribution(albums);
    const n = measured.length;
    if (!n) return '<section class="ov-panel ov-levels"><h2>Album loudness</h2><p>No loudness results yet. Imported measurements and new scans will appear here.</p></section>';
    const peak = Math.max(...bins.map(b => b.count));
    const bars = bins.map(({count,min,max},i) => {
      const height = count ? Math.max(2,100*count/peak) : 0;
      const label = !min ? "Below −22" : !max ? "−4 and above" : min + " to " + max;
      const tip = label + " LUFS · " + count.toLocaleString() + (count === 1 ? " album" : " albums");
      return `<button data-min="${min}" data-max="${max}" data-sort="quietest" ${count ? "" : "disabled"}
          aria-label="${tip}" title="${tip}">
        <span>${count || ""}</span>
        <svg viewBox="0 0 10 100" preserveAspectRatio="none" aria-hidden="true">
          <rect y="${100-height}" width="10" height="${height}"/>
        </svg><span>${i === 0 ? "&lt;−22" : i === 10 ? "≥−4" : min}</span>
      </button>`;
    }).join("");
    const extreme = (label, a) => `<button class="ov-event" data-artist="${escape(a.artist)}" data-album="${escape(a.album)}">
        <span><small>${label}</small><strong>${escape(a.album)}</strong> · ${escape(a.artist)}</span>
        <span class="ov-count">${display(a.levels.lufs,2)} LUFS</span></button>`;
    const probable = albums.filter(a => a.findings.includes("vinyl")).length;
    const possible = albums.filter(a => a.findings.includes("vinyl_possible")).length;
    return `<section class="ov-panel ov-levels"><div>
        <div class="ov-line"><h2>Album loudness</h2><strong class="ov-count">Median ${display(median,2)} LUFS</strong></div>
        <p>${n.toLocaleString()} of ${albums.length.toLocaleString()} measured. Select a bar to browse a loudness range.</p>
        <div class="level-bars">${bars}</div>
        <div class="ov-line level-caption"><span>Quieter</span><span>LUFS · lower bound</span><span>Louder</span></div>
      </div><div>
        <div class="ov-line"><h2>Collection extremes</h2><div class="level-links">
          <button data-sort="quietest">Quietest first</button><button data-sort="loudest">Loudest first</button></div></div>
        ${extreme("Quietest",measured[0])}${n>1 ? extreme("Loudest",measured.at(-1)) : ""}
        <div class="ov-line level-sources"><h2>Vinyl transfers</h2>
          <div class="level-links"><button data-sort="vinyl" data-code="vinyl">${probable} probable</button>
          <button data-sort="vinyl" data-code="vinyl_possible">${possible} possible</button></div></div>
      </div></section>`;
  }

  function assessment(a) {
    const has = code => a.findings?.includes(code);
    const advice = [];
    if (has("quiet_verified")) advice.push("Quiet tracks match other CD rips. Re-ripping this edition is unlikely to raise the level.");
    else if (has("attenuation")) advice.push("Many tracks are quiet with headroom to spare. Compare with a trusted copy of the same edition before replacing it. The original mastering could account for this.");
    else if (has("quiet_dynamic")) advice.push("Quiet passages leave room for strong peaks. A wide peak-to-loudness gap can be intentional. Keep this copy unless you hear a problem.");
    else if (has("quiet")) advice.push("Much of this album is quiet. Check another copy of the same mastering to distinguish a low recording level from gain applied later.");
    if (has("imbalance")) advice.push("Listen for a persistent shift left or right and compare on a second playback system.");
    if (has("vinyl") || has("vinyl_possible")) advice.push("A repeating low-frequency pattern can come from a turntable. Check the release and listen for surface noise or speed differences. A vinyl transfer can sound excellent.");
    if (!advice.length && finite(a.levels.lufs)) advice.push("No album-wide loudness or vinyl finding. Individual tracks can still differ in volume.");
    return advice.join(" ");
  }

  function comparison(lufs, median, group) {
    if (!finite(lufs) || !finite(median)) return "";
    const diff = lufs - median;
    const text = Math.abs(diff) < 0.05 ? "Near" : display(Math.abs(diff)) + (diff > 0 ? " LU louder than" : " LU quieter than");
    return `${text} the ${group} median (${display(median)} LUFS)`;
  }

  const units = [
    ["lufs", "Loudness", "LUFS", "Perceived level over the recording. A more negative number sounds quieter."],
    ["peak", "True peak", "dBTP", "Estimated highest signal between samples. Values above zero can overload some playback systems."],
    ["sample", "Sample peak", "dBFS", "The largest recorded sample. A low peak can indicate unused headroom."],
    ["plr", "Peak to loudness", "dB", "The gap from average loudness to true peak. A large gap can preserve strong transients."],
    ["lra", "Loudness range", "LU", "How much the loudness varies through the music. A wider range can be intentional."],
    ["lr", "Left − right", "dB", "Difference in average channel level. Positive values favor the left channel and negative values favor the right."]
  ];
  function metrics(l) {
    return units.map(([key, name, unit, tip]) => `<div title="${tip}"><small>${name}</small>
      ${finite(l[key]) ? (key === "lr" ? signed(l[key]) : display(l[key],2)) + " " + unit : "—"}</div>`).join("");
  }

  function vinylEvidence(l) {
    const fields = [
      finite(l.vinyl) && "Vinyl score " + display(l.vinyl,0) + "/100",
      finite(l.rpm) && display(l.rpm,2) + " RPM estimate",
      finite(l.resonance) && display(l.resonance,2) + " Hz resonance",
      finite(l.edge_db) && display(l.edge_db) + " LUFS at the quieter edge"
    ].filter(Boolean);
    return fields.length ? `<p class="level-evidence">${fields.join(" · ")}</p>` : "";
  }

  function albumDetail(a) {
    const l = a.levels;
    if (!l) return '<p class="level-empty">No loudness measurements available for this scan.</p>';
    const comparisons = [
      comparison(l.lufs,l.library_median,"library"), comparison(l.lufs,l.artist_median,"artist"),
      finite(l.percentile) && "Louder than about " + display(l.percentile,0) + "% of measured albums"
    ].filter(Boolean);
    const eligible = finite(l.eligible) ? l.eligible : 0;
    const counts = [["quiet_tracks","quiet"],["imbalance_tracks","with channel imbalance"],["vinyl_hits","with vinyl indicators"]]
      .filter(([key]) => finite(l[key])).map(([key,label]) => l[key] + " " + label);
    return `<section class="album-levels">
      <h2>Loudness and source</h2><p>${assessment(a) || "Loudness unavailable. Check the individual track measurements."}</p>
      <div class="metrics">${metrics(l)}</div>
      <p>${comparisons.join(" · ")}</p>
      ${counts.length ? `<p>${eligible} eligible tracks · ${counts.join(" · ")}</p>` : ""}
      ${finite(l.med_lufs) && finite(l.med_peak) ? `<p>Median track loudness ${display(l.med_lufs,2)} LUFS · Median true peak ${display(l.med_peak,2)} dBTP</p>` : ""}
      ${vinylEvidence(l)}
      <small>The vinyl score reflects signal clues. Only a known reference can establish the source.</small>
    </section>`;
  }

  function trackMeter(l) {
    if (!finite(l?.lufs)) return "";
    const width = Math.min(100,Math.max(0,(l.lufs+40)*2.5));
    return `<span class="track-meter"><svg viewBox="0 0 100 5" preserveAspectRatio="none" aria-hidden="true">
      <rect width="${width}" height="5"/></svg>${display(l.lufs)} LUFS</span>`;
  }

  function summary(l) {
    if (!l) return "";
    return `<span class="level-line">${display(l.lufs,2)} LUFS · ${display(l.peak,2)} dBTP</span>` +
      (finite(l.vinyl) && l.vinyl > 0 ? `<span class="level-line">Vinyl ${display(l.vinyl,0)}/100</span>` : "");
  }

  const api = {summary,sorts,columns,distribution,compareLevel,inRange,overview,albumDetail,metrics,vinylEvidence,trackMeter};
  if (typeof window !== "undefined") window.Levels = api;
  if (typeof module !== "undefined") module.exports = api;
})();
