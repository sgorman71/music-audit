"use strict";

(() => {
  const analysis = [
    ["confidence", "Minimum confidence", "How certain the model must be about a lossy source.", 0, 100, "%"],
    ["windows", "Minimum windows", "How many parts of a track the model must examine.", 1, 100, ""],
    ["spread", "Maximum spread", "Predictions across the track must vary by less than this amount.", 0.01, 100, "pp"]
  ];
  const priority = [
    ["min_tracks", "Affected tracks", "Minimum number of tracks with a finding.", 1, 10000, ""],
    ["min_percent", "Share of album", "Minimum percentage of tracks with a finding.", 0, 100, "%"]
  ];
  const loudness = [
    ["quiet_lufs", "Quiet threshold", "The album and enough individual tracks must fall below this level.", -70, 0, "LUFS"],
    ["low_peak", "Low true peak", "Compare the median track peak with this level to identify unused headroom.", -60, 0, "dBTP"],
    ["dynamic_plr", "Dynamic recording", "Minimum gap between album loudness and true peak for a dynamic classification.", 1, 60, "dB"],
    ["imbalance_db", "Channel imbalance", "Minimum level difference favoring the same side across tracks.", 0.1, 60, "dB"]
  ];
  const coverage = [
    ["level_tracks", "Minimum tracks", "Only tracks at least a minute long count.", 1, 10000, ""],
    ["level_percent", "Share of eligible tracks", "Minimum share showing the same pattern.", 1, 100, "%"]
  ];
  const vinyl = [
    ["vinyl_possible", "Possible vinyl", "Minimum score for a possible turntable source.", 1, 100, "/100"],
    ["vinyl_probable", "Probable vinyl", "Requires enough supporting tracks and a score at least as high as possible vinyl.", 1, 100, "/100"]
  ];
  const fields = [...analysis, ...priority, ...loudness, ...coverage, ...vinyl];

  function displayValue(key, value) {
    return ["confidence", "spread"].includes(key) ? Number((value * 100).toFixed(8)) : value;
  }

  function readSettings(values) {
    const settings = {accept:values.getAll("accept")};
    for (const [key] of fields) {
      if (!values.has(key)) continue;
      const n = Number(values.get(key));
      settings[key] = ["confidence", "spread"].includes(key) ? n / 100 : n;
    }
    return settings;
  }

  function inputs(group, settings) {
    return group.map(([key, label, description, min, max, unit]) => `
      <label class="pref-row">
        <span>${label}<small>${description}</small></span>
        <span class="pref-value"><input type="number" name="${key}" min="${min}" max="${max}"
          step="${unit ? "any" : 1}" value="${h(displayValue(key, settings[key]))}" required>${unit}</span>
      </label>`).join("");
  }

  function albumCount(count) {
    return count.toLocaleString() + (count === 1 ? " album" : " albums");
  }

  function renderSettings(element, data, actions) {
    const {settings, defaults} = data;
    const rules = Object.keys(findings).filter(key => !["integrity", "error"].includes(key));
    element.innerHTML = `
      <div class="pref-heading">
        <div><h1>Settings</h1><p>These choices apply to everyone using this library.</p></div>
        <button type="button" data-defaults>Restore recommended defaults</button>
      </div>
      <form class="preferences">
        <div class="pref-stack">
          <section class="pref-card">
            <h2>Lossy source detection</h2>
            <p>The model must meet all three thresholds to support a suspected lossy finding. A stricter limit can leave more tracks inconclusive.</p>
            ${inputs(analysis, settings)}
            <p class="pref-hint">Changes take effect on the next analysis. Rescan an album to update its findings now. Spread is in percentage points (pp).</p>
          </section>
          <section class="pref-card">
            <h2>Worst first</h2>
            <p>Albums below either minimum move down the list. Integrity failures and scan errors keep their priority.</p>
            ${inputs(priority, settings)}
            <p class="pref-hint">Uses the results you already have. No rescan needed.</p>
          </section>
        </div>
        <section class="pref-card">
          <h2>Automatic acceptance</h2>
          <p>Accept an album only when <strong>every finding</strong> is checked below. One unchecked finding keeps it open.</p>
          <div class="pref-rules">${rules.map(key => `
            <label class="pref-row">
              <span class="badge ${key}">${h(findings[key])}</span>
              <input type="checkbox" name="accept" value="${key}" ${settings.accept.includes(key) ? "checked" : ""}>
            </label>`).join("")}
          </div>
          <div class="pref-locked">
            <span>No findings</span><span class="badge review-resolved">Resolved</span>
            <span>Integrity failure or scan error</span><span class="badge review-open">Open</span>
          </div>
          <p class="pref-hint">Saving sets the rules for new and changed findings. To update earlier decisions too, preview the existing library below.</p>
        </section>
        <section class="pref-card">
          <h2>Loudness and balance</h2>
          <p>More negative LUFS values sound quieter. These rules use the original audio level, independent of ReplayGain tags.</p>
          ${inputs(loudness, settings)}
          <p class="pref-hint">Save to use these thresholds on future scans. Preview and apply below to update earlier measurements without reading the audio again.</p>
        </section>
        <section class="pref-card">
          <h2>Track coverage and vinyl</h2>
          <p>Quiet albums, channel imbalance and probable vinyl require both track minimums. A vinyl score measures evidence strength, not probability.</p>
          ${inputs(coverage, settings)}
          ${inputs(vinyl, settings)}
          <div class="pref-buttons">
            <button type="button" data-reset>Discard edits</button>
            <button type="submit" class="primary">Save settings</button>
          </div>
        </section>
        <section class="pref-card pref-preview">
          <div class="pref-heading">
            <div>
              <h2>Apply rules to existing albums</h2>
              <p>Preview loudness, balance, vinyl and review changes from stored measurements. Notes and review history stay intact.</p>
              <label><input type="checkbox" name="override"> Include earlier reviews and manual decisions</label>
              <small>By default, earlier reviews stay protected, including albums accepted in bulk with version 0.1.5.</small>
            </div>
            <button type="button" data-preview>Preview changes</button>
          </div>
          <div role="status" data-impact></div>
        </section>
      </form>`;
    const form = element.querySelector("form");
    const impact = form.querySelector("[data-impact]");
    let preview;
    function invalidate() {
      preview = null;
      impact.replaceChildren();
    }
    form.oninput = invalidate;
    form.querySelector("[data-reset]").onclick = () => {
      form.reset();
      invalidate();
    };
    element.querySelector("[data-defaults]").onclick = () => {
      form.reset();
      for (const [key] of fields) form.elements.namedItem(key).value = displayValue(key, defaults[key]);
      for (const box of form.querySelectorAll("[name=accept]")) box.checked = defaults.accept.includes(box.value);
      invalidate();
      actions.notice("Recommended defaults loaded. Save to keep them.");
    };

    async function submit(mode) {
      if (form.querySelector("[type=submit]").disabled || !form.reportValidity()) return;
      const values = new FormData(form);
      const override = mode !== "save" && values.has("override");
      const body = {settings:readSettings(values), preview:mode === "preview", apply:mode === "apply", override};
      if (body.apply) {
        if (!preview) return;
        const warning = override ? " This includes manual decisions." : "";
        if (!confirm(`Save all settings and update ${albumCount(preview.count)}?${warning}`)) return;
        body.token = preview.token;
      }
      invalidate();
      const controls = [...element.querySelectorAll("button, input")];
      controls.forEach(control => { control.disabled = true; });
      try {
        const result = await actions.api("/api/settings", body);
        if (body.preview) {
          preview = result;
          impact.innerHTML = `<strong>${albumCount(result.count)} would change</strong>
            <div class="pref-transitions">${result.changes.map(item =>
              `<span>${item.from === item.to ? "Findings changed · " : h(item.from) + " → "}${h(item.to)} <strong>${h(item.count)}</strong></span>`).join("")}</div>
            ${result.count ? '<button type="button" class="primary">Save settings and apply changes</button>' : ""}`;
          if (result.count) impact.querySelector("button").onclick = () => submit("apply");
        } else {
          await actions.reload();
          actions.notice(body.apply ? `Settings saved. Updated ${albumCount(result.count)}.` : "Settings saved.");
        }
      } catch (error) {
        actions.notice(error.message);
      } finally {
        controls.forEach(control => { control.disabled = false; });
      }
    }
    form.onsubmit = event => { event.preventDefault(); submit("save"); };
    form.querySelector("[data-preview]").onclick = () => submit("preview");
  }

  function describeView(query, labels) {
    const codes = query.codes || [];
    const sortLabels = {
      quietest:"Quietest first", loudest:"Loudest first", headroom:"Most headroom", vinyl:"Vinyl score",
      priority:"Worst first", artist:"Artist A–Z", album:"Album A–Z", affected:"Most affected tracks",
      scanned:"Recently scanned", oldest:"Oldest scan", status:"Review status", format:"Audio format", total:"Most tracks"
    };
    return [query.queue || "All", query.artist, query.q && `“${query.q}”`, query.format, query.status,
      query.min_lufs || query.max_lufs ? `${query.min_lufs || "Any"} to ${query.max_lufs || "any"} LUFS` : "",
      codes.map(key => labels[key]).join(query.mode === "all" ? " + " : " or "),
      sortLabels[query.sort] || sortLabels.priority].filter(Boolean).join(" · ");
  }

  async function updateView(actions, body, message) {
    await actions.api("/api/views", body);
    await actions.reload();
    actions.notice(message);
  }

  function nameView(query, actions, previous) {
    const dialog = document.createElement("dialog");
    dialog.className = "pref-dialog";
    dialog.setAttribute("aria-labelledby", "view-title");
    dialog.innerHTML = `<h2 id="view-title">${previous ? "Rename view" : "Save view"}</h2>
      <p>${h(describeView(query, findings))}</p>
      <form>
        <label>View name<input name="name" required maxlength="80" autofocus
            placeholder="e.g. Hi-res to check" value="${h(previous || "")}"></label>
        <p role="alert"></p>
        <button type="button">Cancel</button><button class="primary">Save</button>
      </form>`;
    const field = dialog.querySelector("input");
    const error = dialog.querySelector("[role=alert]");
    dialog.onclose = () => dialog.remove();
    dialog.querySelector("button").onclick = () => dialog.close();
    dialog.querySelector("form").onsubmit = async event => {
      event.preventDefault();
      const name = field.value.trim();
      if (!name) {
        error.textContent = "Enter a name for this view.";
        return;
      }
      if (name === previous) return dialog.close();
      const button = dialog.querySelector(".primary");
      if (button.disabled) return;
      button.disabled = true;
      try {
        const body = previous ? {name:previous, rename:name} : {name, query};
        await updateView(actions, body, previous ? "View renamed." : "View saved.");
        dialog.close();
      } catch (err) {
        error.textContent = err.message;
        button.disabled = false;
      }
    };
    document.body.append(dialog);
    dialog.showModal();
    field.select();
  }

  function renderViews(element, data, actions) {
    const {views, albums} = data;
    element.innerHTML = `
      <div class="pref-heading">
        <div><h1>Saved views</h1>
          <p>Save a search, filters and sort order from Albums. Matching albums update as the library changes.</p></div>
        <button class="primary" data-browse>Browse albums</button>
      </div>
      <section class="pref-views">
        ${views.some(v => v.default) ? "" : '<p class="pref-home">Overview is your start page.</p>'}
        ${views.map((view, i) => `
          <div class="pref-view" data-index="${i}">
            <div>
              <button class="pref-name" data-action="open">${h(view.name)}</button>
              ${view.default ? '<span class="badge review-resolved">Start page</span>' : ""}
              <p>${h(describeView(view.query, findings))}</p>
            </div>
            <strong>${albumCount(selectAlbums(albums, view.query).length)}</strong>
            <div class="pref-buttons">
              <button data-action="default">${view.default ? "Start on Overview" : "Set as start page"}</button>
              <button data-action="rename">Rename</button>
              <button data-action="delete">Delete</button>
            </div>
          </div>`).join("") || '<div class="empty">No views yet. Choose filters in Albums, then click <strong>Save view</strong>.</div>'}
      </section>`;
    element.querySelector("[data-browse]").onclick = () => actions.view({queue:"All"});
    for (const row of element.querySelectorAll("[data-index]")) {
      const view = views[Number(row.dataset.index)];
      row.onclick = async event => {
        const action = event.target.closest("[data-action]")?.dataset.action;
        if (!action) return;
        if (action === "open") return actions.view(view.query);
        if (action === "rename") return nameView(view.query, actions, view.name);
        const remove = action === "delete";
        if (remove && !confirm(`Delete “${view.name}”? Albums and reviews will stay in your library.`)) return;
        const controls = row.querySelectorAll("button");
        controls.forEach(button => { button.disabled = true; });
        const body = remove ? {name:view.name, delete:true} : {name:view.name, default:!view.default};
        try {
          await updateView(actions, body, remove ? "View deleted." : "Start page updated.");
        } catch (err) {
          actions.notice(err.message);
        } finally {
          controls.forEach(button => { button.disabled = false; });
        }
      };
    }
  }

  if (typeof window !== "undefined") {
    Object.assign(window, {renderSettings, renderViews, saveView:(filters, actions) => nameView(filters, actions)});
  }
  if (typeof module !== "undefined") module.exports = {displayValue, readSettings, describeView};
})();
