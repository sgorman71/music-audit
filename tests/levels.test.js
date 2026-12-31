"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const ui = require("../app/static/levels.js");
const {selectAlbums, albumParams} = require("../app/static/app.js");
const {readSettings, describeView} = require("../app/static/settings.js");

const albums = [-25,-22.01,-22,-20.01,-20,-4,-3,0,null].map((lufs,id) =>
  ({id,album:"Record",artist:"Band",findings:[],levels:{lufs,peak:-id,vinyl:id}}));
albums.push({id:9,album:"Legacy",artist:"Artist",findings:[]});

test("chart ranges match inclusive filters at both edges and exclude silence", () => {
  const {median, bins, measured} = ui.distribution(albums);
  assert.equal(measured.length,8);
  assert.equal(median,(-20.01-20)/2);
  for (const bin of bins) assert.equal(selectAlbums(albums,{min_lufs:bin.min,max_lufs:bin.max}).length,bin.count);
  assert.equal(bins[0].count,2);
  assert.equal(bins.at(-1).count,3);
  assert.match(ui.overview([],String),/No loudness/);
  assert.match(ui.overview(albums,String),/8 of 10 measured/);
});

test("level sorting always places unknowns last and ranges survive navigation", () => {
  for (const [sort,first] of Object.entries({quietest:0,loudest:7,headroom:8,vinyl:8})) {
    const result = selectAlbums(albums,{sort});
    assert.equal(result[0].id,first);
    assert.ok(!Number.isFinite(result.at(-1).levels?.lufs));
  }
  const filters = {min_lufs:"-22",max_lufs:"-20",sort:"quietest"};
  const saved = Object.fromEntries(albumParams(filters));
  assert.equal(describeView(saved,{}),"All · -22 to -20 LUFS · Quietest first");
  assert.deepEqual(selectAlbums(albums,saved).map(a => a.id),[2,3,4]);
});

test("album guidance distinguishes CD evidence and uncertainty, never inserts arbitrary markup", () => {
  const levels = {lufs:-21,library_median:-14,lr:0,edge_db:-46,rpm:33.33,peak:"<script>"};
  const album = {levels,findings:["quiet_verified","vinyl_possible"]};
  const html = ui.albumDetail(album);
  assert.match(html,/match other CD rips/);
  assert.match(html,/7.0 LU quieter/);
  assert.match(html,/33.33 RPM/);
  assert.match(html,/-46.0 LUFS/);
  assert.equal(html, ui.albumDetail({...album, levels:{...levels, peak:null}}));
  assert.equal(html.includes(levels.peak), false);
  assert.doesNotMatch(html, /NaN|undefined/);
  assert.ok(ui.metrics({...levels, peak:0}).includes("0.00 dBTP"));
  assert.match(ui.albumDetail({...album,findings:["attenuation"]}),/trusted copy/);
  assert.match(ui.albumDetail({}),/No loudness measurements/);
  assert.equal(ui.trackMeter({lufs:null}),"");
  assert.match(ui.trackMeter(levels),/-21.0 LUFS/);
});

test("level settings preserve signed values, coverage percentages and accepted findings", () => {
  const current = {quiet_lufs:-19.5,low_peak:-6,level_tracks:3,level_percent:60,
    imbalance_db:4,dynamic_plr:15,vinyl_possible:50,vinyl_probable:80};
  assert.deepEqual(readSettings(new URLSearchParams({...current,accept:"quiet_dynamic"})),
    {...current,accept:["quiet_dynamic"]});
});
