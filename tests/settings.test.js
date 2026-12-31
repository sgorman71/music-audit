"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {displayValue, readSettings, describeView} = require("../app/static/settings.js");

test("analysis percentages round-trip and album percentages stay in percent", () => {
  const current = {confidence:0.91, spread:0.125, windows:4, min_tracks:3, min_percent:35};
  const values = new URLSearchParams();
  for (const [key, value] of Object.entries(current)) values.set(key, displayValue(key, value));
  assert.equal(values.get("confidence"), "91");
  assert.equal(values.get("spread"), "12.5");
  assert.equal(values.get("min_percent"), "35");
  assert.deepEqual(readSettings(values), {...current, accept:[]});
  values.append("accept", "diagnostic");
  values.append("accept", "uncertain");
  assert.deepEqual(readSettings(values).accept, ["diagnostic", "uncertain"]);
});

test("saved views describe their scope, matching mode and sort", () => {
  const labels = {lossy:"Lossy", diagnostic:"Diagnostic"};
  const filters = {artist:"Test", queue:"All", q:"summer", format:"FLAC", status:"Open",
    codes:["lossy","diagnostic"], mode:"all", sort:"scanned"};
  assert.equal(describeView(filters, labels),
    "All · Test · “summer” · FLAC · Open · Lossy + Diagnostic · Recently scanned");
  assert.match(describeView({...filters, mode:"any"}, labels), /Lossy or Diagnostic/);
  assert.equal(describeView({}, labels), "All · Worst first");
});
